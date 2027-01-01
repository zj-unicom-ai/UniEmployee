# Changelog

## 1.3.0 (2027-01-01)

### 新增

- 经营分析接入数据分析专家。三清单和智联制造通过现有 UniConnect 实例提供 MCP，小数用 `list_modules`、`scope`、`summary`、`customers` 查询当前账号获准的模块。平台签发 30 秒委托凭证，经营分析按预登记手机号唯一匹配业务账号，数据范围由经营分析自身执行。`summary` 生成的看板由平台登录态转发，在沙箱 iframe 中展示。详见[经营分析接入指南](docs/guide/business-analysis-mcp.md)。
- 新增「待办审批」页面（个人菜单入口），集中处理外部数字员工调用产生的审批单，核对工具和参数后批准或拒绝。外部客户端的提示文案与导出的 Skill 同步指向该页面。
- 新增 [UniConnect 通用只读 REST 连接器](docs/guide/uniconnect-rest.md)，可配置个人 Bearer 密钥验证、账号字段和 GET 工具，复用网关身份、续期及回收流程。

### 优化

- 统一后台视觉风格。资源中心与 MCP 网关重做页头、分类磁贴和卡片；平台首页、对话工作台、产物工作区、会话历史、员工管理、连接器、运行评估、案例页和小察行业研究对齐同一套页头、卡片与色阶规范。案例页由深色改为浅色，运行评估去掉独立主题。
- 资源中心与 MCP 网关支持按名称、ID、描述搜索过滤。
- 知应工单员工被问「有哪些技能」「能做什么」时，按本次实际授权的工具说明能力，不再误触发咨询或生成工单草稿。

### 修复

- 修复侧边栏在「系统设置」展开后菜单过长、压住底部「返回首页」的问题。侧边栏改为 logo 固定、主导航可滚动、底部入口固定三段布局。
- 修复部分模型把子代理任务说明放进 `task` 参数导致调用失败的问题。中间件把该参数归一化为 `task`/`description`，子代理委派提示同步明确只传 `subagent_type` 和 `description`。

### 升级说明

- DeepAgents 从 `0.7.53` 升至 `0.7.58`，LangGraph 升至 `1.3.6`，同步更新兼容依赖。上游修复固定技能的文件读取权限、工具搜索及文件路径处理，并更新 wcmatch 以修复安全问题。上游摘要中间件默认保留旧 `write_file` 和 `edit_file` 参数，避免截断影响提示缓存匹配。
- 更新后端并重启；重新构建前端。若环境中显式设置了 `APP_VERSION`，同步更新为 `1.3.0`。

## 1.2.0 (2027-01-01)

### 新增

- 远程 MCP 连接器支持个人访问令牌。管理员配置服务地址和工具策略，成员分别授权。平台按租户、用户和连接器加密保存凭据。
- 可选的知应工单连接器支持自助绑定。成员核对知应账号后，平台自动创建独立的 UniConnect 身份、签发限定虚拟服务的令牌并按需续期。聊天页会提示未绑定或需要重新授权的成员。
- 知应适配器通过 REST 和 MCP 提供只读查询。第三方客户端只需目标员工的 `employee:invoke` 授权，即可让员工按调用者的业务权限查询工单。
- 新增 `AGENT_LAZY_START=1`，可跳过启动时的全员预热，在首次调用时编译员工。默认仍预热全部员工。

### 授权与回收

- 适配器验证签名、受众、时效和一次性声明 ID，查询前核对知应账号。换绑后旧身份失效。解绑、停用或删除用户会移除本地映射，远端回收失败时进入重试队列。
- 网关个人令牌、知应个人密钥分别管理。解除平台绑定不会撤销知应侧的原始密钥。

### 升级说明

- 更新后端并重启，平台自动创建绑定和回收表。重新构建前端，若环境中显式设置了 `APP_VERSION`，同步更新为 `1.2.0`。
- 现有 OAuth 和个人令牌连接器可继续使用。启用知应自助绑定需配置专用网关、独立适配器、持久化加密密钥及可轮换的管理会话。原有静态映射不会自动迁移。
- 本期通过个人密钥和账号确认完成绑定，未接入企业同人校验。防重放记录保存在适配器进程内，按单进程部署。详见[接入与复验指南](docs/guide/uniconnect-zhiying.md)。

## 1.1.1 (2026-12-27)

### 安全修复

- 修复内置变更类工具绕过人工审批的问题（issue #96，感谢 Vancir 报告与复现脚本）：`write_file`、`edit_file`、`delete`、`execute`、`run_python` 不经过工具表，此前不在审批名单内，管理员会话里模型读到外部内容中的指令后可不经审批卡直接写文件（伪造已发布简报归档）或执行命令。
- 现在这些工具一律先挂人工审批：写操作除长期记忆目录 `/memories/` 外都需确认，写 `/skills/`、`/sops/` 直接拒绝（技能与 SOP 只在编译期播种）；`execute` 与 `run_python` 无条件需确认，工具表里的 `needs_approval` 为空也不会关闭。
- 子代理继承同一套审批配置，子代理内的写操作同样冒泡为审批卡。
- MCP 网关外部调用不受影响：仍由 `restrict_spec` 收成只读工具集，不叠加这层审批。

### 升级说明

- 无需迁移或清库，重启服务后生效；已编译缓存的 agent 会随重启重建。
- 管理员在 `local_shell`/`sandbox` 员工（数据分析、算网运营等）上的写盘与命令执行现在每步都要审批，这是预期的行为变化。

### 已知限制

- `/memories/` 写入仍免审批：注入内容可以污染该用户的长期记忆，尚未加闸门。
- 管理员的 MCP 连接器工具仍不挂审批（破坏性名称只在网关外部调用时被过滤）。

### 验证

- 新增 `tests/test_builtin_tool_approval.py`（13 项）覆盖编译层配置、真实 agent 图上的拒绝/批准落盘、记忆写入免审批、技能写入被拒、子代理审批冒泡。
- 后端 `pytest` 通过（排除依赖本机 8787 服务的 `requires_live_server` 测试，750 项通过、1 项跳过）；未在修复前的版本上运行实机测试。

## 1.1.0 (2026-12-26)

### 通过 MCP 调用数字员工

- 管理员在「员工管理 → 发布与集成」按租户发布员工：对外介绍、调用范围（所有有权账号 / 指定用户或直属部门）、是否允许下载专属 Skill；发布与停止发布立即生效并写审计日志。页面配置优先于 `MCP_GATEWAY_EMPLOYEES` 环境名单，显式关闭不会回退环境变量。
- 用户在「MCP 网关」选择已发布员工签发个人令牌（新增 `employee:read` / `employee:invoke` 权限，签发时固定授权员工范围）、下载专属 Skill ZIP、复制含令牌的 MCP 配置，并在该页处理数字员工触发的审批。
- `/mcp/agent` 新增 5 个固定工具：`list_employees`、`get_employee`、`invoke_employee`、`get_employee_run`、`cancel_employee_run`，复用平台的会话、运行、审批与事件持久化；原有 `search_capabilities` / `execute_capability` 契约不变。
- 新增通用 Skill 示例 `examples/skills/uniemployee/SKILL.md`，供客户端按任务自动选择员工。

### 权限边界

- 每次调用同时校验令牌权限与授权员工、账号状态与租户、员工发布范围；外部任务一律按普通用户权限运行，管理员令牌也不例外。
- 外部调用使用独立编译缓存：仅保留筛选过的只读业务工具、只读连接器工具和受人工审批保护的工单、简报、退款流程；主员工与子代理都不能执行 Shell、写文件或访问共享工作区。
- MCP 会话与 Web 会话隔离：会话 ID 前缀 `c_mcp_` 并绑定发起令牌，Web 端不能续聊，其他令牌不能读取或接管；任务结果只投影答复与产物摘要，不透传工具参数、思考过程、内部路径和异常详情。
- 审批只能在平台登录态处理；恢复时重新校验原令牌与发布范围，按发起人权限续跑，撤销令牌或停止发布后不能恢复。退款审批检查点按外层会话隔离，不同客户端不共享。

### 升级说明

- 应用启动时自动创建 `employee_publications` 表并为 `mcp_gateway_tokens` 补 `employee_ids` 列，无需清库。
- **首次升级请保留原 `MCP_GATEWAY_EMPLOYEES` 环境名单**：迁移会把已有员工令牌限定在当时环境名单与账号既有员工权限的交集，之后新发布的员工不会自动进入旧令牌。缺失名单时旧令牌的员工范围为空，需重新签发；连接器权限不受影响。
- 外部模式不提供任意 Python 执行与文件写入，依赖这些能力的分析任务仍需在平台内完成。

### 已知限制

- 网关令牌是不透明随机串而非标准 OAuth2 授权码流程，仅支持 stdio 或强制 OAuth 授权码流程的客户端无法直接接入。
- MCP 侧暂不支持文件上传与任务产物下载，产物只返回摘要。
- 任务结果按运行事件重建，默认保留 7 天（`AGENT_RUN_EVENT_RETENTION_DAYS`），清理后返回 `run_events_expired`。

### 验证

- 后端 `pytest` 通过（排除依赖本机 8787 服务的 `requires_live_server` 测试，共 737 项），前端 Vite 生产构建通过。
- PostgreSQL 集成测试与依赖本机服务的实机测试未在本次验证中运行。

## 1.0.2 (2026-12-19)

- 更新 Web/API 补丁版本标记至 `1.0.2`。

## 1.0.1 (2026-12-19)

### 依赖升级

- DeepAgents 从 `0.7.41` 升至 `0.7.53`，同步升级 LangGraph 至 `1.3.5` 及兼容的 LangChain、checkpoint 和 LangSmith 依赖。
- 更新生产依赖锁及 Web/API 版本标记至 `1.0.1`。部署时重新安装依赖或构建镜像并重启服务。

### 验证

- 使用生产依赖锁安装后，后端 pytest 通过，前端 Vite 生产构建通过。
- PostgreSQL 和外部服务集成测试未在本次本地验证中运行。

## 1.0.0 (2026-12-03)

### Web 与桌面业务链路统一

