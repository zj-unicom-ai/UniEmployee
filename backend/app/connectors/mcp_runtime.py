"""Shared remote MCP discovery, policy and inspection helpers."""

from __future__ import annotations

from typing import Any

from langchain_mcp_adapters.client import MultiServerMCPClient

from app.catalog import resources
from app.connectors import oauth


DESK_WORKFLOW_TOOLS = frozenset({
    "desk-get-current-user", "desk-consult-service-desk", "desk-submit-service-ticket",
    "desk-list-service-tickets", "desk-get-service-ticket", "desk-review-service-ticket",
    "desk-query-system-tickets", "desk-rest",
})
DESK_WRITE_TOOLS = frozenset({"desk-submit-service-ticket", "desk-review-service-ticket"})


def tool_policy_allows(tool: Any, policy: Any) -> bool:
    """Apply connector-level tool policy before a tool reaches an agent or tester."""
    if not isinstance(policy, dict):
        return True
    if policy.get("mode") == "desk_workflow":
        return tool.name in DESK_WORKFLOW_TOOLS
    allowed = policy.get("allow")
    if isinstance(allowed, list) and allowed and tool.name not in {str(name) for name in allowed}:
        return False
    if policy.get("mode") == "read_only":
        metadata = getattr(tool, "metadata", None) or {}
        return isinstance(metadata, dict) and metadata.get("readOnlyHint") is True
    return True


def tool_summary(tool: Any) -> dict[str, Any]:
    metadata = getattr(tool, "metadata", None) or {}
    schema = getattr(tool, "args_schema", None)
    if isinstance(schema, dict):
        input_schema = schema
    elif hasattr(schema, "model_json_schema"):
        input_schema = schema.model_json_schema()
    elif hasattr(schema, "schema"):
        input_schema = schema.schema()
    else:
        input_schema = {"type": "object", "properties": {}}
    if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
        input_schema = {"type": "object", "properties": {}}
    return {
        "name": str(getattr(tool, "name", "")),
        "title": str(metadata.get("title") or getattr(tool, "name", "")),
        "description": str(getattr(tool, "description", "") or ""),
        "read_only": metadata.get("readOnlyHint") is True,
        "input_schema": input_schema,
    }


def _server_config(
    connector: dict[str, Any],
    user_id: str,
    tenant_id: str,
    bearer_token: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    config = connector.get("config") or {}
    if not isinstance(config, dict) or not oauth.uses_user_credentials(config):
        raise oauth.OAuthError("当前工具检查仅支持带用户凭据的远程 MCP 连接器。")
    oauth.validate_connector_config(config)
    transport = str(config.get("transport") or "http").lower().replace("-", "_")
    if transport not in {"http", "streamable_http", "sse"}:
        raise oauth.OAuthError("远程 MCP 连接器必须使用 HTTP、Streamable HTTP 或 SSE。")
    url = str(config.get("url") or "").strip()
    if not url.startswith("https://") and config.get("auth_type") not in ("uniconnect_zhiying", "uniconnect_rest", "uniconnect_zhiying_enterprise", "uniconnect_business_analysis"):
        raise oauth.OAuthError("远程 MCP 地址必须使用 HTTPS。")

    policy = config.get("tool_policy") if isinstance(config.get("tool_policy"), dict) else {}
    server = {
        key: value for key, value in config.items()
        if key != "auth_type"
        and key not in {"tool_policy", "allow_personal_access_token"}
        and not key.startswith("oauth_")
    }
    server["transport"] = "streamable_http" if transport in {"http", "streamable_http"} else "sse"
    server["auth"] = oauth.bearer_auth_for_token(bearer_token) if bearer_token else oauth.runtime_auth(
        connector["id"], user_id, tenant_id
    )
    return server, policy


async def connector_tools(
    connector_id: str,
    user_id: str,
    tenant_id: str,
    *,
    bearer_token: str | None = None,
    managed: bool = False,
) -> tuple[Any, list[Any], dict[str, Any]]:
    """Return MCP client, discovered tools and connector tool policy."""
    connector = resources.get_connector(connector_id)
    if not connector:
        raise oauth.OAuthError("连接器不存在或已停用。")
    if managed:
        from app.connectors.uniconnect import validate
        validate(connector.get("config"))
    server, policy = _server_config(connector, user_id, tenant_id, bearer_token)
    client = MultiServerMCPClient({connector_id: server})
    tools = await client.get_tools(server_name=connector_id)
    return client, tools, policy


def visible_tools(tools: list[Any], policy: dict[str, Any]) -> list[Any]:
    return [tool for tool in tools if tool_policy_allows(tool, policy)]


def serialize_tool_result(value: Any, *, max_chars: int | None = 8000) -> str:
    """Serialize MCP results, optionally bounding previews shown by the UI."""
    import json

    try:
        result = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        result = str(value)
    if max_chars is not None and len(result) > max_chars:
        return result[:max_chars] + "…（结果已截断）"
    return result
