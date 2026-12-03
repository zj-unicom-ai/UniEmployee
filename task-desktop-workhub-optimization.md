# 桌面 App 工作台功能优化

## 任务要求

### 用户原始 QUERY
> 接下来需要优化这个桌面 app 功能

### 明确调整
无。用户未指定具体功能点，向用户确认后未获答复。按当前仓库最近改动（`desktop-workspace` 中 workhub / workbench 模块，2026-11-23~28）默认以“工作台（WorkHub）与其内嵌业务页”为本次优化对象。

### 需求清单
- r1（must，content_quality）修复工作台「最近任务」区块恒为空、无可点击数据的问题，接入真实本机会话数据。
- r2（must，content_quality）周报页 `window.alert` 阻塞交互与 ref 回调写法改为页内提示与标准 effect 监听。
- r3（should，content_quality）本机服务地址可为环境变量覆盖，避免正式版硬编码个人目录与端口。
- r4（must，delivery）改动后 `apps/app` 类型检查通过，不破坏既有路由与构建。

## 环境理解

- 桌面端为 `desktop-workspace/`（OpenWork MIT workspace，React 19.2.8 + Electron + 本地 server），Web 管理端在根目录 `frontend/`、`backend/`。
- 工作台相关源码：`apps/app/src/react-app/domains/workhub/*`、`domains/workbench/*`、`shell/session-route.tsx`。
- 工作台应用注册表为静态配置，`WorkHubMain` 由 `session-route.tsx` 渲染，当前 `runs={[]}`，最近任务区块恒为空。
- 周报技能路径、UniStudio 地址与启动命令为硬编码本机路径。
- 工具链：系统 node 走 `/Users/wrg/.nvm/versions/node/v24.22.1/bin`（`~/.local/bin/node` 在沙箱内 EPERM），pnpm 不可用；类型检查用 `node node_modules/typescript/bin/tsc -p tsconfig.json --noEmit`。
- 基线：改动前 `apps/app` 类型检查通过（无输出，退出码 0）。

## 规划及进度

### 当前计划
- [x] 定位工作台与内嵌页实现、确认基线类型检查通过
- [x] 工作台「最近任务」接入真实会话并支持打开
- [x] 周报页交互与监听修复
- [x] 本机服务地址环境变量化（UniStudio、周报平台）
- [x] 类型检查复核（tsc --noEmit 通过）

### 未解决项与下一步
- 用户未确认具体优化功能点；若后续指定其他方向（语音输入、权限审批、打包更新、定时任务），以用户指定为准。
- 运行时验证受限：沙箱内 `bun` 与 esbuild 子进程均返回 EPERM，`vite build` 与 UI 渲染测试无法执行；本轮只完成类型检查，界面行为待在可用环境中实测。
- `WEEKLY_REPORT_SKILL_PATH` 仍为本机绝对路径（已作为默认值保留，未纳入本轮）。

## 关键证据及证据分析

- `session-route.tsx:4149`：`<WorkHubMain ... runs={[]} />`，最近任务区块只会渲染“还没有任务执行记录”。
- `session-route.tsx:417`：`WEEKLY_REPORT_SKILL_PATH = "/Users/wrg/Important/working/weekly-report/skills/weekly-report/SKILL.md"`，个人绝对路径进入产品文案。
- `workbench-page.tsx:6-8`：`UNISTUDIO_ORIGIN` 与启动命令硬编码 `127.0.0.1:8610` 与 `/Users/wrg/Important/UniStudio`。
- `weekly-report-page.tsx:6-13`：`useCallback` 作为 ref 回调返回清理函数，且用 `window.alert` 提示。
- 会话数据源：`sessionsByWorkspaceId[selectedWorkspaceId]`，时间字段 `time.updated/created`（可能为秒，需归一化到毫秒），状态经 `getSessionStatus` / `isActiveSessionStatus` 判定。
- 实施结果：`workhub-types.ts` 新增 `WorkHubRecentTask` 与 `recentTasks/onOpenTask/onCreateTask`；`workhub-main.tsx` 新增 `TaskRow`、最近任务优先渲染真实会话、空态给“新建任务”；`session-route.tsx` 新增 `workhubRecentTasks`（过滤子会话/归档、秒→毫秒归一化、取最近 5 条）与打开/新建处理器；`weekly-report-page.tsx` 改为 `useRef` + `useEffect` 监听并以页内 `role="alert"` 提示替代 `window.alert`；`workbench-page.tsx` 与周报页 origin 支持 `VITE_UNISTUDIO_ORIGIN` / `VITE_WEEKLY_REPORT_ORIGIN`，启动命令仅在开发版或显式配置时显示。
- 校验：`node node_modules/typescript/bin/tsc -p tsconfig.json --noEmit` 退出码 0（改动前后各一次）。

## 工具使用与问题反馈

- pnpm 不可用（corepack 缓存目录 EPERM），改用项目内 typescript 直接运行 tsc。
- `~/.local/bin/node` 在沙箱内不可执行，需显式 `export PATH=/Users/wrg/.nvm/versions/node/v24.22.1/bin:$PATH`。

## 中间产物与文档

- 本文件：任务状态文档。