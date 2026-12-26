"""在现有 Streamable HTTP 网关注册固定的员工工具集合。"""
import logging
from typing import Annotated

from pydantic import Field

from app.employee_gateway import service
from app.employee_gateway.policy import GatewayError

log = logging.getLogger(__name__)
WaitSeconds = Annotated[int, Field(ge=0, le=20)]


def register_employee_tools(mcp, current_principal):
    async def call(operation, *args):
        try:
            result = operation(current_principal(), *args)
            if isinstance(result, dict):
                return result
            return await result
        except GatewayError as exc:
            return {"error": exc.code, "message": str(exc)}
        except Exception:
            log.exception("数字员工网关调用失败 %s", operation.__name__)
            return {"error": "execution_failed", "message": "数字员工调用失败。"}

    @mcp.tool
    async def list_employees() -> dict:
        """列出当前令牌可发现的数字员工及其职责。调用前先确认员工 ID。"""
        return await call(service.list_employees)

    @mcp.tool
    async def get_employee(employee_id: str) -> dict:
        """查看数字员工的技能简介、可指定的技能名称和示例问题。"""
        return await call(service.get_employee, employee_id)

    @mcp.tool
    async def invoke_employee(
        employee_id: str,
        message: Annotated[str, Field(min_length=1, max_length=32000)],
        conversation_id: str | None = None,
        pinned_skills: Annotated[list[str] | None, Field(max_length=8)] = None,
        wait_seconds: WaitSeconds = 5,
    ) -> dict:
        """提交任务。首次省略 conversation_id，追问复用它。pinned_skills 取技能 name。
        最多等待 20 秒，0 表示立即返回。queued/running 时用 run_id 查询，切勿重复提交。
        interrupted 时请用户在 UniEmployee 审批，审批后查询 resumed_run_id。
        """
        return await call(service.invoke_employee, employee_id, message, conversation_id,
                          pinned_skills, wait_seconds)

    @mcp.tool
    async def get_employee_run(run_id: str, wait_seconds: WaitSeconds = 0) -> dict:
        """查询本令牌发起的任务。done 返回 answer 和产物摘要，审批后可查询续跑任务。"""
        return await call(service.get_employee_run, run_id, wait_seconds)

    @mcp.tool
    async def cancel_employee_run(run_id: str) -> dict:
        """请求取消本令牌尚未结束的任务。cancelling 时请稍后查询最终状态。"""
        return await call(service.cancel_employee_run, run_id)
