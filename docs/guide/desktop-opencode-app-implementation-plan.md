# UniEmployee 桌面 App 实施方案（OpenCode 引擎）

状态：桌面核心任务流与设置模块中文化已完成开发版验收；正式跨平台打包、语音录制及企业云功能仍未验收。2026-11-22 已将 OpenWork MIT 核心 workspace（上游 commit `209186d8c6`）整体导入 `desktop-workspace/`，保留 React 应用、Electron 桌面壳、本地 workspace/session server 和共享 packages；明确排除 OpenWork 的 `ee/`。早期简化版 prototype 已清理，避免维护第二套桌面对话实现。React app 与 server 曾构建通过，开发版 Electron 能启动到完整工作区。启动过程中修复了 SQLite 首次建库目录、V1/V2 数据库隔离、本机 owner-token 请求头和已有 OpenCode provider 配置传递。实际窗口已显示上游输入框、附件入口、语音入口和消息复制操作；未要求标题即可开始任务。此前测试 GLM 收到 Coding Plan 已过期；继续检查发现本机 OpenCode 明确选择 `magpie/codex/gpt-6-luna`，由本地插件动态提供模型目录，桌面配置选择逻辑已修正为保留这种静态 `models` 为空的模型。已修复 V2 同步时遗漏本地插件动态模型目录的问题；桌面 V2 API 已列出 13 个 Magpie 模型，默认 `magpie/codex/gpt-6-luna`，同一会话首答“模型连接正常”和追问“连续追问正常”均成功完成。旧元景密钥因开发版 Electron safeStorage 身份不同而无法解密；桌面任务继续由本地 OpenCode 引擎执行，现有“数字员工会话”继续由 UniEmployee FastAPI 服务端运行，后续通过明确的适配层衔接。

逐项验收和当前边界见[桌面核心流程与设置模块验收记录](./desktop-core-verification-2026-11-22.md)。

## 1. 产品目标与边界

- 个人版：安装后选择本地文件夹，直接创建任务；能看到执行过程、处理权限请求、停止和继续任务、查看文件产物。用户无需预先安装 OpenCode，也无需部署 PostgreSQL。
- 企业版：在个人版之上接入组织登录、员工/技能模板、模型与连接器策略、授权、审批、审计和管理。企业服务端下发允许使用的能力，桌面端仍负责本机文件与进程。
- 保留现有 `frontend/` Web 管理端及 `backend/` FastAPI 服务。桌面任务由 OpenCode 执行；现有数字员工仍由 deepagents/LangGraph 执行。跨引擎调用必须有明确的入口、身份与记录关联，不能把两种会话当作同一条会话直接合并。
- 桌面 App 的产品名暂沿用项目名，不在代码结构中绑定最终品牌。

## 2. OpenWork 源码基础与复用原则

用户明确要求以 `/Users/wrg/mystudy/openwork` 的成熟桌面应用为基础直接复用源码，不再重新实现它已有的对话模块和细节。已导入 OpenWork 上游 commit `209186d8c6` 的 MIT 核心 workspace，源文件与包结构保留在 `desktop-workspace/`：

| 能力 | 当前源码位置（相对 `desktop-workspace/`） | 复用方式 |
|---|---|---|
| 聊天、消息时间线、任务列表 | `apps/app/src/react-app/domains/session/`、`apps/app/src/components/chat/` | 直接使用上游实现，产品适配应落在配置或窄适配层 |
| 输入框、附件、粘贴、语音输入 | `apps/app/src/react-app/domains/session/surface/composer/` | 直接使用完整 Composer 和 Electron dictation 接口 |
| 长对话滚动、跳到最新、草稿队列 | `apps/app/src/react-app/domains/session/surface/` | 保持上游滚动控制器与草稿状态管理 |
| 复制、消息操作、权限和工具详情 | `apps/app/src/components/chat/`、`apps/app/src/react-app/domains/session/` | 复用现有消息操作、工具和审批交互 |
| 桌面壳与本地服务启动 | `desktop-workspace/apps/desktop/electron/`、`desktop-workspace/apps/server/src/` | 复用上游 Electron 生命周期、本地 API、OpenCode V1/V2 兼容层 |
| UI 与运行时共享包 | `packages/` | 保留完整 workspace 依赖图和对应许可证/第三方声明 |

上游根目录 `LICENSE` 明确将 `ee/` 排除在 MIT 授权之外。本次导入未包含任何 `ee/` 内容；上游 MIT `LICENSE` 与包级第三方 notices 保留。UniEmployee 不使用 OpenWork 托管模型分析遥测；`models-task-analytics` 目前是本地空适配点，后续如需审计或分析，应接入 UniEmployee 自己的授权契约。

