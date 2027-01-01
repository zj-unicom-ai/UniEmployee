"""Opt-in: real gateway, real 知应, UniEmployee HTTP login, runtime and chat."""

import asyncio
import json
import os
import secrets
from contextlib import closing

import httpx
import pytest
from app import agent_runs, auth, catalog, compiler, runtime, traces
from app.connectors import oauth
from app.connectors import uniconnect as uc
from cryptography.fernet import Fernet
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore


@pytest.fixture
def managed_env(monkeypatch, tmp_path):
    # Each parametrized server runs on a fresh event loop.
    monkeypatch.setattr(runtime, "_lock", asyncio.Lock())
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("OIDC_ISSUER", "")
    monkeypatch.delenv("MCP_DISABLED", raising=False)
    monkeypatch.setattr(runtime, "_store", InMemoryStore())
    monkeypatch.setattr(runtime, "_checkpointer", InMemorySaver())
    for attr in ("_agents", "_skill_bindings", "_mcp_clients"):
        monkeypatch.setattr(runtime, attr, {})
    monkeypatch.setattr(runtime, "WORKSPACE_DATA", tmp_path / "data")
    monkeypatch.setattr(compiler, "WORKSPACE_DATA", tmp_path / "data")
    monkeypatch.setattr(traces, "DB", tmp_path / "traces.db")
    agent_runs.init_tables()


def setup_accounts(endpoint, model):
    config = {
        "transport": "http",
        "url": endpoint,
        "auth_type": uc.MODE,
        "tool_policy": {"mode": "read_only"},
    }
    oauth.validate_connector_config(config)
    catalog.create_connector("desk", "知应客服工单", config=config)
    catalog.create_employee(
        {
            "id": "desk-reader",
            "name": "知应客服",
            "model": model,
            "persona": "查询用户工单时调用 desk-list-service-tickets。只回答本人工单的完整标题，原样保留英文标题。",
            "connectors": ["desk"],
        }
    )
    password = secrets.token_urlsafe(18)
    for user in ["linxiao", "lisi"]:
        catalog.users.create_user(user, auth.hash_password(password), user_id=user)
        catalog.assign_employee(user, "desk-reader")
    return password


def client_at(url, user, password):
    c = httpx.Client(base_url=url, trust_env=False, timeout=90)
    session = (
        c.post(
            "/api/auth/login?desktop=true",
            json={"username": user, "password": password},
        )
        .raise_for_status()
        .json()
    )
    c.desktop_refresh = session["refresh_token"]
    c.headers["Authorization"] = "Bearer " + session["token"]
    return closing(c)


def do_bind(client, token):
    path = "/api/connectors/desk/zhiying"
    info = client.post(path, json={"token": token}).raise_for_status().json()["account"]
    result = client.post(path, json={"token": token, "confirm_id": info["id"]})
    if not result.is_success:
        print(result.json().get("detail"))
    result.raise_for_status()
    assert result.json()["account"] == info
    assert token not in result.text
    return info


def chat(c):
    cid = (
        c.post("/api/employees/desk-reader/conversations")
        .raise_for_status()
        .json()["conversation_id"]
    )
    response = c.post(
        f"/api/conversations/{cid}/messages",
        json={"message": "查询我在知应的工单，列出完整标题"},
    ).raise_for_status()
    body = response.text

    assert c.get("/api/runs/" + response.headers["x-run-id"]).json()["status"] == "done"
    events = [
        json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")
    ]
    assert any(
        e["type"] == "tool"
        and e["status"] == "end"
        and e["name"] in ("desk-list-service-tickets", "desk-rest")
        for e in events
    )
    return "".join(e["content"] for e in events if e["type"] == "token")


def use_model(monkeypatch):
    if os.getenv("UE_LIVE_MODEL") == "1":
        return os.environ["MODEL_NAME"]
    from langchain_core.language_models.fake_chat_models import (
        FakeMessagesListChatModel,
    )
    from langchain_core.messages import AIMessageChunk, ToolMessage
    from langchain_core.outputs import ChatGenerationChunk

    class ToolModel(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _stream(self, messages, *args, **kwargs):
            if isinstance(messages[-1], ToolMessage):
                answer = AIMessageChunk(content="工单结果 " + str(messages[-1].content))
            else:
                answer = AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {
                            "name": "desk-list-service-tickets",
                            "id": "call_1",
                            "args": "{}",
                            "index": 0,
                        }
                    ],
                )
            yield ChatGenerationChunk(message=answer)

    monkeypatch.setattr(compiler, "_init_model", lambda _: ToolModel(responses=[]))
    return "lab"