- Web 连接器中心新增按租户、用户、连接器管理的个人分配和 OAuth 凭据；个人授权与数字员工的连接器绑定分开控制。
- UniEmployee 桌面工作区通过 PKCE 登录、系统安全存储和本机 MCP 桥接器调用个人连接器。服务商 token 留在后端，服务端按每次调用检查租户、用户授权和工具策略。
- 新增独立的 `/mcp/agent` 入站 MCP 网关，向第三方客户端提供能力查询与执行；网关 token 与 Web/桌面登录会话分开签发、撤销。
- 加强桌面会话续期和租户隔离；OAuth 凭据仍可在过期后自动续期，撤销用户分配会立即阻止桌面端继续访问。
- 恢复并登记客户解决方案文档工具，移除文档模板中未经业务核实的 SLA、价格和联系方式。
- 更新业务说明：示例员工分为 6 个核心岗位与 2 个专项分析员工；明确 Web 员工运行时、桌面本机 Agent、个人连接器授权和第三方 MCP 网关的边界。

### 原生多平台 IM

- 支持飞书、钉钉、企业微信、微信 iLink、QQ、腾讯元宝、Telegram、Discord、华为小艺和 MQTT 原生通道；IM 消息进入 UniEmployee 会话、记忆、护栏与 Trace 链路。
- IM 频道支持凭据配置、员工绑定与连接探测；旧 Webhook provider 记录继续兼容。
- 原生 IM 通道凭据与 OAuth 凭据共用稳定的 `CONNECTOR_OAUTH_ENCRYPTION_KEY` 加密。

### 升级说明

- 应用启动时会自动创建或补齐连接器分配、个人 OAuth 会话、桌面登录会话及 MCP 网关 token 所需表结构；无需清库。已有员工连接器绑定不会自动转换为个人分配，管理员需在 Web 资源中心为成员明确授予桌面连接器访问。
- 启用个人 OAuth 连接器或原生 IM 通道前，配置长期稳定的 `CONNECTOR_OAUTH_ENCRYPTION_KEY`；连接器 OAuth 还需设置服务商登记一致的 `CONNECTOR_OAUTH_REDIRECT_URI`。GitHub、Slack 等需要 OAuth App 的预设还需由管理员提供自己的 OAuth App 配置。
- 反向代理部署 MCP 网关时设置可信的 `MCP_GATEWAY_PUBLIC_URL`；网关访问凭据需在管理界面单独签发，不与登录 JWT 混用。
- UniEmployee Web/API 版本标记升级为 `1.0.0`。桌面工作区包版本继续由其 Electron 发布脚本从桌面 release tag 注入。

### 验证

- 后端全量 pytest 通过；前端 Vite 生产构建通过。
- 桌面 `pnpm check`、React 工作区生产构建和 6 项连接器桥接测试通过；本机未安装 Helm，`pnpm check` 按项目脚本跳过 Helm 才会运行的 feature-sync 项。
- 未配置真实服务商 OAuth App 凭据；真实外部授权流程未在本机执行。原生 IM 未连接真实平台机器人凭据；完整 Electron 安装包未构建；本机无 Docker，依赖 Docker 的桌面浏览器环境未运行。

## 0.26.0 (2026-11-21)

### 新增：原生 IM 多平台接入

- 复用 Octop MIT 许可 `octop-gateway` 协议适配器，新增飞书、钉钉、企业微信、微信 iLink、QQ、腾讯元宝、Telegram、Discord、华为小艺和 MQTT 原生通道；接入方式可显式选原生或 Webhook。
- IM 频道页面新增平台凭据配置、员工绑定、连接状态和连接探测；消息桥接到 UniEmployee 会话，并支持收发附件。
- 原生平台凭据在 conversations 数据库中使用 Fernet 加密保存；升级前已有的非原生 provider 记录继续按 Webhook 接入。

### 升级说明

- 新增配置通道前设置稳定的 `CONNECTOR_OAUTH_ENCRYPTION_KEY`；变更该密钥前需迁移已保存的 OAuth 和 IM 加密数据。
- 安装新增的 `octop-gateway==1.0.3` 依赖并重启服务。平台机器人仍需在各自开发者后台开通相应消息权限。

## 0.25.0 (2026-11-21)

### 新增：OAuth MCP 连接器

- 支持 OAuth 2.0 Authorization Code + PKCE、OAuth metadata discovery、动态客户端注册及静态客户端配置。
- 新增“我的连接器”页面；凭据按租户、用户和连接器隔离加密保存，支持按需刷新与 401 重试。
- 增加 HTTPS/DNS 固定校验，避免 OAuth 服务地址解析到非公开网络；管理员可显式配置私网服务例外。

### 升级说明

- 启动时自动创建 OAuth 连接器数据表。启用前需设置稳定的 `CONNECTOR_OAUTH_ENCRYPTION_KEY` 和服务商登记一致的 `CONNECTOR_OAUTH_REDIRECT_URI`。
- 断开操作只移除 UniEmployee 本地凭据；如需撤销服务商侧授权，需在 OAuth 服务商处操作。

### 验证

- OAuth 模拟流程：3 项通过；MCP 装配与运行时回归：8 项通过；前端 Vite 构建通过。
- 本机按 CI 过滤规则运行的 SQLite 后端测试通过；PostgreSQL 集成测试未在本机运行。

## 0.24.1 (2026-11-20)

### 依赖升级与修复

- DeepAgents 从 0.7.29 升至 0.7.41，LangGraph 从 1.2.12 升至 1.2.24，并同步兼容的 LangChain 与 checkpoint 依赖。
- 将模型拒答作为独立错误呈现，避免归类成内部故障，也不向用户暴露模型服务商的异常详情。

### 升级说明

- 更新后端依赖并重启应用；无需重播种员工目录或修改员工配置。

### 验证

- 后端全量 pytest 通过；日期窗口回归用例改为固定时间，避免随运行日期漂移。
- 前端 Vite 生产构建通过。

## 0.24.0 (2026-10-29)

### 新增：市场信源采集与联通 PPT 生成

- 小察工作台新增 RSS 信源管理、清单导入预览、单源试抓、持续采集批次控制、原文版本与待核验资料页面；启动时恢复中断的采集任务。
- HRBP 新增中国联通风格 PPT 技能，可生成可编辑演示文稿并在会话中预览；支持会话文件卡片查看 PPT 预览。
- RAGFlow 检索服务不可用时返回明确状态，让对话继续使用其他可用资料。

### 升级说明

- 更新 Python 依赖并重启应用。市场信源相关表会在启动时幂等创建，无需清库；信源仍需管理员显式导入或配置后启用。
- PPT 导出依赖部署环境提供演示文稿生成运行时；未配置时技能按内容稿方式交付。

### 验证

- SQLite 后端 CI 套件：681 passed、1 skipped、42 deselected；新增市场信源与 PPT 定向测试：24 项通过。
- 前端 Vite 生产构建通过。全量本机测试中依赖正在运行的 8787 服务的浏览器/API 用例因本机账号状态不匹配失败；CI 过滤后的套件通过。

## 0.23.0 (2026-10-26)

### 新增：小察行业研究工作台

- 将小察升级为行业深度研究员，新增具身智能、AI 前沿观察、政策分析三类主题的证据工作台；支持观察分类、来源追溯、版本化细分研判与主题综合研判。
- 新增公开链接采集流水线，具备租户隔离、URL 去重、私网地址拦截、任务断点恢复和证据范围校验；失败时保留已完成步骤并可重试。
- 增加入站研究 MCP（需单独配置 token），并让日常市场简报先沉淀可复用观察、再提交人工审批发布。
- 启动时为旧库幂等补齐研究技能与工具；迁移保留管理员自定义人设、知识库和用户覆盖。

### 升级说明

- 重启后自动创建研究观察、研判和链接任务表，无需清库。新入口位于 `/app/market-intel`；市场研究 MCP 默认关闭，配置 `MARKET_RESEARCH_MCP_TOKEN` 后启用。
- 本地政策主题数据已保存在共享 PostgreSQL 中；代码升级不重置这些研究记录。

### 验证

- 后端：657 passed、1 skipped、42 deselected（排除依赖本机 8787 服务、外部网络与浏览器的用例）；市场研究、采集、目录迁移、自动化和 MCP 覆盖均通过。
- 前端 market-intel 数据逻辑测试：12 项通过；Vite 生产构建通过。
- 未过滤的全仓测试也命中当前运行的本机 8787 服务与真实 Bocha 搜索；本机登录状态/接口返回与测试默认账号不匹配，且 Bocha 搜索请求超时。这些依赖外部运行环境的用例未作为本次代码失败处理。

## 0.22.0 (2026-10-21)

### 新增：小网安全实操能力

- 为小网增加安全实操技能，支持 CTF、安全日志、脱敏与 AI 安全题；通过 OpenSandbox 执行附件分析，保存答案、证据和完整解题报告，并可导出会话记录。
- 比赛模式可配置赛事模型，运行时限制可用工具与数据源；新增模拟竞赛运行脚本。
- 小网既有故障、指标、容量和 SOP 能力保持可用；应用启动时幂等补齐安全技能和工具指派。

### 依赖升级

- Deep Agents 升级至 0.7.29，LangGraph 升级至 1.2.12，并同步兼容的 LangChain 依赖。
- 沙箱镜像增加 `pycryptodome`，供离线密码学分析使用。

### 升级说明

- 更新后端依赖并重启应用；使用安全实操前需启用并配置 OpenSandbox。安全代码执行不会回退到宿主机。
- 重新构建并部署 `uniemployee/sandbox:py312-data` 镜像，以提供新增的密码学依赖。
- 已有数据库通过启动时的 net-ops backfill 幂等补齐技能与工具指派；不会覆盖管理员自定义人设。

### 验证

- 定向安全实操、沙箱与流式错误测试通过；前端构建通过。
- PR CI 的 SQLite 后端测试、PostgreSQL 集成测试、前端构建全部通过。

## 0.21.6 (2026-10-08)

### 新增：Deep Agents 技能运行能力

- 升级 Deep Agents 至 0.7.23，支持同一会话内重载更新技能、主动固定技能，以及技能专属工具按需开放。
- 聊天页可为当前请求选择技能；客户画像和故障影响分析分别绑定本体专属工具，沿用员工授权、权限护栏和审批流程。
- 技能取消指派后回收对应 Store 文件；会话历史显示技能标签，不把内部规程正文当作用户消息展示。

### 升级说明

- 更新部署依赖并重启应用后生效；已有 PostgreSQL 数据无需清库或重播种。
- 已在对话中读取或固定的技能保留当时的内容快照；要使用新内容可重新读取或再次选择技能。

