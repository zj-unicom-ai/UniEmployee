# 通过 MCP 调用 UniEmployee 数字员工

第三方桌面客户端通过 `/mcp/agent` 调用服务端员工。平台负责模型、知识库、技能、会话、审批和执行记录。需要按任务自动选择员工的客户端，可以配合 [UniEmployee Skill 示例](../../examples/skills/uniemployee/SKILL.md) 使用。

## 开放与接入

1. 管理员在部署环境的 `.env` 中填写实际租户和允许开放的员工 ID，然后重启服务。Docker Compose 部署修改环境后需重新创建应用容器。

   ```dotenv
   MCP_GATEWAY_EMPLOYEES='{"default":["unicom-presale","net-ops"],"tenant-b":["xiaoshu"]}'
   MCP_GATEWAY_PUBLIC_URL=https://ai.example.com
   ```

   未配置、JSON 无效、租户未列出时，员工目录为空。普通用户只能使用已分配且已开放的员工。管理员可以查看和调用本租户已开放的员工，任务按普通用户权限运行。反向代理环境请将公网根地址换成实际 HTTPS 地址。

2. 用户在 UniEmployee 的「MCP 网关」页面签发个人接入令牌。只调用数字员工时勾选「调用数字员工」即可。为每个客户端单独签发，并立即保存只显示一次的明文。现有连接器令牌不会自动获得员工权限。

   | 令牌权限 | 允许的操作 |
   |---|---|
   | `employee:read` | 列出员工、查看技能简介和示例 |
   | `employee:invoke` | 包含目录读取，并允许提交、追问、查询和取消自己的任务 |
   | `mcp:read` | 检索已授权的连接器能力 |
   | `mcp:write` | 执行连接器能力 |

3. 在桌面端配置远程 MCP Server，传输方式选择 Streamable HTTP，URL 填 `https://ai.example.com/mcp/agent`，请求头使用 `Authorization: Bearer <个人网关令牌>`。本地直接连接可用 `http://127.0.0.1:8787/mcp/agent`。网关使用独立令牌，要求客户端支持自定义 Bearer 头。仅支持 stdio 或强制 OAuth 授权码流程的客户端无法直接使用。
4. 支持 Agent Skills 的客户端可将仓库中的 `examples/skills/uniemployee/` 整个目录放入其技能目录。Skill 只指导选人、追问和查询，令牌留在客户端的 MCP 配置中。可以先问「请列出我能调用的 UniEmployee 数字员工」。

## 调用示例

下表展示 MCP 工具名和 `arguments`。将示例 ID 替换为前一步返回的值。

| 工具 | 参数示例 | 用途 |
|---|---|---|
| `list_employees` | `{}` | 列出可见员工的 id、姓名和职责 |
| `get_employee` | `{"employee_id":"unicom-presale"}` | 获取技能名称、说明和示例 |
| `invoke_employee` | `{"employee_id":"unicom-presale","message":"请介绍企业专线的办理流程"}` | 新建会话并执行 |
| `invoke_employee` | `{"employee_id":"unicom-presale","conversation_id":"c_mcp_…","message":"要准备哪些资料？"}` | 同一会话追问 |
| `get_employee_run` | `{"run_id":"ar_…","wait_seconds":10}` | 等待或查询结果 |
| `cancel_employee_run` | `{"run_id":"ar_…"}` | 请求取消，随后查询最终状态 |

`message` 最长 32000 字符。可选 `pinned_skills` 为至多 8 个技能名称，取自员工详情的 `skills[].name`，服务端按当前分配校验。当前版本接收文本，使用员工预设模型。文件上传、产物下载和按员工签发令牌尚未开放。

提交默认最多等 5 秒，查询默认立即返回。两者的 `wait_seconds` 均可设为 0 至 20 的整数，仅控制本次请求的等待时间。后台执行独立于 HTTP 连接。响应中的 `conversation_id` 用于追问，`run_id` 用于跟踪单次任务。

- `queued`、`running` 表示仍在执行。用同一令牌继续查询。同一会话并发提交会返回 `error=active_run` 和已有任务 ID，新消息不会写入。
- `done` 返回 `answer` 和 `artifacts` 摘要。网关按运行事件重建结果，默认保留 7 天，由 `AGENT_RUN_EVENT_RETENTION_DAYS` 控制。清理后返回 `run_events_expired`。
- `interrupted` 返回 `approval_id`。发起人在「MCP 网关」页点击刷新，核对工具和参数后批准或拒绝。客户端重新查询原任务，拿到 `resumed_run_id` 后查询该续跑任务。审批只能通过平台登录态处理。
- `cancelling` 表示已请求取消。最终状态可能是 `cancelled`、`error`、`abandoned`（服务重启）或已完成。取消不会撤回已经发生的操作。

## 权限边界

每次 MCP 请求都检查令牌、用户状态和租户。任务绑定原令牌、租户、用户与员工，同账号新令牌也不能读取旧任务或接管 Web 对话。平台已有的用户级员工记忆仍按用户和员工共享。撤销令牌会阻止后续请求和审批恢复，正在运行的任务如需停止，应先取消再撤销。

外部调用使用独立的编译缓存，只保留筛选过的业务工具、只读连接器工具和受审批保护的工单、简报或退款流程。主员工和子代理均不能通过内置工具执行 Shell、写文件或访问共享工作区。外部模式不提供任意 Python 执行。依赖这些能力的分析任务可能需要在平台内完成。发布前请检查员工的知识库、连接器、技能简介和示例是否适合交给第三方客户端。

## 原有连接器工具

`search_capabilities(query, limit)` 按关键词检索当前用户已授权且可用的 OAuth 连接器工具。`execute_capability(name, arguments)` 按返回的精确名称执行，受连接器策略及网关破坏性操作名称限制。内部原子工具的直接调用默认关闭。平台向外连接 CRM 等服务的配置仍在「连接器」页面管理。
