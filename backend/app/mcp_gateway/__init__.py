"""对外 MCP 网关（/mcp/agent）。

把 UniEmployee 从"只能消费外部 MCP 服务"升级为"自身也是一个可被第三方
MCP 客户端（Claude Code / Cursor / 自研桌面 OpenCode 壳等）接入的节点"。

设计上参照 OpenWork 的 `/mcp/agent` 网关思路重写（协议/架构层面的借鉴，
不是代码移植——两边语言栈不同，OpenWork 该模块又落在其 ee/ 目录下，按其
EE License 不能直接复制源码；这里是用 Python/FastAPI 按同样的设计原则
重新实现）：

1. 固定两工具契约：`search_capabilities` + `execute_capability`，工具集
   不随企业接入的连接器数量线性膨胀，模型靠语义检索发现能力而不是一次性
   看到全部工具定义。
2. Token 非自洽：现有 `app/auth.py` 的 JWT 校验已经做到"回库校验用户状态"
   （`_user_from_payload`），这里在其基础上为网关 token 再加一层强制反查
   ——网关 token 被显式撤销（`revoke_gateway_token`）后立即失效，不等待
   JWT 自身的 `exp` 过期。
3. 破坏性操作黑名单：`policy.py` 维护一张硬编码名单，任何会删除员工/连接器/
   密钥等不可逆操作，永远不能通过 `execute_capability` 触达，必须走原有
   的管理后台 UI。
"""