### 验证

- 后端全量测试：618 passed、41 skipped；前端构建通过。
- PR CI 的 SQLite 测试、PostgreSQL 集成测试、前端构建全部通过。

## 0.21.5 (2026-10-08)

### 测试基线：PostgreSQL 集成 CI 与测试分层

- CI 拆分为 SQLite 单元/服务测试、PostgreSQL 集成测试、前端构建三个独立 job；PG job 使用一次性 PostgreSQL 16 服务和 `codex_test_` 独立数据库
- 普通测试继续强制临时 SQLite；显式 PG 模式增加后端、数据库名前缀、主机、端口与凭据护栏，并拒绝收集集成目录外的测试
- 将依赖 8787、Playwright 和真实外部服务的用例明确分类，并从常规 CI 后端套件排除
- 新增 PostgreSQL 旧表迁移、事务回滚、并发幂等、租户过滤、真实 HMAC Webhook 重放，以及 LangGraph Checkpoint/Store 往返测试；无真实模型调用
- 增加 owner 授权黄金评测 JSONL 读取 fixture；无业务负责人标准答案时不运行或伪报业务正确率

### 验证

- SQLite 回归与测试分类检查：见 `docs/implementation/TEST_EVIDENCE.md`
- PostgreSQL 集成测试在本机未执行；由 PR CI 一次性 PostgreSQL 服务验证，不能替代生产启动/备份恢复演练

## 0.21.4 (2026-10-08)

### 安全增强：生产启动预检与演示资产门禁

- `.env` 在解析数据库目录和认证模块级配置前加载，启动预检先于数据库初始化、数据播种与资源回填
- 生产环境拒绝弱 JWT 密钥、SQLite / 默认 PostgreSQL 密码、非 Secure Cookie、未启用或未认证的宿主机回退沙箱，以及未限定数据集的 RAGFlow 密钥
- 检查 workspace 与日志目录可写性；启用中的事件自动化必须配置至少 32 字节 Webhook 密钥
- 汇总旧库 CRM 演示指派、本体 seed 数据和 workspace 模拟 CSV；检测到后停止启动并要求人工核对，不自动删除或迁移
- 对外 HTTPS、OIDC 本地登录策略、RAGFlow 数据来源及备份/恢复演练明确提示人工确认

### 升级说明

- `APP_ENV=production` 部署须配置 PostgreSQL 非默认密码、至少 32 字节随机 `JWT_SECRET`、`AUTH_COOKIE_SECURE=1`、`SANDBOX_ENABLED=1` 与 `SANDBOX_API_KEY`；配置 RAGFlow API key 时还须提供显式 `RAGFLOW_DATASET_IDS`。
- 若启用了事件自动化，任务密钥不足 32 字节将阻止生产启动；请先在管理页轮换密钥。
- 旧演示资产会生成明确报错，应用不代替管理员迁移或删除数据。

### 验证

- 启动预检、演示资产隔离、自动化凭据定向回归：60 项通过
- 后端全量测试：592 passed、40 skipped；前端 Vite 构建通过
- 未运行 PostgreSQL 启动/迁移/恢复演练：当前环境 Docker daemon 不可用，且未安装 `initdb` / `pg_ctl` / `psql`

## 0.21.3 (2026-10-08)

### 安全增强：自动化执行身份与租户隔离

- 自动化任务保存租户归属；管理接口按当前管理员租户列出、读取、更新、删除任务及执行记录
- 创建/启用任务校验运行身份为同租户有效用户，且被授权使用目标员工；每次触发重新校验账号和员工分配
- Agent 执行接收可信租户与用户授权上下文，并将管理员身份权限收敛为普通用户权限
- 执行记录保留租户、触发方与运行主体快照；旧数据库启动时幂等补列并迁移
- 审批记录新增 `decided_by`，持久记录实际作出批准/拒绝决定的用户
- Webhook HMAC 升级到 v2，将租户 ID 纳入签名，阻止同密钥/同事件标识跨租户复用

### 升级说明

- 启用中的任务必须把“运行身份”设为有效用户 ID，且该用户已获授权使用所选员工；无法解析为有效用户的旧 `default` / 无效身份会在触发时安全失败，请部署后核对并更新任务。
- 生产 Webhook 调用方需从 v1 迁移为 v2 签名，并在计算签名时加入任务租户 ID。
- 本项目当前没有租户生命周期表；此版本隔离自动化记录和执行上下文，不代表具备 SaaS 多租户认证或租户停用治理能力。

### 验证

- 自动化身份、租户隔离、审批决策人和旧表迁移定向测试：41 项通过
- 后端全量测试：573 passed、40 skipped；前端构建通过

## 0.21.2 (2026-10-08)

### 修复：自动化 Webhook 认证与密钥回显

- 生产事件 Webhook 改用 HMAC-SHA256，签名绑定请求方法、路径、时间戳、幂等键和原始请求体摘要；过期、篡改和替换幂等键的重放会被拒绝
- 生产启用的事件任务要求至少 32 字节密钥；开发环境保留旧请求体 `secret` 兼容
- 自动化管理 API 不再回传密钥；前端密码输入留空时保留已有密钥，提供密钥配置状态

### 验证

- `tests/test_automation_execution_routes.py` 与 `tests/test_automations.py`：30 项通过
- 后端全量测试：565 passed、40 skipped；前端 `npm run build` 通过

### 升级说明

- 生产事件 Webhook 调用方需迁移为 HMAC 签名；启用任务若密钥少于 32 字节，部署前需在管理页轮换并同步调用方。

## 0.21.1 (2026-10-02)

### 升级说明

- **DeepAgents 依赖升级至 0.7.21**：同步更新 LangChain / Google GenAI 适配器及 Pydantic 兼容版本；保留现有运行时配置，不启用新的可选文件系统能力

### 验证

- 后端 CI 测试、前端生产构建通过；DeepAgents 相关定向测试通过
- 完整本地测试中依赖运行服务的用例与升级前基线一致；其余测试通过

## 0.20.0 (2026-09-24)

### 新增：分析对话与产物工作区优化

- **HTML 看板纳入产物工作区**：对话内通过 `REPORT_HTML_START/END` 输出的完整 HTML 看板，在新生成时自动保存并登记为会话产物；打开历史对话时幂等补登记，保留原有对话内预览，并支持在产物工作区查看、下载和按现有权限共享
- **历史看板批量回填**：新增 `scripts/backfill_inline_reports.py`，可预览并批量归档历史对话里的助手看板内容；忽略工具消息，避免把技能模板或工具输出重复登记
- **小数工作台体验对齐**：定制分析对话复用通用工作台的历史会话侧栏、执行详情面板和标准宽度/全宽模式，同时保留数据源、模型、SQL 展示和表格问答能力

### 优化

- 产物工作区增加分页，每页显示 15 项
- 对话中已归档的 HTML 看板显示工作区入口；常规文件继续使用原有文件卡片
- `conversation_files` 增加 `artifact_type`，既有数据库启动时幂等迁移

### 验证

- `npx vite build` 通过；Python 文件语法编译通过；本地 `/health` 检查通过

## 0.19.1 (2026-09-20)

### 修复：资源中心模块全面梳理（#55–#61）

- **工具编辑死接口修复 + 审批策略即时生效**（#55）：`PUT /admin/tools/{id}` 此前前端无入口，且改 `needs_approval` 后员工的 `interrupt_on` 不同步（重编译仍读存量旧值，审批开关实际不生效）。现 `update_tool` 同步重算受影响员工并落库、按受影响列表失效编译缓存；前端工具卡片补编辑弹窗（ID/名称只读、描述 + 需审批开关），并明示"工具由代码注册，此处仅维护元信息与审批策略"
- **技能"内置"标签误标**（#56）：原判断 `v-if="it.dir"` 恒为真导致所有技能（含上传的自定义技能）都显示"内置"标签；改用后端 `is_custom` 字段区分内置/自定义
- **普通用户权限收窄**（#57）：技能"查看内容"按钮仅 admin 可见（原普通用户点击调管理接口必 403，误导为技能损坏）；`/api/catalog` 响应剥离 SOP 全文 `content`（内部流程文档仅管理员可见，id/名称/描述目录字段保留，管理员视角不变）
- **删除技能磁盘清理**（#58）：删除自定义技能同步清理 `skills-custom/{id}/` 目录（原仅软删 DB、目录永久残留，叠加同 ID 再上传的复活机制会产生幽灵内容）；带路径穿越防护，内置技能删除保护不变
- **前端反馈优化**（#59）：RAGFlow 数据集空态区分"接口报错 / 未配置 API KEY / 无数据集"三种情况并在编辑弹窗透出具体错误（原先一律显示"未返回数据集"）；技能查看弹窗"编辑"按钮仅对自定义技能显示；删除失败提示改读后端 `error` 字段
- **API 一致性**（#60）：`create_connector` 返回 `{"id":...}` 与其他 create 端点统一（原 `{"cid":...}`，无消费方）；`update_kb` 未传 `ragflow_dataset_id` 时保留原值（部分更新语义与 `update_employee` 对齐）；catalog 工具列表补透出 `source` 字段
- **自动 id 同秒覆盖修复**（#61）：`emp_/kb_/sop_/conn_` 四处自动生成 id 由纯秒级时间戳改为追加 `uuid.uuid4().hex[:6]` 后缀（与 orgs/users 既有模式一致），同秒连续创建不再因 `ON CONFLICT DO UPDATE` 静默互相覆盖

### 验证

- 新增回归测试：工具审批策略联动（interrupt_on 开关即时重算 / 未关联与软删员工隔离）、公开目录脱敏（SOP 全文剥离 + 目录保留）、技能删除磁盘清理 + 内置保护、自动 id 唯一性（员工连续创建 + SOP 路由抽查）
- 各 PR 对应测试子集全绿（41 + 29 + 30 项）；`npx vite build` 通过；环境性失败（登录/token/浏览器类，依赖运行中服务）均与 main 基线对比确认非本次引入

## 0.19.0 (2026-09-20)

### 平台护栏升级：analyst 全局配置管理收紧 + 工具能力策略统一 allow/deny

