"""子代理委派参数兼容与 Deep Agents 工具校验回归测试。"""

import asyncio

import pytest
from deepagents import create_deep_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.prebuilt.tool_node import ToolCallRequest
from pydantic import PrivateAttr

from app.subagent_calls import SubagentCallMiddleware, _normalize_task_request


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"subagent_type": "market-researcher", "description": "检索今日热点资讯",
          "task": "联网检索并附来源"},
         {"subagent_type": "market-researcher",
          "description": "检索今日热点资讯\n\n任务要求：\n联网检索并附来源"}),
        ({"subagent_type": "worker", "task": "完整任务"},
         {"subagent_type": "worker", "description": "完整任务"}),
        ({"subagent_type": "worker", "description": "完整任务", "task": "完整任务"},
         {"subagent_type": "worker", "description": "完整任务"}),
        ({"subagent_type": "worker", "description": "正常调用"},
         {"subagent_type": "worker", "description": "正常调用"}),
    ],
)
def test_normalize_task_arguments(args, expected):
    request = ToolCallRequest(tool_call={"name": "task", "args": args, "id": "call-1"},
                              tool=None, state={}, runtime=None)
    result = _normalize_task_request(request)
    assert result.tool_call["args"] == expected
    assert request.tool_call["args"] == args


def test_unrecognized_or_invalid_arguments_are_not_silently_discarded():
    args = {"subagent_type": "worker", "description": 42, "task": "详细要求"}
    request = ToolCallRequest(tool_call={"name": "task", "args": args, "id": "call-1"},
                              tool=None, state={}, runtime=None)
    assert _normalize_task_request(request) is request
    request = request.override(tool_call={"name": "task", "id": "call-2",
                                          "args": {"description": "摘要", "task": "要求", "other": 1}})
    assert _normalize_task_request(request).tool_call["args"]["other"] == 1
    request = request.override(tool_call={"name": "another_tool", "id": "call-3",
                                          "args": {"task": "原始参数"}})
    assert _normalize_task_request(request) is request


class SequenceModel(BaseChatModel):
    _responses: list = PrivateAttr(default_factory=list)
    _seen: list = PrivateAttr(default_factory=list)

    def __init__(self, responses):
        super().__init__()
        self._responses = list(responses)

    @property
    def _llm_type(self):
        return "subagent-call-test"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self._seen.extend(messages)
        return ChatResult(generations=[ChatGeneration(message=self._responses.pop(0))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def test_deepagents_dispatches_full_instructions_before_schema_validation():
    parent = SequenceModel([
        AIMessage(content="", tool_calls=[{
            "name": "task", "id": "call-1",
            "args": {"subagent_type": "market-researcher", "description": "检索今日热点资讯",
                     "task": "联网检索中国和国际热点，返回来源链接"},
        }]),
        AIMessage(content="调研完成"),
    ])
    worker = SequenceModel([AIMessage(content="检索结果")])
    agent = create_deep_agent(
        model=parent,
        subagents=[{"name": "market-researcher", "description": "市场调研",
                    "model": worker, "tools": [], "system_prompt": "完成调研"}],
        middleware=[SubagentCallMiddleware()],
    )
    result = asyncio.run(agent.ainvoke({"messages": [HumanMessage(content="请调研")]}))
    assert result["messages"][-1].content == "调研完成"
    tool_result = next(m for m in result["messages"] if isinstance(m, ToolMessage))
    assert tool_result.status != "error" and "检索结果" in tool_result.content
    task_message = next(m for m in worker._seen if isinstance(m, HumanMessage))
    assert "检索今日热点资讯" in task_message.content
    assert "联网检索中国和国际热点，返回来源链接" in task_message.content
