"""Notion remote MCP preset and dynamic OAuth setup regressions."""

import asyncio

from app import catalog
from app.catalog import seeds
from app.connectors import oauth


def test_notion_matches_openwork_remote_oauth_preset():
    seeds.seed_if_empty()
    seeds.backfill_connectors()

    notion = catalog.get_connector("notion")
    assert notion["config"]["transport"] == "http"
    assert notion["config"]["url"] == "https://mcp.notion.com/mcp"
    assert notion["config"]["auth_type"] == "oauth2"
    assert notion["config"]["oauth_resource"] == "https://mcp.notion.com/mcp"
    assert notion["config"].get("oauth_client_required") is not True
    assert seeds.CONNECTOR_ASSIGN["notion"] == ["biz-analyzer"]
    assert oauth.oauth_client_status("notion")["configured"] is True


def test_notion_oauth_discovery_reports_dynamic_registration(monkeypatch):
    catalog.create_connector(
        "notion",
        "Notion MCP",
        config={
            "transport": "http",
            "url": "https://mcp.notion.com/mcp",
            "auth_type": "oauth2",
            "oauth_resource": "https://mcp.notion.com/mcp",
        },
    )

    async def discover(_config, _url):
        return "https://mcp.notion.com", "https://mcp.notion.com/mcp", {
            "authorization_endpoint": "https://mcp.notion.com/authorize",
            "token_endpoint": "https://mcp.notion.com/token",
            "registration_endpoint": "https://mcp.notion.com/register",
            "scopes_supported": ["default"],
        }

    monkeypatch.setattr(oauth, "_discover_oauth", discover)
    result = asyncio.run(oauth.discover_oauth_service("notion"))

    assert result["issuer"] == "https://mcp.notion.com"
    assert result["resource"] == "https://mcp.notion.com/mcp"
    assert result["dynamic_registration"] is True
    assert result["scopes_supported"] == ["default"]