@pytest.fixture
def managed_binding(monkeypatch, managed_env):
    from types import SimpleNamespace

    from app.connectors import mcp_runtime

    endpoint = "https://connect.example.com/servers/tickets/mcp"
    monkeypatch.setenv("UNICONNECT_ZHIYING_MCP_URL", endpoint)
    monkeypatch.setenv("ZHIYING_URL", "https://desk.example.com")
    monkeypatch.setenv("UNICONNECT_READER_ROLE_ID", "reader")
    setup_accounts(endpoint, "lab")
    principal = []
    token = "zy_" + secrets.token_hex(24)
    personal = secrets.token_hex(24)

    def gateway_mock(request):
        path = request.url.path
        if path == "/rbac/roles/reader":
            return httpx.Response(
                200, json={"scope": "global", "permissions": uc.PERMISSIONS}
            )
        if path == "/auth/email/admin/users":
            body = json.loads(request.content)
            assert not body["is_admin"]
            principal.append(body["email"])
        elif path == "/tokens":
            body = json.loads(request.content)
            assert body["user_email"] == principal[0]
            assert body["scope"] == {
                "server_id": "tickets",
                "permissions": uc.PERMISSIONS,
            }
            return httpx.Response(
                200,
                json={
                    "access_token": personal,
                    "token": {
                        "id": "t1",
                        "user_email": principal[0],
                        "server_id": "tickets",
                    },
                },
            )
        else:
            assert path == f"/rbac/users/{principal[0]}/roles"
        return httpx.Response(201)

    async def inspect_key(value):
        assert value == token
        return {"id": "1", "username": "linxiao"}

    async def discover(*key, bearer_token, managed):
        assert managed and bearer_token == personal
        return (
            None,
            [SimpleNamespace(name="list", metadata={"readOnlyHint": True})],
            {"mode": "read_only"},
        )

    monkeypatch.setattr(
        uc,
        "admin",
        lambda: httpx.AsyncClient(
            base_url="https://connect.example.com",
            transport=httpx.MockTransport(gateway_mock),
        ),
    )
    monkeypatch.setattr(uc, "inspect_key", inspect_key)
    monkeypatch.setattr(mcp_runtime, "connector_tools", discover)
    key = ("desk", "linxiao", "default")
    asyncio.run(uc.bind(key, token, "1"))
    return key, principal[0], token, personal


def test_managed_binding_is_scoped(managed_binding):
    key, principal, token, personal = managed_binding
    assert uc.lookup(principal)["token"] == token
    assert uc.account(key) == {"id": "1", "username": "linxiao"}
    assert not uc.binding(("desk", "lisi", "default"))
    assert not uc.authorized(("desk", "linxiao", "other"))
    assert token not in uc.binding(key)["business_ciphertext"]
    assert personal not in oauth._connection_credentials(*key)[1]
    catalog.unassign_employee("linxiao", "desk-reader")
    assert uc.lookup(principal) is None
    with pytest.raises(oauth.OAuthReauthorizationRequired):
        asyncio.run(
            oauth._refresh_credentials(*key, request_url=httpx.URL(uc.endpoint()))
        )
    assert oauth.disconnect(*key)
    assert not uc.binding(key)
    with uc.transaction() as con:
        assert (
            con.execute(
                "SELECT principal FROM connector_token_revocations WHERE token_id='t1'"
            ).fetchone()["principal"]
            == principal
        )


def test_managed_request_target_and_rejection(managed_binding):
    key, principal, _, personal = managed_binding

    async def check():
        seen = []

        def reject(request):
            seen.append(request.url)
            assert request.headers["Authorization"] == "Bearer " + personal
            return httpx.Response(401)

        async with httpx.AsyncClient(
            auth=oauth.runtime_auth(*key), transport=httpx.MockTransport(reject)
        ) as c:
            for url in ["https://other.example.com/mcp", uc.endpoint(), uc.endpoint()]:
                with pytest.raises(oauth.OAuthReauthorizationRequired):
                    await c.post(url)
        assert seen == [httpx.URL(uc.endpoint())]

    asyncio.run(check())
    assert oauth.connection_status(*key)["status"] == "reauthorization_required"
    assert uc.lookup(principal) is None


