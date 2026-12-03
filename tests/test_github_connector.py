"""GitHub remote MCP connection, credential and tool-policy regressions."""

import asyncio
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from app import catalog
from app.auth_context import AuthContext
from app.catalog import seeds
from app.connectors import mcp_runtime, oauth
from app.routes import connectors as connector_routes


def _github_config():
    return {
        "transport": "http",
        "url": "https://api.githubcopilot.com/mcp/",
        "auth_type": "oauth2",
        "oauth_issuer": "https://github.com/login/oauth",
        "oauth_resource": "https://api.githubcopilot.com/mcp/",
        "oauth_scopes": "repo read:org read:user",
        "allow_personal_access_token": True,
        "tool_policy": {"mode": "read_only"},
    }


def _admin_context():
    return AuthContext(
        user_id="admin-1", username="admin", tenant_id="tenant-1", org_id=None,
        org_ids=frozenset(), role="admin", permissions=frozenset({"*"}),
    )


class _Tool:
    def __init__(self, name, *, read_only, value):
        self.name = name
        self.description = name
        self.metadata = {"title": name, "readOnlyHint": read_only}
        self.value = value

    async def ainvoke(self, arguments):
        return {"arguments": arguments, "result": self.value}


def test_github_is_seeded_as_read_only_remote_mcp():
    seeds.backfill_connectors()
    github = catalog.get_connector("github")
    assert github["config"]["url"] == "https://api.githubcopilot.com/mcp/"
    assert github["config"]["allow_personal_access_token"] is True
    assert github["config"]["tool_policy"] == {"mode": "read_only"}
    assert seeds.CONNECTOR_ASSIGN["github"] == ["biz-analyzer"]


def test_oauth_app_secret_is_encrypted_and_client_status_is_non_secret(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("github", "GitHub MCP", config=_github_config())

    async def discover(_config, _url):
        return "https://github.com/login/oauth", "https://api.githubcopilot.com/mcp/", {
            "authorization_endpoint": "https://github.com/login/oauth/authorize",
            "token_endpoint": "https://github.com/login/oauth/access_token",
        }

    monkeypatch.setattr(oauth, "_discover_oauth", discover)
    result = asyncio.run(oauth.configure_oauth_client("github", "github-client-id", "secret-value"))
    con = catalog.db._conn()
    row = con.execute(
        "SELECT client_id,client_secret_ciphertext FROM connector_oauth_clients WHERE connector_id=?",
        ("github",),
    ).fetchone()
    con.close()

    assert result["configured"] is True
    assert result["client_id"] == "github-client-id"
    assert "secret-value" not in row["client_secret_ciphertext"]
    assert oauth.oauth_client_status("github") == {
        "configured": True,
        "client_id": "github-client-id",
        "has_client_secret": True,
    }


def test_pat_connect_discovers_only_read_only_tools_and_encrypts_credential(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("github", "GitHub MCP", config=_github_config())
    monkeypatch.setattr(
        connector_routes, "_visible_oauth_connectors",
        lambda _context: {"github": {"id": "github", "auth_methods": ["personal_access_token"]}},
    )
    discovered = [
        _Tool("get_me", read_only=True, value={"login": "example"}),
        _Tool("create_issue", read_only=False, value="must not be exposed"),
    ]

    async def fake_tools(*_args, **_kwargs):
        return object(), discovered, {"mode": "read_only"}

    monkeypatch.setattr(mcp_runtime, "connector_tools", fake_tools)
    result = asyncio.run(connector_routes.connect_personal_access_token(
        "github", connector_routes.PersonalAccessTokenInput(token="ghp-example-token"), _admin_context()
    ))

    assert result["status"] == "connected"
    assert [tool["name"] for tool in result["tools"]] == ["get_me"]
    status = oauth.connection_status("github", "admin-1", "tenant-1")
    assert status["status"] == "connected"
    assert status["credential_type"] == "github_pat"
    credentials, ciphertext = oauth._connection_credentials("github", "admin-1", "tenant-1")
    assert credentials["access_token"] == "ghp-example-token"
    assert "ghp-example-token" not in ciphertext


def test_tool_test_endpoint_runs_read_only_tool_and_rejects_write_tool(monkeypatch):
    monkeypatch.setenv("CONNECTOR_OAUTH_ENCRYPTION_KEY", Fernet.generate_key().decode())
    catalog.create_connector("github", "GitHub MCP", config=_github_config())
    oauth.store_personal_access_token("github", "admin-1", "tenant-1", "ghp-example-token")
    monkeypatch.setattr(
        connector_routes, "_visible_oauth_connectors",
        lambda _context: {"github": {"id": "github", "auth_methods": ["personal_access_token"]}},
    )
    discovered = [
        _Tool("get_me", read_only=True, value={"login": "example"}),
        _Tool("create_issue", read_only=False, value="must not run"),
    ]

    async def fake_tools(*_args, **_kwargs):
        return object(), discovered, {"mode": "read_only"}

    monkeypatch.setattr(mcp_runtime, "connector_tools", fake_tools)
    result = asyncio.run(connector_routes.test_connector_tool(
        "github", "get_me", connector_routes.McpToolTestInput(arguments={}), _admin_context()
    ))
    assert '"login": "example"' in result["result"]

    with pytest.raises(HTTPException) as error:
        asyncio.run(connector_routes.test_connector_tool(
            "github", "create_issue", connector_routes.McpToolTestInput(arguments={}), _admin_context()
        ))
    assert error.value.status_code == 404


def test_read_only_tool_policy_requires_provider_annotation():
    readonly = SimpleNamespace(name="get_me", metadata={"readOnlyHint": True})
    unknown = SimpleNamespace(name="unknown", metadata={})
    write = SimpleNamespace(name="create_issue", metadata={"readOnlyHint": False})
    policy = {"mode": "read_only"}
    assert mcp_runtime.tool_policy_allows(readonly, policy)
    assert not mcp_runtime.tool_policy_allows(unknown, policy)
    assert not mcp_runtime.tool_policy_allows(write, policy)
