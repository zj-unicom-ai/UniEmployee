"""真实 Streamable HTTP、令牌、数据库与后台任务，模型流使用离线替身。"""
import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import agent_runs, approvals, auth, catalog, compiler, conversations, runtime
from app.auth_context import from_user
from app.mcp_gateway import router, tokens
from app.routes.conversations import router as conversation_router
from app.streaming import sse


def issue(user="u1", scopes=("employee:invoke",)):
    ids = ["net", "other"] if any(s.startswith("employee:") for s in scopes) else []
    return tokens.issue_token(user, "t1", scopes=list(scopes), employee_ids=ids)["token"]


@pytest.fixture
def client(monkeypatch):
    agent_runs.init_tables()
    for uid in ("u1", "u2", "reviewer"):
        catalog.create_user(uid, "unused", user_id=uid, tenant_id="t1",
                            role="admin" if uid == "reviewer" else "user")
    for eid in ("net", "other", "hidden", "unassigned"):
        catalog.create_employee({"id": eid, "name": eid, "role": "运营", "model": "test",
                                 "persona": "私有人设"})
        if eid != "unassigned":
            for uid in ("u1", "u2"):
                catalog.assign_employee(uid, eid)
    monkeypatch.setenv("MCP_GATEWAY_EMPLOYEES", '{"t1":["net","other","unassigned"]}')
    app = FastAPI(lifespan=router.gateway_mcp_lifespan)
    app.include_router(conversation_router)
    app.include_router(router.gateway_tokens_router)
    app.dependency_overrides[auth.get_auth_context] = lambda: from_user(catalog.get_user("reviewer"))
    router.mount_gateway_mcp(app)
    with TestClient(app) as http:
        yield http


def call(client, token, name, **kwargs):
    r = client.post("/mcp/agent", headers={"Authorization": f"Bearer {token}",
                    "Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": name, "arguments": kwargs}})
    assert r.status_code == 200, r.text
    res = json.loads(next(line[6:] for line in r.text.splitlines() if line.startswith("data: ")))
    assert not res["result"].get("isError"), res
    return res["result"]["structuredContent"]


def test_directory_scopes_and_fail_closed(client, monkeypatch):
    legacy = issue(scopes=("mcp:read", "mcp:write"))
    assert call(client, legacy, "list_employees")["error"] == "insufficient_scope"
    token = issue(scopes=("employee:read",))
    rows = call(client, token, "list_employees")["employees"]
    assert {r["id"] for r in rows} == {"net", "other"}
    assert set(rows[0]) == {"id", "name", "role"}
    item = call(client, token, "get_employee", employee_id="net")
    assert set(item) == {"id", "name", "role", "examples", "skills"}
    for eid in ("hidden", "unassigned", "missing"):
        assert call(client, token, "get_employee", employee_id=eid)["error"] == "employee_unavailable"
    assert call(client, token, "invoke_employee", employee_id="net", message="x")["error"] == "insufficient_scope"
    for value in ('{"other":["net"]}', '["net"]', 'oops', '{"t1":"net"}', '{}'):
        monkeypatch.setenv("MCP_GATEWAY_EMPLOYEES", value)
        assert not call(client, token, "list_employees")["employees"]


