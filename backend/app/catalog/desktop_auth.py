"""Desktop PKCE grants and revocable, fixed-lifetime desktop sessions."""

import base64
import hashlib
import secrets
import time
from datetime import datetime, timezone

from .db import _conn


def issue_desktop_auth_code(user_id: str, code_challenge: str, ttl_seconds: int = 90) -> str:
    """Create a short-lived opaque code bound to the desktop PKCE challenge."""
    code = secrets.token_urlsafe(32)
    now = int(time.time())
    con = _conn()
    try:
        con.execute("DELETE FROM desktop_auth_codes WHERE expires_at <= ?", (now,))
        con.execute(
            "INSERT INTO desktop_auth_codes(code_hash,user_id,code_challenge,expires_at,created_at) "
            "VALUES(?,?,?,?,?)",
            (hashlib.sha256(code.encode()).hexdigest(), user_id, code_challenge,
             now + ttl_seconds, datetime.now(timezone.utc).isoformat()),
        )
        con.commit()
    finally:
        con.close()
    return code


def consume_desktop_auth_code(code: str, code_verifier: str) -> str | None:
    """Consume a grant once. A failed verifier also burns the code."""
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    now = int(time.time())
    con = _conn()
    try:
        row = con.execute(
            "DELETE FROM desktop_auth_codes WHERE code_hash=? AND expires_at>? "
            "RETURNING user_id,code_challenge",
            (code_hash, now),
        ).fetchone()
        if row is None:
            return None
        con.commit()
        user_id, expected = row[0], row[1]
    finally:
        con.close()
    if not secrets.compare_digest(str(expected), code_verifier_challenge(code_verifier)):
        return None
    return str(user_id)


def code_verifier_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")


def issue_desktop_session(user: dict, method: str, expires_at: int) -> str | None:
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    con = _conn()
    try:
        con.execute("DELETE FROM desktop_sessions WHERE expires_at <= ?", (int(time.time()),))
        inserted = con.execute(
            "INSERT INTO desktop_sessions(token_hash,user_id,login_method,expires_at) "
            "SELECT ?,id,?,? FROM users WHERE id=? AND password_hash=? "
            "AND deleted_at IS NULL AND status='active' AND must_change_password=0",
            (token_hash, method, expires_at, user["id"], user["password_hash"]),
        )
        con.commit()
        return token if inserted.rowcount else None
    finally:
        con.close()


def find_desktop_session(token: str) -> dict | None:
    con = _conn()
    try:
        row = con.execute(
            "SELECT u.*,s.login_method,s.expires_at FROM desktop_sessions s "
            "JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>? "
            "AND u.status='active' AND u.deleted_at IS NULL AND u.must_change_password=0",
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def revoke_desktop_session(token: str):
    con = _conn()
    try:
        con.execute("DELETE FROM desktop_sessions WHERE token_hash=?",
                    (hashlib.sha256(token.encode()).hexdigest(),))
        con.commit()
    finally:
        con.close()
