"""Mounted Streamable HTTP lifecycle regression for the public MCP gateway."""

from contextlib import AsyncExitStack, asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.mcp_gateway import router as gateway_router
from app.mcp_gateway import tokens


def test_mounted_gateway_initializes_before_streamable_http_handshake(monkeypatch):
    monkeypatch.setattr(
        tokens,
        "verify_token",
        lambda _header: SimpleNamespace(user_id="u_mcp_http", tenant_id="tenant-a"),
    )

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(gateway_router.gateway_mcp_lifespan(app))
            yield

    app = FastAPI(lifespan=lifespan)
    gateway_router.mount_gateway_mcp(app)

    with TestClient(app) as client:
        response = client.post(
            "/mcp/agent",
            headers={
                "Authorization": "Bearer test-gateway-token",
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "gateway-lifecycle-test", "version": "1.0"},
                },
            },
        )

    assert response.status_code == 200
    assert "UniEmployee Connect" in response.text
