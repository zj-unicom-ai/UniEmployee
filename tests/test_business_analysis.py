import asyncio
import sqlite3

import httpx
import jwt
import pytest

from app.connectors import business_analysis as ba
from app.connectors import oauth


@pytest.fixture
def delegated(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_bytes(b"k" * 64)
    key.chmod(0o600)
    monkeypatch.setenv("BUSINESS_ANALYSIS_DELEGATION_KEY_FILE", str(key))
    monkeypatch.setenv("BUSINESS_ANALYSIS_MCP_URL", "http://127.0.0.1:4444/servers/test/mcp")
    monkeypatch.setenv("BUSINESS_ANALYSIS_TENANT", "default")
    monkeypatch.delenv("LOCAL_SMS_TEST", raising=False)
    monkeypatch.setattr(ba.catalog, "get_user", lambda uid: {
        "id": uid, "tenant_id": "default", "status": "active", "role": "user"})
    monkeypatch.setattr(ba.catalog, "assigned_employee_ids", lambda uid: ["xiaoshu"])
    monkeypatch.setattr(ba.catalog, "get_effective_config", lambda uid, emp: {
        "connectors": [ba.CONNECTOR_ID]})
    db = tmp_path / "identity.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE verified_mobiles(tenant TEXT,user_id TEXT,phone TEXT,revision TEXT)")
        c.execute("INSERT INTO verified_mobiles VALUES(?,?,?,?)", ("default", "u1", "13800000001", "verified"))
    def connect():
        c = sqlite3.connect(db)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(ba.catalog, "_conn", connect)
    return db


def test_signed_identity_uses_verified_server_data(delegated):
    token = ba.assertion("u1", "default", "report", "example.html")
    claims = jwt.decode(token, b"k" * 64, algorithms=["HS256"], audience=ba.AUDIENCE,
                        issuer=ba.ISSUER)
    assert claims["sub"] == "u1" and claims["phone"] == "+8613800000001"
    assert claims["filename"] == "example.html" and claims["exp"] - claims["iat"] == 30


def test_pending_revoked_and_cross_tenant_are_denied(delegated, monkeypatch):
    with pytest.raises(ba.BusinessIdentityError):
        ba.subject("u1", "other")
    with sqlite3.connect(delegated) as c:
        c.execute("UPDATE verified_mobiles SET revision='pending:123'")
    with pytest.raises(ba.BusinessIdentityError):
        ba.subject("u1", "default")
    monkeypatch.setattr(ba.catalog, "assigned_employee_ids", lambda uid: [])
    with pytest.raises(ba.BusinessIdentityError):
        ba.subject("u1", "default")


def test_test_sms_requires_explicit_opt_in(delegated, monkeypatch):
    monkeypatch.setenv("LOCAL_SMS_TEST", "1")
    monkeypatch.delenv("BUSINESS_ANALYSIS_ALLOW_TEST_IDENTITIES", raising=False)
    with pytest.raises(ba.BusinessIdentityError):
        ba.subject("u1", "default")
    monkeypatch.setenv("BUSINESS_ANALYSIS_ALLOW_TEST_IDENTITIES", "1")
    assert ba.subject("u1", "default")["tenant"] == "default"


def test_connector_rejects_other_endpoints_and_shared_credentials(delegated):
    config = {"transport": "http", "url": ba.endpoint(), "auth_type": ba.MODE,
              "tool_policy": {"mode": "read_only"}}
    oauth.validate_connector_config(config)
    with pytest.raises(oauth.OAuthError):
        oauth.validate_connector_config({**config, "url": "https://other.example/mcp"})
    with pytest.raises(oauth.OAuthError):
        oauth.validate_connector_config({**config, "token": "unexpected"})


def test_auth_rejects_redirect_to_another_host(delegated):
    async def request():
        auth = ba.DelegatedAuth("u1", "default")
        async with httpx.AsyncClient(auth=auth) as client:
            await client.get("https://other.example/servers/test/mcp")
    with pytest.raises(ba.BusinessIdentityError):
        asyncio.run(request())
