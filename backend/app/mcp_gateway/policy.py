"""网关暴露策略：哪些能力能被 `execute_capability` 触达。

对标 OpenWork `ee/apps/den-api/src/mcp/policy.ts` 的"白名单 Tag + 黑名单
Tag/Path/OperationId 三层过滤"思路，但 UniEmployee 当前没有 OpenAPI
operation 级别的自动生成目录（connector 工具是运行时从 MCP server 动态
发现的，内部能力是手写的员工工具），所以落地成更简单的两层：

1. 内部原子工具（`app/tools/*`、员工 Skill/SOP）：默认不通过网关暴露。
   只有显式加入 `GATEWAY_EXPOSABLE_LOCAL_TOOLS` 的工具才可能被外部
   agent 调用——默认拒绝，而不是默认允许再列黑名单，这是比 OpenWork
   更保守的起点（OpenWork 的 Den API 本身就是一个巨大的 REST 服务，
   默认暴露再拉黑更合理；UniEmployee 这里要暴露的是"企业内部连接器"，
   默认拒绝更符合当前阶段的风险偏好，后续按需放开）。
2. 连接器工具（经 MCP 客户端动态发现的外部服务工具）：复用
   `app/connectors/mcp_runtime.tool_policy_allows()` 已有的
   allow-list/read_only 过滤，网关层再叠加一次"永不可通过网关暴露的
   操作名模式"硬性兜底。
"""

from __future__ import annotations

import re

# 显式允许通过网关暴露的内部原子工具白名单。新增一个工具想开放给第三方
# agent，必须显式加进来——这是故意的摩擦，逼着每次开放都过一次 review。
GATEWAY_EXPOSABLE_LOCAL_TOOLS: frozenset[str] = frozenset()

# 永不能通过网关暴露的操作名模式（不区分内部工具还是连接器工具）：
# 删除、密钥、重置密码类操作必须走管理后台 UI，不能被 agent 触达。
_BLOCKED_NAME_PATTERNS = (
    re.compile(r"delete", re.IGNORECASE),
    re.compile(r"remove", re.IGNORECASE),
    re.compile(r"revoke", re.IGNORECASE),
    re.compile(r"reset_password", re.IGNORECASE),
    re.compile(r"client_secret", re.IGNORECASE),
    re.compile(r"api[_-]?key", re.IGNORECASE),
)


def is_destructive_name(tool_name: str) -> bool:
    """按名称模式判断是否为硬性拦截的破坏性操作。"""
    return any(pattern.search(tool_name) for pattern in _BLOCKED_NAME_PATTERNS)


def local_tool_allowed(tool_name: str) -> bool:
    """内部原子工具是否可以通过网关暴露：白名单 AND 不在破坏性名单内。"""
    if is_destructive_name(tool_name):
        return False
    return tool_name in GATEWAY_EXPOSABLE_LOCAL_TOOLS


def connector_tool_allowed(tool_name: str, read_only: bool, policy: dict | None) -> bool:
    """连接器工具是否可以通过网关暴露。

    复用 `mcp_runtime.tool_policy_allows` 已经做的 allow-list/read_only
    过滤（调用方应已经先过一遍那层），这里只再叠加破坏性名称的硬性拦截，
    即便连接器自己的 policy 允许，名称匹配到删除/撤销类模式也强制拒绝。
    """
    if is_destructive_name(tool_name):
        return False
    return True