@pytest.mark.parametrize("action", ["disable", "delete", "clear"])
def test_remove_user_grant(managed_binding, action):
    key, principal, _, _ = managed_binding
    if action == "disable":
        catalog.update_user("linxiao", status="disabled")
    elif action == "delete":
        catalog.delete_user("linxiao")
    else:
        oauth.clear_connector("desk")
    assert uc.lookup(principal) is None and uc.binding(key) is None
    assert oauth.connection_status(*key)["status"] == "disconnected"


def test_generated_password_avoids_gateway_sequence_rejection(monkeypatch):
    # Deliberately include both ascending and descending runs in the random input.
    monkeypatch.setattr(
        uc.secrets, "token_bytes", lambda n: bytes.fromhex("abcdef9876" * 4)
    )
    password = uc.gateway_password()
    assert len(password) < 72
    assert "abc" not in password and "987" not in password


def test_management_session_is_private(monkeypatch, tmp_path):
    session = tmp_path / "session"
    session.write_text("test-only")
    session.chmod(0o644)
    monkeypatch.setenv("UNICONNECT_SESSION_FILE", str(session))
    with pytest.raises(oauth.OAuthError, match="权限"):
        uc.admin()
    session.chmod(0o600)
    session.write_text("Bearer test-only")
    with pytest.raises(oauth.OAuthError, match="格式"):
        uc.admin()


def test_pinned_read_only_config(monkeypatch):
    endpoint = "https://connect.example.com/servers/tickets/mcp"
    monkeypatch.setenv("UNICONNECT_ZHIYING_MCP_URL", endpoint)
    config = {
        "transport": "http",
        "url": endpoint,
        "auth_type": uc.MODE,
        "tool_policy": {"mode": "read_only"},
    }
    oauth.validate_connector_config(config)
    for change in [
        {"url": "https://other.example.com/mcp"},
        {"headers": {}},
        {"tool_policy": {}},
        {"allow_personal_access_token": True},
    ]:
        with pytest.raises(oauth.OAuthError):
            oauth.validate_connector_config({**config, **change})
    monkeypatch.setenv(
        "UNICONNECT_ZHIYING_MCP_URL", endpoint.replace("https:", "http:")
    )
    with pytest.raises(oauth.OAuthError):
        uc.endpoint()


