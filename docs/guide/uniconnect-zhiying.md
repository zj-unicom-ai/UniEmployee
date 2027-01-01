# 通过 UniConnect 查询本人的知应工单

同一个数字员工和同一个虚拟服务可以供多人使用。成员只需在 UniEmployee 绑定一次自己的**知应个人密钥**。服务端根据登录态确定租户和用户，自动创建隔离的网关身份及令牌。知应按自己的访问规则返回数据。

## 成员操作

1. 在员工对话页选择「前往绑定」，或在「连接器」找到知应工单并选择「立即绑定」。
2. 打开知应「Agent 接入中心」，用自己的账号创建个人密钥。仅在绑定表单粘贴，勿发到聊天中。
3. 选择「验证账号」，核对姓名、用户名和部门后「确认绑定」。选择「返回对话」查询工单。
4. 更换密钥时重新绑定。在「详情」解除绑定会移除平台凭据。若要彻底作废知应密钥，还需在知应撤销。

自研客户端可复用相同的 UniEmployee 登录态。调用 `GET /api/connectors` 查找 `auth_methods` 含 `zhiying` 的连接器。向 `POST /api/connectors/{id}/zhiying` 提交 `{"token":"<个人密钥>"}` 获取账号预览，用户确认后再提交同一密钥和字符串字段 `confirm_id`（预览的 `account.id`）。解除绑定调用 `DELETE /api/connectors/{id}/oauth`。后续聊天和桌面端工具调用都只携带平台会话，无需传业务用户 ID 或网关令牌。

## 管理员部署

本次按独立的 UniConnect / ContextForge v1.1.3 实例验证。仅开放工单列表和详情。部署前准备以下配置。

| 配置 | 使用位置 | 用途 |
| --- | --- | --- |
| `ZHIYING_URL` | 平台、适配器 | 知应服务根地址，使用 HTTPS，单机实验可用 HTTP 127.0.0.1 |
| `ZHIYING_PUBLIC_URL` | 平台 | 可选，成员浏览器访问知应的地址，默认同上 |
| `CONNECTOR_OAUTH_ENCRYPTION_KEY` | 平台、适配器 | 同一持久化 Fernet 密钥，生成方法见 .env.example。已有部署保留原值 |
| `UNICONNECT_ZHIYING_MCP_URL` | 平台、适配器 | 只读虚拟服务的完整地址 `https://<网关>/servers/<虚拟服务ID>/mcp` |
| `UNICONNECT_READER_ROLE_ID` | 平台 | 专用全局角色 ID，无继承，仅含 `servers.read`、`servers.use`、`tools.read`、`tools.execute` |
| `UNICONNECT_SESSION_FILE` | 仅平台 | 受保护的绝对路径，文件内容仅含网关管理员登录会话 access_token，无 Bearer 前缀，权限 0400 或 0600 |
| `IDENTITY_CLAIMS_SECRET` | 网关、适配器 | 独立的身份声明签名密钥，至少 32 个随机字节，不复用登录密钥 |
| `ZHIYING_MCP_AUD`、`ZHIYING_REST_AUD` | 仅适配器 | 分别填写上游 Gateway ID、独立 REST Tool ID |

1. 在专用网关开启 `IDENTITY_PROPAGATION_ENABLED=true`、`IDENTITY_SIGN_CLAIMS=true`、`IDENTITY_PROPAGATION_MODE=headers`。只允许受信任的上游地址，保留 SSRF 防护，关闭跨用户结果缓存。使用受限网络隔离专用网关。实验脚本中的 public 可见范围仅用于一次性容器。
2. 平台正常启动时自动建表。适配器使用同一 catalog 数据库和加密密钥，需要读取用户、员工、授权、绑定信息并更新授权状态。在独立进程下启动，只允许网关通过内网 TLS 代理访问。适配器进程不挂载管理会话文件。首次可以先不设受众及虚拟服务地址，完成工具发现后再补齐。

```sh
PYTHONPATH=backend uv run uvicorn app.connectors.zhiying_bridge:managed_app \
  --factory --host 127.0.0.1 --port 9391 --workers 1
```

3. 注册指向适配器 `/mcp` 的 Streamable HTTP Gateway，可选注册 GET `/tickets` REST Tool，输入为空对象，标记 `readOnlyHint=true`、`destructiveHint=false`。前者调用知应 MCP，后者调用知应 HTTP API。将这两类只读工具关联到专用虚拟服务，确保新建读者有访问权限。把 Gateway 和 REST 工具各自的 ID 填入对应受众。未配置受众的路径拒绝数据调用。
4. 创建表中所述读者角色，挂载平台专用管理会话。该版本代他人建账号、授权和签发令牌依赖管理员登录会话。用密钥管理系统在过期前原子更新文件，进程每次管理操作都会重读。禁止将会话写入连接器配置、员工工作区或日志。确保员工的文件工具、Shell、沙箱及其他进程无权读取服务端秘密。会话过期将影响新绑定、续期和远端回收。
5. 补齐配置并重启适配器和平台。在「资源中心 → 连接器 → 自定义添加」选择「知应工单（用户自助绑定）」，将连接器关联到员工，给成员分配员工。桌面端直接调用工具还需把连接器直接分配给成员。已有个人令牌连接器不会自动迁移，切换后需成员自行绑定。
6. 保持调度器运行。若关闭 `AUTOMATIONS_DISABLED` 所控制的调度功能，后台不会定时重试回收。可检查 catalog 表 `connector_token_revocations` 的积压数量，恢复会话后等待调度重试。下线前先解除授权并确认队列清空。

