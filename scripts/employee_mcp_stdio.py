"""只支持 stdio 的本地 Agent 通过此入口连接 UniEmployee 员工网关。"""
import os
from urllib.parse import urlsplit

from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server import create_proxy


def build_proxy():
    endpoint = os.getenv("UNIEMPLOYEE_MCP_URL", "http://127.0.0.1:8787/mcp/agent").strip()
    parsed = urlsplit(endpoint)
    local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
            or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))):
        raise ValueError("请使用 HTTPS 或本机回环 HTTP 的 MCP 地址。")
    token = os.getenv("UNIEMPLOYEE_MCP_TOKEN", "").strip()
    if not token.startswith("ue_mcp_"):
        raise ValueError("请在 UNIEMPLOYEE_MCP_TOKEN 设置个人员工网关令牌。")
    transport = StreamableHttpTransport(endpoint, headers={"Authorization": f"Bearer {token}"})
    proxy = create_proxy(transport, name="UniEmployee Employees")
    proxy.enable(only=True, names={"list_employees", "get_employee", "invoke_employee",
                                   "get_employee_run", "cancel_employee_run"})
    return proxy


if __name__ == "__main__":
    build_proxy().run(transport="stdio", show_banner=False)
