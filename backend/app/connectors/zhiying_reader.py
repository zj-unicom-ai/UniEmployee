"""知应工单列表直接呈现当前工具结果，不让模型重写业务数据。"""

import json
import re
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

LIST = "desk-list-service-tickets"
REST = "desk-rest"
FAILED = "知应工单查询未成功，无法确认工单数量。请检查连接器授权和账号映射后重试。"


def list_answer(message: ToolMessage) -> str:
    if message.status != "success":
        return FAILED
    content = message.content
    if isinstance(content, list):
        if (
            len(content) != 1
            or not isinstance(content[0], dict)
            or content[0].get("type") != "text"
        ):
            return FAILED
        content = content[0].get("text")
    if not isinstance(content, str):
        return FAILED
    try:
        rows = json.loads(content)
    except ValueError:
        return FAILED
    if not isinstance(rows, list):
        return FAILED
    if not rows:
        return "当前知应账号下暂无工单（0 条）。"
    lines = [f"当前知应账号共有 {len(rows)} 条工单。"]
    for row in rows:
        if not isinstance(row, dict) or type(row.get("id")) is not int:
            return FAILED
        title = row.get("title")
        status = row.get("status")
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(status, str)
        ):
            return FAILED
        lines.append(f"- #{row['id']} {' '.join(title.split())}（{status}）")
    return "\n".join(lines)


def reply(text):
    return AIMessage(content=text, additional_kwargs={"desk_answer": True})


class DeskReaderMiddleware(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        last = request.messages[-1]
        if isinstance(last, ToolMessage) and last.name in (LIST, REST):
            return reply(list_answer(last))
        if isinstance(last, HumanMessage) and isinstance(last.content, str):
            text = last.content
            if re.search(r"工单|tickets?", text, re.IGNORECASE) and not re.search(
                r"详情|编号|#?\d+|创建|提交|修改|删除|催办|撤销|关闭", text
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
