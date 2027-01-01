"""可信企业身份与知应委托。用户不能通过工具参数指定业务账号。"""

import asyncio
import logging
import os
import re
import time
import uuid
from contextlib import closing

import httpx
import jwt

from app import catalog
from app.connectors import oauth, uniconnect

log = logging.getLogger(__name__)
ISSUER = "uniemployee"
AUDIENCE = "zhiying-enterprise"
_locks = {}


def _value(kind, value):
    if not isinstance(value, str):
        raise oauth.OAuthError("企业身份缺少匹配字段。")
    value = value.strip()
    pattern = {
        "employee_number": r"[A-Za-z0-9._-]{1,80}",
        "phone_number": r"\+[1-9][0-9]{7,14}",
        "platform_user_id": r"[A-Za-z0-9_-]{1,100}",
    }.get(kind)
    if not pattern or not re.fullmatch(pattern, value):
        raise oauth.OAuthError("企业身份匹配字段格式无效。")
    return value


def source():
    kind = os.getenv("ZHIYING_IDENTITY_KIND", "employee_number")
    if kind == "platform_user_id":
        issuer = os.getenv("ZHIYING_PLATFORM_ISSUER", "").strip()
        if not issuer.startswith("urn:uniemployee:") or len(issuer) > 200:
            raise oauth.OAuthError("请配置平台身份命名空间。")
    else:
        issuer = os.getenv("ZHIYING_IDENTITY_ISSUER", "").strip()
        if kind not in ("employee_number", "phone_number") or not issuer or len(issuer) > 200:
            raise oauth.OAuthError("请配置可信 OIDC 签发方与身份字段。")
    return kind, issuer


def identity(user_id, tenant):
    """只使用服务端账号及已验证 OIDC 身份，或显式配置的平台用户 ID。"""
    user = catalog.get_user(user_id)
    if not user or user["tenant_id"] != tenant or user["status"] != "active" or user.get("must_change_password"):
        raise oauth.OAuthError("平台账号不可用。")
    kind, issuer = source()
    if kind == "platform_user_id":
        subject = dict(tenant=tenant, issuer=issuer, kind=kind, value=_value(kind, user_id))
        if os.getenv("ZHIYING_AUTO_MOBILE") == "1" and user["role"] == "user":
            with closing(catalog._conn()) as con:
                row = con.execute("SELECT phone,revision FROM verified_mobiles WHERE tenant=? AND user_id=?",
                                  (tenant, user_id)).fetchone()
            if row and not row["revision"].startswith("pending:"):
                subject.update(mobile=row["phone"], revision=row["revision"])
        return subject
    column = {"employee_number": "employee_no", "phone_number": "verified_phone"}[kind]
    with closing(catalog._conn()) as con:
        rows = con.execute(
            f"SELECT i.{column} AS value FROM user_identities i "
            "WHERE i.user_id=? AND i.issuer=?", (user_id, issuer),
        ).fetchall()
        if len(rows) != 1:
            raise oauth.OAuthError("企业身份缺失、未验证或存在重复。")
        value = _value(kind, rows[0]["value"])
        owners = con.execute(
            f"SELECT DISTINCT i.user_id FROM user_identities i JOIN users u ON u.id=i.user_id "
            f"WHERE i.issuer=? AND i.{column}=? AND u.tenant_id=? AND u.status='active' "
            "AND u.deleted_at IS NULL AND u.auth_provider<>'local'",
            (issuer, value, tenant),
        ).fetchall()
    if {row["user_id"] for row in owners} != {user_id} or user["auth_provider"] == "local":
        raise oauth.OAuthError("企业身份缺失、未验证或存在重复。")
    return dict(tenant=tenant, issuer=issuer, kind=kind, value=value)


def assertion(subject, purpose, account_id=None, payload=None):
    secret = os.getenv("ZHIYING_DELEGATION_SECRET", "")
    if len(secret.encode()) < 32:
        raise oauth.OAuthError("请配置知应委托签名密钥。")
    now = int(time.time())
    claims = dict(iss=ISSUER, aud=AUDIENCE, iat=now, exp=now + 30,
                  jti=uuid.uuid4().hex, purpose=purpose, tenant=subject["tenant"], identity=subject)
    if account_id is not None:
        claims["account_id"] = str(account_id)
    if payload is not None:
        claims["payload"] = payload
    return jwt.encode(claims, secret, algorithm="HS256")


async def request(subject, purpose, account_id=None, ticket_id=None):
    base = uniconnect.trusted_url("ZHIYING_URL")
    paths = {"resolve": "/api/enterprise/resolve", "tickets": "/api/enterprise/tickets"}
    if purpose == "ticket":
        if type(ticket_id) is not int or ticket_id <= 0:
            raise oauth.OAuthError("工单编号无效。")
        path = "/api/enterprise/tickets/" + str(ticket_id)
    else:
        path = paths[purpose]
    token = assertion(subject, purpose, account_id)
    async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
        response = await client.get(base + path, headers={"Authorization": "Bearer " + token})
    if response.status_code in (401, 403, 404):
        raise DeskIdentityError("知应企业身份未匹配、已停用或无权访问。")
    response.raise_for_status()
    return response.json()