def test_multi_turn_isolation_and_result_projection(client, monkeypatch):
    turns = []

    async def stream(conv, body, **kwargs):
        turns.append((conv, body, kwargs))
        yield sse({"type": "thinking", "content": "私密"})
        yield sse({"type": "tool", "args": "私密"})
        yield sse({"type": "token", "content": "<think>私密</think>答"})
        yield sse({"type": "token", "content": "案"})
        yield sse({"type": "file", "name": "报告", "path": "私密", "artifact_id": 7})
        yield sse({"type": "message_end"})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    token = issue()
    assert call(client, token, "invoke_employee", employee_id="net", message="  ")["error"] == "invalid_request"
    assert call(client, token, "invoke_employee", employee_id="net", message="x",
                pinned_skills=["unknown"])["error"] == "invalid_request"
    first = call(client, token, "invoke_employee", employee_id="net", message="第一问")
    assert first["status"] == "done" and first["answer"] == "答案"
    assert first["artifacts"] == [{"name": "报告", "artifact_id": 7}]
    assert "私密" not in str(first)
    conv = first["conversation_id"]
    run_id = first["run_id"]
    assert call(client, token, "get_employee_run", run_id=run_id) == first
    second = call(client, token, "invoke_employee", employee_id="net", message="继续", conversation_id=conv)
    assert second["run_id"] != run_id and second["conversation_id"] == conv
    assert turns[1][0] == turns[0][0] == conv
    assert turns[0][2]["auth_context"]["user_id"] == "u1"
    assert conversations.get(conv)["message_count"] == 2
    for wrong in (issue(), issue("u2")):
        assert call(client, wrong, "invoke_employee", employee_id="net", message="x",
                    conversation_id=conv)["error"] == "not_found"
        for name in ("get_employee_run", "cancel_employee_run"):
            assert call(client, wrong, name, run_id=run_id)["error"] == "not_found"
    assert call(client, token, "invoke_employee", employee_id="other", message="x",
                conversation_id=conv)["error"] == "not_found"
    conversations.create("c_web", "net", user_id="u1", tenant_id="t1")
    assert call(client, token, "invoke_employee", employee_id="net", message="x",
                conversation_id="c_web")["error"] == "not_found"
    catalog.unassign_employee("u1", "net")
    assert call(client, token, "get_employee_run", run_id=run_id)["error"] == "employee_unavailable"


def test_long_task_busy_cancel_and_safe_error(client, monkeypatch):
    async def stream(conv, body, **kwargs):
        if body["messages"][0]["content"] == "等待":
            await asyncio.sleep(60)
        yield sse({"type": "error", "message": "私密"})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    token = issue()
    result = call(client, token, "invoke_employee", employee_id="net", message="等待", wait_seconds=0)
    rid = result["run_id"]
    assert result["status"] in ("queued", "running")
    conv = result["conversation_id"]
    busy = call(client, token, "invoke_employee", employee_id="net", message="继续", conversation_id=conv)
    assert busy["error"] == "active_run" and busy["run_id"] == rid
    assert conversations.get(conv)["message_count"] == 1
    assert call(client, token, "cancel_employee_run", run_id=rid)["status"] == "cancelling"
    assert call(client, token, "get_employee_run", run_id=rid, wait_seconds=2)["status"] == "cancelled"
    result = call(client, token, "invoke_employee", employee_id="net", message="继续", conversation_id=conv)
    assert result["status"] == "error" and "私密" not in str(result)


def test_platform_approval_resumes_as_owner(client, monkeypatch):
    async def stream(conv, body, **kwargs):
        if isinstance(body, dict):
            rec = approvals.create(conv, "net", "create_ticket", {"secret": 123},
                                   user_id="u1", tenant_id="t1")
            yield sse({"type": "approval_required", "approval_id": rec["approval_id"], "args": rec["args"]})
        else:
            assert kwargs["auth_context"]["user_id"] == "u1"
            assert kwargs["role"] == "user"
            yield sse({"type": "token", "content": "已审批"})
            yield sse({"type": "message_end"})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    token = issue()
    result = call(client, token, "invoke_employee", employee_id="net", message="工单")
    assert result["status"] == "interrupted" and "secret" not in str(result)
    blocked = call(client, token, "invoke_employee", employee_id="net", message="继续",
                   conversation_id=result["conversation_id"])
    assert blocked["error"] == "approval_required"
    assert client.get("/api/mcp-gateway/approvals").json()["items"] == []
    client.app.dependency_overrides[auth.get_auth_context] = lambda: from_user(catalog.get_user("u1"))
    pending = client.get("/api/mcp-gateway/approvals").json()["items"]
    assert [item["approval_id"] for item in pending] == [result["approval_id"]]
    client.app.dependency_overrides[auth.get_auth_context] = lambda: from_user(catalog.get_user("reviewer"))
    response = client.post(f"/api/approvals/{result['approval_id']}/decision", json={"decision": "approve"})
    assert response.status_code == 200
    updated = call(client, token, "get_employee_run", run_id=result["run_id"])
    assert updated["resumed_run_id"] == response.json()["run_id"]
    assert call(client, token, "get_employee_run", run_id=updated["resumed_run_id"], wait_seconds=2)["answer"] == "已审批"


