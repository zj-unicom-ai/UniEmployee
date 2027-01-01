"""本地账号一次性手机验证。单进程挑战，重启后须重新发送。"""
import os
import re
import secrets
import time
from contextlib import closing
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


@router.get("")
def status(user=Depends(auth.get_current_user)):
    with closing(catalog._conn()) as con:
        row = con.execute("SELECT phone FROM verified_mobiles WHERE user_id=? AND tenant=?",
                          (user["id"], user["tenant_id"])).fetchone()
    return {"suffix": row["phone"][-4:] if row else "",
            "enabled": bool(os.getenv("SMS_URL") and os.getenv("SMS_TOKEN"))}


@router.post("/send")
async def send(body: Mobile, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    token = os.getenv("SMS_TOKEN")
    if not token or not os.getenv("SMS_URL"):
        raise HTTPException(503, "尚未配置短信服务")
    now = time.monotonic()
    code = f"{secrets.randbelow(1000000):06d}"
    with _lock:
        for k in list(_sent):
            if now - _sent[k][-1] >= 3600:
                del _sent[k]
        for k in list(_pending):
            if _pending[k][2] <= now:
                del _pending[k]
        for k in (key, phone):
            times = [t for t in _sent.get(k, []) if now - t < 3600]
            if times and (now - times[-1] < 60 or len(times) >= 5):
                raise HTTPException(429, "发送过于频繁，请稍后再试")
            _sent[k] = times
        for k in (key, phone):
            _sent[k].append(now)
        challenge = [phone, code, now + 300, 5]
        _pending.pop(key, None)
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
            response = await client.post(trusted_url("SMS_URL"),
                headers={"Authorization": "Bearer " + token},
                json={"phone": phone, "code": code, "app": "uniemployee"})
            response.raise_for_status()
    except Exception:
        raise HTTPException(503, "短信发送失败") from None
    with _lock:
        _pending[key] = challenge
    return {"ok": True}


@router.post("/verify")
def verify(body: Mobile, user=Depends(auth.get_current_user)):
    phone = normalize(body.phone)
    key = (user["tenant_id"], user["id"])
    code = body.code.get_secret_value()
    with _lock:
        item = _pending.get(key)
        if not item or item[2] <= time.monotonic():
            raise HTTPException(400, "请重新获取验证码")
        item[3] -= 1
        valid = item[0] == phone and re.fullmatch("[0-9]{6}", code) and secrets.compare_digest(item[1], code)
        if valid or not item[3]:
            del _pending[key]
        if not valid:
            raise HTTPException(400, "验证码无效")
    with transaction() as con:
        result = con.execute("INSERT INTO verified_mobiles(tenant,user_id,phone,revision) "
                             "VALUES(?,?,?,?) ON CONFLICT DO NOTHING", (*key, phone, secrets.token_hex(16)))
        if result.rowcount != 1:
            raise HTTPException(409, "已有绑定，请联系管理员核验")
    audit.log("create", "verified_mobile", user["id"], admin=user)
    return {"ok": True}