- **analyst 全局配置管理权限收紧到 admin**（#50）：术语 / SQL 示例 / 同义词 / KB 绑定 / 连接器绑定等全局配置操作一律 `Depends(auth.require_admin)` + 写 catalog 审计日志；`list_employee_connectors` 默认 `include_config=False` 不下发 MCP 密钥；前端 `analyst/kbs` 与 `analyst/connectors` 路由加 `requiresAdmin` 守卫，操作按钮按角色隐藏，连接器配置脱敏展示
- **工具能力策略升级为统一 allow/deny**（#51）：工具护栏从「单一白名单」升级为 `tool_allowlist` / `tool_denylist` / `mcp_default_deny` / `mcp_allowlist` 四字段（fnmatch 通配），MCP 默认拒绝、按 server 分组授权；本地工具 / 闭包工具 / MCP 工具统一过 `_guard_tool`；子代理编译传 `user_id` 避免绕过护栏；热改护栏配置触发全员工具缓存失效；前端 ToolCallsPage 新增 allow/deny/MCP 配置 UI

### 修复：报告新窗口会话隔离 + SSE 断流兜底

- **报告新窗口改受控壳页面**（#52）：此前 ReportViewer.vue 用 Blob URL 打开报告，新窗口脚本能通过 `window.opener` 回连主站 cookie/token；改走 `/report-viewer.html` 受控壳页面，主站 token / cookie 不会自动带到该页，壳页面读 localStorage 中报告 HTML 后注入 `<iframe sandbox="allow-scripts">`（不放 `allow-same-origin` 防 DOM 操作主站）
- **SSE 断流兜底 + 启动遗留 Trace 收口**（#53）：客户端断开 SSE 时服务端 `asyncio` 取消 `_stream_run` 生成器，此前 Trace 仍停留在 `running`、已流给浏览器的 token 不进 checkpoint，刷新后整段结果凭空消失。新增 `except asyncio.CancelledError` 分支：先 flush pending Trace + 调 `_persist_partial_response`（`asyncio.shield` 防一起被取消）把已流出 `bot_text` 追加为 AIMessage 写入 checkpoint + `finish_run(status='cancelled')`；启动时 `traces.finish_stale_running()` 把上次进程遗留的 `status='running'` Trace 收口为 `abandoned`，避免运维排障误判

### 验证

- 新增 `tests/test_analyst_permissions.py`（admin + 普通用户越权场景）、`tests/test_streaming_errors.py::test_cancelled_stream_marks_trace_and_persists_partial_answer`；扩展 `tests/test_guard.py` / `test_builtin_tools_guard.py` / `test_mcp_connectors.py` 覆盖 allow/deny 通配、MCP 默认拒绝 + 按 server 授权、子代理编译注入 user_id 场景
- 各 PR 对应测试子集全绿（197 + 29 + 26 项）；`npx vite build` 通过；服务端路由注册冒烟通过

## 0.18.0 (2026-09-19)

### 企业身份与租户安全

- **OIDC 单点登录**：新增通用授权码登录，覆盖 OpenID Connect Discovery、JWK 签名、issuer/audience/nonce/state 校验与 HTTP-only 平台会话。
- **外部身份绑定**：以不可变 `issuer + sub` 匹配用户，绝不按邮箱合并；IdP 用户组只能通过本地受控映射授权，原始角色声明不能直接提权。
- **紧急本地访问**：启用 SSO 后，只有种子紧急管理员保留本地密码登录能力。
- **租户授权上下文**：请求统一产出包含用户、租户、组织树和权限的 `AuthContext`，并注入 Agent 运行时配置。
- **运行数据租户隔离**：会话、附件入口、Trace 和审批持久化并校验 `tenant_id`；单企业存量数据会安全迁移到固定企业租户。
- **发布可靠性**：后端测试不再依赖预构建前端静态目录，CI 后端/前端任务可独立运行。

### 验证

- 新增 OIDC 身份绑定、SSO 会话、授权上下文与跨租户隔离测试。
- 后端测试集与前端生产构建均已在 CI 通过。

## 0.17.0 (2026-09-17)

### 重磅：小数升级数据分析师方法论 + 新员工小保析（保险经营分析）

- **分析师六步工作流**：小数从「数据库问数助手」升级为数据分析师——理解业务问题 → 获取数据 → 验证数据 → 分析 → 归因 → 生成结论 → 输出报告；persona 与 `data-analysis` 技能规程同步重写，输出强制区分事实/推断/建议，重要结论必须说明数据质量限制
- **数据验证工具落地**：新增 `sql_db_profile`（数据表画像：行数/字段非空率/数值范围/均值/分类 Top 值）与 `sql_db_quality_check`（SQL 或目标表质量检查：空结果/样本量/缺失/重复风险），方言感知的保守标识符引用，仅走表名白名单内对象
- **归因技能**：新增 `sql-root-cause-analysis` 技能（不依赖 run_python 的 SQL 归因规程：确认异常 → 维度下钻 → 贡献度拆解），老库由 `backfill_xiaoshu_skills` 幂等补绑
- **新员工小保析（insurance-analyst）**：第八个内置员工，保险经营分析数字员工（保费收入/赔付率/续保率/渠道贡献/机构异常识别），配 `insurance-operations-analysis` 技能；`scripts/generate_insurance_demo_data.py` 生成可复现演示数据集（workspace/data 不入库，脚本入库）
- **前端修复**：报告新窗口打开改 Blob URL（修复 `noopener` 返回 null 导致打开失败）；报告 HTML 提取增加可渲染性校验（避免误提取短片段）；AnalystView 去除与 ChatMessage 重复的报告渲染；ChatView 打开历史会话时加载对应员工信息

### 测试

- 新增 8 个用例：`sql_db_profile` 画像输出与空表名拒绝、`sql_db_quality_check` 通过/小样本告警/空结果拦截/表名直查，小保析种子能力校验；内置员工数断言更新为 8
- 相关用例全绿；vite build 通过（全量 pytest 失败清单与 main 基线一致，均为既有登录 401/429、playwright 环境失败）

## 0.16.0 (2026-09-15)

### 新增：企业业务本体深化阶段 1 第二项——多跳路径与场景查询

- **通用关系探索**：新增 `ontology_expand`（有限深度节点/边展开）与 `ontology_find_paths`（实体到实体/实体到类型的中文证据路径），工具层对深度、条数、关系类型和遍历预算做硬限制，避免把整张图谱塞进模型上下文
- **场景化查询**：新增 `ontology_customer_360`（客户跟踪人/联系人/项目/合同/订单/产品全景）与 `ontology_fault_impact`（基站覆盖片区/客户/VIP/维护人/回传链路）；分别默认授权 xiaoxiao 与 net-ops，资源中心可独立开关
- **底层加固**：关系查询补租户双向过滤，阻断跨租户实体 id 探测；实体解析支持名称与业务编号（如基站 BS-003）；路径文本按真实遍历方向输出，不再混淆 schema 边方向与查询方向；补齐 CRM 演示中已在使用的 `contact`、`sign`、`decide` schema，中文路径无需回退英文代码
- **管理端**：本体页新增「路径查询」视图，可选择起点、目标实体/目标类型与最大跳数，直接查看逐跳证据
- **技能接线**：customer-360 与 fault-impact-analysis 优先调用场景工具，需要追证时再回到通用一跳/路径查询

### 测试

- 新增多跳/场景测试：跨租户关系隔离、关系展开与过滤、实体/类型路径、客户 360、故障影响、场景工具授权与 tenant 绑定、catalog 工具回填
- 全量 pytest：新增用例全绿，失败清单与 main 基线一致（均为既有登录 401/429、playwright 类环境失败）

## 0.15.0 (2026-09-14)

### 新增：企业业务本体对话写回（ontology_write）——本体深化阶段 1 第一项

- **对话即录入**：新增闭包工具 `ontology_write`，员工可在对话中把用户明确陈述的业务事实写回企业本体（全企业共享），支持三种操作：
  - `create_entity` 新增实体（同名查重，已存在则提示走更新，不重复建）
  - `update_entity` 增量更新（props 按 key 浅合并不抹其他字段，区别于管理端整包覆盖）
  - `create_relation` 建立关系边（端点可用 id 或「类型+名称」指定，名称自动解析、歧义报错；复用既有 schema 两端类型校验；同类型重边幂等去重）
- **授权红线**：写回是独立工具授权，未在资源中心勾选的员工编译时根本不注入该工具（模型无法调用）；system prompt 的写回规程也按授权挂载。默认仅授权 xiaoxiao（客户事实）与 hrbp（员工事实），老库由 `backfill_ontology_tools()` 幂等补登记/补指派，其余内置员工不补
- **数据溯源 + 审计**：entities/relations 新增 `source`（seed/admin/chat/import）、`source_ref`（来源会话 id，取自运行时 thread_id）、`created_by`（操作人）三列，老库启动幂等 ALTER 补列、存量数据标 seed；每次写回写 catalog 审计日志（chat_create_entity/chat_update_entity/chat_create_relation，含 before/after 快照），幂等重边不重复审计
- 管理端既有 CRUD 的写入默认标 source=admin；资源中心工具列表自动出现「企业本体写回」开关，无需前端改动
- 招牌演示：对 HRBP 说「记一下，王工升职为信息化部副总监」→ 下一轮问「王工什么职位」，答案来自本体而非模型记忆

### 测试

- 新增 7 个用例：迁移幂等与 seed 溯源默认值、props 合并更新与溯源落标、名称解析（精确/模糊唯一/歧义/未命中）、关系写回去重、工具授权闸门、工具级全流程（新增→查重拒绝→合并更新→按名建边→schema 拒绝→审计齐全）、跨租户写回隔离
- 编译器接线冒烟：授权员工实际装配 ontology_write 且 system prompt 挂写回规程，未授权员工不注入

## 0.14.1 (2026-09-12)

### 新增：市场情报数字员工「小察」（market-intel）

- 第七个内置员工：值守式情报岗（区别于 biz-analyzer 内按需问答的 market-intelligence 技能），持续监测行业/竞品/政策 → HTML 在线看板输出
- 员工配置：composed/state 后端（看板走对话内 HTML 通道，无文件系统），intel-scouter 只读检索子代理（≥3 次检索委派采集），newsnow/playwright 连接器指派；老库经 `backfill_employees_if_missing` / `backfill_connectors` 幂等补种
- 三个技能（SKILL.md 播种进 Store，运行时 read_file）：
  - **market-daily-brief**：多源采集→筛选核实→每日简报看板（纯 CSS：预警横幅/头条/竞品卡墙/政策/建议关注/来源汇总，每条强制来源+日期标注）
  - **competitor-deep-dive**：竞品档案附录（声湃/光屿/极映）+ 联网核实 + 对标看板（对比总表/SWOT/ECharts 价格带图）
  - **market-alert-triage**：先核实后分级的 P0/P1/P2 预警简卡
