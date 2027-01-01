"""企业身份来源、网关授权、委托边界与目录管理。"""

import asyncio
import json
import secrets
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from starlette.testclient import TestClient

from app import catalog
from app.connectors import enterprise as ent, mcp_runtime, oauth, uniconnect as uc, zhiying_bridge
from app.connectors.gateway_identity import HEADER, ISSUER


@pytest.fixture
def settings(monkeypatch):
    values = {
        "ZHIYING_URL": "https://desk.example.com",
        "UNICONNECT_ZHIYING_MCP_URL": "https://connect.example.com/servers/desk/mcp",
        "UNICONNECT_BASE_URL": "https://connect.example.com",
        "UNICONNECT_READER_ROLE_ID": "reader",
        "ZHIYING_IDENTITY_ISSUER": "https://idp.example.com",
        "ZHIYING_IDENTITY_KIND": "employee_number",
        "ZHIYING_DELEGATION_SECRET": secrets.token_hex(32),
        "ZHIYING_DIRECTORY_SECRET": secrets.token_hex(32),
        "CONNECTOR_OAUTH_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


def sso(number, **claims):
    return catalog.find_or_create_oidc_user(
        provider="enterprise", issuer="https://idp.example.com", tenant_id="default", org_id=None,
        claims={"sub": "subject-" + number, "employee_number": number, **claims},
    )["id"]


def test_identity_is_verified_unique_and_tenant_scoped(settings, monkeypatch):
    a = sso("E001", phone_number="+8613800000000", phone_number_verified=True)
    b = sso("E002", phone_number="+8613900000000", phone_number_verified=False)
    assert ent.identity(a, "default")["value"] == "E001"
    with pytest.raises(oauth.OAuthError):
        ent.identity(a, "other")
    monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "phone_number")
    assert ent.identity(a, "default")["value"] == "+8613800000000"
    with pytest.raises(oauth.OAuthError):
        ent.identity(b, "default")
    monkeypatch.setenv("ZHIYING_IDENTITY_ISSUER", "https://other.example.com")
    with pytest.raises(oauth.OAuthError):
        ent.identity(a, "default")
    monkeypatch.setenv("ZHIYING_IDENTITY_ISSUER", "https://idp.example.com")
    monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "employee_number")
    catalog.find_or_create_oidc_user(
        provider="enterprise", issuer="https://idp.example.com", tenant_id="default", org_id=None,
        claims={"sub": "duplicate", "employee_number": "E001"},
    )
    with pytest.raises(oauth.OAuthError):
        ent.identity(a, "default")
    monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "platform_user_id")
    monkeypatch.setenv("ZHIYING_PLATFORM_ISSUER", "urn:uniemployee:local")
    local = catalog.users.create_user("local", "unused", user_id="local-user")
    assert ent.identity(local, "default")["value"] == local
    with pytest.raises(oauth.OAuthError):
        ent.identity(local, "other")


