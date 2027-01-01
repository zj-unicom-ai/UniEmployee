"""The local stdio adapter exposes only the employee contract."""
import asyncio
import socket
import sys
from pathlib import Path

import pytest
import uvicorn
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StdioTransport

from scripts.employee_mcp_stdio import build_proxy


@pytest.mark.parametrize("url", ["http://example.org/mcp/agent", "https://user@example.org/mcp/agent",
                                 "https://example.org/mcp/agent?token=secret", "file:///mcp/agent"])
def test_reject_unsafe_endpoint(monkeypatch, url):
    monkeypatch.setenv("UNIEMPLOYEE_MCP_URL", url)
    monkeypatch.setenv("UNIEMPLOYEE_MCP_TOKEN", "ue_mcp_example")
    with pytest.raises(ValueError, match="HTTPS"):
        build_proxy()


def test_stdio_process_discovers_and_calls_employee():
    from fastmcp.server.dependencies import get_http_request

    server = FastMCP("fixture")

    @server.tool
    def invoke_employee(employee_id: str, message: str) -> dict:
        assert get_http_request().headers["authorization"] == "Bearer ue_mcp_example"
        return {"employee_id": employee_id, "answer": message, "status": "done"}

    @server.tool
    def execute_capability() -> str:
        return "unrelated"

    async def run():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            app = server.http_app(path="/mcp/agent", stateless_http=True)
            web = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
            task = asyncio.create_task(web.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(30):
                    while not web.started:
                        if task.done():
                            await task
                            pytest.fail("server stopped")
                        await asyncio.sleep(0.01)
                    script = Path(__file__).resolve().parents[1] / "scripts/employee_mcp_stdio.py"
                    transport = StdioTransport(sys.executable, [str(script)], env={
                        "UNIEMPLOYEE_MCP_URL": f"http://127.0.0.1:{port}/mcp/agent",
                        "UNIEMPLOYEE_MCP_TOKEN": "ue_mcp_example",
                    })
                    async with Client(transport) as client:
                        assert [t.name for t in await client.list_tools()] == ["invoke_employee"]
                        result = await client.call_tool("invoke_employee", {
                            "employee_id": "helper", "message": "你好"})
                        assert result.data == {"employee_id": "helper", "answer": "你好", "status": "done"}
            finally:
                web.should_exit = True
                await task

    asyncio.run(run())
