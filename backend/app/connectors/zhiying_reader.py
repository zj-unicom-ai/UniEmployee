"""知应工单列表直接呈现当前工具结果，不让模型重写业务数据。"""

import json
import re
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

LIST = "desk-list-service-tickets"
REST = "desk-rest"
FAILED = "知应工单查询未成功，无法确认工单数量。请检查连接器授权和账号映射后重试。"


def list_payload(message: ToolMessage, question: str = "") -> dict | None:
    """只从成功的本人列表工具结果提取展示字段。"""
    if message.status != "success":
        return None
    content = message.content
    if isinstance(content, list):
        if (len(content) != 1 or not isinstance(content[0], dict)
                or content[0].get("type") != "text"):
            return None
        content = content[0].get("text")
    if not isinstance(content, str):
        return None
    try:
        rows = json.loads(content)
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    items = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] <= 0
                or not isinstance(row.get("title"), str) or not row["title"].strip()
                or not isinstance(row.get("status"), str) or not row["status"].strip()):
            return None
        item = {"id": row["id"], "title": " ".join(row["title"].split()),
                "status": row["status"].strip()}
        if isinstance(row.get("department"), str):
            item["department"] = row["department"].strip()
        if type(row.get("updated")) is int and row["updated"] > 0:
            item["updated"] = row["updated"]
        items.append(item)
    groups = {"未办结": {"待受理", "处理中", "待确认"}, "待处理": {"待受理", "处理中"}}
    groups.update({s: {s} for s in ("待受理", "处理中", "待确认", "已办结")})
    selected = next((s for s in groups if s in question), None)
    if selected:
        items = [item for item in items if item["status"] in groups[selected]]
    return {"kind": "zhiying_ticket_list", "scope": selected or "全部",
            "total": len(items), "items": items}


def list_text(payload: dict | None) -> str:
    if payload is None:
        return FAILED
    items, scope = payload["items"], payload["scope"]
    if not items:
        return ("当前知应账号下暂无工单（0 条）。" if scope == "全部"
                else f"当前知应账号下没有{scope}工单。")
    label = "" if scope == "全部" else scope
    lines = [f"当前知应账号共有 {len(items)} 条{label}工单。"]
    lines.extend(f"- #{item['id']} {item['title']}（{item['status']}）" for item in items)
    return "\n".join(lines)


def list_answer(message: ToolMessage, question: str = "") -> str:
    return list_text(list_payload(message, question))


def reply(text, payload=None):
    metadata = {"desk_answer": True}
    if payload is not None:
        metadata["desk_result"] = payload
    return AIMessage(content=text, additional_kwargs=metadata)


class DeskReaderMiddleware(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        last = request.messages[-1]
        if isinstance(last, ToolMessage) and last.name in (LIST, REST):
            question = next((m.content for m in reversed(request.messages)
                             if isinstance(m, HumanMessage) and isinstance(m.content, str)), "")
            if not re.search(r"详情|编号|#?\d+|查看刚才|这张|那张|最新处理", question):
                payload = list_payload(last, question)
                return reply(list_text(payload), payload)
        if isinstance(last, HumanMessage) and isinstance(last.content, str):
            text = last.content
            ticket_id = re.search(r"(?:#|WO-)([0-9]{1,15})(?![0-9])", text, re.IGNORECASE)
            if (ticket_id and int(ticket_id.group(1)) > 0
                    and re.search(r"详情|最新处理", text)
                    and not re.search(r"创建|提交|验收|退回|办结|关闭|删除", text)):
                name = "desk-get-service-ticket"
                if any(getattr(tool, "name", None) == name for tool in request.tools):
                    return AIMessage(content="", tool_calls=[{
                        "name": name, "args": {"id": int(ticket_id.group(1))}, "id": uuid4().hex,
                    }])
            if re.search(r"工单|tickets?", text, re.IGNORECASE) and not re.search(
                r"详情|编号|#?\d+|创建|提交|修改|删除|催办|撤销|关闭|咨询|FAQ|知识|报修|草稿|验收|退回|确认|关单|全平台|全站|统计|管理员|队列|部门|查看刚才|这张|那张|最新处理", text, re.IGNORECASE
            ):
                names = {getattr(tool, "name", None) for tool in request.tools}
                name = next((n for n in (LIST, REST) if n in names), None)
                if not name:
                    return reply(FAILED)
                # Route through the normal tool node so guards and tracing still apply.
                return AIMessage(
                    content="",
                    tool_calls=[{"name": name, "args": {}, "id": uuid4().hex}],
                )
        return await handler(request)