def test_real_employee_graph_with_offline_model(client, monkeypatch, tmp_path):
    """覆盖 MCP → 编译 → 模型 → Checkpointer → 第二轮；不请求真实模型。"""
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.store.memory import InMemoryStore
    from app import streaming, traces

    calls, bindings = [], []

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            bindings.append({t.get("name") if isinstance(t, dict) else t.name for t in tools})
            return self

        def _generate(self, messages, *args, **kwargs):
            calls.append([m.content for m in messages])
            return super()._generate(messages, *args, **kwargs)

    async def no_title(*args):
        pass

    for attr in ("_agents", "_skill_bindings", "_mcp_clients"):
        monkeypatch.setattr(runtime, attr, {})
    monkeypatch.setattr(runtime, "_checkpointer", InMemorySaver())
    monkeypatch.setattr(runtime, "_store", InMemoryStore())
    monkeypatch.setattr(runtime, "WORKSPACE_DATA", tmp_path)
    monkeypatch.setattr(streaming, "WORKSPACE_DATA", tmp_path)
    monkeypatch.setattr(streaming, "_gen_title", no_title)
    monkeypatch.setattr(traces, "DB", tmp_path / "traces.db")
    model = Model(responses=[
        AIMessage(content="回答一"), AIMessage(content="回答二"),
        AIMessage(content="", tool_calls=[{"name": "start_refund", "id": "refund-1",
                  "args": {"order_id": "O12345", "reason": "质量问题"}}]),
        AIMessage(content="已处理"),
    ])
    monkeypatch.setattr(compiler, "_init_model", lambda _: model)
    skill_dir = tmp_path / "impact"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: impact\ndescription: 分析影响\n---\n# 故障分析\n内部规程示例")
    catalog.upsert_skill("impact", "影响分析", "分析影响", str(skill_dir))
    catalog.create_employee({"id": "net", "name": "网", "model": "test", "backend": "local_shell",
                             "skills": ["impact"],
                             "tools": ["run_python", "create_ticket", "kb_search", "ontology_write", "start_refund"]})
    token = issue("reviewer")
    detail = call(client, token, "get_employee", employee_id="net")
    assert detail["skills"][0]["name"] == "impact" and "内部规程" not in str(detail)
    first = call(client, token, "invoke_employee", employee_id="net", message="问一",
                 pinned_skills=["impact"])
    assert "内部规程示例" in str(calls)
    assert first["status"] == "done" and first["answer"] == "回答一", first
    second = call(client, token, "invoke_employee", employee_id="net", message="问二",
                  conversation_id=first["conversation_id"])
    assert second["answer"] == "回答二"
    assert "回答一" in calls[-1]
    assert "kb_search" in bindings[0] and "read_file" in bindings[0]
    assert not bindings[0] & {"execute", "write_file", "run_python", "create_ticket", "ontology_write"}
    assert "net|reviewer|gateway" in runtime._agents
    pending = call(client, token, "invoke_employee", employee_id="net", message="申请退款")
    assert pending["status"] == "interrupted", pending
    approval = approvals.get(pending["approval_id"])
    assert approval["inner_thread"].endswith(pending["conversation_id"])
    decision = client.post(f"/api/approvals/{pending['approval_id']}/decision", json={"decision": "reject"})
    assert decision.status_code == 200
    resumed = call(client, token, "get_employee_run", run_id=decision.json()["run_id"], wait_seconds=5)
    assert resumed["status"] == "done", resumed
    assert "拒绝" in str(calls[-1])


