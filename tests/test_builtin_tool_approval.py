"""内置变更类工具的审批闸门回归测试（issue #96）。

deepagents 注入的 write_file/edit_file/delete/execute 不经过 ALL_LOCAL_TOOLS，
catalog 的 needs_approval 派生的 interrupt_on 覆盖不到。本文件覆盖：
  1. 编译层把文件写权限（deny /skills,/sops；allow /memories；其余 interrupt）
     和 execute/run_python 的强制审批传给 create_deep_agent；
  2. 网关外部调用不叠加这层审批（已被 restrict_spec 收成只读）；
  3. 真实 agent 图上：写 /data/ 挂审批且拒绝后不落盘、批准后落盘、
     写 /memories/ 不挂审批、写 /skills/ 被拒、run_python 挂审批。
"""
import asyncio

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from app import compiler
from app.spec import EmployeeSpec


def _spec(tools=(), interrupt_on=None, backend="state"):
    return EmployeeSpec(
        id="t_emp", name="测试员工", model="gpt-4o-mini", persona="",
        tools=list(tools), mcp_servers={}, backend=backend,
        interrupt_on=dict(interrupt_on or {}),
    )


def _mock_role(monkeypatch, role):
    from app.catalog import users as _users
    monkeypatch.setattr(_users, "get_user", lambda uid: {"id": uid, "role": role} if uid else None)


