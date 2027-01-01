"""经营分析 MCP 的受限企业委托。身份只取自服务端已验证的手机号。"""

import asyncio
import hashlib
import json
import os
import re
import stat
import time
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import jwt
from langchain.tools import tool

from app import catalog
from app.connectors import oauth

MODE = "uniconnect_business_analysis"
CONNECTOR_ID = "business-analysis"
EMPLOYEE_ID = "xiaoshu"
HEADER = "x-uniemployee-delegation"
ISSUER = "uniemployee-business-analysis"
AUDIENCE = "business-analysis-mcp"
_renew_lock = asyncio.Lock()


class BusinessIdentityError(oauth.OAuthError):
    pass


def endpoint():
    value = os.environ.get("BUSINESS_ANALYSIS_MCP_URL", "").rstrip("/")
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
            or not (parsed.scheme == "https" or
                    (parsed.scheme == "http" and parsed.hostname == "127.0.0.1"))
            or not re.fullmatch(r"/servers/[a-zA-Z0-9_-]+/mcp", parsed.path)):
        raise BusinessIdentityError("请管理员配置经营分析网关地址。")
    return value


def base_url():
    value = os.environ.get("BUSINESS_ANALYSIS_URL", "").rstrip("/")
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username is not None or parsed.path or parsed.query
            or parsed.fragment or not (parsed.scheme == "https" or
            (parsed.scheme == "http" and parsed.hostname == "127.0.0.1"))):
        raise BusinessIdentityError("请管理员配置经营分析服务地址。")
    return value


def private_file(env):
    path = Path(os.environ.get(env, ""))
    if not path.is_absolute():
        raise BusinessIdentityError("经营分析凭证文件未配置。")
    try:
        with path.open("rb") as f:
            mode = os.fstat(f.fileno()).st_mode
            if not stat.S_ISREG(mode) or stat.S_IMODE(mode) & 0o077:
                raise BusinessIdentityError("经营分析凭证文件权限无效。")
            value = f.read(16384).strip()
    except OSError:
        raise BusinessIdentityError("经营分析凭证文件不可用。") from None
    return value


def validate(config):
    if config != {"transport": "http", "url": endpoint(), "auth_type": MODE,
                  "tool_policy": {"mode": "read_only"}}:
        raise BusinessIdentityError("经营分析连接器必须使用服务端登记的只读网关。")


def subject(user_id, tenant):
    user = catalog.get_user(user_id)
    if (not user or user["status"] != "active" or user["tenant_id"] != tenant
            or user.get("must_change_password")
            or tenant != os.environ.get("BUSINESS_ANALYSIS_TENANT", "default")):
        raise BusinessIdentityError("当前账号无权访问经营分析。")
    if user["role"] != "admin" and EMPLOYEE_ID not in catalog.assigned_employee_ids(user_id):
        raise BusinessIdentityError("当前账号未获分配数据分析专家。")
    cfg = catalog.get_effective_config(user_id, EMPLOYEE_ID) or {}
    if CONNECTOR_ID not in cfg.get("connectors", []):
        raise BusinessIdentityError("数据分析专家尚未绑定经营分析连接器。")
    if os.environ.get("LOCAL_SMS_TEST") == "1" and os.environ.get("BUSINESS_ANALYSIS_ALLOW_TEST_IDENTITIES") != "1":
        raise BusinessIdentityError("测试手机号身份未获准用于经营分析。")
    with closing(catalog._conn()) as db:
        row = db.execute("SELECT phone,revision FROM verified_mobiles WHERE tenant=? AND user_id=?",
                         (tenant, user_id)).fetchone()
    if not row or row["revision"].startswith("pending:"):
        raise BusinessIdentityError("请先在 UniEmployee 验证预留手机号。")
    phone = re.sub(r"[\s-]", "", str(row["phone"]))
    if phone.startswith("+86"):
        phone = phone[3:]
    elif phone.startswith("0086"):
        phone = phone[4:]
    if not re.fullmatch(r"1[3-9][0-9]{9}", phone):
        raise BusinessIdentityError("手机号格式无效，请联系管理员。")
    return {"sub": user_id, "tenant": tenant, "phone": "+86" + phone}