def test_revoked_token_cannot_resume(client, monkeypatch):
    async def stream(conv, body, **kwargs):
        rec = approvals.create(conv, "net", "create_ticket", {}, user_id="u1", tenant_id="t1")
        yield sse({"type": "approval_required", "approval_id": rec["approval_id"]})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    token = issue()
    pending = call(client, token, "invoke_employee", employee_id="net", message="请求审批")
    assert tokens.revoke_token(tokens.verify_token(f"Bearer {token}").token_id, "u1", "t1")
    decision = client.post(f"/api/approvals/{pending['approval_id']}/decision", json={"decision": "approve"})
    assert decision.status_code == 403
    assert not agent_runs.resumed_run(pending["approval_id"])


def test_cancel_before_first_schedule_releases_lock():
    agent_runs.init_tables()

    async def scenario():
        run = agent_runs.create(conv_id="early", tenant_id="t1", user_id="u1", employee_id="net")
        agent_runs.launch(run["id"], {}, user_id="u1", role="user", tenant_id="t1")
        assert agent_runs.cancel(run["id"])
        await agent_runs.wait_for_run(run["id"], 1)
        assert agent_runs.get(run["id"])["status"] == "cancelled"
        assert agent_runs.active_for_conversation("early") is None

    asyncio.run(scenario())


@pytest.fixture
def publication_client(client):
    from app.routes.admin import router as admin_router

    client.app.include_router(admin_router)
    client.app.dependency_overrides.pop(auth.get_auth_context)
    catalog.create_user("admin2", "unused", user_id="admin2", tenant_id="t2", role="admin")

    def login(uid):
        client.app.dependency_overrides[auth.get_current_user] = lambda: catalog.get_user(uid)
        return client

    return login


def test_publication_access_and_live_changes(publication_client, monkeypatch):
    from app import audit

    login = publication_client
    path = "/api/admin/employees/net/publication"
    assert login("u1").put(path, json={"enabled": False}).status_code == 403
    assert login("reviewer").get(path).json()["publication"]["source"] == "environment"
    assert not login("admin2").get(path).json()["publication"]["enabled"]
    admin = login("reviewer")
    for value in ({"user_ids": ["admin2"]}, {"org_ids": ["missing"]}, {}):
        assert admin.put(path, json={"enabled": True, "audience": "selected", **value}).status_code == 422
    org = catalog.create_org("业务部")
    child = catalog.create_org("子部门", org)
    catalog.update_user("u1", org_id=org, set_org=True)
    catalog.update_user("u2", org_id=child, set_org=True)
    body = {"enabled": True, "description": "处理业务咨询", "audience": "selected", "org_ids": [org]}
    assert admin.put(path, json=body).status_code == 200
    assert not login("admin2").get(path).json()["publication"]["enabled"]
    token_path = "/api/mcp-gateway/tokens"
    grant = {"scopes": ["employee:invoke"], "employee_ids": ["net", "net"]}
    assert login("u2").post(token_path, json=grant).status_code == 422
    assert login("reviewer").post(token_path, json=grant).status_code == 422
    user = login("u1")
    for invalid in ({"scopes": ["employee:read"]}, {"employee_ids": ["net"]},
                    {**grant, "employee_ids": ["net", "unassigned"]}):
        assert user.post(token_path, json=invalid).status_code == 422
    issued = user.post(token_path, json=grant).json()
    token = issued["token"]
    assert issued["employee_ids"] == ["net"]
    assert user.get(token_path).json()["items"][0]["employee_ids"] == ["net"]
    assert token not in user.get(token_path).text
    assert call(user, token, "list_employees")["employees"] == [
        {"id": "net", "name": "net", "role": "处理业务咨询"}]
    assert call(user, token, "get_employee", employee_id="net")["role"] == "处理业务咨询"
    assert call(user, token, "invoke_employee", employee_id="other", message="x")["error"] == "employee_unavailable"
    assert not tokens.employee_grant_active(issued["id"], "u1", "t1", "other")
    catalog.update_user("u1", org_id=None, set_org=True)
    assert not call(user, token, "list_employees")["employees"]
    assert login("reviewer").put(path, json={**body, "user_ids": ["u1"]}).status_code == 200
    assert call(user, token, "list_employees")["employees"]

    async def stream(*args, **kwargs):
        yield sse({"type": "token", "content": "ok"})
        yield sse({"type": "message_end"})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    done = call(user, token, "invoke_employee", employee_id="net", message="业务咨询")
    assert done["answer"] == "ok"
    assert login("reviewer").put(path, json={"enabled": False}).status_code == 200
    assert call(user, token, "get_employee_run", run_id=done["run_id"])["error"] == "employee_unavailable"
    assert not call(user, token, "list_employees")["employees"]
    assert audit.list_logs(obj_type="employee_publication")[1] == 3


