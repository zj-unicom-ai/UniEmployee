"""知应工单列表直接呈现当前工具结果，不让模型重写业务数据。"""

import json
import re
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

LIST = "desk-list-service-tickets"
REST = "desk-rest"
FAILED = "知应工单查询未成功，无法确认工单数量。请检查连接器授权和账号映射后重试。"

_CAPABILITY_QUESTION = re.compile(
    r"(?:请问|请|麻烦|能不能|可以|能)?"
    r"(?:告诉我|介绍一下|介绍下|介绍|说一下|说说|讲讲|列出)?"
    r"(?:你自己|您自己|你|您)?(?:的)?(?:目前|现在)?"
    r"(?:能提供|可以提供|能做|可以做|具备|提供|有|会)?"
    r"(?:哪些|那些|什么样的|什么)?(?:技能|能力|功能|服务)"
    r"(?:包|列表)?(?:吗|呢|呀)?"
)
_WHAT_CAN_YOU_DO = re.compile(
    r"(?:请问|请)?(?:你|您)(?:能|可以|会)(?:做|干|提供)(?:什么|哪些事|什么事情)(?:吗|呢)?"
)


def capability_question(text: str) -> bool:
    """仅识别独立的能力咨询，避免拦截实际工单请求。"""
    text = re.sub(r"\s+", "", text).strip("？?。！!，,")
    return bool(text and (_CAPABILITY_QUESTION.fullmatch(text) or _WHAT_CAN_YOU_DO.fullmatch(text)))


def capability_answer(tools, skills=(), *, employee_name="知应客服") -> str:
    """依据本次编译实际授权的工具说明能力，不触发 FAQ 或工单操作。"""
    names = {getattr(tool, "name", "") for tool in tools
             if "无权限" not in str(getattr(tool, "description", ""))}
    capabilities = []
    if "desk-consult-service-desk" in names:
        capabilities.append("查询知应已发布的常见问题答案，未命中时可协助准备工单草稿。")
    if names.intersection({LIST, REST}):
        capabilities.append("查询本人在知应的工单列表和状态。")
    if "desk-get-service-ticket" in names:
        capabilities.append("按编号查询本人工单详情。")
    if "desk-submit-service-ticket" in names:
        capabilities.append("在你确认草稿并通过平台审批后提交工单。")
    if "desk-review-service-ticket" in names:
        capabilities.append("对本人待确认的工单申请办结或退回，需你确认并通过平台审批。")
    if "desk-query-system-tickets" in names:
        capabilities.append("具备知应管理员权限时，可查询全平台工单统计或列表。")
    if "desk-get-current-user" in names:
        capabilities.append("核对当前绑定的知应账号和部门。")
    lines = [f"我是{employee_name}。"]
    if capabilities:
        lines += ["当前可协助你完成以下事项：", *(f"- {item}" for item in capabilities)]
    else:
        lines.append("当前没有可用的知应工单工具，请联系管理员检查连接器授权。")
    skill_names = [s["name"] for s in skills if isinstance(s, dict) and isinstance(s.get("name"), str)]
    if skill_names:
        lines.append("已配置的技能：" + "、".join(skill_names) + "。")
    return "\n".join(lines)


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
    def __init__(self, *, available_tools=None, employee_name="知应客服"):
        super().__init__()
        self.available_tools = available_tools
        self.employee_name = employee_name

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
            if capability_question(text):
                tools = self.available_tools if self.available_tools is not None else request.tools
                state = getattr(request, "state", None) or {}
                return reply(capability_answer(tools, state.get("skills_metadata") or (),
                                               employee_name=self.employee_name))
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
