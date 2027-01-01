"""知应工单写入的审批参数。仅执行已批准的同一组参数。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError


Department = Literal["信息技术部", "综合行政部", "财务部", "人力资源部", "综合客服"]

AGENT_GUIDANCE = """
知应工单操作以本次工具结果为准。用 desk-get-current-user 核对身份。
用户询问你的技能或能做什么时，根据当前授权说明能力，不调用咨询工具，也不生成工单草稿。
咨询或报修先调用 desk-consult-service-desk。命中时说明答案和来源，未命中时展示标题、部门和描述供用户核对。
只有用户明确确认草稿后才调用 desk-submit-service-ticket，confirmed=true，沿用草稿 key。
提交和验收会触发平台审批。超时先查询列表，重试沿用原 key。
本人列表用 desk-list-service-tickets，详情用 desk-get-service-ticket。
验收前先读取最新详情和 version，仅本人待确认工单可操作。用户明确确认后调用 desk-review-service-ticket，
close 表示办结，reopen 表示退回并填写原因。管理员统计使用 desk-query-system-tickets，权限由知应核验。
人工接单和提交处理结果在知应网页完成。工具报错时说明失败，不推断工单数量或状态。
"""


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SubmitArgs(StrictArgs):
    confirmed: Literal[True]
    key: UUID
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)
    department: Department


class ReviewArgs(StrictArgs):
    confirmed: Literal[True]
    id: int = Field(strict=True, gt=0)
    version: int = Field(strict=True, gt=0)
    action: Literal["close", "reopen"]
    note: str = Field(default="", max_length=2000)


def approved(entry, action, args):
    from app import approvals

    model = {"submit": SubmitArgs, "review": ReviewArgs}[action]
    if not entry.get("user_id") or not entry.get("tenant_id") or not entry.get("connector_id"):
        return False
    try:
        normalized = model.model_validate(args).model_dump(mode="json")
    except ValidationError:
        return False
    tool = entry["connector_id"] + "-" + {
        "submit": "submit-service-ticket", "review": "review-service-ticket"
    }[action]
    return approvals.claim_approved(entry["user_id"], entry["tenant_id"], tool,
                                    normalized, model)
