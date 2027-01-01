"""兼容模型把子代理任务说明放进 task 参数的调用。"""

from langchain.agents.middleware import AgentMiddleware


def _normalize_task_request(request):
    call = request.tool_call or {}
    args = call.get("args")
    if call.get("name") != "task" or not isinstance(args, dict):
        return request

    instructions = args.get("task")
    description = args.get("description")
    if not isinstance(instructions, str) or not instructions.strip():
        return request
    if description is not None and not isinstance(description, str):
        return request

    # 保留简短描述和详细要求，其他未知参数继续交给原工具校验。
    normalized = dict(args)
    del normalized["task"]
    if not description or not description.strip():
        normalized["description"] = instructions
    elif description.strip() != instructions.strip():
        normalized["description"] = f"{description}\n\n任务要求：\n{instructions}"
    return request.override(tool_call={**call, "args": normalized})


class SubagentCallMiddleware(AgentMiddleware):
    """在 Deep Agents 校验 task 工具参数前合并任务说明。"""

    name = "UniEmployeeSubagentCallMiddleware"

    def wrap_tool_call(self, request, handler):
        return handler(_normalize_task_request(request))

    async def awrap_tool_call(self, request, handler):
        return await handler(_normalize_task_request(request))