## 绑定与撤销

- 平台在预览和确认时都用知应 `/api/me` 核对账号。以租户、平台用户、连接器为主键，同一知应实例中的一个业务账号在该 catalog 只能绑定一次。持有密钥并确认账号是本期依据，未与企业 SSO 做同人比对。
- 网关为每次绑定创建随机的非管理员身份，令牌限定到该虚拟服务，有效期 7 天，第 6 天后首次使用自动换发。平台分别加密保存业务密钥和网关授权，换绑切断旧身份。网关返回 401 或知应拒绝密钥时要求重新绑定。
- 适配器校验签名、签发方、受众、有效期和一次性声明 ID，再按签名中的身份查询当前授权。每次查询前还会核对知应账号 ID 和用户名。不会降级到共享账号。防重放记录保存在单进程内存，重启会丢失，多实例部署前需共享原子存储。
- 解绑、删除或停用用户会移除本地映射，远端撤销失败时留在队列重试。旧网关账号停用后保留。撤回全部分配后拒绝查询，用户仍可移除自己的凭据。

## 第三方调用已发布的员工

在「员工管理 → 发布与集成」指定允许使用这名员工的用户。成员先在平台绑定自己的知应账号。桌面端可使用本人登录会话，第三方客户端需通过本人登录态签发仅含 `employee:invoke` 且只选该员工的令牌。无需给第三方直接分配连接器。对外部客户端只提供平台 MCP 地址和个人网关令牌，切勿分发知应密钥、管理会话或多人共用的管理员令牌。

客户端通过 Streamable HTTP 连接 `/mcp/agent`，使用 `Authorization: Bearer <个人网关令牌>`。先调用 `list_employees`，使用其返回的员工 ID 调用 `invoke_employee`。例如

```json
{"employee_id":"desk-reader","message":"查询我的知应工单","wait_seconds":5}
```

示例员工 `desk-reader` 只配置一个知应自助绑定连接器时，常规工单列表查询直接使用本轮只读工具的完整返回值生成数量、编号、标题与状态。请保留 `desk-list-service-tickets` 或 `desk-rest` 工具名，并同步重启适配器和平台。只有工具明确返回空数组时才显示 0 条。缺失内容、格式错误或授权失败均不能作为零工单的依据。

若状态为 `queued` 或 `running`，使用同一令牌调用 `get_employee_run`，传入返回的 `run_id`。完成后读取 `answer`。不同令牌之间不能读取对方的任务。详见 [员工 MCP 接入指南](mcp-gateway.md)。

有多个外部连接器且启动预热过慢时，可设置 `AGENT_LAZY_START=1`，让员工首次调用时按需编译。该选项不关闭 MCP。

## 本机复验

准备 Docker Desktop、Node.js 24+、已安装 desktop-workspace/apps/server 的依赖（含 tsx 和 MCP SDK）、已安装依赖的知应源码。容器需能通过 host.docker.internal 访问宿主机测试服务。在 UniEmployee 根目录执行

```sh
ZHIYING_DIR="$HOME/coding/kefu--demo" UE_ZHIYING_LAB=1 PYTHONPATH=backend \
  uv run python -m pytest tests/test_uniconnect_identity.py tests/test_zhiying_self_service.py -v
```

默认使用确定性的测试模型，其他服务走真实调用。若需实际模型与浏览器，在安装 Python Playwright 和 Chromium 后构建前端，配置支持工具调用的模型，再运行

```sh
(cd frontend && npx vite build)
UE_DESK_BROWSER=1 UE_LIVE_MODEL=1 UE_ZHIYING_LAB=1 PYTHONPATH=backend \
  uv run python -m pytest tests/test_uniconnect_identity.py tests/test_zhiying_self_service.py -v
```

测试使用临时 catalog、一次性网关和知应 `makeApp(":memory:")`，创建两名测试用户与两张虚构工单。验证浏览器登录、绑定、对话与解绑，桌面端直接运行真实 MCP 处理模块，不启动桌面窗口。第三方员工测试通过平台接口签发个人令牌，经 /mcp/agent 并发调用同一员工，验证工单隔离、跨用户任务查询拒绝、令牌撤销与停止发布。另覆盖并发隔离、越权详情、重复绑定、续期、换绑、撤销、停用和管理会话不可用后的重试。

已有个人网关令牌接入仍可使用 `zhiying_bridge:from_env`，通过受保护的 `ZHIYING_BINDINGS` JSON 文件按网关签名用户 ID 映射到 `{"username":"<用户名>","token":"<知应密钥>"}`。自助绑定使用 `managed_app`，无需维护该文件。其他第三方服务仍需适配各自的密钥验证、数据范围和接口。
