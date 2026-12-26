"""一期按租户显式发布，网关令牌和当前账号权限同时生效。"""
import json
import os

from app import catalog, conversations
from app.auth_context import AuthContext, from_user
from app.mcp_gateway.tokens import Principal, employee_grant_active


class GatewayError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def published_ids(tenant_id: str) -> set[str]:
    try:
        tenants = json.loads(os.environ.get("MCP_GATEWAY_EMPLOYEES", "{}"))
    except ValueError:
        return set()
    ids = tenants.get(tenant_id) if isinstance(tenants, dict) else None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return set()
    return set(ids)


def access(principal: Principal, *, discover: bool = False) -> tuple[AuthContext, set[str]]:
    if not (principal.has_scope("employee:invoke") or
            discover and principal.has_scope("employee:read")):
        raise GatewayError("insufficient_scope", "令牌缺少数字员工权限。")
    return owner_access(principal.user_id, principal.tenant_id)


def owner_access(user_id: str, tenant_id: str) -> tuple[AuthContext, set[str]]:
    user = catalog.get_user(user_id)
    if (not user or user["status"] != "active" or user.get("must_change_password")
            or user["tenant_id"] != tenant_id or user["role"] not in {"user", "admin"}):
        raise GatewayError("access_denied", "账号当前不可用。")
    ids = published_ids(tenant_id)
    if user["role"] != "admin":
        ids &= set(catalog.assigned_employee_ids(user_id))
    # 管理员可见已发布目录，但外部任务、数据源和审批恢复不继承管理权限。
    return from_user({**user, "role": "user"}), ids


def require_employee(ids: set[str], employee_id: str) -> dict:
    cfg = catalog.get_employee_config(employee_id) if employee_id in ids else None
    if not cfg:
        raise GatewayError("employee_unavailable", "员工未开放或未分配。")
    return cfg


def owned_conversation(principal: Principal, conv_id: str, employee_id: str) -> dict:
    meta = conversations.get(conv_id)
    if (not meta or not conv_id.startswith("c_mcp_")
            or meta["channel_id"] != f"mcp:{principal.token_id}"
            or meta["tenant_id"] != principal.tenant_id
            or meta["user_id"] != principal.user_id
            or meta["employee_id"] != employee_id):
        raise GatewayError("not_found", "会话或任务不可用。")
    return meta


def execution_context(conv_id: str, user_id: str, tenant_id: str, employee_id: str) -> AuthContext:
    """后台启动及审批恢复时重新校验原授权，不借用审批人的权限。"""
    meta = conversations.get(conv_id)
    channel = (meta or {}).get("channel_id") or ""
    if (not meta or not channel.startswith("mcp:") or meta["user_id"] != user_id
            or meta["tenant_id"] != tenant_id or meta["employee_id"] != employee_id):
        raise GatewayError("not_found", "会话或任务不可用。")
    if not employee_grant_active(channel.removeprefix("mcp:"), user_id, tenant_id):
        raise GatewayError("access_denied", "原 MCP 令牌已失效，无法执行任务。")
    context, allowed = owner_access(user_id, tenant_id)
    require_employee(allowed, employee_id)
    return context


# 仅限网关内的员工运行时，不能通过 execute_capability 单独调用。
_READ_TOOLS = frozenset({
    "get_current_time", "get_my_id", "kb_search", "query_product_wiki", "list_product_catalog",
    "bocha_search", "ontology_find_entities", "ontology_query_relations", "ontology_expand",
    "ontology_find_paths", "ontology_customer_360", "ontology_fault_impact",
    "sql_db_smart_search", "sql_db_table_schema", "sql_db_table_relationship",
    "sql_db_query", "sql_db_query_checker", "sql_db_profile", "sql_db_quality_check",
})


def restrict_spec(spec):
    """主员工仅增加有人工审批保护的写操作。子代理没有独立审批，保持只读。"""
    allowed = _READ_TOOLS | {"start_refund"}
    allowed |= {name for name in ("create_ticket", "publish_briefing")
                if spec.interrupt_on.get(name)}
    tools = [t for t in spec.tools if t in allowed]
    subagents = [{**sub, "fs_tools": [], "tools": [t for t in sub.get("tools", [])
                                                   if t in _READ_TOOLS]}
                 for sub in spec.subagents]
    return spec.model_copy(update={
        "tools": tools, "subagents": subagents, "backend": "state",
        "interrupt_on": {k: v for k, v in spec.interrupt_on.items() if k in tools},
    })
