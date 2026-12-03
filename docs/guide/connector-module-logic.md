# 连接器模块业务逻辑

## 对象与权限

- **连接器定义**保存在 `connectors`，由管理员配置 MCP 地址、认证方式和工具策略。
- **个人分配**保存在 `user_connector_assignments`，按租户、用户和连接器建立授权。管理员只可向同租户的启用用户分配。
- **个人凭据**保存在 `connector_oauth_connections`，以租户、用户和连接器为键加密存储。每个人完成自己的服务商 OAuth 授权；连接器密钥与个人 token 都留在后端。
- **员工绑定**仍保存在 `employee_connectors`，用于决定哪些数字员工可以调用该连接器。个人分配不会自动修改员工能力，员工绑定也不会自动授予桌面端权限。

## 用户流程

1. 管理员在资源中心添加或维护远程 MCP 连接器。
2. 管理员在连接器卡片中选择同租户成员并保存个人分配。
3. 成员在 `/app/my-connectors` 查看分配给自己的连接器，完成个人账号授权、检查工具目录或移除自己的本地凭据。
4. 既有员工绑定继续出现在个人页，以保持旧部署行为；这些旧绑定不会被提升为个人分配。

## 桌面端调用

- 桌面端通过现有 PKCE 登录流程取得当前用户的 UniEmployee 会话；连接器同步不要求该用户绑定任何数字员工。
- `GET /api/connectors/desktop` 只返回明确分配给该用户且已授权的连接器，不返回服务商凭据。OAuth access token 到期但 refresh token 仍可用时，`refresh_required` 仍可供桌面调用，刷新由后端处理。
- `POST /api/connectors/{connector_id}/tools/{tool_name}/invoke` 每次调用都核对租户、用户分配、连接状态和连接器工具策略。
- 桌面应用把这些端点桥接为本地 MCP 服务，聊天引擎通过 MCP `tools/list` 和 `tools/call` 列出、调用工具；登录态变化会触发本地工具目录重新连接。
- 桌面端只收到 MCP 工具目录和调用结果；UniEmployee 平台短期访问令牌在桌面桥接时按需续期，服务商 OAuth 凭据继续保存在后端加密凭据库。服务端保留完整 MCP 调用结果与错误标记。
- 取消个人分配后，桌面列表与调用接口立即拒绝该用户；凭据不转交给其他用户。若仍保存个人凭据，个人页保留“访问已撤销”的清理入口，只允许删除本人、同租户凭据，不恢复工具访问。过期或失效凭据也可直接移除。

## 页面职责

- **连接器**：列出当前用户可用的连接器，查看访问来源、个人账号状态和 MCP 工具目录。
- **资源中心 → 连接器**：管理员维护共享定义、添加远程 OAuth MCP，并给同租户个人分配或撤销访问。
- **数字员工 → 连接器**：继续管理员工运行时的工具绑定，与个人分配分开保存和审计。

## 当前接入范围

- 已提供 19 个远程 OAuth MCP 预设，涵盖 GitHub、Notion、Linear、Slack、Stripe、Sentry、Figma、Airtable、Vercel、Render、monday.com、PostHog、Grafana、Context7、Hugging Face、Cal.com、Canva、Polar 和 Granola；管理员可再添加自定义远程 OAuth MCP。
- 预设连接器只在远程 MCP 服务可用、UniEmployee 回调地址已配置且 OAuth 服务发现成功后才能授权。GitHub 和 Slack 还需要管理员配置自己的 OAuth App；UniEmployee 不复用 OpenWork 的客户端密钥。
- OpenWork 的 Google Workspace、Microsoft 365 原生 API 适配器，以及团队/全组织共享入口，不属于当前 MCP 个人授权链路，尚未迁入。当前访问授予粒度是租户内个人。
- `/api/connectors/desktop` 和 `invoke` 构成服务端授权边界；桌面端经本地 MCP 桥接器使用这些端点，不读取服务商密钥。
- `/mcp/agent` 是独立的入站 MCP 网关，使用独立 token 和能力白名单；它不经过桌面本机桥接器，也不使用桌面登录 JWT。

## 状态与检查

- access token 到期但凭据尚未失效时，工具发现、只读测试及调用会进入现有 OAuth 自动续期流程；刷新失败后再提示重新授权。
- 工具目录保留 MCP 返回的完整 JSON 参数定义（含必填项与嵌套类型）。个人页可选择任意策略允许的只读工具，查看参数定义并填写 JSON 参数测试；写入工具不能通过测试接口调用。
- 资源中心展示回调地址、OAuth App 的配置缺项。配置齐备仅表示可以发起授权，不代表远程服务已经通过连通性检查。