@pytest.mark.slow
@pytest.mark.skipif(
    os.getenv("UE_ZHIYING_LAB") != "1", reason="requires Docker Desktop + 知应"
)
@pytest.mark.parametrize(
    "flow",
    [
        "api",
        "employee",
        pytest.param(
            "browser",
            marks=pytest.mark.skipif(
                os.getenv("UE_DESK_BROWSER") != "1",
                reason="requires built frontend + Playwright",
            ),
        ),
    ],
)
def test_self_service(managed_env, monkeypatch, tmp_path, flow):
    from concurrent.futures import ThreadPoolExecutor

    from app.main import app

    from scripts.uniconnect.lab import bridge, desk, gateway, register, serve

    aud = {}
    with (
        gateway() as (admin, secret, ip),
        desk() as (base, bindings, revoke),
        bridge(base, secret, uc.lookup, aud, managed=True) as port,
    ):
        endpoint = register(admin, f"http://{ip}:{port}", aud)
        role = (
            admin.post(
                "/v1/rbac/roles",
                json={
                    "name": "ticket_reader",
                    "scope": "global",
                    "permissions": uc.PERMISSIONS,
                },
            )
            .raise_for_status()
            .json()
        )
        session = tmp_path / "session"
        session.touch(mode=0o600)
        session.write_text(admin.headers["Authorization"].split()[1])
        for name, value in {
            "UNICONNECT_SESSION_FILE": str(session),
            "UNICONNECT_READER_ROLE_ID": role["id"],
            "ZHIYING_URL": base,
            "UNICONNECT_ZHIYING_MCP_URL": endpoint,
        }.items():
            monkeypatch.setenv(name, value)
        password = setup_accounts(endpoint, use_model(monkeypatch))
        if flow == "employee":
            from app.mcp_gateway.router import gateway_mcp_lifespan

            monkeypatch.setattr(app.router, "lifespan_context", gateway_mcp_lifespan)
            with serve(app, "on") as port:
                return employee_gateway_flow(
                    f"http://127.0.0.1:{port}", password, bindings
                )
        with serve(app, "off") as web:
            url = f"http://127.0.0.1:{web}"
            if flow == "browser":
                return browser_flow(url, password, bindings)
            with (
                client_at(url, "linxiao", password) as a,
                client_at(url, "lisi", password) as b,
            ):
                ka = bindings["linxiao@example.com"]["token"]
                kb = bindings["lisi@example.com"]["token"]
                assert do_bind(a, ka)["username"] == "linxiao"
                other = do_bind(b, kb)
                assert other["username"] == "lisi"
                duplicate = a.post(
                    "/api/connectors/desk/zhiying",
                    json={"token": kb, "confirm_id": other["id"]},
                )
                assert duplicate.status_code == 422 and "已绑定" in duplicate.text
                assert (
                    a.post(
                        "/api/connectors/desk/zhiying",
                        json={"token": kb, "confirm_id": "mismatch"},
                    ).status_code
                    == 422
                )
                assert (
                    a.get("/api/connectors").json()["items"][0]["account"]["username"]
                    == "linxiao"
                )

                def tool(c, name="desk-rest", **args):
                    r = c.post(
                        f"/api/connectors/desk/tools/{name}/test",
                        json={"arguments": args},
                    )
                    return r.raise_for_status().json()["result"]

                assert "lab-linxiao" in tool(a)
                import subprocess

                catalog.replace_connector_user_assignments(
                    "desk", "default", ["linxiao", "lisi"]
                )
                for client, name, other in [
                    (a, "linxiao", "lisi"),
                    (b, "lisi", "linxiao"),
                ]:
                    response = subprocess.check_output(
                        ["node", "scripts/uniconnect/desktop.mjs"],
                        input=json.dumps(
                            {"refreshToken": client.desktop_refresh, "apiBaseUrl": url}
                        ),
                        text=True,
                        timeout=45,
                        env={"PATH": os.environ["PATH"]},
                    )
                    assert "lab-" + name in response and "lab-" + other not in response
                    assert not any(
                        k in response for k in (ka, kb, client.desktop_refresh, secret)
                    )
                assert "lab-lisi" not in tool(a, "desk-get-service-ticket", id=2)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ra, rb = pool.map(chat, [a, b])
                assert "lab-linxiao" in ra and "lab-lisi" not in ra
                assert "lab-lisi" in rb and "lab-linxiao" not in rb
                assert all(
                    s not in ra + rb for s in [ka, kb, secret, session.read_text()]
                )
                key = ("desk", "linxiao", "default")
                first = uc.binding(key)
                credentials, _ = oauth._connection_credentials(*key)
                credentials["expires_at"] = 1
                oauth._save_refreshed_credentials(*key, credentials)
                assert "lab-linxiao" in tool(a)
                old = uc.binding(key)
                assert (
                    first["token_id"] != old["token_id"]
                    and first["principal"] == old["principal"]
                )
                do_bind(a, ka)
                assert uc.lookup(old["principal"]) is None
                assert "lab-linxiao" in tool(a)
                revoke("linxiao")
                denied = a.post(
                    "/api/connectors/desk/tools/desk-rest/test", json={"arguments": {}}
                )
                assert denied.status_code == 409 and "lab-" not in denied.text, (
                    denied.text[:120]
                )
                assert (
                    a.get("/api/connectors").json()["items"][0]["status"]
                    == "reauthorization_required"
                )
                assert "lab-lisi" in tool(b)
                session.rename(tmp_path / "offline")
                a.delete("/api/connectors/desk/oauth").raise_for_status()
                with uc.transaction() as con:
                    assert con.execute(
                        "SELECT token_id FROM connector_token_revocations"
                    ).fetchone()
                (tmp_path / "offline").rename(session)
                assert not uc.binding(key)
                assert (
                    a.post(
                        "/api/connectors/desk/tools/desk-rest/test", json={}
                    ).status_code
                    == 409
                )
                who = uc.binding(("desk", "lisi", "default"))["principal"]
                catalog.update_user("lisi", status="disabled")
                assert uc.lookup(who) is None

                asyncio.run(uc.drain())
                with uc.transaction() as con:
                    assert not con.execute(
                        "SELECT token_id FROM connector_token_revocations"
                    ).fetchall()


