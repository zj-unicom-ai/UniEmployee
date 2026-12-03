"""MCP 网关核心闭环：令牌签发/反查/撤销、能力检索、破坏性操作拦截。"""

import asyncio

import pytest

from app import catalog
from app.mcp_gateway import capabilities, policy, tokens


def _make_user(user_id="u_gw_test", tenant_id="default"):
    catalog.create_user(f"{user_id}_name", "pw-hash-not-used", role="user",
                         tenant_id=tenant_id, user_id=user_id)
    return user_id, tenant_id


def test_issue_and_verify_token_round_trip():
    user_id, tenant_id = _make_user()
    issued = tokens.issue_token(user_id, tenant_id, client_name="claude-code",
                                 scopes=["mcp:read", "mcp:write"])
    assert issued["token"].startswith(tokens.TOKEN_PREFIX)

    principal = tokens.verify_token(f"Bearer {issued['token']}")
    assert principal.user_id == user_id
    assert principal.tenant_id == tenant_id
    assert principal.has_scope("mcp:read")
    assert principal.has_scope("mcp:write")


def test_verify_token_rejects_missing_or_malformed_header():
    with pytest.raises(tokens.GatewayTokenError):
        tokens.verify_token(None)
    with pytest.raises(tokens.GatewayTokenError):
        tokens.verify_token("Bearer not-a-gateway-token")


def test_revoked_token_fails_immediately_not_waiting_for_expiry():
    """撤销必须立即生效：不依赖 expires_at，这是和普通登录 JWT 的关键区别。"""
    user_id, tenant_id = _make_user()
    issued = tokens.issue_token(user_id, tenant_id, scopes=["mcp:read"])
    header = f"Bearer {issued['token']}"

    tokens.verify_token(header)  # 撤销前应能通过

    revoked = tokens.revoke_token(issued["id"], user_id, tenant_id)
    assert revoked is True

    with pytest.raises(tokens.GatewayTokenError, match="已被撤销"):
        tokens.verify_token(header)


def test_token_fails_closed_when_issuing_user_deactivated():
    """用户被停用后，已签发的网关令牌必须立即失效（强制反查，不是自洽校验）。"""
    user_id, tenant_id = _make_user()
    issued = tokens.issue_token(user_id, tenant_id, scopes=["mcp:read"])
    header = f"Bearer {issued['token']}"

    tokens.verify_token(header)

    catalog.update_user(user_id, status="disabled")
    with pytest.raises(tokens.GatewayTokenError, match="不可用"):
        tokens.verify_token(header)


def test_list_and_revoke_only_affect_owning_user_tenant():
    user_id, tenant_id = _make_user("u_gw_a")
    other_id, other_tenant = _make_user("u_gw_b")
    tokens.issue_token(user_id, tenant_id)
    tokens.issue_token(other_id, other_tenant)

    assert len(tokens.list_tokens(user_id, tenant_id)) == 1
    assert len(tokens.list_tokens(other_id, other_tenant)) == 1

    issued_for_other = tokens.list_tokens(other_id, other_tenant)[0]
    # 跨租户/跨用户撤销必须失败（rowcount=0），不能影响到别人的令牌。
    assert tokens.revoke_token(issued_for_other["id"], user_id, tenant_id) is False


def test_destructive_operation_names_are_always_blocked():
    """破坏性操作名称模式，无论来源是内部工具还是连接器工具，一律硬拒绝。"""
    assert policy.is_destructive_name("delete_connector") is True
    assert policy.is_destructive_name("revoke_oauth_grant") is True
    assert policy.is_destructive_name("rotate_api_key") is True
    assert policy.is_destructive_name("list_tickets") is False

    assert policy.connector_tool_allowed("delete_record", False, None) is False
    assert policy.connector_tool_allowed("search_records", True, None) is True


def test_local_tool_default_deny_until_explicitly_whitelisted():
    """默认拒绝：没有显式加入白名单的内部工具，网关一律不暴露。"""
    assert policy.local_tool_allowed("get_current_time") is False
    assert policy.GATEWAY_EXPOSABLE_LOCAL_TOOLS == frozenset()


def test_search_ranks_by_keyword_hit_count():
    caps = [
        capabilities.Capability("connector:crm:list_leads", "列出 CRM 销售线索",
                                 "connector", "crm", True),
        capabilities.Capability("connector:crm:create_ticket", "创建工单记录",
                                 "connector", "crm", False),
        capabilities.Capability("local:get_current_time", "获取当前时间",
                                 "local", None, True),
    ]
    results = capabilities.search(caps, "crm 线索", limit=5)
    assert results[0]["name"] == "connector:crm:list_leads"


def test_execute_rejects_unknown_capability_prefix():
    with pytest.raises(LookupError):
        asyncio.run(capabilities.execute(
            "not-a-real-prefix:x", {}, user_id="u1", tenant_id="default"
        ))


def test_execute_rejects_connector_tool_not_connected():
    user_id, tenant_id = _make_user("u_gw_c")
    catalog.create_connector("conn_x", "测试连接器", config={
        "transport": "http", "url": "https://example.test/mcp", "auth_type": "oauth2",
    })
    with pytest.raises(PermissionError, match="尚未完成授权"):
        asyncio.run(capabilities.execute(
            "connector:conn_x:some_tool", {}, user_id=user_id, tenant_id=tenant_id
        ))