- 看板统一走 `REPORT_HTML_START/END` 分隔符作为消息文本输出（复用小数报告通道），persona/规程写明禁落盘红线

### 新增：主聊天看板渲染

- ChatMessage 挂载现成 ReportViewer（iframe 沙箱 + 下载/新窗口，此前仅小数工作台渲染）
- ChatView 历史会话恢复补 `extractReport` 抽取，与流式行为一致

### 新增（V2）：自动值守闭环——定时简报 + 发布人工审批 + 预警事件触发

- **publish_briefing 发布审批工具**：tools.needs_approval=["approve","reject"] 派生 interrupt_on，发布前挂人工审批卡，批准前内容不外发；批准后归档 HTML 至 `workspace/data/<uid>/briefings/`（产物文件卡可下载），`MARKET_INTEL_PUBLISH_WEBHOOK` 可选外推
- streaming 产物文件探测加入 publish_briefing，归档即时出文件卡
- **值守任务模板**（`automations.backfill_seeds()`，幂等、默认停用、不覆盖管理员改动）：
  - `auto_seed_market_daily_brief`：工作日 08:30 cron 生成每日简报，无人值守不反问，收尾强制走发布审批
  - `auto_seed_market_alert_event`：外部系统 POST `/api/automations/events/market-signal`（payload 注入 {{payload}}）触发预警研判
- 技能规程补值守模式与发布审批流程；P0/P1 预警外发同走审批闸门
- ChatView 增加小察引导提示

### 测试

- 新增 market-intel 补种、publish_briefing 登记/审批派生/归档包装、值守种子任务幂等共 10 个用例；全量 pytest 失败清单与 0.14.0 基线一致

## 0.14.0 (2026-09-12)

### 新增：客户经理数字员工升级全生命周期经营 + 浙江联通×吉利汽车演示案例

- xiaoxiao（客户经理·解决方案顾问）从签前方案顾问升级为全生命周期客户经理：
  - 新技能 **customer-360**：知识库 → 业务本体 → CRM 三源汇总的客户画像，结论先行、标注来源、风险显性化
  - 新技能 **renewal-scan**：合同临期（≤30 天）/预警（≤90 天）/商机停滞（>14 天）扫描，基于 workspace/datasets 台账 execute 真实跑数
  - **enterprise-sales** 补「拜访后纪要」规程：口述纪要结构化落档 + 偏好写入跨会话记忆 + 升级红线
  - persona 重构：签前+签后双线、技能路由段、审批升级红线（投诉/折扣/赔偿/超 SLA 必须 create_ticket 人工审批）
  - 工具追加 create_ticket 与业务本体关系查询；本体演示数据启动自动播种（`ontology.seed_crm_demo_if_empty`：吉利/零跑客户、联系人、合同、商机、产品及 sign/include/decide/maintain/correspond_to 关系边）

### 修复：create_ticket 工单审批在全新库不生效

- 运行时 interrupt_on 由工具表 needs_approval 自动推导（`_build_interrupt_on`），历史种子把 create_ticket 记为 NULL → 全新库中轻量工单审批不出审批卡
- 种子补默认策略 `["approve","reject"]`；新增 `backfill_ticket_approval()` 启动幂等补老库（不覆盖管理员自定义策略）

### 新增：数字员工产物文件可下载/预览

- 新增 `GET /api/workspace/file`：以 workspace/data 为受控根，路径归一（相对//data/ 虚拟路径/绝对路径）+ resolve 防穿越 + uid 目录用户隔离
- SSE 流内 `_WorkspaceFileWatcher` 快照-对比探测产物（write_file/execute/edit_file/run_python 后），推 file 事件并落库 conversation_files（含归属轮次 turn_no，同回合单文件去重）
- 前端 FileCard 文件卡片（下载 + 文本预览）：实时挂在生成它的回答下方，历史会话按轮次恢复；此前产物只以文本路径出现，服务器文件系统外无法获取

### 新增：演示物料（examples/demo-geely/）

- `generate_xiaoxiao_data.py` 换为浙江联通×吉利汽车背景（零跑汽车对照），产品名对齐联通政企产品线，内嵌四条可扫描故事线
- 演示手册六场景 + 按数字员工绑定的话术速查卡；场景 6「本体价值 A/B」真机实测——无本体=台账推断且自承无法回答，有本体=correspond_to 关系路径直达
- CRM mock 追加吉利/零跑客户与订单（保留原演示数据）

### 修复：首页员工卡片按定制型/编排型分流

- 首页卡片写死 chat 路由，点击定制型员工（xiaoshu）进入编排型聊天页；改用 `routeNameForEmployee` 分流，并补齐 ChatView `?emp=` 预选

### 其他

- gen_solution.js：docx 全局模块回退解析（修复无法独立运行）、方案优势/售后模板改政企服务风格
- seeds 知识库绑定修正：`自研产品Wiki` → 实际存在的 `浙江联通自研产品Wiki`
- customer-360 本体环节改用英文类型代码；ontology_tools 文档补 contact 类型与 sign/decide 动词
- agent 编译缓存特性记档：get_agent 结果不随配置热更新，资源中心改工具/persona 需重启服务

### 验证

- 新增 tests/test_xiaoxiao_extension.py（5 项）与 tests/test_workspace_files.py（6 项）全部通过；全量 pytest 回归失败集与 main 基线一致（33 项存量环境问题，零新增）
- E2E 实测（deepseek-v4-flash + 真实 PG/RAGFlow/CRM）：客户 360 / 续约扫描 / 投诉审批闭环（工单 T0912102010、T0912103003）/ 方案 Word（下载 200、穿越 403）/ 拜访纪要 / 本体 A/B 全部通过
- 前端 vite build 通过

## 0.13.2 (2026-09-10)

### 新增：Playwright MCP 浏览器自动化连接器

- 接入官方 `@playwright/mcp`（npx 型 stdio MCP 连接器），为数字员工提供 24 个浏览器操作工具：`browser_navigate` / `browser_navigate_back` / `browser_click` / `browser_type` / `browser_fill_form` / `browser_snapshot`（无障碍树）/ `browser_take_screenshot` / `browser_find` / `browser_evaluate` / `browser_network_requests` / `browser_file_upload` 等。员工可操作无开放 API 的老旧政务/运维系统、采集网页信息、自动化填报查询。
- 连接器默认以 `--headless --isolated`（无头 + 内存态 profile，不落盘）启动，`cwd=/tmp` 避免项目根 .env 污染 stdio 通道；与其他 MCP 连接器一致，初始化失败自动降级不拖垮服务，`MCP_DISABLED=1` 可整体跳过。
- 首批发给 net-ops（小网·算网运营专家），用于老旧运维系统操作与网页信息采集；其他员工默认不指派，管理员在资源中心按需授权（复用现有 MCP 工具护栏白名单裁剪体系）。
- 老库由 `backfill_connectors()` 幂等补齐连接器登记与指派，无需清库。

### 验证

- 连接器配置结构校验通过；`test_catalog.py` 9 项全部通过，无新增回归
- MCP 实连验证：成功拉起 Playwright MCP 并返回 24 个工具
- 端到端 demo：打开中国政府网 → 页面快照抓到完整无障碍树（导航栏/搜索框/链接列表，含 ref 编号）→ 截图 450KB 真实页面 → `browser_find` 搜索"国务院"命中 11 处
- 数据库确认：`playwright -> net-ops` 连接器授权已通过 backfill 写入 catalog 库

## 0.13.1 (2026-09-09)

### 修复：数据分析 SQL 只读校验从字符串级升级为 AST 级

- **历史漏洞**：`analyst/datasource/manager.py::execute_query` 用 `startswith` 关键词判断 SQL 是否只读，存在多条绕过路径——`/* comment */ DROP TABLE x` 注释前缀绕过、`SELECT ... ; DROP TABLE x` 多语句（stacked queries）、`WITH x AS (DELETE ...) SELECT` CTE 改写 DML、`SELECT ... INTO new_tbl` 建表、`SELECT pg_terminate_backend(pid)` 危险函数调用，均能逃逸只读约束。`analyst.py::preview_table_data` 用 `f"SELECT * FROM {table_name}"` 直接拼字符串，`table_name` 来自 URL 路径参数，等价 SQL 注入通道（`customers; DROP TABLE orders`、`information_schema.tables` 均可注入）。

- **修复策略（纵深防御三道闸）**：
  1. AST 校验：引入 `sqlglot==26.29.0` 按数据源方言解析 SQL，多语句拒绝、根节点必须是 SELECT、CTE 体只允许 SELECT、SELECT INTO 拒绝、危险函数黑名单（pg_terminate_backend / pg_sleep / load_file / sleep / benchmark / sys_exec / xp_cmdshell 等）。解析失败 fail-closed。
  2. 行数硬上限：服务端 `fetchmany(min(limit, _QUERY_MAX_ROWS))` 取代 `fetchall`，杜绝全表载入内存；用户 limit 与全局 `ANALYST_QUERY_MAX_ROWS`（默认 1000）取较小者，SQL 字符串追加 LIMIT 仅作 DB 端兜底。
  3. 服务端超时：PG `SET LOCAL statement_timeout` / MySQL `SET SESSION MAX_EXECUTION_TIME`，可通过 `ANALYST_QUERY_TIMEOUT_SEC`（默认 30s）环境变量覆盖；其他方言退化到 SQLAlchemy `execution_options(timeout=)` 客户端 cancel；失败不阻断（仅日志）。

- **表预览路由注入修复**：新增 `is_table_readable(ds_id, table_name)` 严格白名单（先字符级防注入字符，再 inspector.get_table_names / get_view_names 校验真实存在），不存在即 404；新增 `quote_table_identifier` 用方言 `identifier_preparer.quote_identifier` 引用标识符拼 SQL。两道闸配合等价参数化但支持 identifier 绑定（SQLAlchemy 的 `text(":tbl")` 不支持 identifier 绑定）。

