# MCP 网关：把 UniEmployee 开放给第三方 MCP 客户端

UniEmployee 原本只是 MCP **客户端**——通过 `app/connectors/` 去连接 CRM、
新闻源等外部 MCP 服务，供内部数字员工使用。本篇说的"MCP 网关"是反方向：
让 UniEmployee 自己变成一个 MCP **服务端**，使 Claude Code、Cursor、或自
研的桌面 Agent 壳，能够接入并调用你已经连接好的那些企业能力。

## 心智模型

| | 连接器（已有） | MCP 网关（本篇） |
|---|---|---|
| UniEmployee 的角色 | MCP 客户端 | MCP 服务端 |
| 谁发起连接 | UniEmployee 去连接外部服务 | 第三方客户端连 UniEmployee |
| 管理入口 | 「连接器」页 | 「MCP 网关」页 |
| 对应代码 | `app/connectors/` | `app/mcp_gateway/` |

两者互不影响、可以同时存在：网关暴露的能力，正是你在「连接器」页已经
授权连接的那些工具（以及未来显式加入白名单的内部工具）。

## 第三方客户端怎么接入

1. 登录 UniEmployee，进入「MCP 网关」页，点击「新建接入令牌」。
2. 勾选权限范围：只读（`mcp:read`，只能检索能力）或读写（`mcp:write`，
   还能真正执行）。
3. 签发后令牌只显示一次，立即复制保存。
4. 在第三方客户端里把远程 MCP Server 地址配置为
   `https://<你的部署地址>/mcp/agent`，鉴权方式用 `Authorization: Bearer
   <令牌>`。

对外只暴露两个工具：

- `search_capabilities(query, limit?)` —— 按关键词检索当前可用的能力
  （已连接的外部连接器工具 + 显式开放的内部工具），返回匹配摘要。
- `execute_capability(name, arguments)` —— 执行一个能力，`name` 必须是
  `search_capabilities` 返回过的精确值。

工具集**不会**随企业接入的连接器数量增多而膨胀——这是刻意设计：模型靠
语义检索发现能力，而不是一次性看到几十个具名工具定义占满上下文。

## 安全设计

- **撤销立即生效**：令牌撤销后，下一次请求直接拒绝，不依赖令牌自身的
  过期时间。
- **强制反查用户状态**：签发令牌的用户被停用/删除后，哪怕令牌本身还没
  到期，也立即失效。
- **破坏性操作硬拦截**：名称匹配 `delete`/`remove`/`revoke`/密钥相关
  关键词的操作，无论来自内部工具还是连接器工具，永远不能通过网关调用，
  必须走管理后台的 UI（见 `app/mcp_gateway/policy.py`）。
- **内部工具默认拒绝**：想把某个内部原子工具开放给第三方 agent，必须显式
  加进 `policy.py` 的 `GATEWAY_EXPOSABLE_LOCAL_TOOLS` 白名单——这是故意
  的摩擦，逼着每次开放都过一次 review。默认是空集合，即什么都不开放。

## 配置

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `MCP_GATEWAY_PUBLIC_URL` | 未配置时回退请求的 scheme+host | 网关对外可见的公网地址，用于 RFC 9728 发现端点和 401 挑战。反向代理部署场景应显式配置，否则 Host 头不一定可信 |

## 当前阶段的已知限制

- 鉴权不是标准 OAuth2 授权码流程，而是用户自助签发的不透明随机令牌
  （类似 GitHub Personal Access Token 的心智模型）。严格要求标准
  OAuth2/DCR 的客户端需要后续补一条标准授权码端点。
- `search_capabilities` 目前是关键词子串匹配，不是语义（embedding）检索；
  连接器工具数量较多时建议用更具体的关键词。
- 内部原子工具的网关暴露路径（`policy.local_tool_allowed`）尚未接入
  `compiler.ALL_LOCAL_TOOLS` 的真实执行——当前白名单为空，这条路径还没
  有被实际触发过，加任何工具进白名单前需要先补上执行分发逻辑。

## 相关文档

- [自定义工具开发指南](./custom-tools.md) —— 本地工具与 MCP 连接器的区别
- [配置参考](./configuration.md) —— 全部环境变量说明
