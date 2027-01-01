"""Only verified, current-turn ticket data may be reported as a count."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from app.connectors.zhiying_reader import (
    FAILED,
    LIST,
    DeskReaderMiddleware,
    capability_answer,
    capability_question,
    list_answer,
)
from langchain_core.messages import HumanMessage, ToolMessage


def result(content, status="success"):
    return ToolMessage(content=content, name=LIST, status=status, tool_call_id="call")


@pytest.mark.parametrize(
    "content", [[], "", "null", "{}", "403", "not json", "[{}]", '[{"error":"denied"}]']
)
def test_invalid_list_never_becomes_zero(content):
    assert list_answer(result(content)) == FAILED


def test_empty_and_failed_are_distinct():
    assert list_answer(result("[]", "error")) == FAILED
    assert (
        list_answer(result([{"type": "text", "text": "[]"}]))
        == "当前知应账号下暂无工单（0 条）。"
    )


def test_desk_reader_uses_current_tool_result_without_model():
    async def no_model(_):
        pytest.fail("the model must not invent tickets or rewrite a verified count")

    middleware = DeskReaderMiddleware()
    request = SimpleNamespace(
        messages=[result("[]"), HumanMessage("帮我查询我的知应工单")], tools=[]
    )
    assert asyncio.run(middleware.awrap_model_call(request, no_model)).content == FAILED
    request.tools = [SimpleNamespace(name=LIST)]
    call = asyncio.run(middleware.awrap_model_call(request, no_model))
    assert call.tool_calls[0]["name"] == LIST
    rows = [
        {
            "id": i,
            "title": f"真实标题{i}",
            "status": "待受理",
            "description": "内部信息",
        }
        for i in (15, 31)
    ]
    request.messages += [call, result(json.dumps(rows))]
    answer = asyncio.run(middleware.awrap_model_call(request, no_model)).content
    assert "共有 2 条工单" in answer
    assert "#15 真实标题15" in answer and "#31 真实标题31" in answer
    assert "内部信息" not in answer


def test_status_filter_uses_verified_rows():
    rows = [{"id": 1, "title": "未处理", "status": "待受理"},
            {"id": 2, "title": "待确认", "status": "待确认"},
            {"id": 3, "title": "结束", "status": "已办结"}]
    answer = list_answer(result(json.dumps(rows)), "列出未办结工单")
    assert "2 条未办结工单" in answer and "结束" not in answer
    assert "1 条待处理工单" in list_answer(result(json.dumps(rows)), "列出待处理工单")


@pytest.mark.parametrize("question", [
    "能告诉我你有那些技能吗？", "能告诉我你有哪些技能吗？", "你有哪些技能",
    "请介绍一下你的能力", "你能做什么？",
])
def test_capability_questions_do_not_call_consult_or_model(question):
    async def no_model(_):
        pytest.fail("能力咨询不应触发模型或工单工具")

    tools = [SimpleNamespace(name=name, description="") for name in (
        "desk-consult-service-desk", LIST, "desk-get-service-ticket",
    )]
    request = SimpleNamespace(messages=[HumanMessage(question)], tools=tools, state={})
    answer = asyncio.run(DeskReaderMiddleware().awrap_model_call(request, no_model))
    assert not answer.tool_calls
    assert "查询本人" in answer.content
    assert "工单详情" in answer.content
    assert "请明确回复" not in answer.content
    assert "写代码" not in answer.content


@pytest.mark.parametrize("question", [
    "查询我的工单", "帮我创建工单", "我有哪些技能", "请查询工单中的技能培训问题",
    "你有哪些技能？顺便帮我提交工单",
])
def test_business_requests_are_not_capability_questions(question):
    assert not capability_question(question)


def test_capabilities_only_include_available_authorized_tools():
    tools = [
        SimpleNamespace(name=LIST, description="查询"),
        SimpleNamespace(name="desk-submit-service-ticket", description="该工具当前对您的账号无权限"),
    ]
    answer = capability_answer(tools, [{"name": "工单查询"}])
    assert "查询本人" in answer and "工单查询" in answer
    assert "提交工单" not in answer and "管理员权限" not in answer
    assert "没有可用" in capability_answer([])


def test_capability_question_skips_model_and_tools_in_agent_graph():
    from deepagents import create_deep_agent
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.tools import tool

    class UncalledModel(BaseChatModel):
        @property
        def _llm_type(self):
            return "uncalled"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, *args, **kwargs):
            pytest.fail("能力咨询不应调用模型")

    @tool("desk-consult-service-desk")
    def consult(question: str) -> str:
        """查询知应 FAQ。"""
        pytest.fail("能力咨询不应查询 FAQ")

    @tool(LIST)
    def list_tickets() -> str:
        """查询本人工单。"""
        pytest.fail("能力咨询不应查询工单")

    tools = [consult, list_tickets]
    agent = create_deep_agent(model=UncalledModel(), tools=tools,
                              middleware=[DeskReaderMiddleware(available_tools=tools)])
    result = asyncio.run(agent.ainvoke({"messages": [HumanMessage("能告诉我你有哪些技能吗？")]}))
    assert "查询本人" in result["messages"][-1].content
    assert not result["messages"][-1].tool_calls