def employee_gateway_flow(url, password, bindings):
    """A third-party client gets only employee:invoke and never a desk credential."""
    from concurrent.futures import ThreadPoolExecutor

    from app.employee_gateway import publications
    from app.mcp_gateway import tokens

    users = ["linxiao", "lisi"]
    publication = publications.Publication(
        enabled=True, audience="selected", user_ids=users, description="查询本人工单"
    )
    publications.save("default", "desk-reader", publication, "lab-admin")
    grants = {}
    for user in users:
        with client_at(url, user, password) as client:
            do_bind(client, bindings[user + "@example.com"]["token"])
            grants[user] = (
                client.post(
                    "/api/mcp-gateway/tokens",
                    json={
                        "client_name": "External MCP",
                        "scopes": ["employee:invoke"],
                        "employee_ids": ["desk-reader"],
                    },
                )
                .raise_for_status()
                .json()
            )
        assert not catalog.assigned_connector_ids(user, "default")

    def rpc(user, name, **arguments):
        response = httpx.post(
            url + "/mcp/agent",
            timeout=40,
            trust_env=False,
            headers={
                "Authorization": "Bearer " + grants[user]["token"],
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
        )
        response.raise_for_status()
        event = next(
            line[6:] for line in response.text.splitlines() if line.startswith("data: ")
        )
        assert all(
            row["token"] not in event for row in [*bindings.values(), *grants.values()]
        )
        return json.loads(event)["result"]["structuredContent"]

    def invoke(user):
        assert [e["id"] for e in rpc(user, "list_employees")["employees"]] == [
            "desk-reader"
        ]
        task = rpc(
            user,
            "invoke_employee",
            employee_id="desk-reader",
            message="帮我查询我的知应工单",
            wait_seconds=0,
        )
        for _ in range(4):
            if task.get("status") not in ("running", "queued"):
                break
            task = rpc(user, "get_employee_run", run_id=task["run_id"], wait_seconds=20)
        assert task.get("status") == "done", task.get("error")
        assert "共有 1 条工单" in task["answer"]
        return task

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(invoke, users)
    assert "lab-linxiao" in a["answer"] and "lab-lisi" not in a["answer"]
    assert "lab-lisi" in b["answer"] and "lab-linxiao" not in b["answer"]
    assert rpc("lisi", "get_employee_run", run_id=a["run_id"])["error"] == "not_found"
    assert tokens.revoke_token(grants["linxiao"]["id"], "linxiao", "default")
    with pytest.raises(httpx.HTTPStatusError) as exc:
        rpc("linxiao", "list_employees")
    assert exc.value.response.status_code == 401
    assert rpc("lisi", "list_employees")["employees"]
    publications.save(
        "default", "desk-reader", publications.Publication(enabled=False), "lab-admin"
    )
    assert not rpc("lisi", "list_employees")["employees"]


def browser_flow(url, password, bindings):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as api:
        browser = api.chromium.launch()
        for name, other in (("linxiao", "lisi"), ("lisi", "linxiao")):
            ctx = browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(9000)
            page.goto(url + "/login?next=/app/chat%3Femp%3Ddesk-reader")
            page.get_by_placeholder("用户名").fill(name)
            page.get_by_placeholder("密码", exact=True).fill(password)
            page.locator(".login-btn").click()
            page.get_by_text("前往绑定", exact=True).click()
            field = page.get_by_placeholder("粘贴知应个人密钥")
            field.fill(bindings[name + "@example.com"]["token"])
            page.get_by_text("验证账号", exact=True).click()
            page.get_by_text("请核对知应账号").wait_for()
            assert name in page.locator(".n-drawer .n-alert").last.inner_text()
            page.get_by_text("确认绑定", exact=True).click()
            page.get_by_text("返回对话", exact=True).click(timeout=30000)
            page.get_by_placeholder("向数字员工提问…").fill(
                "请调用 desk-list-service-tickets 查询我的工单，只回答实际的完整标题。"
            )
            with page.expect_response(
                lambda r: r.url.endswith("/messages") and r.request.method == "POST",
                timeout=90000,
            ) as result:
                page.get_by_text("发送", exact=True).click()
            events = result.value.text()
            assert "desk-list-service-tickets" in events and "lab-" + name in events
            page.locator(".msgs").get_by_text(
                "lab-" + name, exact=False
            ).first.wait_for(timeout=15000)
            assert "lab-" + other not in page.locator(".msgs").inner_text()
            page.goto(url + "/app/my-connectors")
            page.get_by_text("详情", exact=True).click()
            page.on("dialog", lambda dialog: dialog.accept())
            page.get_by_text("解除绑定", exact=True).click()
            page.get_by_text("立即绑定", exact=True).wait_for(timeout=20000)
            assert uc.binding(("desk", name, "default")) is None
            ctx.close()
        browser.close()