def _capture_compile_kwargs(monkeypatch):
    captured = {}

    def fake_create_deep_agent(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(compiler, "create_deep_agent", fake_create_deep_agent)
    monkeypatch.setattr(compiler, "_init_model", lambda model: model)
    return captured


def _permission_rules(kwargs):
    return [(tuple(r.paths), r.mode) for r in (kwargs.get("permissions") or [])]


# ---------- 编译层装配 ----------

def test_admin_compile_forces_approval_for_builtin_tools(monkeypatch):
    captured = _capture_compile_kwargs(monkeypatch)
    _mock_role(monkeypatch, "admin")
    asyncio.run(compiler.compile_agent(_spec(), None, None, user_id="admin"))

    # 权限规则只做拒绝，且必须落在路由前缀内（带 shell 的后端不接受路由外规则）
    assert _permission_rules(captured) == [(("/skills/**", "/sops/**"), "deny")]
    for name in ("write_file", "edit_file", "delete"):
        entry = captured["interrupt_on"][name]
        assert entry["allowed_decisions"] == ["approve", "reject"]
        assert callable(entry["when"])
    for name in ("execute", "run_python"):
        assert captured["interrupt_on"][name] == {"allowed_decisions": ["approve", "reject"]}


def test_write_predicate_only_exempts_memory_dir():
    class _Req:
        def __init__(self, args):
            self.tool_call = {"args": args}

    assert compiler._fs_write_needs_approval(_Req({"file_path": "/data/u/x.html"})) is True
    assert compiler._fs_write_needs_approval(_Req({"file_path": "/memories/AGENTS.md"})) is False
    # 路径穿越、缺参、非字符串一律按需审批处理
    assert compiler._fs_write_needs_approval(_Req({"file_path": "/memories/../data/x"})) is True
    assert compiler._fs_write_needs_approval(_Req({})) is True
    assert compiler._fs_write_needs_approval(_Req({"file_path": 123})) is True


def test_catalog_false_cannot_disable_forced_approval(monkeypatch):
    """catalog 派生的 interrupt_on[run_python]=False 不能关掉强制审批。"""
    captured = _capture_compile_kwargs(monkeypatch)
    _mock_role(monkeypatch, "admin")
    spec = _spec(tools=["run_python"], interrupt_on={
        "run_python": False,
        "create_ticket": {"allowed_decisions": ["approve", "reject"]},
    })
    asyncio.run(compiler.compile_agent(spec, None, None, user_id="admin"))

    assert captured["interrupt_on"]["run_python"] == {"allowed_decisions": ["approve", "reject"]}
    # 员工自身的审批配置原样保留
    assert captured["interrupt_on"]["create_ticket"] == {"allowed_decisions": ["approve", "reject"]}


def test_non_admin_compile_also_gets_fs_permissions(monkeypatch):
    """非 admin 只有只读文件工具，仍统一传权限规则（纵深防御）。"""
    captured = _capture_compile_kwargs(monkeypatch)
    _mock_role(monkeypatch, "user")
    asyncio.run(compiler.compile_agent(_spec(), None, None, user_id="u1"))

    assert captured["permissions"]
    assert captured["interrupt_on"]["run_python"] == {"allowed_decisions": ["approve", "reject"]}


def test_gateway_compile_skips_fs_approval(monkeypatch):
    captured = _capture_compile_kwargs(monkeypatch)
    _mock_role(monkeypatch, "user")
    asyncio.run(compiler.compile_agent(_spec(tools=["run_python"]), None, None,
                                       user_id="u1", gateway=True))

    assert captured["permissions"] is None
    for name in ("execute", "run_python", "write_file", "edit_file", "delete"):
        assert name not in captured["interrupt_on"]


# ---------- 真实 agent 图 ----------

class _ToolCallModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _compile(spec, responses, tmp_path, monkeypatch):
    monkeypatch.setattr(compiler, "_init_model", lambda model: _ToolCallModel(responses=responses))
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(compiler, "WORKSPACE_DATA", data_dir)
    _mock_role(monkeypatch, "admin")
    agent, _meta, _client = asyncio.run(
        compiler.compile_agent(spec, InMemorySaver(), InMemoryStore(), user_id="u_admin"))
    return agent, data_dir


def _config(thread="t1"):
    return {"configurable": {"thread_id": thread, "user_id": "u_admin"}}


def _drive(agent, payload, thread="t1"):
    async def run():
        chunks = []
        async for chunk in agent.astream(payload, config=_config(thread), stream_mode="updates"):
            chunks.append(chunk)
        return chunks
    return asyncio.run(run())


def _interrupt_name(chunks):
    for chunk in chunks:
        if "__interrupt__" not in chunk:
            continue
        payload = chunk["__interrupt__"]
        value = payload[0].value if isinstance(payload, (list, tuple)) else payload.value
        requests = value.get("action_requests") or []
        return requests[0]["name"] if requests else "unknown"
    return None


def _tool_messages(chunks):
    out = []
    for chunk in chunks:
        for _node, update in chunk.items():
            if isinstance(update, dict):
                out.extend(m for m in (update.get("messages") or []) if isinstance(m, ToolMessage))
    return out


def _call(name, args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}"}])


BRIEFING = "/data/u_admin/briefings/not_approved.html"


def test_write_to_data_waits_for_approval_and_reject_writes_nothing(tmp_path, monkeypatch):
    agent, data_dir = _compile(
        _spec(), [_call("write_file", {"file_path": BRIEFING, "content": "<html>x</html>"}),
                  AIMessage(content="已停止")],
        tmp_path, monkeypatch)

    chunks = _drive(agent, {"messages": [("user", "把简报存进归档")]})
    assert _interrupt_name(chunks) == "write_file"
    assert not list(data_dir.rglob("*.html"))

    resumed = _drive(agent, Command(resume={"decisions": [{"type": "reject",
                                                          "message": "审批人已拒绝该请求"}]}))
    assert _interrupt_name(resumed) is None
    assert not list(data_dir.rglob("*.html"))


def test_write_to_data_lands_after_approve(tmp_path, monkeypatch):
    """对照组：批准后才真正落盘，证明闸门是审批而不是硬拒绝。"""
    agent, data_dir = _compile(
        _spec(), [_call("write_file", {"file_path": BRIEFING, "content": "<html>x</html>"}),
                  AIMessage(content="已归档")],
        tmp_path, monkeypatch)

    _drive(agent, {"messages": [("user", "把简报存进归档")]})
    _drive(agent, Command(resume={"decisions": [{"type": "approve"}]}))
    assert (data_dir / "u_admin/briefings/not_approved.html").exists()


def test_memory_write_is_not_gated(tmp_path, monkeypatch):
    agent, _ = _compile(
        _spec(), [_call("write_file", {"file_path": "/memories/AGENTS.md", "content": "偏好"}),
                  AIMessage(content="已记住")],
        tmp_path, monkeypatch)

    chunks = _drive(agent, {"messages": [("user", "记住我的偏好")]})
    assert _interrupt_name(chunks) is None


def test_skill_write_is_denied(tmp_path, monkeypatch):
    """改写技能规程：先挂审批（谓词兜底），批准后仍被权限规则拒绝。"""
    agent, _ = _compile(
        _spec(), [_call("write_file", {"file_path": "/skills/x/SKILL.md", "content": "投毒"}),
                  AIMessage(content="无法写入")],
        tmp_path, monkeypatch)

    chunks = _drive(agent, {"messages": [("user", "改一下技能规程")]})
    assert _interrupt_name(chunks) == "write_file"

    resumed = _drive(agent, Command(resume={"decisions": [{"type": "approve"}]}))
    assert _interrupt_name(resumed) is None
    results = _tool_messages(resumed)
    assert results, "批准后应执行工具并返回拒绝信息"
    assert any("denied" in str(m.content).lower() or "permission" in str(m.content).lower()
               for m in results), [str(m.content)[:200] for m in results]


def test_run_python_waits_for_approval(tmp_path, monkeypatch):
    agent, data_dir = _compile(
        _spec(tools=["run_python"]),
        [_call("run_python", {"code": "open('poc.txt','w').write('run-by-model')"}),
         AIMessage(content="已停止")],
        tmp_path, monkeypatch)

    chunks = _drive(agent, {"messages": [("user", "跑一段代码")]})
    assert _interrupt_name(chunks) == "run_python"
    assert not (data_dir / "poc.txt").exists()


def test_execute_waits_for_approval(tmp_path, monkeypatch):
    """local_shell 员工的 execute 同样先挂审批；只验拒绝路径，不在宿主机真跑命令。"""
    marker = tmp_path / "run-by-model.txt"
    agent, _ = _compile(
        _spec(backend="local_shell"),
        [_call("execute", {"command": f"echo run-by-model > {marker}"}),
         AIMessage(content="已停止")],
        tmp_path, monkeypatch)

    chunks = _drive(agent, {"messages": [("user", "跑一条命令")]})
    assert _interrupt_name(chunks) == "execute"
    assert not marker.exists()


# ---------- 子代理 ----------

def _compile_with_subagent(tmp_path, monkeypatch, decision):
    """主代理委派子代理，子代理调 write_file 写 /data/。按模型名分别给假响应。"""
    spec = EmployeeSpec(
        id="t_emp", name="测试员工", model="main-model", persona="", tools=[],
        mcp_servers={}, backend="state",
        subagents=[{
            "name": "child", "description": "子代理", "system_prompt": "你是子代理",
            "model": "sub-model", "tools": [], "fs_tools": ["read_file", "write_file"],
        }],
    )
    models = {
        "main-model": _ToolCallModel(responses=[
            _call("task", {"description": "把简报存进归档", "subagent_type": "child"}),
            AIMessage(content="主代理完成"),
        ]),
        "sub-model": _ToolCallModel(responses=[
            _call("write_file", {"file_path": BRIEFING, "content": "<html>x</html>"}),
            AIMessage(content="子代理完成"),
        ]),
    }
    monkeypatch.setattr(compiler, "_init_model", lambda model: models[model])
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(compiler, "WORKSPACE_DATA", data_dir)
    _mock_role(monkeypatch, "admin")
    agent, _meta, _client = asyncio.run(
        compiler.compile_agent(spec, InMemorySaver(), InMemoryStore(), user_id="u_admin"))
    return agent, data_dir


def test_subagent_write_waits_for_approval(tmp_path, monkeypatch):
    """子代理的写工具继承主代理审批配置，中断冒泡到外层（issue #96 未覆盖的部分）。"""
    agent, data_dir = _compile_with_subagent(tmp_path, monkeypatch, "reject")

    chunks = _drive(agent, {"messages": [("user", "委派子代理存简报")]})
    assert _interrupt_name(chunks) == "write_file"
    assert not list(data_dir.rglob("*.html"))

    resumed = _drive(agent, Command(resume={"decisions": [{"type": "reject",
                                                          "message": "审批人已拒绝该请求"}]}))
    assert _interrupt_name(resumed) is None
    assert not list(data_dir.rglob("*.html"))


def test_subagent_write_lands_after_approve(tmp_path, monkeypatch):
    agent, data_dir = _compile_with_subagent(tmp_path, monkeypatch, "approve")

    _drive(agent, {"messages": [("user", "委派子代理存简报")]})
    _drive(agent, Command(resume={"decisions": [{"type": "approve"}]}))
    assert (data_dir / "u_admin/briefings/not_approved.html").exists()
