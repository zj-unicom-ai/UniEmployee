"""UniConnect user credentials, signed caller identity and opt-in real 知应 checks."""

import asyncio
import os
import secrets
import time

import httpx
import jwt
import pytest
from app import catalog, compiler
from app.auth_context import AuthContext
from app.connectors import mcp_runtime, oauth
from app.connectors.zhiying_bridge import ISSUER, IdentityVerifier
from app.routes import connectors
from app.spec import EmployeeSpec
from cryptography.fernet import Fernet
from langchain_mcp_adapters.client import MultiServerMCPClient

CONFIG = dict(
    transport="http",
    url="https://connect.example.com/servers/desk/mcp",
    auth_type="personal_access_token",
    tool_policy={"mode": "read_only"},
)


def test_signed_caller():
    secret = secrets.token_hex(32)
    verify = IdentityVerifier(secret).verify
    now = int(time.time())
    claims = dict(iss=ISSUER, id="a", iat=now, exp=now + 60, jti="one", aud="desk")

    def sign(**kwargs):
        return jwt.encode({**claims, **kwargs}, secret, algorithm="HS256")

    for token in (
        "",
        jwt.encode(claims, secrets.token_hex(32)),
        sign(aud="other"),
        sign(exp=now - 1),
        sign(service_account=True),
        sign(iss="other"),
    ):
        with pytest.raises(PermissionError):
            verify(token, "desk")
    assert verify(sign(), "desk") == "a"
    with pytest.raises(PermissionError):
        verify(sign(), "desk")


def test_personal_only(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert oauth.uses_user_credentials(CONFIG) and not oauth.is_oauth_config(CONFIG)
    for invalid in (
        dict(headers={"Authorization": "shared"}),
        dict(url="http://example.org"),
        dict(url="https://a?key=x"),
    ):
        with pytest.raises(oauth.OAuthError):
            oauth.validate_connector_config({**CONFIG, **invalid})
    catalog.create_connector("desk", "UniConnect", config=CONFIG)
    oauth.store_personal_access_token("desk", "a", "org", "sample")
    assert (
        oauth.connection_status("desk", "a", "org")["credential_type"]
        == "personal_access_token"
    )
    assert oauth.connection_status("desk", "a", "other")["status"] == "disconnected"

    async def send():
        async with httpx.AsyncClient(
            auth=oauth.runtime_auth("desk", "a", "org"),
            transport=httpx.MockTransport(lambda req: httpx.Response(401)),
        ) as client:
            await client.get(CONFIG["url"])

    with pytest.raises(oauth.OAuthReauthorizationRequired):
        asyncio.run(send())
    assert (
        oauth.connection_status("desk", "a", "org")["status"]
        == "reauthorization_required"
    )


@pytest.mark.slow
@pytest.mark.skipif(
    os.getenv("UE_ZHIYING_LAB") != "1", reason="requires Docker Desktop + 知应"
)
def test_real_uniconnect_zhiying(monkeypatch):
    from scripts.uniconnect.lab import bridge, create_users, desk, gateway, register

    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("desk", "UniConnect", config=CONFIG)
    aud = {}
    with (
        gateway() as (admin, secret, ip),
        desk() as (base, bindings, revoke),
        bridge(base, secret, bindings, aud) as port,
    ):
        endpoint = register(admin, f"http://{ip}:{port}", aud)
        tokens = create_users(admin, endpoint.split("/")[-2])
        monkeypatch.delenv("MCP_DISABLED", raising=False)

        def local_client(servers):
            # Only substitute the local Docker port in this isolated lab.
            assert servers["desk"]["url"] == CONFIG["url"]
            servers["desk"]["url"] = endpoint
            return MultiServerMCPClient(servers)

        monkeypatch.setattr(compiler, "MultiServerMCPClient", local_client)
        monkeypatch.setattr(mcp_runtime, "MultiServerMCPClient", local_client)
        spec = EmployeeSpec(
            id="desk-reader",
            name="工单查询",
            model="unused",
            persona="只读",
            mcp_servers={"desk": CONFIG},
            connectors=["desk"],
        )
        for user in tokens:
            catalog.users.create_user(user, "unused", user_id=user, tenant_id="org")
        catalog.replace_connector_user_assignments("desk", "org", list(tokens))

        async def run():
            async def discover(user):
                context = AuthContext(
                    user, user, "org", None, frozenset(), "user", frozenset()
                )
                visible = connectors._visible_oauth_connectors(context)["desk"]
                assert visible["desktop_available"] and visible["auth_methods"] == [
                    "personal_access_token"
                ]
                result = await connectors.connect_personal_access_token(
                    "desk",
                    connectors.PersonalAccessTokenInput(token=tokens[user]),
                    context,
                )
                assert result["credential_type"] == "personal_access_token"
                tools, _ = await compiler._assemble_tools(
                    spec, user_id=user, gateway=True
                )
                return {t.name: t for t in tools}

            a, b = await asyncio.gather(discover("linxiao"), discover("lisi"))

            async def call(tools, name, **args):
                return str(await tools[name].ainvoke(args))

            async def check(tools, owner, other):
                for tool in ["desk-rest", "desk-list-service-tickets"]:
                    result = await call(tools, tool)
                    assert "lab-" + owner in result and "lab-" + other not in result

            await asyncio.gather(
                check(a, "linxiao", "lisi"), check(b, "lisi", "linxiao")
            )
            detail = "desk-get-service-ticket"
            assert "lab-lisi" in await call(b, detail, id=2)
            denied = await call(a, detail, id=2)
            assert "lab-lisi" not in denied and "error" in denied.lower()
            assert (
                httpx.get(
                    f"http://127.0.0.1:{port}/tickets",
                    headers={"X-Forwarded-User-Id": "lisi@example.com"},
                    trust_env=False,
                ).status_code
                == 403
            )
            # A credential mapped to the wrong account must never return that account's tickets.
            entry = bindings["linxiao@example.com"]
            saved = entry["token"]
            entry["token"] = bindings["lisi@example.com"]["token"]
            wrong = await call(a, detail, id=2)
            assert "error" in wrong.lower() and "lab-lisi" not in wrong
            entry["token"] = saved
            revoke("linxiao")
            for tool in ["desk-rest", "desk-list-service-tickets"]:
                result = await call(a, tool)
                assert "lab-" not in result and (
                    "403" in result or "error" in result.lower() or "未授权" in result
                )
            await check(b, "lisi", "linxiao")

        asyncio.run(run())