### 验证

- 新增 40 个单元测试覆盖关键绕过路径：多语句拒绝、CTE 改写 DML 拒绝、SELECT INTO 拒绝、危险函数拒绝（pg_terminate_backend / sleep / load_file / benchmark）、注释前缀 DROP 拒绝、SQL 语法错误 fail-closed、fetchmany 全局行数硬上限、is_table_readable 拒 8 类注入字符串（`; DROP` / `WHERE 1=1` / `--` / `/* */` / information_schema / `' OR '1'='1` / UNION 等）
- analyst 全套 193 个测试通过；其他模块未回归（isolation/security/assignment/browser 失败在 main 上同存，与本次无关）
- 前端构建通过

## 0.13.0 (2026-09-09)

### 重磅变更：net-ops 试点接入 OpenSandbox 沙箱执行环境 + 平台首页视觉与导航重构

- **代码执行与文件操作从宿主机直接 subprocess 迁移到 OpenSandbox 沙箱容器**：net-ops（小网·算网运营专家）的 `execute` / 文件工具不再在 app 宿主机直接执行，而是按会话（thread_id）路由到专属沙箱容器（OpenSandbox server 起 docker 容器，TTL 30 分钟空闲回收，重启可重连）。每个会话一个沙箱、容器间互不影响；**沙箱不可用时明确报错，不回退宿主机执行**（避免安全机制失效）。`SANDBOX_ENABLED=1` 全局开关；未置 1 时回退 LocalShellBackend（开发/测试/未部署 server 环境零行为变化）。

- **数据布局重构以支持多租户隔离**：用户上传与生成文件从 `workspace/data/uploads/<uid>/<conv>/` 调整为 `workspace/data/<uid>/uploads/<conv>/`，沙箱内 hostPath 挂载按 `<uid>` subPath 限定本用户目录可见性（沙箱内 `ls /data` 看不到其他用户）；共享数据集（算网运营 CSV 等）迁到 `workspace/datasets/`，沙箱内只读挂载到 `/datasets/`。net-ops persona 与 3 个 SKILL.md（fault-impact-analysis / ops-metrics-analysis / resource-capacity-analysis）数据集路径从裸文件名改为 `/datasets/...`。

- **侧边栏栏目重构与平台首页视觉升级**：IM 频道从主导航移入「系统设置」子菜单（admin 可见）；栏目顺序调整——员工管理上移至第三位、会话历史下移至系统设置前；n-menu 改为受控展开（`v-model:expanded-keys`），切到非系统设置栏目时自动收起父项，修复"系统设置展开后不收起"问题。平台首页 hero 区改蓝青渐变背景 + 装饰光斑 + 顶部 badge + 用户名金色渐变；统计卡片加左侧色条 + hover 上浮；快捷入口独立成 section + 投影增强；数字员工卡片 hover 上浮 + 状态点脉冲动画。同时修复 `HomeView.startChat` 未区分 `kind=custom` 的问题——点击 xiaoshu 现在正确跳转 analyst 工作台而非老 chat 路由。

### 新增

- **沙箱镜像构建文件**：`sandbox/image/Dockerfile` 基于 `python:3.12-slim` 预装 pandas / numpy / duckdb / matplotlib / openpyxl / python-docx / pyarrow / seaborn，与宿主 LocalShellBackend 数据分析栈能力对齐；不覆盖 entrypoint（保留 OpenSandbox SDK 默认 `tail -f /dev/null`，避免健康检查失败）

- **`run_python` 工具双路径执行**：沙箱模式下代码写入沙箱 `/tmp/_run_<rand>.py` → `cd /data && python3 ...` 执行；非沙箱模式保持原宿主机 subprocess 路径。三道护栏（20000 字符代码上限 / 6000 字符输出上限 / 120s 超时）始终生效

- **`backfill_sandbox_backend()` + `backfill_workspace_paths()` 启动钩子**：前者幂等把 net-ops 的 backend 字段对齐为 sandbox 并按特征句同步 persona 路径（管理员改过的 persona 不覆盖）；后者 best-effort 迁移老 uploads 目录结构与 netops CSV 到 datasets/（不删源、不阻断启动）

### 修复

- **DuckDB 文件位置规范化**：用户级 `uploaded_tables.duckdb` 从 uploads 子目录提到用户目录根下，沙箱内只读访问 uploads 时不必暴露 duckdb 文件（pandas 不需要，sql 工具走宿主侧 duckdb）

- **附件路径校验**：`validate_attachment_path` 与 fileqa `virtual_to_real` 同步新路径前缀 `/data/<uid>/uploads/`，防止路径伪造/穿越

- **菜单展开状态失控**：n-menu 默认 uncontrolled 模式下父项展开独立于选中项，系统设置展开后切到其他栏目不收起；改为 `v-model:expanded-keys` 受控，`onMenuSelect` 中判断非系统设置范围内栏目时清空 expandedKeys 触发自动收起

- **xiaoshu 入口跳错路由**：`HomeView.startChat` 此前对所有员工统一 push 到 chat 路由，xiaoshu（kind=custom）本应走 analyst 工作台；改为按 `emp.kind === 'custom'` 分流，后端 `/employees` 已返回 kind 字段无需改后端

### 验证

- pytest 全量回归通过（含 sandbox_mgr 14 项 + 新增 paths 迁移钩子单测）；未启用 SANDBOX_ENABLED 时 net-ops / biz-analyzer / xiaoshu 行为零变化
- 前端 `npx vite build` 通过；本次 UI 改动纯样式 + 路由分流，未触碰后端/数据迁移

### 已知限制

- 本版仅 net-ops 试点接入沙箱；xiaoshu / xiaoxiao / biz-analyzer 仍是 local_shell，后续独立 PR 铺开
- 真实沙箱联通需 OpenSandbox server 与 `sandbox/image/Dockerfile` 构建后的镜像，并配置 `[storage] allowed_host_paths` 放行 `SANDBOX_HOST_DATA` / `SANDBOX_HOST_DATASETS` 两个宿主机路径前缀
- 预热池、egress FQDN 白名单、生产 api_key 强制、孤儿沙箱清扫为二期优化项

***

## 0.12.0 (2026-09-09)

### 重磅变更：多模型可选 + 数据分析数据源权限体系（私有隔离 / 公共共享）

- **对话模型不再写死**：模型此前由员工 yaml 的 `${MODEL_NAME}` 环境变量唯一确定，对话页不可见也不可选。本版新增「模型管理」模块并打通全链路选择：**管理端配置多模型（含默认模型）→ 对话工作台/数据分析工作台顶栏下拉选择 → 请求体携带 → 会话级绑定 → 运行时按模型编译独立 agent（缓存键隔离）**。优先级：请求体 model > 会话绑定 model > 员工默认配置

- **数据分析数据源从「无鉴权全局共享」升级为「登录 + 私有隔离 + 公共共享」**：此前 `/api/analyst/*` 接口未登录即可访问，数据源详情接口会返回解密后的数据库明文密码，且所有用户共享全部数据源（owner_id 写入链路断裂形同虚设）。本版按「使用/管理」两级权限重构整个数据源权限体系

### 新增

- **模型管理（admin）**：catalog 库新增 `ai_models` 表（OpenAI 兼容协议，存供应商/base_url/加密 api_key），「系统设置 → 模型管理」页面 CRUD + 设默认模型；首次启动自动播种默认模型（读取 `.env` 的 `OPENAI_API_KEY`）；`GET /api/ai-models` 普通用户可访问（仅 LLM 类型，不含 api_key）；`resolve_runtime_model` 运行时按 DB 配置解析

- **对话页模型选择**：ChatView / AnalystView 顶栏模型下拉框（默认显示当前生效模型），切换员工重置默认、打开历史会话恢复绑定模型；`conversations` 表加 `model` 列（首条消息绑定，后续消息回退使用）；`runtime.get_agent(model_override)` 按 `\|m:{model}` 追加缓存键，不同模型编译独立 agent 互不污染

- **数据源私有隔离**：普通用户仅可见/可用**自己创建**的数据源；`owner_id` 修复为记录当前登录用户；创建/更新/删除/写标注全部加归属校验，越权统一 404 不暴露资源存在性

- **公共数据源（is_public）**：`datasources` 表加 `is_public` 列，迁移时把存量数据源统一标记为公共（保留升级前共享行为）；公共源对全员开放**使用**（下拉可选、问数连库、表结构/预览/标注只读），但**管理**（编辑配置/删除/改公共标记/写标注）仍限 owner 与管理员；`is_public` 仅管理员可设置，普通用户提交强制归零；前端列表显示「公共」徽标 + 管理员快捷开关，非可管理数据源显示「只读」并禁用编辑/删除/标注输入

- **运行时纵深校验**：streaming 注入数据源前做归属校验（越权不注入）；sql 工具层新增用户上下文 contextvar 二次校验，伪造 ds_id 绕过前端也会被拦截并记日志

### 修复

- **数据分析「数据源不存在」**：前端回传 JSON 格式 `{"kind":"database","id":"ds:ds_xxx"}` 时 `parse_data_source` 未剥 `ds:/kb:/conn:` 前缀，导致注入双前缀 ID 查库必然失败（此前表现为数字员工提示"数据源失效需重新选择"，实际数据源一直在库中）；同时 `_resolve_datasource_id` 改为会话注入（用户 UI 选择）优先于 LLM 传值，防止 LLM 从历史消息捞到陈旧/已删除数据源 ID 覆盖当前选择

- **数据源接口鉴权缺失**：`/api/analyst` 整组路由补登录依赖（未登录从 200 → 401）；详情接口不再返回明文密码（脱敏 `***`，编辑保存时后端回填原密码，测试连接密码回填仅限可管理者）

- **审计日志页贴边**：`.audit-page` 缺 padding 导致内容顶格，补齐与系统设置其他页一致的边距规范（18px 28px 24px）+ 自身滚动

### 验证

- analyst 专项 153 项 + 核心 80 项测试全通过；未登录访问 analyst 接口全部 401；跨用户脚本实测私有隔离/公共源可见性/只读约束；前端构建通过

***

## 0.10.0 (2026-09-04)

### 重磅变更：数字员工从「被动问答」升级为「主动执行」——自动化任务平台

