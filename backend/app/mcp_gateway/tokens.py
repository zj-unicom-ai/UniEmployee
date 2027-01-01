"""网关令牌的签发、校验（强制反查）、撤销。

对应 OpenWork `ee/apps/den-api/src/mcp/auth.ts` 的 `verifyMcpRequest`：
那边是 JWT + opaque token 双轨校验、并对 grant/session/组织成员资格做
实时反查。这里用 UniEmployee 已有的技术栈重写为单一路径：

- 令牌本身是不透明随机串（不是 JWT）：天然不能自解析，必须查库——
  这样"反查"不是一个额外加上去的步骤，而是校验流程本身。
- 每次校验都会看：令牌是否存在、是否过期、是否被撤销、签发用户是否
  仍然 active（复用 `app/auth.py` 已有的 `catalog.get_user` 状态检查
  逻辑，不重新发明）。
- 不缓存"校验通过"的结果——当前量级下（企业内部网关，不是互联网级流量）
  直接查库即可；真正需要降延迟时再按 OpenWork `cache.auth.session()`
  的读穿透缓存模式加一层 Redis，现在没有 Redis 依赖不引入新基础设施。
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from app import catalog
from app.catalog.db import _conn
from app.mcp_gateway.db import now_str

TOKEN_PREFIX = "ue_mcp_"
DEFAULT_TTL_HOURS = 24 * 30  # 网关令牌给第三方客户端长期挂着用，默认 30 天
VALID_SCOPES = {"mcp:read", "mcp:write", "employee:read", "employee:invoke"}


class GatewayTokenError(ValueError):
    """用户可读的网关令牌错误（签发/校验失败）。"""


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _normalize_scopes(scopes: list[str] | None) -> list[str]:
    if not scopes:
        return ["mcp:read"]
    normalized = [s for s in dict.fromkeys(scopes) if s in VALID_SCOPES]
    if not normalized:
        raise GatewayTokenError("请至少选择一项有效的网关权限。")
    return normalized


def _employee_ids(raw: str) -> list[str]:
    try:
        ids = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return ids if isinstance(ids, list) and all(isinstance(i, str) for i in ids) else []


def issue_token(
    user_id: str,
    tenant_id: str,
    *,
    client_name: str = "",
    scopes: list[str] | None = None,
    ttl_hours: int = DEFAULT_TTL_HOURS,
    employee_ids: list[str] | None = None,
) -> dict:
    """为一个已登录用户签发一枚网关令牌，返回其明文（仅此一次可见）。"""
    normalized_scopes = _normalize_scopes(scopes)
    selected = list(dict.fromkeys(employee_ids or []))
    if {"employee:read", "employee:invoke"}.intersection(normalized_scopes):
        from app.employee_gateway.policy import owner_access, GatewayError
        if not selected:
            raise GatewayTokenError("请选择授权的数字员工")
        try:
            _, available = owner_access(user_id, tenant_id)
        except GatewayError as exc:
            raise GatewayTokenError(str(exc)) from exc
        existing = {row["id"] for row in catalog.list_employees_meta()}
        if not set(selected).issubset(available.keys() & existing):
            raise GatewayTokenError("所选员工未开放或未分配，请刷新后重试")
    elif selected:
        raise GatewayTokenError("选择员工需要数字员工权限")
    secret = secrets.token_urlsafe(32)
    token_id = f"mcpgw_{secrets.token_hex(12)}"
    created_at = now_str()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    con = _conn()
    con.execute(
        "INSERT INTO mcp_gateway_tokens"
        "(id,token_hash,user_id,tenant_id,client_name,scopes,created_at,expires_at,employee_ids) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            token_id,
            _hash(secret),
            user_id,
            tenant_id,
            client_name.strip() or None,
            " ".join(normalized_scopes),
            created_at,
            expires_at,
            json.dumps(selected),
        ),
    )
    con.commit()
    con.close()
    return {
        "id": token_id,
        "token": f"{TOKEN_PREFIX}{secret}",
        "scopes": normalized_scopes,
        "employee_ids": selected,
        "expires_at": expires_at,
    }


def list_tokens(user_id: str, tenant_id: str) -> list[dict]:
    """列出某用户名下所有网关令牌的非敏感元信息（永不返回令牌原文）。"""
    con = _conn()
    rows = con.execute(
        "SELECT id,client_name,scopes,employee_ids,created_at,expires_at,revoked_at,last_used_at "
        "FROM mcp_gateway_tokens WHERE user_id=? AND tenant_id=? "
        "ORDER BY created_at DESC",
        (user_id, tenant_id),
    ).fetchall()
    con.close()
    return [{**dict(row), "employee_ids": _employee_ids(row["employee_ids"])} for row in rows]


def revoke_token(token_id: str, user_id: str, tenant_id: str) -> bool:
    """撤销一枚令牌；立即生效——下一次校验直接拒绝，不等 expires_at。"""
    con = _conn()
    cur = con.cursor()
    cur.execute(
        "UPDATE mcp_gateway_tokens SET revoked_at=? "
        "WHERE id=? AND user_id=? AND tenant_id=? AND revoked_at IS NULL",
        (now_str(), token_id, user_id, tenant_id),
    )
    ok = cur.rowcount > 0
    con.commit()
    con.close()
    return ok


class Principal:
    """一次校验通过后的调用身份，供网关路由和工具分发使用。"""

    __slots__ = ("user_id", "tenant_id", "scopes", "token_id", "employee_ids")

    def __init__(self, user_id: str, tenant_id: str, scopes: set[str], token_id: str,
                 employee_ids: tuple[str, ...] = ()):
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.scopes = scopes
        self.token_id = token_id
        self.employee_ids = frozenset(employee_ids)

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


def verify_token(authorization_header: str | None) -> Principal:
    """校验 Authorization: Bearer 头，强制反查令牌/用户状态；任何环节失败都抛错。"""
    if not authorization_header or not authorization_header.lower().startswith("bearer "):
        raise GatewayTokenError("缺少 Bearer 令牌。")
    raw = authorization_header[7:].strip()
    from . import desktop
    if raw.startswith(desktop.PREFIX):
        return desktop.verify(raw)
    if not raw.startswith(TOKEN_PREFIX):
        raise GatewayTokenError("令牌格式无效。")
    secret = raw[len(TOKEN_PREFIX):]
    if not secret:
        raise GatewayTokenError("令牌格式无效。")

    con = _conn()
    row = con.execute(
        "SELECT id,user_id,tenant_id,scopes,employee_ids,expires_at,revoked_at "
        "FROM mcp_gateway_tokens WHERE token_hash=?",
        (_hash(secret),),
    ).fetchone()
    con.close()
    if not row:
        raise GatewayTokenError("令牌不存在或已失效。")
    row = dict(row)

    # 撤销检查：不依赖过期时间，撤销是独立的、立即生效的路径。
    if row.get("revoked_at"):
        raise GatewayTokenError("令牌已被撤销，请重新接入。")

    expires_at = row.get("expires_at")
    if expires_at:
        try:
            expiry = datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            expiry = None
        if expiry and expiry <= datetime.now(timezone.utc):
            raise GatewayTokenError("令牌已过期，请重新接入。")

    # 强制反查用户状态：用户被停用/删除后，已签发的令牌立即失效，
    # 不能靠令牌自身的 scopes/exp 继续放行——这是和现有 JWT 会话
    # 校验（app/auth.py::_user_from_payload）同样的安全前提，这里
    # 对网关令牌重复一遍，因为网关令牌的生命周期（默认 30 天）远比
    # 登录 session 的 JWT（默认 24 小时）长，更需要主动反查兜底。
    user = catalog.get_user(row["user_id"])
    if not user or user.get("status") != "active":
        raise GatewayTokenError("签发该令牌的用户已不可用。")
    if user.get("tenant_id") != row["tenant_id"]:
        raise GatewayTokenError("令牌所属租户与用户当前租户不一致，请重新接入。")

    _touch_last_used(row["id"])
    scopes = {s for s in (row.get("scopes") or "").split() if s in VALID_SCOPES}
    if not scopes:
        raise GatewayTokenError("令牌缺少有效的权限范围。")
    return Principal(row["user_id"], row["tenant_id"], scopes, row["id"],
                     tuple(_employee_ids(row["employee_ids"])))


def employee_grant_active(token_id: str, user_id: str, tenant_id: str, employee_id: str) -> bool:
    """平台恢复外部审批时，原接入授权必须仍然有效。"""
    from . import desktop
    if token_id.startswith(desktop.PREFIX):
        from app.employee_gateway import publications
        user = desktop.session_user(token_id.removeprefix(desktop.PREFIX), user_id, tenant_id)
        return bool(user and employee_id in publications.available(user))
    con = _conn()
    try:
        row = con.execute(
            "SELECT scopes,employee_ids FROM mcp_gateway_tokens WHERE id=? AND user_id=? AND tenant_id=? "
            "AND revoked_at IS NULL AND expires_at>?",
            (token_id, user_id, tenant_id, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")),
        ).fetchone()
        return bool(row and "employee:invoke" in row["scopes"].split()
                    and employee_id in _employee_ids(row["employee_ids"]))
    finally:
        con.close()


def _touch_last_used(token_id: str) -> None:
    """记录最近一次使用时间，仅用于前端状态展示，失败不影响鉴权结果。"""
    try:
        con = _conn()
        con.execute(
            "UPDATE mcp_gateway_tokens SET last_used_at=? WHERE id=?",
            (now_str(), token_id),
        )
        con.commit()
        con.close()
    except Exception:
        pass