def test_employee_skill_download_is_private_and_portable(publication_client, monkeypatch):
    import io
    import zipfile
    import yaml

    login = publication_client
    monkeypatch.setenv("MCP_GATEWAY_PUBLIC_URL", "https://example.org/ue/")
    path = "/api/admin/employees/hidden/publication"
    download = "/api/mcp-gateway/employees/hidden/skill"
    catalog.assign_employee("u1", "hidden")
    assert login("u1").get(download).status_code == 404
    payload = {"enabled": True, "audience": "selected", "user_ids": ["u1"],
               "description": "售前: 产品咨询\n---\n其他信息", "skill_enabled": True}
    assert login("reviewer").put(path, json=payload).status_code == 200
    assert login("admin2").get(download).status_code == 404
    assert login("u2").get(download).status_code == 404
    directory = login("u1").get("/api/mcp-gateway/employees").json()
    assert directory["endpoint"] == "https://example.org/ue/mcp/agent"
    assert next(r["skill_enabled"] for r in directory["items"] if r["id"] == "hidden")
    archive = login("u1").get(download)
    assert archive.status_code == 200 and archive.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert z.namelist() == ["uniemployee-hidden/SKILL.md"]
        content = z.read(z.namelist()[0]).decode()
    meta = yaml.safe_load(content.split("\n---\n")[0])
    assert set(meta) == {"name", "description"} and "产品咨询" in meta["description"]
    assert "私有人设" not in content and "ue_mcp_" not in content
    assert "invoke_employee" in content and '"hidden"' in content
    assert login("reviewer").put(path, json={**payload, "skill_enabled": False}).status_code == 200
    assert login("u1").get(download).status_code == 404


def test_old_tokens_snapshot_only_original_environment_on_upgrade(client, monkeypatch):
    from app.employee_gateway import publications

    token = issue()
    con = catalog.db._conn()
    con.execute("ALTER TABLE mcp_gateway_tokens DROP COLUMN employee_ids")
    con.commit()
    con.close()
    monkeypatch.setenv("MCP_GATEWAY_EMPLOYEES", '{"t1":["net"]}')
    catalog.init()
    publications.save("t1", "other", publications.Publication(enabled=True), "reviewer")
    monkeypatch.setenv("MCP_GATEWAY_EMPLOYEES", '{"t1":["net","other"]}')
    catalog.init()
    assert [e["id"] for e in call(client, token, "list_employees")["employees"]] == ["net"]


def test_publication_does_not_reactivate_after_recreation(publication_client):
    admin = publication_client("reviewer")
    path = "/api/admin/employees/net/publication"
    assert admin.put(path, json={"enabled": True}).status_code == 200
    catalog.delete_employee("net")
    catalog.create_employee({"id": "net", "name": "重新创建的员工"})
    assert not admin.get(path).json()["publication"]["enabled"]


