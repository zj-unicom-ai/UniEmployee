"""能力目录：`search_capabilities` 的检索源 + `execute_capability` 的分发目标。

一次 capability 来自两类来源：
  - connector:<connector_id>:<tool_name>  —— 该用户已完成授权的连接器工具
    （复用 `app/connectors/mcp_runtime.py`，不重新发明连接逻辑）
  - local:<tool_name> —— 显式加入网关白名单的内部原子工具

不做成"每个工具都是一个独立 MCP tool"，而是统一塞进一张可检索的列表，
原因见 OpenWork `/mcp/agent` 的设计动机：工具集一旦跟连接器数量线性
增长，模型上下文会被工具定义本身撑爆。这里反而更需要这个约束，因为
UniEmployee 一个租户内可能同时挂着 CRM、新闻源、知识库等好几个连接器。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.catalog import resources
from app.connectors import mcp_runtime, oauth
from app.mcp_gateway import policy


@dataclass
class Capability:
    name: str
    summary: str
    source: str  # "local" | "connector"
    connector_id: str | None
    read_only: bool


async def list_capabilities(user_id: str, tenant_id: str) -> list[Capability]:
    """列出当前用户可用的全部 capability（已过策略过滤）。"""
    items: list[Capability] = []

    for tool_name in sorted(policy.GATEWAY_EXPOSABLE_LOCAL_TOOLS):
        if policy.local_tool_allowed(tool_name):
            items.append(
                Capability(
                    name=f"local:{tool_name}",
                    summary=f"内部工具 {tool_name}",
                    source="local",
                    connector_id=None,
                    read_only=True,
                )
            )

    for connector_id in resources.assigned_connector_ids(user_id, tenant_id):
        connector = resources.get_connector(connector_id)
        if not connector:
            continue
        config = connector.get("config") or {}
        if not oauth.uses_user_credentials(config):
            continue
        status = oauth.connection_status(connector_id, user_id, tenant_id)
        if not oauth.runtime_connection_usable(status):
            continue
        try:
            _, discovered, tool_policy = await mcp_runtime.connector_tools(
                connector_id, user_id, tenant_id
            )
        except Exception:
            # 连接器挂了不拖垮整个网关：跳过它，其它连接器照常可用。
            continue
        for tool in mcp_runtime.visible_tools(discovered, tool_policy):
            summary = mcp_runtime.tool_summary(tool)
            if not policy.connector_tool_allowed(
                tool.name, summary["read_only"], tool_policy
            ):
                continue
            items.append(
                Capability(
                    name=f"connector:{connector_id}:{tool.name}",
                    summary=summary["description"] or summary["title"],
                    source="connector",
                    connector_id=connector_id,
                    read_only=summary["read_only"],
                )
            )
    return items


def search(capabilities: list[Capability], query: str, limit: int = 5) -> list[dict]:
    """极简关键词检索：name/summary 命中计分，按命中数排序。

    先用最简单的子串匹配跑通链路；真要上语义检索（embedding）是后续
    优化项，不是让网关"能用"的必要条件——参照 OpenWork
    `search_capabilities` 当前也是 BM25/关键字起步，不是必须一步到位
    上向量检索。
    """
    terms = [t for t in query.lower().split() if t]
    if not terms:
        return [_capability_dict(c) for c in capabilities[:limit]]

    scored: list[tuple[int, Capability]] = []
    for cap in capabilities:
        haystack = f"{cap.name} {cap.summary}".lower()
        score = sum(1 for term in terms if term in haystack)
        if score > 0:
            scored.append((score, cap))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_capability_dict(cap) for _, cap in scored[:limit]]


def _capability_dict(cap: Capability) -> dict[str, Any]:
    return {
        "name": cap.name,
        "summary": cap.summary,
        "source": cap.source,
        "read_only": cap.read_only,
    }


async def execute(
    capability_name: str,
    arguments: dict[str, Any],
    *,
    user_id: str,
    tenant_id: str,
) -> dict[str, Any]:
    """执行一个 capability；capability_name 必须是 search 返回过的精确值。"""
    if capability_name.startswith("local:"):
        tool_name = capability_name[len("local:"):]
        if not policy.local_tool_allowed(tool_name):
            raise PermissionError(f"能力 {capability_name} 未开放给网关调用。")
        raise NotImplementedError(
            "内部工具的网关执行路径尚未接入 compiler.ALL_LOCAL_TOOLS；"
            "当前 GATEWAY_EXPOSABLE_LOCAL_TOOLS 为空，不会走到这里。"
        )

    if capability_name.startswith("connector:"):
        _, connector_id, tool_name = capability_name.split(":", 2)
        if not resources.get_connector(connector_id):
            raise LookupError(f"连接器 {connector_id} 不存在或已停用。")
        if not oauth.uses_user_credentials((resources.get_connector(connector_id) or {}).get("config") or {}):
            raise PermissionError("该连接器尚未支持网关调用。")
        status = oauth.connection_status(connector_id, user_id, tenant_id)
        if not oauth.runtime_connection_usable(status):
            raise PermissionError("该连接器尚未完成授权，请先在个人连接器页面授权。")
        _, discovered, tool_policy = await mcp_runtime.connector_tools(
            connector_id, user_id, tenant_id
        )
        tools = mcp_runtime.visible_tools(discovered, tool_policy)
        tool = next((t for t in tools if t.name == tool_name), None)
        if tool is None:
            raise LookupError(f"工具 {tool_name} 不存在或未获连接器策略授权。")
        if not policy.connector_tool_allowed(tool.name, False, tool_policy):
            raise PermissionError(f"能力 {capability_name} 被网关策略拦截（破坏性操作）。")
        result = await tool.ainvoke(arguments)
        return {
            "capability": capability_name,
            "result": mcp_runtime.serialize_tool_result(result, max_chars=None),
            "is_error": False,
        }

    raise LookupError(f"未知能力：{capability_name}")