def test_managed_enterprise_provisions_and_isolates(settings, monkeypatch):
    config = dict(transport="http", url=settings["UNICONNECT_ZHIYING_MCP_URL"],
                  auth_type=uc.ENTERPRISE, tool_policy={"mode": "read_only"})
    oauth.validate_connector_config(config)
    catalog.create_connector("desk", "知应", config=config)
    a, b = sso("E001"), sso("E002")
    catalog.replace_connector_user_assignments("desk", "default", [a, b])
    key_a, key_b = ("desk", a, "default"), ("desk", b, "default")
    requests = []
    issued = []

    async def downstream(subject, purpose, account_id=None, ticket_id=None):
        requests.append((subject, purpose, account_id, ticket_id))
        account = {"E001": "1", "E002": "2"}[subject["value"]]
        if purpose == "resolve":
            return {"id": account, "username": "user" + account}
        assert account_id == account
        return [{"id": int(account), "title": "ticket-" + account, "status": "处理中"}]

    def gateway(request):
        path = request.url.path
        if path.startswith("/rbac/roles/"):
            return httpx.Response(200, json={"scope": "global", "permissions": uc.PERMISSIONS})
        if path == "/tokens":
            body = json.loads(request.content)
            issued.append(body["user_email"])
            return httpx.Response(200, json={"access_token": "gateway-" + str(len(issued)),
                "token": {"user_email": body["user_email"], "server_id": "desk", "id": secrets.token_hex(8)}})
        return httpx.Response(201)

    async def discover(*args, **kwargs):
        return None, [SimpleNamespace(name="list-service-tickets", metadata={"readOnlyHint": True})], config["tool_policy"]

    monkeypatch.setattr(ent, "request", downstream)
    monkeypatch.setattr(uc, "admin", lambda: httpx.AsyncClient(
        base_url="https://connect.example.com", transport=httpx.MockTransport(gateway)))
    monkeypatch.setattr(mcp_runtime, "connector_tools", discover)

    async def provision():
        assert await ent.ensure(key_a)
        assert await ent.ensure(key_b)
        assert not await ent.ensure(key_a)

    asyncio.run(provision())
    assert len(issued) == 2
    assert uc.lookup(issued[0])["identity"]["value"] == "E001"
    assert uc.lookup(issued[1])["identity"]["value"] == "E002"
    assert "token" not in uc.lookup(issued[0])
    secret = secrets.token_hex(32)
    bridge = zhiying_bridge.create_app(settings["ZHIYING_URL"], secret, uc.lookup,
                                       {"mcp": "aud", "rest": "rest"}, managed=True, publish_rest=True)
    with TestClient(bridge) as client:
        def call(principal, name="list_service_tickets"):
            now = int(time.time())
            signed = jwt.encode(dict(iss=ISSUER, aud="aud", id=principal, iat=now,
                                     exp=now + 30, jti=secrets.token_hex(8)), secret)
            return client.post("/mcp", headers={HEADER: signed, "Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": name, "arguments": {}}}).json()["result"]

        assert json.loads(call(issued[0])["content"][0]["text"])[0]["id"] == 1
        assert json.loads(call(issued[1])["content"][0]["text"])[0]["id"] == 2
        assert json.loads(call(issued[1], "rest")["content"][0]["text"])[0]["id"] == 2
        ent.suspend(key_a)
        assert call(issued[0], "rest")["isError"]
        assert uc.lookup(issued[0]) is None
        assert call(issued[0])["isError"]
        catalog.replace_connector_user_assignments("desk", "default", [a])
        assert uc.lookup(issued[1]) is None

    async def recovery():
        ent.suspend(key_a)
        assert uc.lookup(issued[0]) is None
        assert await ent.ensure(key_a)
        assert uc.lookup(issued[0])
        uc.invalidate(issued[0])
        ent.suspend(key_a)
        with pytest.raises(oauth.OAuthError, match="撤销"):
            await ent.ensure(key_a)

    asyncio.run(recovery())


def test_directory_control_plane_uses_separate_key(settings, monkeypatch):
    seen = []
    original = httpx.AsyncClient

    def handle(request):
        token = request.headers["authorization"].split()[1]
        claims = jwt.decode(token, settings["ZHIYING_DIRECTORY_SECRET"], algorithms=["HS256"],
                            audience="zhiying-directory", issuer="uniemployee")
        seen.append(claims)
        if request.method == "GET":
            return httpx.Response(200, json=[{"kind": "employee_number", "issuer": settings["ZHIYING_IDENTITY_ISSUER"], "value": "E001"}])
        return httpx.Response(201, json={"ok": True})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    async def run():
        result = await ent.directory("default", "list")
        assert result["items"][0]["value"] == "E001"
        await ent.directory("default", "create", "E001", 1)
        await ent.directory("default", "delete", "E001")

    asyncio.run(run())
    assert [c["purpose"] for c in seen] == ["directory:list", "directory:create", "directory:delete"]
    assert seen[1]["identity"]["tenant"] == "default" and seen[1]["account_id"] == "1"
    assert len({c["jti"] for c in seen}) == 3


def test_reset_grant_is_tenant_scoped(settings, monkeypatch):
    from fastapi import HTTPException
    from app.routes.connectors import EnterpriseResetInput, reset_enterprise

    catalog.create_connector("desk", "知应", config={
        "transport": "http", "url": settings["UNICONNECT_ZHIYING_MCP_URL"],
        "auth_type": uc.ENTERPRISE, "tool_policy": {"mode": "read_only"},
    })
    user = sso("E001")
    async def noop(*args):
        pass
    monkeypatch.setattr(uc, "drain", noop)
    async def run():
        with pytest.raises(HTTPException) as exc:
            await reset_enterprise("desk", EnterpriseResetInput(user_id=user),
                                   {"id": "admin", "tenant_id": "other"})
        assert exc.value.status_code == 404
        result = await reset_enterprise("desk", EnterpriseResetInput(user_id=user),
                                        {"id": "admin", "tenant_id": "default"})
        assert result == {"ok": True}
    asyncio.run(run())


