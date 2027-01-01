"""知应企业工单工具的审批、权限与代理契约。"""
import asyncio
import json
import secrets
import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
from starlette.testclient import TestClient

from app import approvals, compiler
from app.connectors import desk_workflow, enterprise, mcp_runtime, uniconnect, zhiying_bridge
from app.connectors.gateway_identity import HEADER, ISSUER
from app.spec import EmployeeSpec


def test_workflow_bridge_requires_matching_single_use_approval(monkeypatch):
    secret = secrets.token_hex(32)
    calls = []
    entries = {
        "principal": dict(identity={"tenant": "default"}, id="2", user_id="u1",
                          tenant_id="default", connector_id="desk"),
        "other": dict(identity={"tenant": "default"}, id="3", user_id="u2",
                      tenant_id="default", connector_id="desk"),
    }

    async def downstream(identity, account, purpose, payload):
        calls.append((account, purpose, payload))
        return {"ok": True}

    monkeypatch.setattr(enterprise, "workflow_request", downstream)
    app = zhiying_bridge.create_app("http://127.0.0.1:3917", secret, entries.get,
                                    {"mcp": "aud"}, managed=True, publish_rest=True,
                                    publish_workflow=True)
    args = dict(confirmed=True, key=str(uuid4()), title="设备故障",
                description="无法开机", department="信息技术部")
    with TestClient(app) as client:
        def rpc(principal, method, params=None):
            now = int(time.time())
            token = jwt.encode(dict(iss=ISSUER, aud="aud", id=principal, iat=now,
                                    exp=now + 30, jti=secrets.token_hex(16)), secret)
            response = client.post("/mcp", headers={HEADER: token, "Accept": "application/json, text/event-stream"},
                                   json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
            response.raise_for_status()
            return response.json()["result"]

        def call(principal, name, arguments):
            return rpc(principal, "tools/call", {"name": name, "arguments": arguments})

        tools = rpc("principal", "tools/list")["tools"]
        assert {t["name"] for t in tools} == {
            "get_current_user", "consult_service_desk", "submit_service_ticket",
            "list_service_tickets", "get_service_ticket", "review_service_ticket",
            "query_system_tickets", "rest",
        }
        assert call("principal", "submit_service_ticket", args)["isError"]
        record = approvals.create("c", "desk-reader", "desk-submit-service-ticket", args,
                                  user_id="u1", tenant_id="default")
        assert call("principal", "submit_service_ticket", args)["isError"]
        approvals.decide(record["approval_id"], "approve", "default", decided_by="u1")
        assert call("other", "submit_service_ticket", args)["isError"]
        assert call("principal", "submit_service_ticket", {**args, "title": "已修改"})["isError"]
        assert not call("principal", "submit_service_ticket", args).get("isError")
        assert calls == [("2", "submit", {k: v for k, v in args.items() if k != "confirmed"})]
        assert call("principal", "submit_service_ticket", args)["isError"]

        review = dict(confirmed=True, id=1, version=2, action="reopen", note="仍无法开机")
        record = approvals.create("c", "desk-reader", "desk-review-service-ticket", review,
                                  user_id="u1", tenant_id="default")
        approvals.decide(record["approval_id"], "approve", "default", decided_by="u1")
        assert not call("principal", "review_service_ticket", review).get("isError")
        assert calls[-1] == ("2", "review", {k: v for k, v in review.items() if k != "confirmed"})
        assert call("principal", "review_service_ticket", review)["isError"]
        assert not call("principal", "consult_service_desk", {"question": "设备故障"}).get("isError")
        assert calls[-1] == ("2", "consult", {"question": "设备故障"})


def test_approval_rejects_expired_missing_actor_and_invalid_args():
    args = dict(confirmed=True, id=1, version=1, action="close")
    entry = dict(user_id="u1", tenant_id="default", connector_id="desk")
    record = approvals.create("c", "desk-reader", "desk-review-service-ticket", args,
                              user_id="u1", tenant_id="default")
    approvals.decide(record["approval_id"], "approve", "default")
    assert not desk_workflow.approved(entry, "review", args)
    assert not desk_workflow.approved(entry, "review", {**args, "confirmed": False})
    assert not desk_workflow.approved({**entry, "tenant_id": ""}, "review", args)


def test_workflow_policy_and_compiler_gate(monkeypatch):
    from app.catalog import users
    monkeypatch.setattr(users, "get_user", lambda uid: {"id": uid, "role": "admin"} if uid else None)
    monkeypatch.setenv("MCP_DISABLED", "1")
    monkeypatch.setattr(compiler, "_init_model", lambda model: model)
    captured = {}
    monkeypatch.setattr(compiler, "create_deep_agent", lambda **kw: captured.update(kw) or object())
    spec = EmployeeSpec(id="test", name="测试", model="test", persona="", tools=[],
                        mcp_servers={"desk": {"tool_policy": {"mode": "desk_workflow"}}}, backend="state")
    asyncio.run(compiler.compile_agent(spec, None, None, user_id="u1"))
    for name in mcp_runtime.DESK_WRITE_TOOLS:
        assert captured["interrupt_on"][name]["allowed_decisions"] == ["approve", "reject"]
    tool = SimpleNamespace(name="desk-submit-service-ticket", metadata={"readOnlyHint": False})
    assert mcp_runtime.tool_policy_allows(tool, {"mode": "desk_workflow"})
    assert not mcp_runtime.tool_policy_allows(tool, {"mode": "read_only"})
    assert not mcp_runtime.tool_policy_allows(SimpleNamespace(name="desk-other"), {"mode": "desk_workflow"})
    asyncio.run(compiler.compile_agent(spec, None, None, user_id="u1", gateway=True))
    assert not (mcp_runtime.DESK_WRITE_TOOLS & captured["interrupt_on"].keys())


def test_real_agent_interrupts_before_desk_write(monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.store.memory import InMemoryStore
    from langgraph.types import Command
    from app.catalog import users
    from app.streaming import _extract_interrupt

    args = dict(confirmed=True, key=str(uuid4()), title="测试", description="隔离验证",
                department="信息技术部")
    entry = dict(user_id="u1", tenant_id="default", connector_id="desk")
    writes = []

    @tool("desk-submit-service-ticket")
    def submit(confirmed: bool, key: str, title: str, description: str, department: str):
        """提交已确认的工单。"""
        data = dict(confirmed=confirmed, key=key, title=title, description=description, department=department)
        assert desk_workflow.approved(entry, "submit", data)
        writes.append(data)
        return "已提交"

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    responses = [
        AIMessage(content="", tool_calls=[{"name": submit.name, "args": args, "id": "call1"}]),
        AIMessage(content="处理完成"),
    ]
    monkeypatch.setattr(users, "get_user", lambda uid: {"id": uid, "role": "user"} if uid else None)
    monkeypatch.setattr(compiler, "_init_model", lambda _: Model(responses=responses))
    async def assemble(*a, **kw):
        return [submit], None
    monkeypatch.setattr(compiler, "_assemble_tools", assemble)
    spec = EmployeeSpec(id="workflow-test", name="测试", model="test", persona="", tools=[],
                        mcp_servers={"desk": {"tool_policy": {"mode": "desk_workflow"}}}, backend="state")
    config = {"configurable": {"thread_id": "test-workflow", "user_id": "u1"}}

    async def run():
        agent, _, _ = await compiler.compile_agent(spec, InMemorySaver(), InMemoryStore(), user_id="u1")
        chunks = [c async for c in agent.astream({"messages": [("user", "提交工单")]},
                                                config=config, stream_mode="updates")]
        interrupt = next(c["__interrupt__"] for c in chunks if "__interrupt__" in c)
        name, requested, inner = _extract_interrupt(interrupt)
        assert name == submit.name and requested == args and inner is None
        assert not writes
        ap = approvals.create("c", spec.id, name, requested, user_id="u1", tenant_id="default")
        approvals.decide(ap["approval_id"], "approve", "default", decided_by="u1")
        _ = [c async for c in agent.astream(Command(resume={"decisions": [{"type": "approve"}]}),
                                            config=config, stream_mode="updates")]
        assert writes == [args]

    asyncio.run(run())
