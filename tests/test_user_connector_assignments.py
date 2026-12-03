"""个人连接器分配与桌面代理调用回归测试。"""

import asyncio

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi import HTTPException

from app import auth, catalog
from app.catalog import seeds
from app.auth_context import AuthContext
from app.connectors import mcp_runtime, oauth
from app.routes import admin as admin_routes
from app.routes import connectors as connector_routes


def _oauth_config():
    return {
        "transport": "http",
        "url": "https://mcp.example.com/mcp",
        "auth_type": "oauth2",
        "tool_policy": {"mode": "read_only"},
    }


def _context(user_id="u_alice", tenant_id="tenant-a", role="user"):
    permissions = frozenset({"*"}) if role == "admin" else frozenset({"employee:use"})
    return AuthContext(
        user_id=user_id, username=user_id, tenant_id=tenant_id, org_id=None,
        org_ids=frozenset(), role=role, permissions=permissions,
    )


def _admin_client(monkeypatch, admin):
    app = FastAPI()
    app.include_router(admin_routes.router)
    app.dependency_overrides[auth.require_admin] = lambda: admin
    monkeypatch.setattr(admin_routes.audit, "log", lambda *args, **kwargs: None)
    return TestClient(app)


def test_remote_mcp_catalog_presets_backfill_for_existing_catalogs():
    seeds.backfill_connectors()

    expected = {
        "linear": "https://mcp.linear.app/mcp",
        "stripe": "https://mcp.stripe.com",
        "sentry": "https://mcp.sentry.dev/mcp",
        "granola": "https://mcp.granola.ai/mcp",
        "polar": "https://mcp.polar.sh/mcp/polar-mcp",
        "slack": "https://mcp.slack.com/mcp",
    }
    for connector_id, url in expected.items():
        connector = catalog.get_connector(connector_id)
        assert connector is not None
        assert connector["config"]["url"] == url
        assert connector["config"]["auth_type"] == "oauth2"

    assert catalog.get_connector("google-workspace") is None
    assert catalog.get_connector("microsoft-365") is None


def test_presets_only_offer_auth_methods_supported_by_personal_connector_flow():
    from app.connectors.presets import CONNECTOR_PRESETS

    preset_ids = {item["id"] for item in CONNECTOR_PRESETS}
    # Exa and Tavily presets described organization API keys, while this page
    # only configures OAuth or a user's personal access token.
    assert not {"exa", "tavily"} & preset_ids


def test_connector_assignments_are_tenant_scoped_and_replace_atomically(monkeypatch):
    catalog.create_connector("notion", "Notion", config=_oauth_config())
    catalog.create_user("alice", "x", user_id="u_alice", tenant_id="tenant-a")
    catalog.create_user("bob", "x", user_id="u_bob", tenant_id="tenant-b")
    admin = {"id": "u_admin", "username": "admin", "role": "admin", "tenant_id": "tenant-a"}
    client = _admin_client(monkeypatch, admin)

    saved = client.put(
        "/api/admin/connectors/notion/assignments",
        json={"user_ids": ["u_alice"]},
    )
    assert saved.status_code == 200
    assert saved.json()["user_ids"] == ["u_alice"]
    assert catalog.is_connector_assigned_to_user("notion", "u_alice", "tenant-a")
    assert not catalog.is_connector_assigned_to_user("notion", "u_alice", "tenant-b")

    denied = client.put(
        "/api/admin/connectors/notion/assignments",
        json={"user_ids": ["u_bob"]},
    )
    assert denied.status_code == 403
    assert catalog.assigned_connector_ids("u_alice", "tenant-a") == ["notion"]

    listed = client.get("/api/admin/connectors/notion/assignments")
    assert listed.status_code == 200
    assert listed.json()["users"][0]["username"] == "alice"


def test_personal_assignment_appears_for_member_and_desktop_without_exposing_credential(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("notion", "Notion", "Notes", _oauth_config())
    catalog.create_user("alice", "x", user_id="u_alice", tenant_id="tenant-a")
    catalog.replace_connector_user_assignments("notion", "tenant-a", ["u_alice"], "u_admin")
    oauth.store_personal_access_token("notion", "u_alice", "tenant-a", "personal-secret-token")

    listed = asyncio.run(connector_routes.list_my_connectors(_context()))
    item = next(row for row in listed["items"] if row["id"] == "notion")
    assert item["direct_access"] is True
    assert item["desktop_available"] is True
    assert item["status"] == "connected"
    assert "personal-secret-token" not in str(listed)

    desktop = asyncio.run(connector_routes.list_desktop_connectors(_context()))
    assert [row["id"] for row in desktop["items"]] == ["notion"]
    assert "personal-secret-token" not in str(desktop)


def test_desktop_invoke_requires_direct_assignment_and_applies_tool_policy(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("notion", "Notion", config=_oauth_config())
    catalog.replace_connector_user_assignments("notion", "tenant-a", ["u_alice"], "u_admin")
    oauth.store_personal_access_token("notion", "u_alice", "tenant-a", "personal-secret-token")

    class Tool:
        name = "search"
        description = "Search pages"
        metadata = {"title": "Search", "readOnlyHint": True}

        async def ainvoke(self, arguments):
            return {"query": arguments["query"], "title": "Result"}

    async def fake_tools(*_args, **_kwargs):
        return object(), [Tool()], {"mode": "read_only"}

    monkeypatch.setattr(mcp_runtime, "connector_tools", fake_tools)
    result = asyncio.run(connector_routes.invoke_assigned_connector_tool(
        "notion", "search", connector_routes.McpToolTestInput(arguments={"query": "notes"}), _context()
    ))
    assert result["tool"] == "search"
    assert '"title": "Result"' in result["result"]
    assert "personal-secret-token" not in str(result)

    catalog.replace_connector_user_assignments("notion", "tenant-a", [], "u_admin")
    with pytest.raises(HTTPException) as error:
        asyncio.run(connector_routes.invoke_assigned_connector_tool(
            "notion", "search", connector_routes.McpToolTestInput(arguments={"query": "notes"}), _context()
        ))
    assert error.value.status_code == 404
