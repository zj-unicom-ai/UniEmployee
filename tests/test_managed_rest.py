import os
import asyncio
import json
import secrets
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from starlette.testclient import TestClient

from app import catalog
from app.auth_context import from_user
from app.connectors import mcp_runtime, oauth, provider_bridge, providers, uniconnect as uc
from app.connectors.gateway_identity import HEADER, ISSUER
from app.routes.connectors import bind_provider, DeskKeyInput
from scripts.uniconnect.lab import serve


def test_rest_users(tmp_path, monkeypatch):
    api = FastAPI()

    @api.get("/me")
    def me(request: Request):
        return {"data": {"number": request.headers["authorization"].split("-")[-1]}}

    @api.get("/orders")
    def orders(request: Request, page: int):
        return {"page": page, "owner": me(request)["data"]["number"]}

    endpoint = "https://connect.example.com/servers/orders/mcp"
    secret = secrets.token_hex(32)
    path = tmp_path / "providers.json"
    for name, value in {
        "UNICONNECT_PROVIDERS_FILE": str(path),
        "UNICONNECT_PROVIDER_ENDPOINT": endpoint,
        "UNICONNECT_BASE_URL": "https://connect.example.com",
        "UNICONNECT_READER_ROLE_ID": "reader",
        "IDENTITY_CLAIMS_SECRET": secret,
        "CONNECTOR_OAUTH_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("UNICONNECT_ZHIYING_MCP_URL", raising=False)
    config = dict(
        auth_type=uc.GENERIC, url=endpoint, transport="http", tool_policy={"mode": "read_only"}
    )

    def gateway(request):
        if request.url.path.startswith("/rbac/roles/"):
            return httpx.Response(200, json=dict(scope="global", permissions=uc.PERMISSIONS))
        if request.url.path == "/tokens":
            body = json.loads(request.content)
            assert body["scope"]["server_id"] == "orders"
            return httpx.Response(
                200,
                json=dict(
                    access_token="gateway",
                    token=dict(
                        user_email=body["user_email"], server_id="orders", id=secrets.token_hex(8)
                    ),
                ),
            )
        return httpx.Response(201)

    async def discover(*args, **kwargs):
        return (
            None,
            [SimpleNamespace(name="orders", metadata={"readOnlyHint": True})],
            config["tool_policy"],
        )

    monkeypatch.setattr(
        uc,
        "admin",
        lambda: httpx.AsyncClient(
            base_url="https://connect.example.com", transport=httpx.MockTransport(gateway)
        ),
    )
    monkeypatch.setattr(mcp_runtime, "connector_tools", discover)
    with serve(api) as port:
        item = dict(
            name="CRM",
            base=f"http://127.0.0.1:{port}",
            endpoint=endpoint,
            audience="crm",
            identity="/me",
            id_field="data.number",
            username_field="data.number",
            tools={"orders": dict(path="/orders", description="订单", params={"page": "int"})},
        )
        path.write_text(json.dumps([item]))
        oauth.validate_connector_config(config)
        for change in ({"url": "https://other.example.com"}, {"headers": {}}, {"tool_policy": {}}):
            with pytest.raises(oauth.OAuthError):
                oauth.validate_connector_config({**config, **change})
        for bad in ("//other.example.com", "/../admin", "https://other.example.com"):
            with pytest.raises(ValueError):
                providers.Provider(**{**item, "identity": bad})
        catalog.create_connector("crm", "CRM", config=config)
        for uid in ("alice", "bob"):
            catalog.users.create_user(uid, "unused", user_id=uid)
        catalog.replace_connector_user_assignments("crm", "default", ["alice", "bob"])
        with TestClient(provider_bridge.create_app(), base_url="http://127.0.0.1:9392") as c:

            def rpc(method, params, signed=""):
                return c.post(
                    "/mcp",
                    headers={HEADER: signed, "Accept": "application/json, text/event-stream"},
                    json=dict(jsonrpc="2.0", id=1, method=method, params=params),
                ).json()["result"]

            tool = rpc("tools/list", {})["tools"][0]
            assert tool["annotations"]["readOnlyHint"]
            assert list(tool["inputSchema"]["properties"]) == ["page"]
            for uid in ("alice", "bob"):
                context = from_user(catalog.get_user(uid))
                body = DeskKeyInput(token="personal-" + uid)
                body.confirm_id = asyncio.run(bind_provider("crm", body, context))["account"]["id"]
                assert asyncio.run(bind_provider("crm", body, context))["status"] == "connected"
                key = ("crm", uid, "default")
                principal = uc.binding(key)["principal"]
                assert (
                    asyncio.run(oauth._refresh_credentials(*key, request_url=httpx.URL(endpoint)))
                    == "gateway"
                )
                now = int(time.time())
                signed = jwt.encode(
                    dict(id=principal, iss=ISSUER, aud="crm", iat=now, exp=now + 60, jti=uid),
                    secret,
                    algorithm="HS256",
                )
                args = dict(name="orders", arguments={"page": 2})
                result = rpc("tools/call", args, signed)
                assert json.loads(result["content"][0]["text"]) == dict(page=2, owner=uid)
                assert rpc("tools/call", args, signed)["isError"]
                assert (
                    uc.lookup(
                        principal,
                        providers.resolve(endpoint).model_copy(update={"audience": "other"}),
                    )
                    is None
                )
            oauth.disconnect(*key)
            assert uc.lookup(principal, providers.resolve(endpoint)) is None


@pytest.mark.slow
@pytest.mark.skipif(os.getenv("UE_REST_LAB") != "1", reason="requires Docker Desktop")
def test_rest_gateway(tmp_path, monkeypatch):
    from scripts.uniconnect.lab import gateway
    from starlette.responses import Response

    api, proxy = FastAPI(), FastAPI()

    @api.get("/me")
    def me(request: Request):
        user = request.headers["authorization"].split("-")[-1]
        return {"id": user, "username": user}

    @api.get("/orders")
    def orders(request: Request, page: int):
        return {"owner": me(request)["id"], "page": page}

    @proxy.post("/mcp")
    async def forward(request: Request):
        headers = {k: v for k, v in request.headers.items() if k != "host"}
        result = adapter.post("/mcp", headers=headers, content=await request.body())
        return Response(result.content, result.status_code, headers=dict(result.headers))

    with gateway() as (admin, secret, ip), serve(api) as port, serve(proxy) as upstream:
        origin = str(admin.base_url).rstrip("/")
        path = tmp_path / "providers.json"
        session = tmp_path / "session"
        session.touch(mode=0o600)
        session.write_text(admin.headers["Authorization"].split()[1])
        for key, value in {
            "UNICONNECT_SESSION_FILE": str(session),
            "UNICONNECT_PROVIDERS_FILE": str(path),
            "UNICONNECT_BASE_URL": origin,
            "IDENTITY_CLAIMS_SECRET": secret,
            "CONNECTOR_OAUTH_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        }.items():
            monkeypatch.setenv(key, value)
        monkeypatch.delenv("UNICONNECT_ZHIYING_MCP_URL", raising=False)

        def bridge(endpoint, audience):
            monkeypatch.setenv("UNICONNECT_PROVIDER_ENDPOINT", endpoint)
            path.write_text(
                json.dumps(
                    [
                        dict(
                            name="CRM",
                            base=f"http://127.0.0.1:{port}",
                            endpoint=endpoint,
                            audience=audience,
                            identity="/me",
                            tools={
                                "orders": dict(
                                    path="/orders", description="订单", params={"page": "int"}
                                )
                            },
                        )
                    ]
                )
            )
            return TestClient(provider_bridge.create_app(), base_url="http://127.0.0.1:9392")

        def post(route, **body):
            return admin.post("/v1/" + route, json=body).raise_for_status().json()

        with bridge(origin + "/servers/setup/mcp", "") as adapter:
            gw = post(
                "gateways",
                name="crm",
                url=f"http://{ip}:{upstream}/mcp",
                transport="STREAMABLEHTTP",
                visibility="public",
            )
        ids = [t["id"] for t in admin.get("/v1/tools").json() if t.get("gatewayId") == gw["id"]]
        assert len(ids) == 1
        server = post(
            "servers", server={"name": "crm", "associated_tools": ids}, visibility="public"
        )
        endpoint = origin + "/servers/" + server["id"] + "/mcp"
        role = post("rbac/roles", name="crm_reader", scope="global", permissions=uc.PERMISSIONS)
        monkeypatch.setenv("UNICONNECT_READER_ROLE_ID", role["id"])
        with bridge(endpoint, gw["id"]) as adapter:
            catalog.create_connector(
                "crm",
                "CRM",
                config=dict(
                    auth_type=uc.GENERIC,
                    url=endpoint,
                    transport="http",
                    tool_policy={"mode": "read_only"},
                ),
            )
            for uid in ("alice", "bob"):
                catalog.users.create_user(uid, "unused", user_id=uid)
            catalog.replace_connector_user_assignments("crm", "default", ["alice", "bob"])

            async def check(uid):
                key = ("crm", uid, "default")
                await uc.bind(key, "personal-" + uid, uid)
                _, tools, policy = await mcp_runtime.connector_tools(*key)
                (tool,) = mcp_runtime.visible_tools(tools, policy)
                result = await tool.ainvoke({"page": 3})
                assert uid in str(result) and "3" in str(result)
                assert ("bob" if uid == "alice" else "alice") not in str(result)
                oauth.disconnect(*key)
                await uc.drain()
                assert not uc.binding(key)

            for uid in ("alice", "bob"):
                asyncio.run(check(uid))
