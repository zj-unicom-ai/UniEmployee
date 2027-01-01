"""MCP 连接器装配测试：验证 compiler 对 node/npx 型连接器透传 command/args/env，
${PYTHON_BIN} 纯 Python 连接器保持旧行为（换成本项目解释器 + ROOT 相对路径），
HTTP 型连接器（Streamable HTTP）归一化为 langchain-mcp-adapters 要求的 transport。"""
import asyncio
import sys

from app import compiler
from app import guard
from app.spec import EmployeeSpec
from app.catalog import seeds
from langchain_core.tools import tool


class _FakeMCPClient:
    """捕获 MultiServerMCPClient 收到的 servers 配置，不真实拉起子进程。"""

    def __init__(self, servers):
        self.captured_servers = servers

    async def get_tools(self):
        return []


def _run(spec):
    captured = {}

    def fake_factory(servers):
        captured["servers"] = servers
        return _FakeMCPClient(servers)

    compiler.MultiServerMCPClient = fake_factory
    try:
        tools, client = asyncio.run(
            compiler._assemble_tools(spec, checkpointer=None))
    finally:
        # 恢复，避免污染其它测试
        from langchain_mcp_adapters.client import MultiServerMCPClient
        compiler.MultiServerMCPClient = MultiServerMCPClient
    return captured["servers"]


def test_newsnow_npx_passthrough():
    """newsnow 用 npx + env 的 stdio 配置应原样透传，command 不被改成 python。"""
    _, _, _, newsnow_cfg = next(
        c for c in seeds.CONNECTOR_SEEDS if c[0] == "newsnow")
    spec = EmployeeSpec(
        id="emp_mcp", name="测试", role="测试",
        model="dummy-model", persona="人设",
        mcp_servers={"newsnow": newsnow_cfg},
    )
    servers = _run(spec)
    n = servers["newsnow"]
    assert n["transport"] == "stdio"
    assert n["command"] == "npx"
    assert n["args"] == ["-y", "newsnow-mcp-server"]
    assert n["env"] == {
        "BASE_URL": "http://localhost:4444",
        # 静默 dotenv banner，避免 stdio MCP 通道被非 JSON 日志污染
        "DOTENV_CONFIG_QUIET": "true",
    }
    assert n["cwd"] == "/tmp"


def test_python_bin_connector_backward_compat():
    """${PYTHON_BIN} 连接器（如 crm）仍解析为本项目解释器 + ROOT 相对路径。"""
    _, _, _, crm_cfg = next(c for c in seeds.CONNECTOR_SEEDS if c[0] == "crm")
    spec = EmployeeSpec(
        id="emp_mcp2", name="测试", role="测试",
        model="dummy-model", persona="人设",
        mcp_servers={"crm": crm_cfg},
    )
    servers = _run(spec)
    c = servers["crm"]
    assert c["command"] == sys.executable
    assert c["args"] == [str(compiler.ROOT / "app/connectors/crm_server.py")]


def test_crm_lab_receives_only_runtime_connection_env(monkeypatch):
    """只读密钥由运行时传给 MCP 子进程，不保存在 catalog 种子里。"""
    monkeypatch.setenv("CRM_LAB_API_URL", "http://api:8000")
    monkeypatch.setenv("CRM_LAB_READ_KEY", "test-read-key")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    _, _, _, lab_cfg = next(c for c in seeds.CONNECTOR_SEEDS if c[0] == "crm_lab")
    assert "CRM_LAB_READ_KEY" not in str(lab_cfg)
    spec = EmployeeSpec(
        id="emp_crm_lab", name="测试", role="测试",
        model="dummy-model", persona="人设",
        mcp_servers={"crm_lab": lab_cfg},
    )
    cfg = _run(spec)["crm_lab"]
    assert cfg["command"] == sys.executable
    assert cfg["args"] == [str(compiler.ROOT / "app/connectors/crm_lab_server.py")]
    assert cfg["env"] == {
        "CRM_LAB_API_URL": "http://api:8000",
        "CRM_LAB_READ_KEY": "test-read-key",
    }


def test_http_connector_transport_normalized():
    """HTTP 型连接器：transport "http" 归一化为 "streamable_http"，url 原样透传。"""
    spec = EmployeeSpec(
        id="emp_mcp3", name="测试", role="测试",
        model="dummy-model", persona="人设",
        mcp_servers={"scrapling": {
            "url": "http://localhost:8000/mcp", "transport": "http"}},
    )
    servers = _run(spec)
    s = servers["scrapling"]
    assert s["transport"] == "streamable_http"
    assert s["url"] == "http://localhost:8000/mcp"