def test_desktop_gateway_device_isolation_and_revocation(client, monkeypatch):
    import time
    from app.catalog.desktop_auth import issue_desktop_session, revoke_desktop_session
    from app.routes.auth import router as auth_router
    from app.employee_gateway.policy import execution_context, GatewayError

    monkeypatch.setenv("DESKTOP_EMPLOYEE_GATEWAY", "1")
    client.app.include_router(auth_router)
    user = catalog.get_user("u1")

    def session():
        return issue_desktop_session(user, "password", int(time.time()) + 600)

    def refresh(value):
        return client.post("/api/auth/desktop/refresh?employee_gateway=true",
                           json={"refresh_token": value}).json()

    async def stream(*args, **kwargs):
        yield sse({"type": "token", "content": "完成"})
        yield sse({"type": "message_end"})

    monkeypatch.setattr(agent_runs, "_stream_run", stream)
    device = session()
    assert "employee_token" not in client.post("/api/auth/desktop/refresh",
                                                json={"refresh_token": device}).json()
    pair = refresh(device)
    token = pair["employee_token"]
    with pytest.raises(tokens.GatewayTokenError):
        tokens.verify_token("Bearer " + pair["token"])
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        auth.decode_token(token.removeprefix("ue_desktop_"))
    assert call(client, token, "search_capabilities", query="x")["error"] == "insufficient_scope"
    assert {r["id"] for r in call(client, token, "list_employees")["employees"]} == {"net", "other"}
    result = call(client, token, "invoke_employee", employee_id="net", message="第一问")
    assert result["answer"] == "完成"
    conv = result["conversation_id"]
    follow = call(client, refresh(device)["employee_token"], "invoke_employee",
                  employee_id="net", message="继续", conversation_id=conv)
    assert follow["conversation_id"] == conv and follow["answer"] == "完成"
    for wrong in (refresh(session())["employee_token"], issue()):
        assert call(client, wrong, "get_employee_run", run_id=result["run_id"])["error"] == "not_found"
    execution_context(conv, "u1", "t1", "net")
    monkeypatch.setenv("DESKTOP_EMPLOYEE_GATEWAY", "0")
    assert "employee_token" not in refresh(device)
    with pytest.raises(tokens.GatewayTokenError):
        tokens.verify_token("Bearer " + token)
    monkeypatch.setenv("DESKTOP_EMPLOYEE_GATEWAY", "1")
    revoke_desktop_session(device)
    with pytest.raises(tokens.GatewayTokenError):
        tokens.verify_token("Bearer " + token)
    with pytest.raises(GatewayError):
        execution_context(conv, "u1", "t1", "net")


def test_model_rotation_retires_desktop_and_gateway_agents_without_logging_keys(monkeypatch):
    from app import audit
    from app.routes.ai_models import update_ai_model

    mid = catalog.create_model({"name": "test", "base_model": "test", "api_domain": "https://example.org",
                                "api_key": "previous-key"})
    keys = ["net", "net|u1", "net|u1|gateway", "net|u1|m:model"]
    for attr in ("_agents", "_skill_bindings", "_mcp_clients"):
        monkeypatch.setattr(runtime, attr, {key: object() for key in keys})
    monkeypatch.setattr(runtime, "_retired_mcp_clients", [])
    snapshots = []
    monkeypatch.setattr(audit, "log", lambda *args, **kwargs: snapshots.append(kwargs))
    assert asyncio.run(update_ai_model({"id": mid, "api_key": "rotated-key"}, None, {}))["ok"]
    assert not runtime._agents and not runtime._skill_bindings and not runtime._mcp_clients
    assert len(runtime._retired_mcp_clients) == len(keys)
    assert snapshots and "previous-key" not in str(snapshots) and "rotated-key" not in str(snapshots)
