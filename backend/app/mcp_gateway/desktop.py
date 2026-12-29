"""桌面会话换取仅适用于员工网关的短期凭据，后续轮次仍绑定同一设备会话。"""
import hashlib
import os
import time
from contextlib import closing

import jwt

from app import auth
from app.catalog.db import _conn
from app.employee_gateway import publications
from app.mcp_gateway.tokens import GatewayTokenError, Principal

PREFIX = "ue_desktop_"
AUDIENCE = "uniemployee-desktop-employees"


def enabled() -> bool:
    return os.getenv("DESKTOP_EMPLOYEE_GATEWAY", "1") == "1"


def issue(user: dict, refresh_token: str) -> str:
    now = int(time.time())
    return PREFIX + jwt.encode({
        "aud": AUDIENCE, "sub": user["id"], "tenant": user["tenant_id"],
        "sid": hashlib.sha256(refresh_token.encode()).hexdigest(),
        "iat": now, "exp": min(now + 90, user["expires_at"]),
    }, auth.SECRET, algorithm=auth.ALGO)


def session_user(session_id: str, user_id: str, tenant_id: str) -> dict | None:
    if not enabled():
        return None
    with closing(_conn()) as con:
        row = con.execute(
            "SELECT u.*,s.login_method FROM desktop_sessions s JOIN users u ON s.user_id=u.id "
            "WHERE s.token_hash=? AND s.expires_at>? AND u.id=? AND u.tenant_id=? "
            "AND u.deleted_at IS NULL AND u.status='active' AND u.must_change_password=0",
            (session_id, int(time.time()), user_id, tenant_id),
        ).fetchone()
    if not row:
        return None
    user = dict(row)
    if ((user["login_method"] == "password" and auth.local_login_allowed(user))
            or (user["login_method"] == "sso" and auth.oidc_enabled())):
        return user
    return None


def verify(raw: str) -> Principal:
    try:
        claims = jwt.decode(raw.removeprefix(PREFIX), auth.SECRET, algorithms=[auth.ALGO],
                            audience=AUDIENCE, options={"require": ["sub", "tenant", "sid", "exp"]})
    except jwt.InvalidTokenError as exc:
        raise GatewayTokenError("桌面调用凭据已失效。") from exc
    user = session_user(claims["sid"], claims["sub"], claims["tenant"])
    if not user:
        raise GatewayTokenError("请重新登录桌面应用。")
    return Principal(user["id"], user["tenant_id"], {"employee:invoke"},
                     PREFIX + claims["sid"], tuple(publications.available(user)))
