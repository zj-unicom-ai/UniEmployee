---
name: uniemployee
description: 当用户指定平台数字员工（如小联、小数、小网）或要求通过 UniEmployee 查询企业知识、委派任务、追问或查询执行进度时使用。
---

# 调用 UniEmployee 数字员工

使用客户端已连接的 UniEmployee MCP 服务。网关令牌由客户端管理，消息中不要包含令牌。

1. 调用 `list_employees`，根据用户指定的名字或任务选择可见员工。需要确认职责时调用 `get_employee(employee_id)`。目标员工不可见时告知用户，不擅自委派给其他员工。
2. 用 `invoke_employee` 发送 `employee_id` 和完成任务必要的 `message`。用户指定技能时，从员工详情中取 `skills[].name` 填入 `pinned_skills`。首次省略 `conversation_id`，同一员工、同一任务的追问复用返回的会话 ID。
3. 保存 `run_id`。遇到 `queued` 或 `running`，调用 `get_employee_run(run_id, wait_seconds=10)` 查询。遇到 `active_run` 表示新消息尚未提交，先查询已有任务。不要通过重复提交来轮询。
4. 遇到 `interrupted`，请用户登录 UniEmployee 的「MCP 网关」页面核对并处理审批。用户处理后重新查询原任务，拿到 `resumed_run_id` 后用它查询后续任务。不得代替用户批准。
5. 遇到 `done`，转述 `answer` 并保留其中的来源。产物摘要只能说明有哪些文件。遇到错误、取消或服务重启，告知用户当前状态，不自动重试有副作用的请求。用户要求停止时调用 `cancel_employee_run` 并核对最终状态。
