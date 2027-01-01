"""本地账号一次性手机验证。单进程挑战，重启后须重新发送。"""
import os
import re
import secrets
import time
from contextlib import closing
from dataclasses import dataclass
from threading import Lock

import httpx
from fastapi import APIRouter, Depends, HTTPException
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
def status(user=Depends(auth.get_current_user)):
    row = registration(user)
    pending = bool(row and row["revision"].startswith("pending:"))
    return {"suffix": row["phone"][-4:] if row and not pending else "",
            "pending_suffix": row["phone"][-4:] if pending else "",
            "enabled": bool(os.getenv("SMS_URL") and os.getenv("SMS_TOKEN"))}


def clear_challenge(tenant, uid):
    with _lock:
        _pending.pop((tenant, uid), None)


def generate_code():
    return f"{secrets.randbelow(1000000):06d}"


@router.post("/send")
async def send(body: Mobile, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    row = registration(user)
    if row and (row["phone"] != phone or not row["revision"].startswith("pending:")):
        raise HTTPException(409, "请核对预留手机号或联系管理员重置")
    token = os.getenv("SMS_TOKEN")
    if not token or not os.getenv("SMS_URL"):
        raise HTTPException(503, "尚未配置短信服务")
    now = time.monotonic()
    code = generate_code()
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
        _pending[key] = challenge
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
def verify(body: Mobile, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    code = body.code.get_secret_value()
    with _lock:
        item = _pending.get(key)
        if not item or not item.sent or item.expires <= time.monotonic():
            raise HTTPException(400, "请重新获取验证码")
        item.attempts -= 1
        valid = item.phone == phone and re.fullmatch("[0-9]{6}", code) and secrets.compare_digest(item.code, code)
        if valid or not item.attempts:
            del _pending[key]
        if not valid:
            raise HTTPException(400, "验证码无效")
    with transaction() as con:
        if item.revision:
            result = con.execute("UPDATE verified_mobiles SET revision=? WHERE tenant=? AND user_id=? AND phone=? AND revision=?",
                                 ("confirmed:" + secrets.token_hex(16), *key, phone, item.revision))
        else:
            result = con.execute("INSERT INTO verified_mobiles(tenant,user_id,phone,revision) "
                                 "VALUES(?,?,?,?) ON CONFLICT DO NOTHING", (*key, phone, secrets.token_hex(16)))
        if result.rowcount != 1:
            raise HTTPException(409, "已有绑定，请联系管理员核验")
    audit.log("create", "verified_mobile", user["id"], admin=user)
    return {"ok": True}
