# 开发者指南（docs/guide/）

面向**动手**的实操手册：怎么配置、怎么部署、怎么扩展。原理与设计动机的深度解读见 [docs/articles](../articles/README.md)（八篇系列：编译机制 / 技能与SOP / 本体 / HITL / Trace / 落地路径）。

| 指南 | 内容 | 适合谁 |
|---|---|---|
| [部署指南](./deployment.md) | 裸机 / Docker Compose / 已有 PG 三种形态、备份恢复、升级与排障速查 | 部署运维 |
| [桌面 App 功能导览](./desktop-app-capability-guide.md) | 深入说明桌面工作区、对话/任务、本机文件、技能与设置的作用、场景和验收边界 | 桌面 App 用户 / 产品负责人 |
| [配置参考](./configuration.md) | 全部环境变量逐项说明（含代码默认值） | 所有人 |
| [新增数字员工指南](./add-employee.md) | 从零接入一个员工的完整流程，以市场情报员工「小察」为贯穿实例 | 开发者 |
| [技能规程（SKILL.md）编写规范](./skill-authoring.md) | 结构模板、触发条件提取规则、看板输出约定、值守模式 | 开发者 / 员工调教者 |
| [自定义工具开发](./custom-tools.md) | @tool 三处登记、人工审批标记、运行时上下文、产物文件推送 | 开发者 |
| [Web 与桌面连接器链路](./connector-module-logic.md) | 个人分配、OAuth 凭据边界、桌面 MCP 桥接与撤权行为 | 开发者 / 管理员 |
| [OAuth MCP 连接器配置](./oauth-mcp-connectors.md) | 回调地址、加密密钥、OAuth App、预设与授权排障 | 管理员 / 运维 |
| [UniConnect 个人账号 REST 接入](./uniconnect-rest.md) | 配置身份接口、字段映射与只读 GET 工具 | 管理员 / 开发者 |
| [知应企业身份自动匹配](./zhiying-enterprise-identity.md) | 企业身份目录、管理员映射与只读委托 | 管理员 / 开发者 |
| [知应工单与 UniConnect](./uniconnect-zhiying.md) | 个人密钥自助绑定、只读工单查询、第三方调用员工与双用户验证 | 成员 / 管理员 / 开发者 |
| [MCP 服务端网关](./mcp-gateway.md) | 管理员发布员工与调用范围，用户签发令牌、下载专属 Skill，第三方客户端经 `/mcp/agent` 调用数字员工与已授权连接器 | 管理员 / 开发者 |
| [产物工作区与部门协作](./artifact-workspace.md) | 个人产物归档、部门共享、文件访问控制与部署注意事项 | 普通用户 / 管理员 / 运维 |
| [桌面 App 实施方案（OpenCode 引擎）](./desktop-opencode-app-implementation-plan.md) | 参考 OpenWork 的工作区、任务与本地引擎能力；桌面架构、阶段交付和企业接入边界 | 产品负责人 / 技术负责人 / 开发者 |
| [桌面核心流程与设置模块验收](./desktop-core-verification-2026-11-22.md) | 核心对话、技能、附件、云端入口隐藏、12 个设置页面中文化与构建/回归结果 | 产品负责人 / 开发者 / 验收人员 |
| [DeerFlow 对比与价值驱动迭代方案](./deerflow-value-driven-iteration-plan.md) | 源码差距、业务收益、优先级、启动条件和 LangChain 架构可行性 | 产品负责人 / 技术负责人 |
| [DeerFlow 工具加载机制与借鉴评估](./deerflow-tool-loading-comparison.md) | 内置/条件工具、社区 provider、MCP 延迟发现、插件加载、当前运行时核验及 UniEmployee 借鉴优先级 | 技术负责人 / 开发者 |
| [DeerFlow 网页抓取与浏览器交付评估](./deerflow-web-crawl-browser-migration.md) | 网页正文抓取、Agent 浏览器工具、实时浏览器交付链路与 UniEmployee 分阶段迁移建议 | 产品负责人 / 技术负责人 / 开发者 |
| [DeerFlow 可借鉴能力补充评估](./deerflow-additional-capabilities-review.md) | 外部工具结果信任处理、行动凭据、Skill 审查、批量子代理、项目上下文等能力的缺口、收益与优先级 | 产品负责人 / 技术负责人 / 开发者 |
| [DeerFlow 能力逐项验证台账](./deerflow-capability-verification-log.md) | P0/P1/P2 验证状态、运行证据、未通过项与继续条件 | 产品负责人 / 验收人员 / 开发者 |
| [本地开源业务系统对接候选](./open-source-business-systems-research.md) | EspoCRM、Zammad、ERPNext、Chatwoot 的场景匹配、部署与 API 依据 | 产品负责人 / 开发者 |
| [本地 CRM Lab 集成验证记录](./crm-lab-integration-validation.md) | 合成 CRM API、MCP 与 Agent 端到端验证结果和 Docker 尚未覆盖项 | 开发者 / 验收人员 |
| [企业业务本体演示问题清单](./ontology-demo-scenarios.md) | 路径查询、客户 360、实体展开、故障影响等 9 个已实测演示场景 | 售前 / 演示人员 / QA |
| [小察数据源配置与持续研究技术方案](./market-intel-source-ingestion-design.md) | 小察信源配置、44 个首批 RSS、一键分批采集、队列进度、稳定性与质量门禁、研究到行动闭环 | 产品负责人 / 技术负责人 / 开发者 |

快速索引：改配置看[配置参考](./configuration.md)；跑不起来看[部署排障速查](./deployment.md#排障速查)；想加员工看[新增指南](./add-employee.md)。
