import hashlib
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth, catalog
from app.catalog.db import _conn
from app.routes.auth import router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_desktop_lifetime_and_device_logout(client):
    passwords = {"username": "desktop", "password": "fixture-password"}
    uid = catalog.create_user("desktop", auth.hash_password(passwords["password"]))
    assert "refresh_token" not in client.post("/api/auth/login", json=passwords).json()
    tokens = [client.post("/api/auth/login?desktop=true", json=passwords).json()["refresh_token"]
              for _ in range(2)]
    first, second = ({"refresh_token": t} for t in tokens)
    assert first != second
    digest = hashlib.sha256(tokens[1].encode()).hexdigest()
    con = _conn()
    try:
        row = con.execute("SELECT expires_at FROM desktop_sessions WHERE token_hash=?", (digest,)).fetchone()
        assert abs(row[0] - int(time.time()) - 30 * 86400) <= 2
        deadline = int(time.time()) + 300
        con.execute("UPDATE desktop_sessions SET expires_at=? WHERE token_hash=?", (deadline, digest))
        con.commit()
        assert client.post("/api/auth/desktop/logout", json=first).status_code == 204
        assert client.post("/api/auth/desktop/refresh", json=first).status_code == 401
        for _ in range(2):
            result = client.post("/api/auth/desktop/refresh", json=second)
            assert result.status_code == 200
            claims = auth.decode_token(result.json()["token"])
            assert (claims["sub"], claims["exp"]) == (uid, deadline)
        con.execute("UPDATE desktop_sessions SET expires_at=0 WHERE token_hash=?", (digest,))
        con.commit()
        assert client.post("/api/auth/desktop/refresh", json=second).status_code == 401
    finally:
        con.close()


def test_credential_changes_revoke_desktop_sessions(client):
    passwords = {"username": "desktop", "password": "fixture-password"}
    uid = catalog.create_user("desktop", auth.hash_password(passwords["password"]))

    def login():
        return client.post("/api/auth/login?desktop=true", json=passwords).json()

    catalog.set_must_change_password(uid)
    assert "refresh_token" not in login()
    catalog.set_must_change_password(uid, False)
    for action in ("disable", "reset", "recreate"):
        credential = {"refresh_token": login()["refresh_token"]}
        if action == "disable":
            assert catalog.update_user(uid, status="disabled")
            assert catalog.update_user(uid, status="active")
        elif action == "reset":
            catalog.set_password(uid, auth.hash_password(passwords["password"]))
        else:
            catalog.delete_user(uid)
            catalog.create_user("desktop", auth.hash_password(passwords["password"]))
        assert client.post("/api/auth/desktop/refresh", json=credential).status_code == 401