- **补上机器触发这半边**：平台此前所有对话 run 均由人发消息发起，定时简报、到期提醒、预警维系这类高价值场景天然无法覆盖。本版新增「自动化任务」子系统：**定时（cron）/ 事件（webhook）两类触发源 → 自动起 run → 结果落会话（可选推送外部 IM）**，数字员工开始具备"到点主动干活、事件来了自动响应"的产品形态

- **执行链路完全复用对话运行时**：自动 run 与人工对话走同一条 `_stream_run` 链路——敏感词护栏、工具调用护栏、长期记忆、Trace 全链路可观测、审批中断全部生效；每次触发的结果都是一条完整会话，在会话历史中可见、可回溯、可继续追问，而非黑盒日志

- **三大典型场景开箱即用**：

  - 每日经营简报——`0 9 * * 1-5` 定时让 xiaoshu 拉数出简报，结果推送到 IM 频道

  - 合同/到期提醒——定时扫描本体数据，到期前自动生成维系建议

  - 事件驱动处理——CRM 退款、监控告警等外部系统 webhook 一发，客服/运维员工立即产出处理方案（如需外发可接审批）

### 新增

- **定时任务（cron）**：`automations` 表 + 调度器随应用 lifespan 启动（30s 扫描周期）；`next_fire_at` CAS 抢占保证多实例/慢执行重入时同一触发点只执行一次；停机期间错过的触发点只补跑一次，不追历史风暴；`AUTOMATIONS_DISABLED=1` 可关闭

- **事件触发（webhook）**：`POST /api/automations/events/{event_key}` 即时触发所有监听该事件的任务；任务级 secret 鉴权（未配置则放行）；事件数据 JSON 自动注入指令模板 `{{payload}}` 占位符（无占位符时附加尾部），`{{now}}` 注入当前时间；同步返回每个任务的执行结果（会话 ID + 完整回复）

- **前端「自动任务」管理页**（admin，侧边栏）：任务列表（触发方式/员工/指令/上次运行状态与次数/失败原因提示）、启停开关、新建编辑弹窗（cron 快捷模板、事件调用地址展示、员工/频道下拉）、「立即运行」手动验收并直接查看 agent 回复

- **结果推送**：任务可绑定 IM 频道，执行结果经频道 `outbound_webhook` 推送到企业微信/飞书等外部 IM；不绑定则静默落会话历史

- **零新增依赖的 cron 解析器**：自实现 5 字段解析（支持 `*` `,` `-` `/`、`7=周日`、日/周同时受限取并集的标准语义），创建/编辑时校验表达式合法性并预排 `next_fire_at`

- **回归测试 tests/test\_automations.py（19 条全通过）**：cron 匹配/next\_fire 计算/非法表达式/CAS 抢占防重/CRUD/启停重排期/模板渲染

### 修复

- traces 聚合 SQL 的 PostgreSQL 方言 bug：`SUM(etype='llm')` 布尔求和写法在 PG 报 `function sum(boolean) does not exist`，导致每次 run 的 llm\_calls/tool\_calls 统计回写失败、trace 卡在 running；改为 `SUM(CASE WHEN ... THEN 1 ELSE 0 END)`（SQLite/PG 双方言兼容）

***

## 0.9.0 (2026-09-01)

### 重磅变更：新增「浙江联通售前客服」，移除旧演示客服 xiaosu

- **新员工 unicom-presale（小联·浙江联通售前客服）**：售前咨询人设（资费/政策/流程必须先 kb\_search 检索、禁止编造），绑定 RAGFlow「浙江联通业务知识库」，工具 kb\_search + create\_ticket

- **新技能 unicom-presale-faq**：浙江联通售前咨询规程（定位主题 → 检索 → 引用来源 → 给下一步建议）

- **RAGFlow「浙江联通业务知识库」**：联网搜集整理的 11 个知识文档（5G 套餐、融合宽带、互联网卡、特色套餐、携号转网、合约变更、靓号、销户异地、话费积分、政企业务、增值国际业务），101 chunks，配套幂等灌入脚本 `scripts/seed_zj_unicom.py`

- **移除 xiaosu（旧演示客服）**：员工 yaml、product-faq / complaint-handling 技能、sop\_complaint 种子及 catalog 记录全部清理，历史会话数据保留；依赖真实种子员工的测试改用 unicom-presale

### 变更

- 调试端点（/api/debug/memory、runtime.dump\_store）默认员工从 xiaosu 改为 unicom-presale

- CONNECTOR\_ASSIGN 中 crm 连接器指派移除 xiaosu；本体工具 backfill 名单加入 unicom-presale

***

## 0.8.0 (2026-08-30)

### 重磅变更：net-ops 从「单技能」升级为「算网运营专家」四能力架构

- **net-ops 人设与能力完整升级**：角色改为「算网运营专家」，backend=local\_shell，4 项核心技能 + 3 条算网专用 SOP 绑定；内置员工保持 6 个，但小网已从 1 个技能 → 4 技能满配

  - **故障影响分析**：告警关联（netops\_alerts.csv 按基站/时间窗/严重度统计）+ 本体多跳（基站 → cover 片区 → 客户 → 筛 VIP → 装维责任人 → 联系方式）

  - **运营指标分析**：趋势/环比/同比 + SLA 达标判定 + 异常日定位与告警归因（联动网元表定位具体故障场景）

  - **资源容量分析**：算力 / 网络 / IDC 三类台账跑数 + 80% 预警/90% 紧急扩容阈值 + 目标 70% 扩容缺口公式 + 本体 deploy\_in/backhaul 归属查询

  - **SOP 路由与执行**：按场景路由到 cutover/emergency/escalation → 刚性步骤逐条执行 → create\_ticket 登记工单 → /memories/ 沉淀处置经验

### 新增

- **三条算网 SOP 制度（catalog seeds + Store 接入）**：

  - sop\_netops\_emergency 算网应急预案启动（5 步：影响面判定 → 分级 → 通知链 → VIP 保障 → 工单登记）

  - sop\_netops\_cutover 网络割接操作规范（6 步：申请 → 影响评估 → 00:00-06:00 时间窗刚性 → 超 90 分钟强制回退 → 执行监控 → 完工）

  - sop\_netops\_escalation 重大故障升级上报（5 步：P1 判定 → 15 分钟到值班长、30 分钟首次升级 → 升级链路 → 工单 → 跟进）

- **老库幂等升级 backfill\_netops\_upgrade()**：三路径互不干扰——SOP 按 slug 幂等补缺；员工-技能/员工-SOP 绑定按 emp\_id+skill\_id(sop\_id) 幂等补缺；persona/description 仅在"管理员未改动"的情况下才覆盖升级，保护自定义修改

- **本体扩展：算网资源域**：新增实体类型 机房(datacenter)/算力节点(compute\_node)/传输链路(link)，关系类型 部署于(deploy\_in)/回传链路(backhaul)；种子播种 2 机房、4 算力节点、3 传输链路 + 4 条 deploy\_in + 4 条 backhaul 关系，与本体已有基站/片区可直接组合多跳查询；函数 `seed_netops_resources_if_empty()` 幂等

- **三份算网演示数据集 + 生成脚本**（scripts/generate\_netops\_data.py，固定随机种子可复现）：

  - netops\_alerts.csv：378 条告警（90 天），P1-P4 四档，埋三条故事线：城东 8/8-8/10 连续 P1 板卡故障、高新 2 号站近 30 天 P2 传输故障频发、周末突发故障

  - netops\_kpi.csv：181 天 × 3 片区的接通率/掉线率/SLA/满意度，KPI 与城东大障日同步跌落

  - netops\_resources.csv：12 条三类资源台账，GPU 训练节点 92.2% + 高新-下沙光缆 87.0% 命中预警

- **专项回归测试 tests/test\_netops\_expert.py（10 条全通过）**：覆盖数据结构/故事线/yaml/触发条件/SOP 播种/backfill 双路径（空库/老库）/本体幂等；pytest 夹具 `tmp_db` 保证 SQLite 不碰真实数据

- **E2E 手动验证脚本 scripts/verify\_netops\_e2e.py**：4 个典型问题 HTTP API 直跑（登录→改密→会话→SSE 流），自动核对工具调用与回答要点，便于改动后的冒烟

### 优化

- README 与 .env.example 中 APP\_VERSION 示例值从历史遗留的 0.4.0/0.6.0 统一追平到 0.8.0

***

## 0.5.0 (2026-08-27)

### 新增

- **MCP 连接器支持 HTTP transport**（#12）：连接器配置 `transport: "http"`（或 `streamable-http` / `streamable_http`）归一化为 Streamable HTTP 接入，url 原样透传；资源中心可直接接入远程 HTTP 型 MCP server（如 scrapling），无需本地子进程。stdio 行为不变

- **网络运营数字员工「小网」**（#10）：内置员工增至 6 个，网络运营专家岗位打样——故障影响分析技能（基站退服 → 覆盖片区 → 受影响客户 → 筛 VIP → 装维责任人 → 登记工单），完整展示企业本体多跳关系查询能力

- **本体扩展：网络运营领域**（#10）：新增实体类型 基站(station) / 片区(area)，关系类型 覆盖(cover) / 维护(maintain) / 居住于(located\_in)；网络运营演示数据「星联通信」（1 组织 / 4 员工 / 4 基站 / 3 片区 / 5 客户），含退服基站 BS-003 场景

- **本体老库平滑升级**（#10）：`backfill_schema_types()` 幂等补齐新增预置类型；`backfill_employees_if_missing()` 幂等补种新内置员工（含技能/工具/授权），已有库无需清库重建

- **本体关系图谱**（#7）：本体页新增「关系图谱」tab，echarts 力导向布局——实体为节点、关系为连线，按实体类型着色 + 图例过滤、连线显示中文关系名、节点大小随关联数变化、悬停高亮邻接、点击节点打开详情、可拖拽/缩放/重新布局

### 优化

- 本体全面中文化显示（#6）：业务关系表格、实体详情、类型定义、下拉选择等处统一显示类型中文名（悬停保留 code），未定义中文名时回退 code

- 类型定义支持编辑保存（#7）：修复编辑弹窗只调创建接口（POST）导致"code 已存在"报错的 bug，编辑走 PUT

### 修复

- 表格 render 函数内按钮改用真实组件对象渲染（#9）：修复本体页操作列按钮无手型光标、无样式、间距挤的问题；编辑/删除按钮配色与间距同会话历史页风格统一（编辑主题蓝、删除红色）

