"""第三方调用数字员工，共用平台的会话、运行、审批及持久化事件。"""
import uuid

from fastapi import HTTPException

from app import agent_runs, approvals, catalog
from app.conversation_turns import start_turn
from app.mcp_gateway.tokens import Principal, employee_grant_active
from app.models import MessageIn
from app.skill_runtime import skill_snapshot
from app.streaming import _strip_thinking
from .policy import GatewayError, access, owned_conversation, require_employee


def list_employees(principal: Principal) -> dict:
    _, allowed = access(principal, discover=True)
    return {"employees": [{"id": row["id"], "name": row["name"],
                           "role": allowed[row["id"]].description or row["role"]}
                          for row in catalog.list_employees_meta() if row["id"] in allowed]}


def get_employee(principal: Principal, employee_id: str) -> dict:
    _, allowed = access(principal, discover=True)
    cfg = require_employee(allowed, employee_id)
    skills = skill_snapshot(employee_id, principal.user_id)
    return {"id": employee_id, "name": cfg["name"], "role": allowed[employee_id].description or cfg["role"],
            "examples": cfg["quick_prompts"][:3],
            "skills": [{k: s[k] for k in ("name", "title", "description")} for s in skills]}


async def invoke_employee(principal: Principal, employee_id: str, message: str,
                          conversation_id: str | None, pinned_skills: list[str] | None,
                          wait_seconds: int) -> dict:
    context, allowed = access(principal)
    require_employee(allowed, employee_id)
    meta = None
    if conversation_id is not None:
        meta = owned_conversation(principal, conversation_id, employee_id)
        if approvals.has_pending(conversation_id):
            raise GatewayError("approval_required", "请先在 UniEmployee 处理待审批事项。")
    else:
        conversation_id = "c_mcp_" + uuid.uuid4().hex
    try:
        body = MessageIn(message=message, pinned_skills=pinned_skills or [])
        run = start_turn(conversation_id, employee_id, body, context=context,
                         meta=meta, channel_id=f"mcp:{principal.token_id}")
    except HTTPException as exc:
        if exc.status_code == 409:
            return {**exc.detail, "conversation_id": conversation_id,
                    "message": "会话已有任务，请查询其状态。本条消息未提交。"}
        raise GatewayError("invalid_request", "请检查消息内容和所选技能。") from exc
    return await get_employee_run(principal, run["id"], wait_seconds)


def _owned_run(principal: Principal, run_id: str) -> dict:
    _, allowed = access(principal)
    run = agent_runs.get(run_id)
    if (not run or run["user_id"] != principal.user_id
            or run["tenant_id"] != principal.tenant_id):
        raise GatewayError("not_found", "会话或任务不可用。")
    owned_conversation(principal, run["conv_id"], run["employee_id"])
    require_employee(allowed, run["employee_id"])
    return run


def _result(run: dict) -> dict:
    result = {"employee_id": run["employee_id"], "conversation_id": run["conv_id"],
              "run_id": run["id"], "status": run["status"]}
    if run["status"] not in {"done", "interrupted"}:
        if run["status"] in {"error", "abandoned"}:
            result["message"] = "任务未完成，请在 UniEmployee 查看运行记录。"
        return result

    # 只投影公开字段。工具参数、思考、内部路径、异常详情均不透传。
    seq = 0
    chunks, files = [], []
    while seq < run["last_seq"]:
        batch = agent_runs.events_after(run["id"], seq, limit=500)
        if not batch:
            return {**result, "error": "run_events_expired", "message": "任务事件已过保留期限。"}
        for event in batch:
            seq = event["seq"]
            payload = event["payload"]
            kind = payload.get("type")
            if kind == "token":
                chunks.append(payload["content"])
            elif kind == "message_end" and "answer" in payload:
                chunks = [payload["answer"]]
            elif kind == "file":
                files.append({k: payload[k] for k in ("artifact_id", "name", "size") if k in payload})
            elif kind == "approval_required":
                approval_id = payload["approval_id"]
                result["approval_id"] = approval_id
                resumed = agent_runs.resumed_run(approval_id)
                if resumed:
                    result["resumed_run_id"] = resumed
                    result["message"] = "已处理审批，请使用 resumed_run_id 查询后续任务。"
                elif (approvals.get(approval_id) or {}).get("status") == "pending":
                    result["message"] = "请在 UniEmployee 个人菜单的「待办审批」处理，随后重新查询本任务。"
                else:
                    result["error"] = "approval_closed"
                    result["message"] = "审批已关闭，请重新发起任务。"
    if run["status"] == "done":
        result.update(answer=_strip_thinking("".join(chunks)), artifacts=files)
    return result


async def get_employee_run(principal: Principal, run_id: str, wait_seconds: int = 0) -> dict:
    run = _owned_run(principal, run_id)
    if wait_seconds and run["status"] not in agent_runs.TERMINAL:
        await agent_runs.wait_for_run(run_id, wait_seconds)
        if not employee_grant_active(principal.token_id, principal.user_id, principal.tenant_id, run["employee_id"]):
            raise GatewayError("access_denied", "令牌已失效。")
        run = _owned_run(principal, run_id)
    return _result(run)


def cancel_employee_run(principal: Principal, run_id: str) -> dict:
    run = _owned_run(principal, run_id)
    if run["status"] in agent_runs.TERMINAL:
        return {"run_id": run_id, "status": run["status"]}
    if not agent_runs.cancel(run_id):
        raise GatewayError("cancel_unavailable", "当前进程无法取消此任务，请重新查询。")
    return {"run_id": run_id, "status": "cancelling"}