UniEmployee 原有 Vue 3/Vite 前端、FastAPI API、数字员工目录、SSE、审批、Trace、组织和身份能力仍保留在项目根目录。桌面 OpenWork 本地 server 承担本地工作区与 OpenCode 任务；UniEmployee 后端承担数字员工和企业服务。两类会话暂不混写存储，后续由显式适配层连接。

## 3. 当前结构

`desktop-workspace/` 是完整 OpenWork workspace 根目录；其内的 `apps/app`、`apps/desktop`、`apps/server` 和 `packages/` 保持上游层次。UniEmployee 的 Vue 管理端与 FastAPI 后端仍在原项目根目录，桌面与 Web 管理端独立构建。桌面任务主线直接复用这套 workspace，不维护简化版平行实现。

```text
UniEmployee/
├── desktop-workspace/            # OpenWork MIT workspace 根目录
│   ├── apps/
│   │   ├── app/                  # React 会话 UI 与完整 Composer
│   │   ├── desktop/              # Electron 主进程、preload 与打包
│   │   └── server/               # 本地 workspace/session API
│   └── packages/                # OpenWork 共享包及第三方声明
├── frontend/                     # UniEmployee Web 管理端
├── backend/                      # FastAPI 企业 API 与数字员工运行时
└── docs/guide/                   # 设计、验收与发布记录
```

桌面 renderer 只能经 OpenWork preload 暴露的接口访问本机能力；API 密钥、进程启动和文件权限留在主进程。后续把 UniEmployee 的身份、员工、工具、审批及审计功能接到桌面端时，应沿用 OpenWork app/server 的模块边界，不再新建平行聊天 UI。

```mermaid
flowchart LR
  UI[桌面任务界面] --> IPC[受控 IPC]
  IPC --> Host[桌面主进程]
  Host --> OC[本地 OpenCode 服务]
  OC --> Files[用户授权的工作区]
  UI --> API[UniEmployee 企业 API]
  API --> Admin[组织配置、审批与审计]
```

个人模式不要求企业 API 在线。企业模式下，服务端管身份、策略和企业记录；本机执行的实际授权由桌面端在动作发生前校验。服务端数字员工需要操作本机文件时，未来通过显式授权的桌面桥接请求，不能让服务端工具默认获得本机目录访问权。

## 4. 关键契约

### 4.1 工作区与任务

- `workspace_id` 对应一处经用户选择的规范化本地目录；工作区记录保存于 App 自有数据目录，不写进现有数字员工目录。
- `desktop_task_id` 是 App 的任务标识；持久保存 `opencode_session_id`、`workspace_id`、引擎版本和状态。OpenCode 会话 ID 只作为引擎引用，不能替代产品任务 ID。
- 企业关联字段（如组织 ID、模板 ID、审计关联 ID）均可选。个人任务不会因用户登录企业账号而自动上传历史或合并到服务端会话。
- 本地任务、服务端数字员工会话分开列示。跨端继续或共享任务必须先定义内容、文件、权限和审计同步契约。

### 4.2 OpenCode 引擎

- 每个 App 发布版本固定一组 OpenCode 二进制、SDK 与 API 适配版本。启动前检查平台、架构、版本和完整性；只连接由本 App 启动并持有凭据的 loopback 实例。
- 首选随安装包携带兼容引擎；若平台包需要首次下载，必须用固定版本、校验和与可重试安装流程。用户机器没有全局 `opencode` 时，正常安装包仍应完成首次任务。
- 用户自定义本机 OpenCode 路径作为高级开发选项；先验证版本和 API 能力，不把系统 PATH 中的任意版本当作默认引擎。
- 给引擎设置 App 专属配置与状态目录，避免与官方 OpenCode、OpenWork 或其他工具的配置、数据库和会话串用。进程退出、重启、窗口关闭和异常中断都要清理或恢复，不能遗留无人管理的服务。
- 任务事件统一映射为消息增量、工具调用、权限请求、完成、停止和失败状态。网络重连后按任务 ID 重取状态与消息，不能仅依赖内存中的事件流。

### 4.3 权限与数据

- 本机文件访问以用户选定工作区为默认范围；越界目录、命令执行和写入动作按 OpenCode 实际权限事件呈现目标与影响范围。
- 企业策略决定允许的模型、工具与连接器范围；桌面端在本机执行前实施策略。服务端审批记录与本机 OpenCode 权限请求是不同对象，需要关联 ID 和明确的批准时效。
- 模型凭据保存在系统安全存储或受保护的本机配置中；IPC 不向 renderer 暴露密钥。企业策略、审计事件与本机任务内容分别定义同步范围；默认不上传本地文件内容。
- 桌面端数据迁移要包含任务索引、工作区授权、引擎配置与凭据引用。发布升级前记录迁移版本，失败后提供回滚或恢复路径。