def test_directory_import_validates_and_reports_partial_failures(settings, monkeypatch):
    from fastapi import HTTPException
    from app.routes.connectors import EnterpriseDirectoryImport, import_enterprise_directory

    async def save(tenant, action, value, account_id):
        assert tenant == "default" and action == "create"
        if value == "E002":
            raise oauth.OAuthError("映射已存在")

    monkeypatch.setattr(ent, "directory", save)
    admin = {"id": "admin", "username": "admin", "tenant_id": "default"}
    async def run():
        duplicate = EnterpriseDirectoryImport(entries=[
            {"value": "E001", "account_id": 1}, {"value": "E001", "account_id": 2}])
        with pytest.raises(HTTPException):
            await import_enterprise_directory(duplicate, admin)
        batch = EnterpriseDirectoryImport(entries=[
            {"value": "E001", "account_id": 1}, {"value": "E002", "account_id": 2}])
        result = await import_enterprise_directory(batch, admin)
        assert result == {"created": 1, "failures": [{"row": 2, "error": "映射已存在"}]}

    asyncio.run(run())


def test_legacy_identity_migration_backfills_only_verified_phone():
    import sqlite3
    from app.catalog.db import _migrate_user_identities

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
      CREATE TABLE users(id TEXT PRIMARY KEY);
      CREATE TABLE user_identities(id TEXT PRIMARY KEY,user_id TEXT,issuer TEXT,employee_no TEXT,claims TEXT);
      INSERT INTO user_identities VALUES('a','u1','issuer',' E1 ','{"phone_number":"+8613800000000","phone_number_verified":true}');
      INSERT INTO user_identities VALUES('b','u2','issuer','E2','{"phone_number":"+8613900000000","phone_number_verified":false}');
    """)
    _migrate_user_identities(con)
    rows = con.execute("SELECT employee_no,verified_phone FROM user_identities ORDER BY id").fetchall()
    assert [(r["employee_no"], r["verified_phone"]) for r in rows] == [("E1", "+8613800000000"), ("E2", "")]
    _migrate_user_identities(con)
    con.close()


@pytest.fixture
def sms_sink(monkeypatch):
    from fastapi import FastAPI, Header
    from scripts.uniconnect.lab import serve
    app = FastAPI()
    codes = {}
    token = secrets.token_hex(32)

    @app.post("/sms")
    def accept(body: dict, authorization: str = Header()):
        assert authorization == "Bearer " + token
        codes[body["app"], body["phone"]] = body["code"]
        return {"ok": True}

    with serve(app, "off") as port:
        monkeypatch.setenv("SMS_TOKEN", token)
        monkeypatch.setenv("SMS_URL", f"http://127.0.0.1:{port}/sms")
        yield codes


@pytest.mark.slow
@pytest.mark.skipif(__import__("os").getenv("UE_ENTERPRISE_LAB") != "1",
                    reason="requires Docker ContextForge and local 知应")
@pytest.mark.parametrize("mobile", [False, True], ids=["oidc", "mobile"])
def test_real_enterprise_gateway(settings, monkeypatch, tmp_path, sms_sink, mobile):
    import os
    import subprocess
    import uuid
    from pathlib import Path

    from scripts.uniconnect.lab import bridge, gateway, register

    desk = Path(os.environ.get("ZHIYING_DIR", Path.home() / "coding/kefu--demo"))
    phones = {"linxiao": "+8613800000001", "lisi": "+8613800000002"}
    if mobile:
        from app.routes import mobile as mobile_routes
        monkeypatch.setattr(mobile_routes, "generate_code", lambda: "123456")
        monkeypatch.setattr(mobile_routes, "_sent", {})
        monkeypatch.setenv("ZHIYING_AUTO_MOBILE", "1")
        monkeypatch.setenv("ZHIYING_TRUST_ADMIN_MOBILE", "1")
        monkeypatch.setenv("ZHIYING_PLATFORM_ISSUER", "urn:uniemployee:lab")
        monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "platform_user_id")
        monkeypatch.setenv("OIDC_ISSUER", "")

    sessions = {}

    def phone_login(client, app, name):
        prefix = "/api/mobile" if app == "zhiying" else "/api/auth/mobile"
        phone = phones[name]
        path = prefix+"/login"
        result = client.post(path+"/send", json={"phone": phone}).raise_for_status()
        assert result.json() == {"ok": True}
        assert client.post(path+"/send", json={"phone": phone}).status_code == 429
        assert sms_sink[app, phone] == "123456"
        assert client.post(path, json={"phone": phone, "code": "000000"}).status_code == 400
        data = {"phone": phone, "code": "123456"}
        response = client.post(path, json=data).raise_for_status().json()
        if app == "uniemployee":
            sessions[name] = response["token"]
            client.headers["Authorization"] = "Bearer " + response["token"]
        assert client.post(path, json=data).status_code == 400
        assert client.get(prefix).json()["suffix"] == phone[-4:]
        return response

    env = {**os.environ, "ZHIYING_DELEGATION_TENANTS": "default"}
    with subprocess.Popen(
        ["node", "scripts/uniconnect/desk.mjs", str(desk / "server.js")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env,
    ) as process:
        try:
            init = json.loads(process.stdout.readline())
            base = "http://127.0.0.1:" + str(init["port"])
            monkeypatch.setenv("ZHIYING_URL", base)
            accounts = {a["username"]: a for a in init["accounts"]}
            ids = {}

            def desk_phones(changes):
                with httpx.Client(base_url=base, trust_env=False) as mgr:
                    mgr.post("/api/login", json=accounts["admin"]).raise_for_status()
                    rows = mgr.get("/api/users").raise_for_status().json()
                    for row in rows:
                        if row["username"] in changes:
                            mgr.post("/api/users", json={**row, "enabled": True,
                                "phone": changes[row["username"]]}).raise_for_status()
                    return {r["username"]: r for r in mgr.get("/api/users").json()}

            if mobile:
                users = desk_phones({"lisi": phones["lisi"]})
                assert not users["lisi"]["phone_verified"]
            for name in ("linxiao", "lisi"):
                with httpx.Client(base_url=base, trust_env=False) as client:
                    user = (phone_login(client, "zhiying", name) if mobile and name == "lisi" else
                            client.post("/api/login", json=accounts[name]).raise_for_status().json())
                    ids[name] = user["id"]
                    client.post("/api/tickets", json={
                        "title": "企业测试-" + name, "description": "隔离验证",
                        "department": "信息技术部", "key": str(uuid.uuid4()),
                    }).raise_for_status()
            if mobile:
                # 先准备工单，再由管理员预登记。此后 linxiao 不登录知应。
                rows = desk_phones({"linxiao": phones["linxiao"]})
                assert not rows["linxiao"]["phone_verified"]
                assert rows["linxiao"]["trusted_registration"]
            with gateway() as (admin, secret, ip):
                role = admin.post("/v1/rbac/roles", json={
                    "name": "enterprise_reader", "scope": "global", "permissions": uc.PERMISSIONS,
                }).raise_for_status().json()
                session = tmp_path / "session"
                session.touch(mode=0o600)
                session.write_text(admin.headers["Authorization"].split()[1])
                monkeypatch.setenv("UNICONNECT_SESSION_FILE", str(session))
                monkeypatch.setenv("UNICONNECT_READER_ROLE_ID", role["id"])
                monkeypatch.setenv("UNICONNECT_BASE_URL", str(admin.base_url).rstrip("/"))
                monkeypatch.setenv("IDENTITY_CLAIMS_SECRET", secret)
                audiences = {}
                with bridge(base, secret, uc.lookup, audiences, managed=True) as port:
                    endpoint = register(admin, f"http://{ip}:{port}", audiences)
                    monkeypatch.setenv("UNICONNECT_ZHIYING_MCP_URL", endpoint)
                    config = dict(transport="http", url=endpoint, auth_type=uc.ENTERPRISE,
                                  tool_policy={"mode": "read_only"})
                    catalog.create_connector("desk", "知应", config=config)
                    if mobile:
                        from app import auth
                        from app.main import app
                        from scripts.uniconnect.lab import serve
                        password = secrets.token_urlsafe(20)
                        mgr = catalog.users.create_user("mobile-admin", auth.hash_password(password), role="admin")
                        headers = {"Authorization": "Bearer "+auth.create_token(catalog.get_user(mgr))}
                        manager = TestClient(app, headers=headers)
                        a, b = [manager.post("/api/admin/users", json={"username":n, "password":password,
                                "phone":phones[n]}).raise_for_status().json()["id"] for n in phones]
                        assert "mobile" not in ent.identity(a, "default")
                        assert desk_phones({})["lisi"]["phone_verified"]
                        with serve(app, "off") as web:
                            for n in phones:
                                with httpx.Client(base_url=f"http://127.0.0.1:{web}", trust_env=False) as client:
                                    phone_login(client, "uniemployee", n)
                    else:
                        a, b = sso("E001"), sso("E002")
                    if not mobile:
                        catalog.replace_connector_user_assignments("desk", "default", [a, b])

                    async def verify():
                        if mobile:
                            with pytest.raises(oauth.OAuthError):
                                await ent.ensure(("desk", a, "default"))
                            assert not (await ent.directory("default", "list"))["items"]
                            return
                        await ent.directory("default", "create", "E001", ids["linxiao"])
                        await ent.directory("default", "create", "E002", ids["lisi"])
                        keys = [("desk", u, "default") for u in (a, b)]
                        await asyncio.gather(*(ent.ensure(key) for key in keys))
                        for key, name, other in zip(keys, ("linxiao", "lisi"), ("lisi", "linxiao")):
                            _, tools, policy = await mcp_runtime.connector_tools(*key, managed=True)
                            tool = next(t for t in mcp_runtime.visible_tools(tools, policy) if t.name == "desk-list-service-tickets")
                            result = str(await tool.ainvoke({}))
                            assert "企业测试-" + name in result
                            assert "企业测试-" + other not in result
                        await ent.directory("default", "delete", "E001")
                        with pytest.raises(oauth.OAuthError):
                            await ent.ensure(keys[0])
                        ent.suspend(keys[0])
                        assert uc.lookup(uc.binding(keys[0])["principal"]) is None

                    asyncio.run(verify())

                    # 通过平台登录态、数字员工和 SSE 走完整问答链路。
                    from app import agent_runs, auth, runtime, traces
                    from app.main import app
                    from langgraph.checkpoint.memory import InMemorySaver
                    from langgraph.store.memory import InMemoryStore
                    from scripts.uniconnect.lab import serve
                    from test_zhiying_self_service import chat, use_model

                    monkeypatch.setattr(runtime, "_lock", asyncio.Lock())
                    monkeypatch.setattr(runtime, "_store", InMemoryStore())
                    monkeypatch.setattr(runtime, "_checkpointer", InMemorySaver())
                    for attr in ("_agents", "_skill_bindings", "_mcp_clients"):
                        monkeypatch.setattr(runtime, attr, {})
                    agent_runs.init_tables()
                    monkeypatch.setattr(traces, "DB", tmp_path / "traces.db")
                    model = use_model(monkeypatch)
                    catalog.create_employee({"id": "desk-reader", "name": "知应客服",
                        "model": model, "persona": "查询本人工单", "connectors": ["desk"]})
                    for user_id in (a, b):
                        catalog.assign_employee(user_id, "desk-reader")
                    # 恢复刚才删除的映射，再从用户会话发起调用。
                    if not mobile:
                        asyncio.run(ent.directory("default", "create", "E001", ids["linxiao"]))
                    with serve(app, "off") as web:
                        for user_id, name, other in ((a, "linxiao", "lisi"), (b, "lisi", "linxiao")):
                            token = sessions[name] if mobile else auth.create_token(catalog.get_user(user_id))
                            with httpx.Client(base_url=f"http://127.0.0.1:{web}", trust_env=False,
                                              timeout=60, headers={"Authorization": "Bearer " + token}) as client:
                                answer = chat(client)
                                assert "企业测试-" + name in answer
                                assert "企业测试-" + other not in answer
                    if mobile:
                        rows = asyncio.run(ent.directory("default", "list"))["items"]
                        assert {x["value"]: x["account_id"] for x in rows} == {a: ids["linxiao"], b: ids["lisi"]}
                        users = manager.get("/api/admin/users?page=1").json()["items"]
                        assert all(u["phone_verified"] for u in users if u["id"] in (a,b))
                        assert all(phones[n] not in str(users) for n in phones)
                        assert not desk_phones({})["linxiao"]["phone_verified"]
                        desk_phones({"lisi": ""})
                        with pytest.raises(oauth.OAuthError):
                            asyncio.run(ent.ensure(("desk", b, "default")))
                        manager.put(f"/api/admin/users/{b}/mobile", json={"phone":""}).raise_for_status()
                        assert "mobile" not in ent.identity(b, "default")
                        asyncio.run(ent.directory("default", "delete", a))
                        with pytest.raises(oauth.OAuthError):
                            asyncio.run(ent.ensure(("desk", a, "default")))
        finally:
            process.terminate()


def test_mobile_verification_is_account_scoped(settings, monkeypatch, sms_sink):
    from app import auth
    from app.main import app
    from app.routes import mobile
    monkeypatch.setattr(mobile, "_pending", {})
    monkeypatch.setattr(mobile, "_sent", {})
    monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "platform_user_id")
    monkeypatch.setenv("ZHIYING_PLATFORM_ISSUER", "urn:uniemployee:test")
    monkeypatch.setenv("ZHIYING_AUTO_MOBILE", "1")
    a, b = [catalog.users.create_user(n, "!test") for n in ("a", "b")]
    client = TestClient(app)
    path = "/api/auth/mobile/"
    phone = "13800000001"
    assert client.post(path+"send", json={"phone": phone}).status_code == 401

    def login(uid):
        client.headers["Authorization"] = "Bearer "+auth.create_token(catalog.get_user(uid))

    login(a)
    assert client.post(path+"send", json={"phone": phone}).is_success
    code = sms_sink["uniemployee", "+86"+phone]
    payload = {"phone": phone, "code": code}
    login(b)
    assert client.post(path+"verify", json=payload).status_code == 400
    login(a)
    assert client.post(path+"verify", json=payload).is_success
    assert ent.identity(a, "default")["mobile"] == "+86"+phone
    login(b)
    mobile._sent.clear()
    assert client.post(path+"send", json={"phone": phone}).is_success
    payload["code"] = sms_sink["uniemployee", "+86"+phone]
    assert client.post(path+"verify", json=payload).status_code == 409
    assert "mobile" not in ent.identity(b, "default")
    mobile._sent.clear()
    assert client.post(path+"send", json={"phone": phone}).is_success
    code = sms_sink["uniemployee", "+86"+phone]
    for _ in range(5):
        assert client.post(path+"verify", json={"phone": phone, "code": "x"}).status_code == 400
    assert client.post(path+"verify", json={"phone": phone, "code": code}).status_code == 400


def test_admin_mobile_lifecycle(settings, monkeypatch, sms_sink):
    from app import auth
    from app.main import app
    from app.routes import mobile
    monkeypatch.setattr(mobile, "_sent", {})
    monkeypatch.setattr(mobile, "_pending", {})
    monkeypatch.setattr(mobile, "generate_code", lambda: "123456")
    monkeypatch.setenv("ZHIYING_IDENTITY_KIND", "platform_user_id")
    monkeypatch.setenv("ZHIYING_PLATFORM_ISSUER", "urn:uniemployee:test")
    monkeypatch.setenv("ZHIYING_AUTO_MOBILE", "1")

    def session(uid):
        return TestClient(app, headers={"Authorization": "Bearer "+auth.create_token(catalog.get_user(uid))})

    admin = session(catalog.users.create_user("mgr", "!test", role="admin"))
    create = {"username":"alice", "phone":"13800000001", "password":secrets.token_urlsafe(16)}
    uid = admin.post("/api/admin/users", json=create).raise_for_status().json()["id"]
    assert admin.post("/api/admin/users", json={**create,"username":"bob"}).status_code == 409
    assert not catalog.get_user_by_username("bob")
    assert create["phone"] not in admin.get("/api/admin/users").text
    url = f"/api/admin/users/{uid}/mobile"
    user = session(uid)
    assert user.put(url, json={"phone":""}).status_code == 403
    other = session(catalog.users.create_user("other", "!test", role="admin", tenant_id="other"))
    assert other.put(url, json={"phone":""}).status_code == 404
    assert "mobile" not in ent.identity(uid,"default")
    first = {"phone":create["phone"], "code":"123456"}
    second = {"phone":"13800000002","code":"123456"}
    send, verify = "/api/auth/mobile/send", "/api/auth/mobile/verify"
    assert user.post(send, json=second).status_code == 409
    user.post(send, json=first).raise_for_status()
    admin.put(url, json=second).raise_for_status()
    assert user.post(verify, json=first).status_code == 400
    mobile._sent.clear()
    user.post(send, json=second).raise_for_status()
    user.post(verify, json=second).raise_for_status()
    assert ent.identity(uid,"default")["mobile"] == "+86"+second["phone"]
    admin.put(url, json={"phone":""}).raise_for_status()
    assert "mobile" not in ent.identity(uid,"default")


def test_phone_login_local_only_and_revision(settings, monkeypatch):
    from app.main import app
    from app.routes import mobile
    from app.routes import auth as login_routes
    monkeypatch.setattr(login_routes, "_LOGIN_FAILS", {})
    monkeypatch.setattr(mobile, "_sent", {})
    monkeypatch.setattr(mobile, "_pending", {})
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOCAL_SMS_TEST", "1")
    monkeypatch.setenv("OIDC_ISSUER", "")
    monkeypatch.setenv("ENTERPRISE_TENANT_ID", "default")
    monkeypatch.delenv("SMS_TOKEN", raising=False)
    monkeypatch.delenv("SMS_URL", raising=False)
    phone = "+8613800000099"
    uid = catalog.users.create_user("local-login", "!test", phone=phone)
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 1234))
    path = "/api/auth/mobile/login"
    payload = {"phone":phone, "code":"123456"}

    def send():
        mobile._sent.clear()
        return client.post(path+"/send", json={"phone":phone})

    assert client.post(path, json=payload).status_code == 400
    send().raise_for_status()
    assert client.post(path, json=payload, headers={"X-Forwarded-For":"192.0.2.1"}).status_code == 400
    monkeypatch.setenv("APP_ENV", "production")
    assert client.post(path, json=payload).status_code == 400
    assert send().status_code == 503
    monkeypatch.setenv("APP_ENV", "development")
    result = client.post(path, json=payload).raise_for_status().json()
    assert result["user"]["id"] == uid
    assert client.post(path, json=payload).status_code == 400
    row = mobile.registration(catalog.get_user(uid))
    assert row["revision"].startswith("confirmed:")
    send().raise_for_status()
    client.post(path, json=payload).raise_for_status()
    assert mobile.registration(catalog.get_user(uid))["revision"] == row["revision"]
    send().raise_for_status()
    with uc.transaction() as con:
        catalog.users.set_mobile(con, "default", uid, phone)
    assert client.post(path, json=payload).status_code == 400
    send().raise_for_status()
    catalog.update_user(uid, status="disabled")
    assert client.post(path, json=payload).status_code == 400


def test_desk_identity_error_stops_before_model(settings, monkeypatch):
    from app import runtime, streaming

    async def denied(key):
        raise ent.DeskIdentityError("请先在 UniEmployee 验证预留手机号，再查询知应工单。")

    async def noop(*args):
        pass

    monkeypatch.setenv("MCP_DISABLED", "0")
    monkeypatch.setitem(streaming.conv_emp_map, "c_desk_denied", "desk-reader")
    monkeypatch.setattr(runtime, "_lock", asyncio.Lock())
    monkeypatch.setattr(runtime, "ensure_user_memory", noop)
    monkeypatch.setattr(ent, "ensure", denied)
    monkeypatch.setattr(ent, "suspend", lambda key: None)
    monkeypatch.setattr(catalog, "get_effective_config", lambda *a: {
        "mcp_servers": {"desk": {"auth_type": uc.ENTERPRISE}}})

    async def run():
        return [json.loads(line[6:]) async for line in streaming._stream_run(
            "c_desk_denied", {"messages": [{"role": "user", "content": "我的工单"}]}, user_id="test")]

    events = asyncio.run(run())
    assert events[-1]["error_code"] == "desk_identity"
    assert "验证预留手机号" in events[-1]["message"]
