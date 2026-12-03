"""连接器参数契约、过期凭据与撤销后清理回归。"""
import asyncio

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from langchain_core.tools import StructuredTool

from app import catalog
from app.auth_context import AuthContext
from app.connectors import mcp_runtime, oauth
from app.mcp_gateway import capabilities
from app.routes import connectors as routes


def context(user="alice", tenant="a"):
    return AuthContext(user_id=user, username=user, tenant_id=tenant, org_id=None,
                       org_ids=frozenset(), role="user", permissions=frozenset({"employee:use"}))


@pytest.fixture
def connection(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("example", "Example", config={
        "transport": "http", "url": "https://mcp.example.com/mcp", "auth_type": "oauth2",
    })
    catalog.replace_connector_user_assignments("example", "a", ["alice"], "admin")
    oauth.store_personal_access_token("example", "alice", "a", "secret")


def test_real_structured_tool_keeps_nested_json_schema():
    schema = {"type": "object", "properties": {"query": {"type": "string"},
              "filters": {"type": "array", "items": {"type": "string"}}}, "required": ["query"]}
    tool = StructuredTool(name="search", description="Search", args_schema=schema,
                          func=lambda **kwargs: kwargs, metadata={"readOnlyHint": True})
    assert mcp_runtime.tool_summary(tool)["input_schema"] == schema


@pytest.mark.parametrize("operation", [
    "discover", "test", "invoke", "gateway_list", "gateway_execute",
])
def test_expired_credentials_reach_runtime_refresh(connection, monkeypatch, operation):
    # Real persisted OAuth credentials: expiry is converted to refresh_required by the API.
    oauth._save_refreshed_credentials("example", "alice", "a", {
        "access_token": "expired", "refresh_token": "refresh", "expires_at": 1,
        "client_id": "client", "metadata": {"token_endpoint": "https://auth.example.com/token"},
    })
    refreshed = []

    async def request(*args, **kwargs):
        import httpx
        refreshed.append(kwargs["form"]["grant_type"])
        return httpx.Response(200, json={"access_token": "fresh", "expires_in": 3600})

    async def tools(*args):
        assert await oauth._refresh_credentials("example", "alice", "a") == "fresh"
        async def search(query: str):
            return query
        tool = StructuredTool.from_function(coroutine=search, name="search", description="Search",
                                            metadata={"readOnlyHint": True})
        return object(), [tool], {}

    monkeypatch.setattr(oauth, "_request", request)
    monkeypatch.setattr(mcp_runtime, "connector_tools", tools)
    assert oauth.connection_status("example", "alice", "a")["status"] == "refresh_required"
    if operation == "discover":
        result = asyncio.run(routes.discover_connector_tools("example", context()))
        assert result["count"] == 1
    elif operation == "gateway_list":
        result = asyncio.run(capabilities.list_capabilities("alice", "a"))
        assert [item.name for item in result] == ["connector:example:search"]
    elif operation == "gateway_execute":
        result = asyncio.run(capabilities.execute(
            "connector:example:search", {"query": "hello"},
            user_id="alice", tenant_id="a",
        ))
        assert "hello" in result["result"]
    else:
        call = routes.test_connector_tool if operation == "test" else routes.invoke_assigned_connector_tool
        result = asyncio.run(call("example", "search", routes.McpToolTestInput(arguments={"query": "hello"}), context()))
        assert "hello" in result["result"]
    assert refreshed == ["refresh_token"]
    assert oauth.connection_status("example", "alice", "a")["status"] == "connected"


def test_desktop_invoke_does_not_truncate_successful_tool_result(connection, monkeypatch):
    payload = "x" * 12_000

    class Tool:
        name = "search"
        description = "Search"
        metadata = {"readOnlyHint": True}

        async def ainvoke(self, _arguments):
            return payload

    async def tools(*_args, **_kwargs):
        return object(), [Tool()], {"mode": "read_only"}

    monkeypatch.setattr(mcp_runtime, "connector_tools", tools)
    result = asyncio.run(routes.invoke_assigned_connector_tool(
        "example", "search", routes.McpToolTestInput(), context()
    ))

    assert len(result["result"]) > 12_000
    assert result["result"].endswith('"' + payload + '"')


def test_revoked_access_can_only_list_and_remove_own_credentials(connection):
    catalog.replace_connector_user_assignments("example", "a", [], "admin")
    item = asyncio.run(routes.list_my_connectors(context()))["items"][0]
    assert item["access_revoked"] and item["has_credentials"]
    assert not item["auth_methods"] and not item["desktop_available"]
    assert asyncio.run(routes.list_desktop_connectors(context()))["items"] == []
    for other in [context("bob"), context(tenant="b")]:
        assert asyncio.run(routes.list_my_connectors(other))["items"] == []
        assert not asyncio.run(routes.disconnect_connector_oauth("example", other))["disconnected"]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.discover_connector_tools("example", context()))
    assert exc.value.status_code == 404
    assert asyncio.run(routes.disconnect_connector_oauth("example", context()))["disconnected"]
    assert asyncio.run(routes.list_my_connectors(context()))["items"] == []


def test_invalid_credentials_still_have_cleanup_entry(connection):
    oauth._save_refreshed_credentials("example", "alice", "a", {"access_token": "bad"}, "reauthorization_required")
    item = asyncio.run(routes.list_my_connectors(context()))["items"][0]
    assert item["has_credentials"] and item["status"] == "reauthorization_required"
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.discover_connector_tools("example", context()))
    assert exc.value.status_code == 409
    assert asyncio.run(routes.disconnect_connector_oauth("example", context()))["disconnected"]
