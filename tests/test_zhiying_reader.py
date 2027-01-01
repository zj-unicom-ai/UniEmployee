"""Only verified, current-turn ticket data may be reported as a count."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from app.connectors.zhiying_reader import (
    FAILED,
    LIST,
    DeskReaderMiddleware,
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