## 5. 分阶段实施与验收

| 阶段 | 交付内容 | 当前状态 | 完成标准 |
|---|---|---|---|
| 0. OpenWork 源码基础 | 导入 MIT 核心 workspace，保留 Electron、React app、本地 server 与 packages；排除 `ee/`；保留上游许可 | 开发版 app/server 构建与真实 Electron 窗口启动、重启验证通过；正式安装包和升级路径未验收 | 项目入口可构建并启动；无 `ee/` 文件或依赖；本地状态不与用户安装的 OpenWork 串用 |
| 1. 本地模型与任务接入 | 复用 OpenWork 本地任务流程；优先使用本机已配置的 Magpie/Codex 模型，并保留元景 `deepseek-v4-flash` 配置入口；保证流式、追问、权限、历史恢复 | 默认模型 `magpie/codex/gpt-6-luna`；首轮、追问、流式进度、标题可省略、停止恢复、重启历史恢复和模型切换已在桌面实测。环境变量 host-token 品牌头不一致已修复。旧元景凭据无法跨 safeStorage 身份解密。 | 可用模型能完成首条消息和连续追问；不要求用户先填任务标题；重启后历史可恢复；无密钥写入仓库 |
| 2. OpenWork 会话能力继承 | 保留附件、语音输入、消息复制、Markdown/表格、工具/思考记录、跳到最新、搜索/归档等上游行为 | 附件上传/CSV 计算、Markdown 表格、复制、分支/编辑重发、跳到最新、技能选择和 XLSX 预览已实测；语音入口保留，实际麦克风录制未验收。 | 无自研简化版覆盖上游组件；桌面真实操作行为与当前导入的 OpenWork 源码一致 |
| 3. UniEmployee 产品接入 | 保留现有员工、技能、模型策略、连接器、审批、Trace/审计入口；设计与本地任务之间的明确关联 | 未开始 | 两类会话边界清晰；个人任务无需企业服务在线；企业身份和策略在本机执行前验证 |
| 4. 发布运维 | 多平台签名与更新、版本兼容、迁移/回滚、诊断导出和部署说明 | 未开始 | macOS/Windows 安装、升级和回滚完成；没有连接 OpenWork 发布或托管服务的默认行为 |

每个阶段拆成小变更合入：先接口与进程生命周期，再任务数据模型，再界面与企业接入。阶段 1 的真实产品验收是进入阶段 2 的前提；单纯构建通过不算完成。

## 6. 首批实施任务

1. **开发版已验证**：在 `desktop-workspace/` 完成 app/server 构建、类型检查和 Electron 启动/重启；当前 Node 24.16.0 低于 workspace 声明的 24.22.1，正式发布包仍需单独验证。
2. **已完成开发版核心验收**：Magpie/Codex 首答与多轮追问、消息流式进度、停止/继续、附件读取、Markdown 表格、模型切换、权限拒绝和真实重启后的历史恢复均已验证。旧元景凭据无法跨开发版 Electron safeStorage 身份解密；本轮没有把 API Key 写入代码、文件或日志。
3. **开发版已隔离**：设置 App 专属 `userData`、OpenWork server token、V1/V2 SQLite 数据库和协议标识；还需检查正式打包的 scheme、更新源与数据目录。
4. **上游交互实测**：真实窗口验证了附件上传、消息复制、停止、分支/编辑重发和长对话跳到最新。语音入口存在但未录制音频；真实 ask 审批按钮、正式安装包和更新流程仍待验收。
5. 明确桌面本地任务到 UniEmployee 员工/工具/审批/Trace 的适配契约，再接入现有 `backend/`；不重造聊天模块。
6. 按 UniEmployee 项目现有 API 与数据库边界实施企业接入；任何 OpenWork `ee/` 文件或依赖都不作为方案。

## 7. 启动前需要固定的决定

- 首发平台：建议 macOS Apple Silicon + Windows x64；其他平台在阶段 0 的打包调查后排期。
- 首版只支持一条经过验证的 OpenCode API 版本线，升级采用“新版本验证、应用发布、迁移与回滚”流程，不自动跟随用户全局安装版本。
- 个人任务数据先保存在本机。企业端记录哪些元数据、哪些内容可上传，需要在阶段 3 的接口设计中逐项确认。
- 品牌名和个人/企业版本的商品命名在发布前确定；目录名 `desktop-workspace/` 不受命名调整影响。