- 类型系统放开预置类型只读限制（#8）：预置实体/关系类型可编辑与软删除（code 仍不可改），配合演示数据场景灵活调整

- 中文 README 移除残留的英文简介段落，双语同步 net-ops 员工信息（#11）

***

## 0.4.0 (2026-08-27)

### 重磅变更：数据库迁移 PostgreSQL

- **存储后端由 SQLite 整体切换为 PostgreSQL**（#3）：面向多用户并发与网络访问的企业共享部署场景，SQLite 单写锁不再适用

- 新增 `app/db.py` 双方言数据访问层：psycopg 连接池 + SQL 方言翻译（`INSERT OR IGNORE→ON CONFLICT`、`AUTOINCREMENT→IDENTITY`、`?→%s`），业务代码保持统一写法；`DB_BACKEND=sqlite` 分支仅测试夹具使用

- checkpointer / store 切换为官方 `langgraph-checkpoint-postgres`（`AsyncPostgresSaver` / `AsyncPostgresStore`），`streaming.py` 启动恢复兼容 PG 表结构

- catalog / conversations / traces / approvals / ontology 全部接入访问层；修复 users 主键秒级时间戳碰撞问题

- `docker-compose.yml` 新增 `db` 服务（postgres:16-alpine，首启自动建 7 个业务库）；新增 `scripts/init_postgres.sql` 与幂等建库脚本 `scripts/init_postgres.sh`（支持 `--host/--port/--prefix`）

- `backup.sh` 改用 `pg_dump`（支持 `PGBIN` 指定路径）；requirements 增补 psycopg / checkpoint-postgres

- **升级注意**：`DB_BACKEND=postgres` + `POSTGRES_*` 环境变量必填（见 `.env.example`），存量 SQLite 数据需自行迁入

### 新增

- 运行评估功能：每条回答 👍/👎 反馈（含点踩原因浮层），管理员评估仪表盘（指标卡片 + 日趋势 + Top 工具 + 反馈明细，`AdminEvaluation.vue`）；SSE 新增 `message_end` 事件携带反馈关联 ID

- 对话附件上传：`/api/conversations/{id}/attachments`（单文件 20MB 限制），附件路径注入消息文本，前端输入栏支持附件选择与消息内附件标签

- 运行 / 工具错误在对话页可见化，用户不再只看到静默失败

- 前端聊天视图组件化：ChatView 拆分为 InputBar / ChatMessage / PipelineSidebar / ConversationSidebar / ReasonPopover

- 开源就绪：CI（后端 pytest + 前端构建）、issue 模板、PR 模板、CODE\_OF\_CONDUCT / SECURITY / CONTRIBUTING 社区文件

- 英文 README（`README.en.md`），中英双语切换；LICENSE 修复为标准 MIT 全文，GitHub 正确识别

### 修复

- 过滤 `content` 内联思考标签，防止污染会话标题生成与历史消息展示（#2）

- 恢复消息评价按钮——聊天视图组件拆分时遗漏了 `message_end` 事件处理导致 `run_id` 为空

- 可靠性修复：文档工具数据按用户隔离、trace 写入失败可观测（不再静默吞错）、退款审批双路径补充测试

- 修复全新环境启动与退款审批路径的 bug（开源前回归）

***

## 0.3.1 (2026-08-04)

### 新增

- 技能动态 Store 同步：新增 `runtime.sync_skills_to_store()`，`get_agent()` 编译前会把当前员工技能内容接入 Store

- 新增 `PUT /admin/skills/{skill_id}/content` 接口：直接保存自定义技能 SKILL.md 内容

- 技能 zip 上传/内容变更后只刷新 Store，不再触发 agent 重编译

- 前端技能编辑弹窗支持直接修改 SKILL.md 内容保存（未选择 zip 且编辑自定义技能时）

- 新增 `runtime.refresh_skills_for_employees()`，技能变更统一刷新受影响员工

- `run_python` 增加代码长度 / 输出大小资源限制，默认 20000 字符输入、6000 字符输出，可环境变量覆盖

- 技能 Store 命名空间按用户隔离：`/skills/` 路由从 `(emp_id)` 调整为 `(user_id or "default", emp_id)`，不同用户视角的技能集合互不覆盖

- 临时提供 `MCP_DISABLED=1` 启动开关，MCP stdio 初始化失败时不再拖垮服务

- IM 频道第一批（Web）：新增 `/api/im/*` 频道接口，启动时自动创建“全员频道”，频道内可选择数字员工、查看会话历史、SSE 流式回复

- 前端 `/app/im` 从占位页替换为 `ImView.vue`，左侧频道列表 + 会话列表 + 聊天区，并复用现有 SSE Markdown / 工具 trace / 审批卡片渲染

### 修复

- 修复技能运行时无法感知 SKILL.md 内容变更的问题

- 修复前端技能编辑弹窗 `openModal` 使用 `await` 但函数未声明 `async` 的编译错误

- 技能路由保持轻量摘要：SKILL.md 全文不进入 system\_prompt，详细规程通过 Store/read\_file 运行时读取（新增契约测试）

- 清理 `tools/kb.py` 死代码 `kb_search`，运行时统一使用 `compiler.make_kb_search` 闭包

- 新增 `runtime.refresh_skills()` 统一技能刷新入口；用户覆盖变化只刷新用户技能视图并清用户变体缓存

- `kb_search` 改为运行时动态查询 catalog，知识库条目不再作为编译期快照固化进工具闭包

- 知识库条目 add/edit/delete 不再触发 agent 重编译，运行时 `kb_search` 自动读取最新条目

- SOP 动态加载：`/sops/` Store 路由 + `sync_sops_to_store()`，SOP 全文不再拼进 system\_prompt，编辑 SOP 后只刷新 Store

- SSE 错误分级：`_stream_run` 异常不再把内部异常文本直接返回前端，改为稳定 `error_code` + 通用提示

- `reconstruct()` 并行工具调用结果不再按顺序错配，改为优先按 `tool_call_id` 精确匹配（结果乱序时也能对应正确的工具调用）

- `recover_conversations()` 增加启动恢复条数上限，默认 `CONV_RECOVER_LIMIT=2000`，避免启动全表扫描

- `employee_of()` 在员工目录为空时不再抛 `IndexError`，返回明确 SSE 错误提示

- 审批中心从内存版改为 SQLite 落库（`approvals.db`）：生效 `APPROVAL_TTL_SECONDS` 过期自动拒绝、`APPROVAL_PENDING_LIMIT` pending 数量上限

- 新增 `runtime.shutdown_mcp()`：应用退出时统一关闭 MCP client（优先 `aclose`，回退 `__aexit__`），避免 stdio 子进程残留

- 前端 SSE 流式请求增加 `AbortController`：页面卸载或发起新请求时中断旧连接，避免服务端挂起时连接不释放

- `.dockerignore` 补全 `frontend/dist/`、`.pytest_cache/` 等缓存目录，镜像构建上下文更干净

- 确认强制改密 API 层拦截已生效：`must_change_password=true` 的用户只能访问登录/改密/当前用户接口，其余 `/api` 返回 403

- 修复管理后台点击左侧菜单整页闪一下的问题：`/app` 子路由不再重建 `MainLayout`，左侧栏保持稳定，内容区独立淡入淡出

### 技术债

- 待办新增 `P6 核心能力动态化（技能 / 知识库 / SOP / MCP）`，用于持续推进“编译期固化”改为“运行时可读取/可分配”

***

## 0.3.0 (2026-07-26)

### 重构

- 移动 5 个 SQLite 数据库从根目录到 `data/db/`，`paths.py` 默认路径同步更新

- 删除废弃的 `app/static/` HTML 文件（已被 `frontend/src/` Vue 前端替代）

- 所有 `.vue`/`.js` 文件顶部加中文文件说明，`__init__.py` 补充包说明

### 新增

- 前端可复用分页组件 `PaginationBar.vue`

- 知识库条目详情弹窗（查看完整内容）

- SOP 展开/收起全文

- 技能内容查看弹窗（SKILL.md 全文）

- 技能编辑弹窗新增 SKILL.md 内容字段

- 公共知识库条目只读接口 `GET /api/knowledge-bases/{id}/entries`

- `pyproject.toml` 项目元数据文件

- `CLAUDE.md`、`TODO.md` 项目文档

### 修复

- 前端路由跳转全部改为按 name 跳转，解决绝对路径不匹配子路由的问题

- 左侧菜单切换闪烁（移除 transition + 改用 keep-alive 缓存组件）

- ChatView 缺失 `useRouter` 导入导致"执行过程"按钮无反应

- HistoryView 缺失 `reactive` 导入导致页面空白

- 资源中心知识库条目 API 路径 `/admin/kbs/` → `/admin/knowledge-bases/`

- 资源中心普通用户无法查看知识库条目（后端新增公共 API）

- Trace 默认折叠（traceExpanded: true → false）

- "执行过程"链接从 `<a href="/trace">` 改为 `router.resolve`

- $router.push('/history') 改为 `{name:'history'}`

### 丰富

- FAQ 知识库从 6 条扩展到 30 条（5 产品线 + 通用政策）

- MOCK\_ORDERS 从 3 个扩展到 10 个

- CRM 客户从 2 个扩展到 6 个

- 销售数据集从 2 产品 × 24 行扩展到 5 产品 × 60 行

- SOP 内容全部重写为完整版本

- product-faq / complaint-handling 技能文档扩充

- 小苏 / 小数人设扩充

### 管理后台

- 资源中心对普通用户可见（只读，admin 有全部 CRUD 权限）

- 员工管理 + 用户管理插入主导航（仅 admin 可见）

- 首页统计修复（并行调用 /employees + /catalog + /conversations）

***

## 0.2.0 (2026-07-24)

### 新增

- 前端 Vue 3 + Vite + Naive UI 重构

- 对话 SSE 流式响应

- HITL 审批决策

- 执行过程追踪（traces）

- 用户 - 员工分配机制

- 资源中心（技能/工具/知识库/SOP/连接器 CRUD）

### 修复

- 软删除各实体级联关系

- 登录限流

- XSS 消毒

***

## 0.1.0 (2026-07-22)

首次提交：myagents 数字员工平台初始代码。
基于 deepagents + LangGraph 的数字员工运行平台，含小苏（客服）和小数（数据分析师）两个员工模板。
