"""工单卡片的数据来源、历史恢复与详情入口。"""
import asyncio
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.connectors.zhiying_reader import DeskReaderMiddleware, list_payload, list_text
from app.streaming import reconstruct


def tool_result(rows, status="success"):
    return ToolMessage(content=json.dumps(rows, ensure_ascii=False), name="desk-list-service-tickets",
                       tool_call_id="call", status=status)


def test_ticket_card_uses_only_verified_fields_and_requested_scope():
    rows = [
        {"id": 9, "title": "  会议室\n灯坏了 ", "status": "待受理", "department": "综合行政部",
         "updated": 1790000000000, "description": "不应进入列表"},
        {"id": 1, "title": "共享盘", "status": "处理中"},
        {"id": 2, "title": "已解决", "status": "已办结"},
    ]
    payload = list_payload(tool_result(rows), "我有哪些待处理工单")
    assert payload["scope"] == "待处理" and payload["total"] == 2
    assert payload["items"][0] == {
        "id": 9, "title": "会议室 灯坏了", "status": "待受理",
        "department": "综合行政部", "updated": 1790000000000,
    }
    assert "不应进入列表" not in json.dumps(payload, ensure_ascii=False)
    assert "已解决" not in list_text(payload)
    assert list_payload(tool_result(rows, "error")) is None
    assert list_payload(tool_result([{"id": True, "title": "x", "status": "待受理"}])) is None
    assert list_payload(tool_result([]))["items"] == []


def test_card_metadata_survives_history_and_restores_old_answers():
    rows = [{"id": 3, "title": "空调", "status": "处理中"}]
    question = HumanMessage("查询待处理工单")
    result = tool_result(rows)
    payload = list_payload(result, question.content)
    start = AIMessage(content="", tool_calls=[{
        "name": "desk-list-service-tickets", "args": {}, "id": "call",
    }])
    for metadata in ({"desk_answer": True, "desk_result": payload}, {"desk_answer": True}):
        answer = AIMessage(content=list_text(payload), additional_kwargs=metadata)
        turns = reconstruct([question, start, result, answer])
        assert turns[-1]["desk_result"] == payload
        assert turns[-1]["content"] == list_text(payload)


def test_detail_action_routes_to_authorized_tool():
    request = SimpleNamespace(
        messages=[HumanMessage("请查看知应工单 #9 的详情和最新处理记录。")],
        tools=[SimpleNamespace(name="desk-get-service-ticket")],
    )
    async def unexpected(_):
        raise AssertionError("should use the requested ticket tool")
    answer = asyncio.run(DeskReaderMiddleware().awrap_model_call(request, unexpected))
    assert answer.tool_calls[0]["name"] == "desk-get-service-ticket"
    assert answer.tool_calls[0]["args"] == {"id": 9}
