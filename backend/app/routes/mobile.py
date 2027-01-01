"""本地账号一次性手机验证。单进程挑战，重启后须重新发送。"""
import os
import re
import secrets
import time
from contextlib import closing
from dataclasses import dataclass
from threading import Lock

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, SecretStr

from app import auth, catalog, audit
from app.connectors.uniconnect import transaction, trusted_url

router = APIRouter(prefix="/api/auth/mobile")
_pending = {}
_sent = {}
_lock = Lock()


@dataclass(repr=False)
class Challenge:
    phone: str
    code: str
    expires: float
    revision: str | None
    attempts: int = 5
    sent: bool = False
    local: bool = False


class Mobile(BaseModel):
    phone: str
    code: SecretStr = SecretStr("")


def normalize(value):
    phone = value.strip()
    if re.fullmatch(r"1[3-9][0-9]{9}", phone):
        phone = "+86" + phone
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise HTTPException(400, "请输入国内手机号或带国家区号的号码")
    return phone


def registration(user):
    with closing(catalog._conn()) as con:
        return con.execute("SELECT phone,revision FROM verified_mobiles WHERE user_id=? AND tenant=?",
                           (user["id"], user["tenant_id"])).fetchone()


@router.get("")
def status(request: Request, user=Depends(auth.get_current_user)):
    row = registration(user)
    pending = bool(row and row["revision"].startswith("pending:"))
    return {"suffix": row["phone"][-4:] if row and not pending else "",
            "pending_suffix": row["phone"][-4:] if pending else "",
            "enabled": local_test(request) or bool(os.getenv("SMS_URL") and os.getenv("SMS_TOKEN"))}


def clear_challenge(tenant, uid):
    with _lock:
        _pending.pop((tenant, uid), None)
        _pending.pop(("login", tenant, uid), None)


def generate_code():
    return f"{secrets.randbelow(1000000):06d}"


@router.post("/send")
async def send(body: Mobile, request: Request, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    row = registration(user)
    if row and (row["phone"] != phone or not row["revision"].startswith("pending:")):
        raise HTTPException(409, "请核对预留手机号或联系管理员重置")
    return await deliver(key, phone, row, request)


def local_test(request):
    blocked = ("forwarded", "x-real-ip", "via")
    return (os.getenv("LOCAL_SMS_TEST") == "1" and os.getenv("APP_ENV") == "development"
            and not os.getenv("SMS_URL") and not os.getenv("SMS_TOKEN")
            and request.client and request.client.host in ("127.0.0.1", "::1")
            and request.url.hostname in ("localhost", "127.0.0.1", "::1")
            and request.headers.get("origin", str(request.base_url).rstrip("/")) == str(request.base_url).rstrip("/")
            and not any(k in blocked or k.startswith("x-forwarded-") for k in request.headers))


async def deliver(key, phone, row, request):
    test = local_test(request)
    token = os.getenv("SMS_TOKEN")
    if not test and (not token or not os.getenv("SMS_URL")):
        raise HTTPException(503, "尚未配置短信服务")
    now = time.monotonic()
    code = "123456" if test else generate_code()
    with _lock:
        for k in list(_sent):
            if now - _sent[k][-1] >= 3600:
                del _sent[k]
        for k in list(_pending):
            if _pending[k].expires <= now:
                del _pending[k]
        for k in (key, phone):
            times = [t for t in _sent.get(k, []) if now - t < 3600]
            if times and (now - times[-1] < 60 or len(times) >= 5):
                raise HTTPException(429, "发送过于频繁，请稍后再试")
            _sent[k] = times
        for k in (key, phone):
            _sent[k].append(now)
        challenge = Challenge(phone, code, now + 300, row["revision"] if row else None)
        challenge.local = bool(test)
        _pending[key] = challenge
        if test:
            challenge.sent = True
            return {"ok": True}
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
            response = await client.post(trusted_url("SMS_URL"),
                headers={"Authorization": "Bearer " + token},
                json={"phone": phone, "code": code, "app": "uniemployee"})
            response.raise_for_status()
    except Exception:
        raise HTTPException(503, "短信发送失败") from None
    with _lock:
        challenge.sent = True
    return {"ok": True}


@router.post("/verify")
def verify(body: Mobile, request: Request, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    item = consume(key, phone, body, request)
    confirm(key, phone, item)
    audit.log("create", "verified_mobile", user["id"], admin=user)
    return {"ok": True}


def consume(key, phone, body, request):
    code = body.code.get_secret_value()
    with _lock:
        item = _pending.get(key)
        if not item or not item.sent or item.local != bool(local_test(request)) or item.expires <= time.monotonic():
            raise HTTPException(400, "请重新获取验证码")
        item.attempts -= 1
        valid = item.phone == phone and re.fullmatch("[0-9]{6}", code) and secrets.compare_digest(item.code, code)
        if valid or not item.attempts:
            del _pending[key]
        if not valid:
            raise HTTPException(400, "验证码无效")
    return item


def confirm(key, phone, item):
    with transaction() as con:
        if item.revision:
            result = con.execute("UPDATE verified_mobiles SET revision=? WHERE tenant=? AND user_id=? AND phone=? AND revision=?",
                                 ("confirmed:" + secrets.token_hex(16), *key, phone, item.revision))
        else:
            result = con.execute("INSERT INTO verified_mobiles(tenant,user_id,phone,revision) "
                                 "VALUES(?,?,?,?) ON CONFLICT DO NOTHING", (*key, phone, secrets.token_hex(16)))
        if result.rowcount != 1:
            raise HTTPException(409, "已有绑定，请联系管理员核验")

def login_account(phone):
    tenant = auth.enterprise_tenant_id()
    with closing(catalog._conn()) as con:
        row = con.execute(
            "SELECT m.revision,m.user_id FROM verified_mobiles m JOIN users u ON u.id=m.user_id "
            "AND u.tenant_id=m.tenant WHERE m.tenant=? AND m.phone=? AND u.deleted_at IS NULL "
            "AND u.status='active' AND u.auth_provider='local'", (tenant, phone)).fetchone()
    user = catalog.get_user(row["user_id"]) if row else None
    if not user or not auth.local_login_allowed(user):
        raise HTTPException(400, "号码未登记或账号不可用，请使用密码登录")
    return user, row


@router.post("/login/send")
async def login_send(body: Mobile, request: Request):
    from app.routes.auth import _login_throttled, _login_record_fail
    ip_key = "mobile-send|" + (request.client.host if request.client else "?")
    if _login_throttled(ip_key):
        raise HTTPException(429, "请求过于频繁")
    _login_record_fail(ip_key)
    phone = normalize(body.phone)
    try:
        user, row = login_account(phone)
    except HTTPException:
        return {"ok": True}
    return await deliver(("login", user["tenant_id"], user["id"]), phone, row, request)


@router.post("/login")
def login_mobile(body: Mobile, request: Request):
    from app.routes.auth import local_session
    phone = normalize(body.phone)
    user, row = login_account(phone)
    key = (user["tenant_id"], user["id"])
    item = consume(("login", *key), phone, body, request)
    if item.revision != row["revision"]:
        raise HTTPException(400, "手机号已更新，请重新获取验证码")
    if item.revision.startswith("pending:"):
        confirm(key, phone, item)
        audit.log("create", "verified_mobile", user["id"], admin=user)
    return local_session(user, request)