async def workflow_request(subject, account_id, purpose, payload):
    paths = {"consult": "consult", "submit": "submit", "review": "review", "system": "system-tickets"}
    if purpose not in paths:
        raise oauth.OAuthError("未知工单操作。")
    token = assertion(subject, purpose, account_id, payload)
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        response = await client.post(
            uniconnect.trusted_url("ZHIYING_URL") + "/api/enterprise/" + paths[purpose],
            headers={"Authorization": "Bearer " + token},
            json={},
        )
    if response.status_code in (401, 403, 404):
        raise oauth.OAuthError("无权执行该知应工单操作，或工单不存在。")
    if response.status_code == 409:
        raise oauth.OAuthError("工单内容或状态已变化，请重新查询并确认。")
    response.raise_for_status()
    return response.json()


async def directory(tenant, action, value=None, account_id=None):
    """仅供平台管理员管理当前租户的知应映射，使用独立控制面密钥。"""
    kind, issuer = source()
    if value is not None:
        value = _value(kind, value)
        if kind == "platform_user_id" and action == "create":
            user = catalog.get_user(value)
            if not user or user["tenant_id"] != tenant or user["status"] != "active":
                raise oauth.OAuthError("平台用户不存在或不属于当前租户。")
    secret = os.getenv("ZHIYING_DIRECTORY_SECRET", "")
    if len(secret.encode()) < 32 or secret == os.getenv("ZHIYING_DELEGATION_SECRET"):
        raise oauth.OAuthError("请配置独立的知应身份目录管理密钥。")
    now = int(time.time())
    claims = dict(iss=ISSUER, aud="zhiying-directory", iat=now, exp=now + 30,
                  jti=uuid.uuid4().hex, purpose="directory:" + action, tenant=tenant)
    if value is not None:
        claims["identity"] = dict(tenant=tenant, issuer=issuer, kind=kind, value=value)
    if action == "create":
        claims["account_id"] = str(account_id)
    token = jwt.encode(claims, secret, algorithm="HS256")
    method = {"list": "GET", "create": "POST", "delete": "DELETE"}[action]
    async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
        response = await client.request(
            method, uniconnect.trusted_url("ZHIYING_URL") + "/api/enterprise/directory",
            headers={"Authorization": "Bearer " + token}, **({"json": {}} if method == "POST" else {}),
        )
    if response.status_code in (400, 403, 404, 409):
        raise oauth.OAuthError({
            400: "身份格式无效。", 403: "知应未授权当前租户的目录管理。",
            404: "知应账号不存在或已停用。", 409: "映射已存在，请先删除旧映射。",
        }[response.status_code])
    response.raise_for_status()
    result = response.json()
    if action == "list":
        return {"kind": kind, "issuer": issuer,
                "items": [row for row in result if row["kind"] == kind and row["issuer"] == issuer]}
    return result


class DeskIdentityError(oauth.OAuthError):
    """只携带可向当前用户展示的身份匹配提示。"""


async def ensure(key):
    """按需创建只读网关身份。每轮重新核对企业目录与平台授权。"""
    lock = _locks.setdefault(tuple(key), asyncio.Lock())
    async with lock:
        if not uniconnect.authorized(key):
            raise oauth.OAuthError("当前用户未获连接器授权。")
        cfg = (catalog.get_connector(key[0]) or {}).get("config") or {}
        if cfg.get("auth_type") != uniconnect.ENTERPRISE:
            raise oauth.OAuthError("连接器不是企业授权模式。")
        subject = identity(key[1], key[2])
        try:
            account = await request(subject, "resolve")
        except DeskIdentityError as exc:
            if (subject["kind"] == "platform_user_id" and os.getenv("ZHIYING_AUTO_MOBILE") == "1"
                    and not subject.get("mobile") and (catalog.get_user(key[1]) or {}).get("role") == "user"):
                raise DeskIdentityError("请先在 UniEmployee 验证预留手机号，再查询知应工单。") from exc
            raise DeskIdentityError("知应未匹配到可用账号，请联系管理员核对预登记手机号、账号状态和访问权限。") from exc
        if not isinstance(account, dict) or not re.fullmatch(r"[1-9][0-9]*", str(account.get("id", ""))) or not account.get("username"):
            raise oauth.OAuthError("知应未返回有效的企业账号。")
        account = {**account, "id": str(account["id"])}
        row = uniconnect.binding(key)
        status = oauth.connection_status(*key)
        if row and status["status"] == "reauthorization_required":
            raise oauth.OAuthError("网关授权已被撤销，请联系管理员重置企业授权。")
        if row and (oauth.runtime_connection_usable(status) or status["status"] == "enterprise_suspended"):
            data = oauth._unseal(row["business_ciphertext"])
            if (data.get("identity") == subject and row["external_id"] == account["id"]
                    and row["endpoint"] == uniconnect.endpoint()
                    and row["desk_url"] == uniconnect.trusted_url("ZHIYING_URL")
                    and status["credential_type"] == uniconnect.ENTERPRISE):
                if status["status"] == "enterprise_suspended":
                    with uniconnect.transaction() as con:
                        con.execute("UPDATE connector_oauth_connections SET status='connected' WHERE "
                                    + uniconnect.WHERE + " AND status='enterprise_suspended'", key)
                    return True
                return False
        await uniconnect.provision(key, account, identity=subject)
        return True


def suspend(key):
    """授权或目录无法核验时，立即阻止旧网关身份继续使用。"""
    with uniconnect.transaction() as con:
        con.execute("UPDATE connector_oauth_connections SET status='enterprise_suspended' WHERE "
                    + uniconnect.WHERE + " AND status IN ('connected','enterprise_suspended')", key)


def prepare_error(exc):
    # Never log upstream response bodies, tokens, or personal identifiers.
    log.warning("知应企业授权校验失败（%s）", type(exc).__name__)