def test_streamable_http_alias_normalized():
    """显式写 "streamable-http"/"streamable_http" 的配置同样归一化不报错。"""
    for alias in ("streamable-http", "streamable_http"):
        spec = EmployeeSpec(
            id="emp_mcp4", name="测试", role="测试",
            model="dummy-model", persona="人设",
            mcp_servers={"svc": {"url": "http://x/mcp", "transport": alias}},
        )
        servers = _run(spec)
        assert servers["svc"]["transport"] == "streamable_http"


def test_mcp_tools_use_unified_capability_policy(monkeypatch):
    """MCP 动态工具默认拒绝普通用户，明确 allow 后才可执行。"""
    @tool
    def order_query(order_id: str) -> str:
        """测试 MCP 查询工具。"""
        return order_id

    class Client:
        def __init__(self, servers):
            pass

        async def get_tools(self):
            return [order_query]

    monkeypatch.setattr(compiler, "MultiServerMCPClient", Client)
    from app.catalog import users as _users
    monkeypatch.setattr(_users, "get_user",
                        lambda uid: {"id": uid, "role": "user"})
    for key, value in (("admin_only_tools", ""), ("tool_allowlist", ""),
                       ("tool_denylist", ""), ("mcp_default_deny", "1"),
                       ("mcp_allowlist", "")):
        guard.set_setting(key, value)

    spec = EmployeeSpec(
        id="emp_mcp_policy", name="测试", role="测试",
        model="dummy-model", persona="人设",
        mcp_servers={"crm": {"transport": "stdio", "command": "x"}},
    )
    tools, _ = asyncio.run(compiler._assemble_tools(
        spec, user_id="u_user"))
    denied = next(t for t in tools if t.name == "order_query")
    assert "无权限" in (getattr(denied, "description", "") or "")

    guard.set_setting("tool_allowlist", "order_query")
    guard.set_setting("mcp_allowlist", "order_query")
    tools, _ = asyncio.run(compiler._assemble_tools(
        spec, user_id="u_user"))
    allowed = next(t for t in tools if t.name == "order_query")
    assert "无权限" not in (getattr(allowed, "description", "") or "")

    # 连接器已绑定到员工时，不需要逐个把工具名加入 mcp_allowlist。
    guard.set_setting("tool_allowlist", "")
    guard.set_setting("mcp_allowlist", "")
    bound_spec = spec.model_copy(update={"connectors": ["crm"]})
    tools, _ = asyncio.run(compiler._assemble_tools(
        bound_spec, user_id="u_user"))
    granted = next(t for t in tools if t.name == "order_query")
    assert "无权限" not in (getattr(granted, "description", "") or "")


def test_missing_stdio_transport_is_filled_and_one_broken_connector_keeps_healthy_tools(monkeypatch):
    monkeypatch.delenv('MCP_DISABLED', raising=False)
    @tool
    def healthy_lookup() -> str:
        """测试连接器工具。"""
        return 'ok'
    seen={}
    class Client:
        def __init__(self, servers): seen.update(servers)
        async def get_tools(self, server_name=None):
            if server_name=='crm': raise RuntimeError('connector unavailable')
            return [healthy_lookup]
    monkeypatch.setattr(compiler,'MultiServerMCPClient',Client)
    spec=EmployeeSpec(id='mcp-isolation',name='测试',role='测试',model='dummy',persona='测试',
        mcp_servers={'crm':{'command':'python','args':[]},'newsnow':{'command':'npx','args':[]}})
    tools,_=asyncio.run(compiler._assemble_tools(spec,checkpointer=None))
    assert seen['crm']['transport']=='stdio'
    assert seen['newsnow']['transport']=='stdio'
    assert 'healthy_lookup' in [t.name for t in tools]


def test_stalled_connector_does_not_block_employee_tools(monkeypatch):
    monkeypatch.delenv("MCP_DISABLED", raising=False)
    monkeypatch.setenv("MCP_DISCOVERY_TIMEOUT_SEC", "0.1")
    cancelled = []

    @tool
    def lookup() -> str:
        """测试工具。"""
        return "ok"

    class Client:
        def __init__(self, servers):
            pass

        async def get_tools(self, server_name):
            if server_name == "slow":
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.append(server_name)
            return [lookup]

    monkeypatch.setattr(compiler, "MultiServerMCPClient", Client)
    spec = EmployeeSpec(id="emp", name="员工", role="测试", model="test", persona="测试",
                        mcp_servers={name: {"command": "test"} for name in ["slow", "healthy"]})
    tools, _ = asyncio.run(compiler._assemble_tools(spec))
    assert cancelled == ["slow"]
    assert [t.name for t in tools].count("lookup") == 1