def assertion(user_id, tenant, purpose, filename=None):
    identity = subject(user_id, tenant)
    key = private_file("BUSINESS_ANALYSIS_DELEGATION_KEY_FILE")
    if len(key) < 32:
        raise BusinessIdentityError("经营分析委托密钥无效。")
    now = int(time.time())
    claims = dict(**identity, iss=ISSUER, aud=AUDIENCE, iat=now, exp=now + 30,
                  jti=uuid.uuid4().hex, purpose=purpose)
    if filename is not None:
        claims["filename"] = filename
    return jwt.encode(claims, key, algorithm="HS256")


def identity_signature(user_id, tenant):
    try:
        data = json.dumps(subject(user_id, tenant), sort_keys=True).encode()
        return hashlib.sha256(data).hexdigest()
    except BusinessIdentityError:
        return None


async def gateway_token():
    """续签仅限本虚拟服务的网关令牌，服务身份无法独立读取业务数据。"""
    async with _renew_lock:
        try:
            record = json.loads(private_file("BUSINESS_ANALYSIS_GATEWAY_TOKEN_FILE"))
            if record["server_id"] != endpoint().split("/")[-2]:
                raise ValueError
            if int(record["expires_at"]) > time.time() + 86400:
                return record["access_token"]
            from app.connectors import uniconnect
            async with uniconnect.admin() as client:
                response = await client.post("tokens", json={
                    "name": "business-analysis-" + uuid.uuid4().hex,
                    "user_email": record["principal"], "team_id": record["team_id"],
                    "expires_in_days": 7, "scope": {"server_id": record["server_id"],
                    "permissions": uniconnect.PERMISSIONS}})
                data = response.raise_for_status().json()
                meta = data["token"]
                if (meta["user_email"] != record["principal"] or meta["server_id"] != record["server_id"]
                        or meta.get("team_id") != record["team_id"]):
                    raise BusinessIdentityError("网关令牌范围不匹配。")
                token_id, token = meta["id"], data["access_token"]
                old_id = record["token_id"]
                record.update(token_id=token_id, access_token=token, expires_at=int(time.time()) + 6 * 86400)
                path = Path(os.environ["BUSINESS_ANALYSIS_GATEWAY_TOKEN_FILE"])
                temp = path.with_name(path.name + "." + uuid.uuid4().hex)
                fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    with os.fdopen(fd, "w") as f:
                        json.dump(record, f)
                    os.replace(temp, path)
                finally:
                    temp.unlink(missing_ok=True)
                try:
                    await client.delete("tokens/admin/" + old_id)
                except httpx.HTTPError:
                    pass
            return token
        except (ValueError, KeyError, OSError, httpx.HTTPError) as exc:
            raise BusinessIdentityError("经营分析网关凭证不可用，请联系管理员。") from exc


class DelegatedAuth(httpx.Auth):
    def __init__(self, user_id, tenant):
        self.user_id, self.tenant = user_id, tenant

    async def async_auth_flow(self, request):
        target = httpx.URL(endpoint())
        if (request.url.scheme, request.url.host, request.url.port, request.url.path.rstrip("/")) != (
                target.scheme, target.host, target.port, target.path.rstrip("/")):
            raise BusinessIdentityError("经营分析网关地址不匹配。")
        request.headers["Authorization"] = "Bearer " + await gateway_token()
        request.headers[HEADER] = assertion(self.user_id, self.tenant, "mcp")
        yield request


async def access_status(user_id, tenant):
    try:
        token = assertion(user_id, tenant, "identity")
        async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
            response = await client.get(base_url() + "/enterprise/identity", headers={HEADER: token})
        if response.status_code == 403:
            return "未匹配到经营分析账号，请管理员核对三清单平台预登记手机号。"
        response.raise_for_status()
        return "经营分析账号已匹配，可通过 list-modules 查询授权模块。"
    except BusinessIdentityError as exc:
        return str(exc)
    except httpx.HTTPError:
        return "经营分析服务暂时不可用，请联系管理员。"


def status_tool(user_id, tenant):
    @tool
    async def business_analysis_access_status() -> str:
        """检查当前用户是否已匹配经营分析账号及服务状态，不返回业务数据。"""
        return await access_status(user_id, tenant)
    return business_analysis_access_status
