"""Managed UniConnect binding. The catalog is authoritative; no caller-selected gateway or identity."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import stat
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app import catalog
from app.connectors import oauth, providers

MODE = "uniconnect_zhiying"
GENERIC = "uniconnect_rest"
ENTERPRISE = "uniconnect_zhiying_enterprise"
MODES = (MODE, GENERIC, ENTERPRISE)
PERMISSIONS = ["servers.read", "servers.use", "tools.read", "tools.execute"]
WHERE = "connector_id=? AND user_id=? AND tenant_id=?"
log = logging.getLogger(__name__)


def gateway_password():
    # ContextForge rejects any run of three sequential letters or digits.
    # Keep 160 random bits and separate each pair of hex characters.
    return secrets.token_bytes(20).hex("!") + "!Az9"


def trusted_url(name):
    value = os.getenv(name, "").rstrip("/")
    p = urlsplit(value)
    if (
        not p.hostname
        or p.username is not None
        or p.query
        or p.fragment
        or not (
            p.scheme == "https" or (p.scheme == "http" and p.hostname == "127.0.0.1")
        )
    ):
        raise oauth.OAuthError(f"请管理员配置 {name}（HTTPS 或本机回环地址）。")
    return value


def endpoint():
    url = trusted_url("UNICONNECT_ZHIYING_MCP_URL")
    if not re.fullmatch(r"/servers/[a-zA-Z0-9_-]+/mcp", urlsplit(url).path):
        raise oauth.OAuthError("请配置知应虚拟服务的 /servers/<ID>/mcp 地址。")
    return url


def gateway_base():
    base = trusted_url("UNICONNECT_BASE_URL") if os.getenv("UNICONNECT_BASE_URL") else endpoint().split("/servers/")[0]
    if os.getenv("UNICONNECT_ZHIYING_MCP_URL") and endpoint().split("/servers/")[0] != base:
        raise oauth.OAuthError("请为同一网关配置管理会话。")
    return base


def profile_for(cid):
    config = (catalog.get_connector(cid) or {}).get("config") or {}
    validate(config)
    return providers.resolve(config["url"]) if config["auth_type"] == GENERIC else None


def target(cid):
    profile = profile_for(cid)
    return profile.endpoint if profile else endpoint()


def validate(config):
    generic = config.get("auth_type") == GENERIC
    mode = (config.get("tool_policy") or {}).get("mode")
    workflow = config.get("auth_type") == ENTERPRISE and mode == "desk_workflow"
    if config != {
        "url": providers.resolve(config.get("url")).endpoint if generic else endpoint(),
        "auth_type": GENERIC if generic else (ENTERPRISE if config.get("auth_type") == ENTERPRISE else MODE),
        "transport": "http",
        "tool_policy": {"mode": "desk_workflow" if workflow else "read_only"},
    }:
        raise oauth.OAuthError("托管连接器必须使用服务端配置的 UniConnect 服务及受支持的权限模式。")


def authorized(key):
    cid, uid, tenant = key
    user = catalog.get_user(uid)
    if (
        not user
        or user["status"] != "active"
        or user["tenant_id"] != tenant
        or user.get("must_change_password")
    ):
        return False
    cfg = (catalog.get_connector(cid) or {}).get("config")
    if not cfg or cfg.get("auth_type") not in MODES:
        return False
    validate(cfg)
    if catalog.is_connector_assigned_to_user(cid, uid, tenant):
        return True
    ids = (
        catalog.resources.employees_using_connector(cid)
        if user["role"] == "admin"
        else catalog.assigned_employee_ids(uid)
    )
    return any(
        cid in (catalog.get_effective_config(uid, eid) or {}).get("connectors", [])
        for eid in ids
    )


async def inspect_key(token):
    base = trusted_url("ZHIYING_URL")
    if not re.fullmatch(r"zy_[A-Za-z0-9_-]{8,500}", token):
        raise oauth.OAuthError("请输入知应接入中心生成的个人密钥。")
    async with httpx.AsyncClient(trust_env=False, timeout=8) as c:
        r = await c.get(base + "/api/me", headers={"Authorization": "Bearer " + token})
        if r.status_code != 200:
            raise oauth.OAuthError("知应未接受此密钥，请检查有效期或重新签发。")
        data = r.json()
        if not data.get("id") or not data.get("username"):
            raise oauth.OAuthError("知应未返回有效的个人账号。")
        return {
            "id": str(data["id"]),
            "username": data["username"],
            "name": data.get("name", ""),
            "department": data.get("department", ""),
        }


def admin():
    # Read from a rotated secret mount, never from a connector or user request.
    path = Path(os.environ["UNICONNECT_SESSION_FILE"])
    if not path.is_absolute():
        raise oauth.OAuthError("请配置 UniConnect 管理会话文件的绝对路径。")
    with path.open() as file:
        mode = os.fstat(file.fileno()).st_mode
        if not stat.S_ISREG(mode) or stat.S_IMODE(mode) not in (0o400, 0o600):
            raise oauth.OAuthError("UniConnect 管理会话文件权限必须是 0400 或 0600。")
        session = file.read().strip()
        if not session or any(ch.isspace() for ch in session):
            raise oauth.OAuthError("UniConnect 管理会话文件格式无效。")
    return httpx.AsyncClient(
        base_url=gateway_base() + "/v1/",
        headers={"Authorization": "Bearer " + session},
        trust_env=False,
        timeout=15,
    )


@contextmanager
def transaction():
    with closing(catalog._conn()) as con:
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise


def enqueue(con, token_id, url, principal=""):
    con.execute(
        "INSERT INTO connector_token_revocations(token_id,endpoint,principal) VALUES(?,?,?) ON CONFLICT(token_id) DO NOTHING",
        (token_id, url, principal),
    )


def detach(con, condition, params):
    # Called inside the same transaction as disconnect, deletion and credential replacement.
    for row in con.execute(
        "SELECT token_id,endpoint,principal FROM connector_user_bindings WHERE "
        + condition,
        params,
    ).fetchall():
        enqueue(con, row["token_id"], row["endpoint"], row["principal"])
    con.execute("DELETE FROM connector_user_bindings WHERE " + condition, params)


async def drain():
    """Local grant removal takes effect even while the gateway is unavailable."""
    with closing(catalog._conn()) as con:
        rows = con.execute(
            "SELECT * FROM connector_token_revocations ORDER BY token_id LIMIT 30"
        ).fetchall()
    if not rows:
        return
    try:
        # Bound the whole batch to avoid blocking a disconnect or the scheduler.
        async with asyncio.timeout(5), admin() as client:
            for row in rows:
                if (
                    row["endpoint"].split("/servers/")[0]
                    != gateway_base()
                ):
                    continue
                tid = row["token_id"]
                if not tid.startswith("pending-"):
                    r = await client.delete("tokens/admin/" + tid)
                    if r.status_code not in (204, 404):
                        log.warning(
                            "UniConnect 撤销令牌失败 HTTP %s，将重试", r.status_code
                        )
                        if r.status_code in (401, 403, 429):
                            break
                        continue
                if row["principal"]:
                    r = await client.patch(
                        "auth/email/admin/users/" + row["principal"],
                        json={"is_active": False},
                    )
                    if r.status_code not in (200, 404):
                        log.warning(
                            "UniConnect 停用账号失败 HTTP %s，将重试", r.status_code
                        )
                        if r.status_code in (401, 403, 429):
                            break
                        continue
                with transaction() as con:
                    con.execute(
                        "DELETE FROM connector_token_revocations WHERE token_id=?",
                        (tid,),
                    )
    except (OSError, KeyError, oauth.OAuthError, httpx.HTTPError):
        log.warning("UniConnect 回收未完成，将重试")


async def issue(client, principal, url):
    server = url.split("/")[-2]
    r = await client.post(
        "tokens",
        json={
            "name": "desk-" + uuid.uuid4().hex,
            "user_email": principal,
            "expires_in_days": 7,
            "scope": {"server_id": server, "permissions": PERMISSIONS},
        },
    )
    data = r.raise_for_status().json()
    meta = data["token"]
    if meta["user_email"] != principal or meta["server_id"] != server:
        raise oauth.OAuthError("网关签发的令牌范围不匹配。")
    return meta["id"], data["access_token"]


def grant(token, mode):
    return {
        "credential_type": mode,
        "access_token": token,
        "expires_at": int(time.time()) + 6 * 86400,
    }


def binding(key):
    with closing(catalog._conn()) as con:
        row = con.execute(
            "SELECT * FROM connector_user_bindings WHERE " + WHERE, key
        ).fetchone()
        return dict(row) if row else None


def account(key):
    row = binding(key)
    if not row:
        return None
    return oauth._unseal(row["business_ciphertext"])["account"]


async def bind(key, token, expected_id):
    profile = profile_for(key[0])
    if (catalog.get_connector(key[0]) or {}).get("config", {}).get("auth_type") == ENTERPRISE:
        raise oauth.OAuthError("企业授权连接器无需个人绑定。")
    info = await profile.inspect(token) if profile else await inspect_key(token)
    if info["id"] != expected_id or not authorized(key):
        raise oauth.OAuthError("账号或授权发生变化，请重新验证。")
    await provision(key, info, token=token)
    return info


async def provision(key, info, *, token=None, identity=None):
    """Issue a gateway identity only after the upstream account has been verified."""
    if not authorized(key) or bool(token) == bool(identity):
        raise oauth.OAuthError("账号或授权发生变化。")
    profile = profile_for(key[0])
    expected_id = info["id"]
    url = profile.endpoint if profile else endpoint()
    base = profile.base if profile else trusted_url("ZHIYING_URL")
    principal = "ue-" + uuid.uuid4().hex + "@example.com"
    business = oauth._seal(
        {"account": info, "principal": principal, **(
            {"identity": identity} if identity else {"token": token}
        )}
    )
    role = os.environ["UNICONNECT_READER_ROLE_ID"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", role):
        raise oauth.OAuthError("请配置网关只读角色。")
    with closing(catalog._conn()) as con:
        owner = con.execute(
            "SELECT user_id,tenant_id,connector_id FROM connector_user_bindings WHERE desk_url=? AND external_id=?",
            (base, expected_id),
        ).fetchone()
        if (
            owner
            and (owner["connector_id"], owner["user_id"], owner["tenant_id"]) != key
        ):
            raise oauth.OAuthError("该业务账号已绑定，请先解除原绑定。")
    created = False
    tid = "pending-" + uuid.uuid4().hex
    try:
        async with admin() as client:
            role_info = (
                (await client.get("rbac/roles/" + role)).raise_for_status().json()
            )
            if (
                role_info.get("scope") != "global"
                or role_info.get("inherits_from")
                or set(role_info.get("permissions", [])) != set(PERMISSIONS)
            ):
                raise oauth.OAuthError(
                    "网关读者角色必须只包含虚拟服务和工具的读取、调用权限。"
                )
            r = await client.post(
                "auth/email/admin/users",
                json={
                    "email": principal,
                    "full_name": "UniEmployee",
                    "password": gateway_password(),
                    "is_admin": False,
                    "password_change_required": False,
                },
            )
            r.raise_for_status()
            created = True
            r = await client.post(
                f"rbac/users/{principal}/roles",
                json={"role_id": role, "scope": "global"},
            )
            r.raise_for_status()
            tid, access = await issue(client, principal, url)
        from app.connectors.mcp_runtime import connector_tools, visible_tools

        _, tools, policy = await connector_tools(
            *key, bearer_token=access, managed=True
        )
        if not visible_tools(tools, policy) or not authorized(key) or target(key[0]) != url:
            raise oauth.OAuthError("网关没有可用的只读工具或授权已撤销。")
        # Never let a superseded gateway identity read the new account.
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        auth = grant(access, ENTERPRISE if identity else (GENERIC if profile else MODE))
        with transaction() as con:
            detach(con, WHERE, key)
            con.execute(
                "INSERT INTO connector_user_bindings(connector_id,user_id,tenant_id,principal,token_id,endpoint,desk_url,external_id,business_ciphertext) VALUES(?,?,?,?,?,?,?,?,?)",
                (*key, principal, tid, url, base, expected_id, business),
            )
            con.execute(
                "INSERT INTO connector_oauth_connections(connector_id,user_id,tenant_id,credentials_ciphertext,status,expires_at,connected_at,updated_at) VALUES(?,?,?,?,'connected',?,?,?) ON CONFLICT(connector_id,user_id,tenant_id) DO UPDATE SET credentials_ciphertext=excluded.credentials_ciphertext,status='connected',expires_at=excluded.expires_at,connected_at=excluded.connected_at,updated_at=excluded.updated_at",
                (*key, oauth._seal(auth), auth["expires_at"], now, now),
            )
    except BaseException:
        if created:
            with transaction() as con:
                enqueue(con, tid, url, principal)
        raise
    finally:
        await drain()


async def access_token(key, credentials, force, previous):
    row = binding(key)
    if not row or not authorized(key) or row["endpoint"] != target(key[0]):
        raise oauth.OAuthReauthorizationRequired("当前业务授权不可用。")
    current = credentials["access_token"]
    if force and previous == current:
        # An explicit gateway rejection must not grant a replacement credential.
        invalidate(row["principal"])
        raise oauth.OAuthReauthorizationRequired("网关授权已失效，请重新绑定账号。")
    if credentials["expires_at"] > time.time():
        return current
    async with admin() as c:
        tid, access = await issue(c, row["principal"], row["endpoint"])
    auth = grant(access, credentials["credential_type"])
    with transaction() as con:
        changed = con.execute(
            "UPDATE connector_user_bindings SET token_id=? WHERE token_id=? AND principal=?",
            (tid, row["token_id"], row["principal"]),
        ).rowcount
        if changed:
            enqueue(con, row["token_id"], row["endpoint"])
            con.execute(
                "UPDATE connector_oauth_connections SET credentials_ciphertext=?,expires_at=? WHERE "
                + WHERE,
                (oauth._seal(auth), auth["expires_at"], *key),
            )
        else:
            enqueue(con, tid, row["endpoint"])
    await drain()
    if not changed:
        raise oauth.OAuthReauthorizationRequired("账号已换绑，请重试。")
    return access


def lookup(principal, profile=None):
    """Only the signed adapter calls this. Never expose raw credentials over HTTP."""
    with closing(catalog._conn()) as con:
        row = con.execute(
            "SELECT b.* FROM connector_user_bindings b JOIN connector_oauth_connections c ON b.connector_id=c.connector_id AND b.user_id=c.user_id AND b.tenant_id=c.tenant_id WHERE b.principal=? AND c.status='connected'",
            (principal,),
        ).fetchone()
    if not row:
        return None
    key = (row["connector_id"], row["user_id"], row["tenant_id"])
    if (
        profile_for(key[0]) != profile
        or row["desk_url"] != (profile.base if profile else trusted_url("ZHIYING_URL"))
        or row["endpoint"] != (profile.endpoint if profile else endpoint())
        or not authorized(key)
    ):
        return None
    data = oauth._unseal(row["business_ciphertext"])
    if data["principal"] != principal:
        return None
    mode = ((catalog.get_connector(key[0]) or {}).get("config") or {}).get("auth_type")
    if (mode == ENTERPRISE) != ("identity" in data):
        return None
    if "identity" in data:
        if not oauth.runtime_connection_usable(oauth.connection_status(*key)):
            return None
        from app.connectors import enterprise

        try:
            current = enterprise.identity(key[1], key[2])
        except oauth.OAuthError:
            return None
        if current != data["identity"]:
            return None
        return {"identity": current, "id": row["external_id"], "user_id": key[1],
                "tenant_id": key[2], "connector_id": key[0]}
    return {
        "username": data["account"]["username"],
        "id": row["external_id"],
        "token": data["token"],
    }


def invalidate(principal):
    with transaction() as con:
        con.execute(
            "UPDATE connector_oauth_connections SET status='reauthorization_required' WHERE (connector_id,user_id,tenant_id) IN (SELECT connector_id,user_id,tenant_id FROM connector_user_bindings WHERE principal=?)",
            (principal,),
        )


def remove_user(con, uid):
    con.execute(
        "DELETE FROM connector_oauth_connections WHERE user_id=? AND (connector_id,tenant_id) IN (SELECT connector_id,tenant_id FROM connector_user_bindings WHERE user_id=?)",
        (uid, uid),
    )
    detach(con, "user_id=?", (uid,))
