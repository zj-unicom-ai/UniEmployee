# 桌面 App 能力模块盘点与完善点评估

## 任务要求

### 用户原始 QUERY
> 先了解这个桌面 app ，针对目前的能力模块，看看存在那些需要完善的

### 明确调整
无。承接上一轮（工作台优化）上下文，用户改为先做整体能力盘点，而非继续改某个具体功能。

### 需求清单
- r1（must，content_quality）基于桌面 App 源码与文档，给出当前能力模块清单，覆盖桌面壳、界面功能域、本地服务与引擎、技能/MCP、设置与权限、打包发布等层面。
- r2（must，content_quality）对每个模块给出成熟度判断与“需要完善”的具体缺口，缺口须有源码或文档证据（文件:行号）。
- r3（must，content_quality）给出优先级排序（先做什么、为什么），并与已确认的验收记录/实施方案阶段对齐。
- r4（must，delivery）交付一份可继续迭代的评估文档，并在对话中给出结论摘要。

## 环境理解

- 桌面端代码：`desktop-workspace/`（Electron 壳 `apps/desktop`、React 界面 `apps/app`、本地 server `apps/server`、共享 `packages/*`）。
- 既有文档：`docs/guide/desktop-app-capability-guide.md`（能力导览）、`desktop-core-verification-2026-11-22.md`（验收记录）、`desktop-opencode-app-implementation-plan.md`（分阶段实施）、`desktop-local-automation-decoupling-plan.md`（本地自动化方案）。
- 已确认：核心对话主链路与设置中文化通过开发版验收；正式跨平台打包、语音录制、企业云功能未验收（见实施计划首段）。工作台「最近任务」原为恒空死区块，已于上一轮接入真实会话。
- 环境限制：沙箱内 `bun`/esbuild 子进程 EPERM，无法运行 vite build、bun test 与桌面应用；本次盘点以源码与文档为主，不宣称运行验证。

## 规划及进度

### 当前计划
- [x] 读取既有能力文档，形成模块骨架
- [x] 源码盘点：桌面壳与系统能力
- [x] 源码盘点：界面功能域与交互
- [x] 源码盘点：本地服务、引擎、技能与 MCP（子任务中断，主任务补做）
- [x] 源码盘点：设置、权限、账号与企业接入
- [x] 质量与交付：测试、打包、i18n（子任务中断，主任务补做）
- [x] 汇总缺口清单并排优先级、产出评估文档

### 未解决项与下一步
- 已确认：云端能力隐藏是有意的产品取舍（`runtime-env.ts:9` 默认 false），但“整域消失且无说明”仍是待完善项。
- 语音录制、真实 ask 审批卡、正式签名包仍属未验收项，本轮未补验。

## 关键证据及证据分析

- P0：更新链路不闭合（`updater.mjs:47-51` 仅读环境变量，builder 配置无 publish，`electron-builder.base.yml:70` notarize false，`windows-sign.cjs:30` 默认跳过签名）；通用 IPC 桥无来源校验（`main.mjs:3455` 与 `:3174-3190`，同文件 `:3456-3460` 已有 `isMainWindowFrame` 却只用于会话读取）。
- P1：设置被禁 tab 回落到同样被禁的 `cloud-account`（`desktop-app-restrictions.ts:45-47` + `settings-route.tsx:2266-2276`）；云能力整域消失（`shell-config.tsx:82`、`session-route.tsx:527-534/536-537/573-576`）；浏览器分区无权限策略、CA 仅 defaultSession（`browser-panel.mjs:33`、`main.mjs:3677-3679`）；API Key 进 `process.env` 被终端继承（`main.mjs:367`、`:3565-3570`）；无托盘、非 mac 关窗即退出（`main.mjs:3804-3808`）；语言切换不重渲染（`i18n/index.ts:74-93`，唯一订阅 `use-browser-presentation.ts:89`）。
- i18n：zh 3142 键 / en 3751 键，缺 609；`activity.filter_all` 等在 zh 缺失；`scripts/i18n-audit.mjs --ci` 以 en 为准，实测退出码 0，故 CI 不报 zh 漂移。
- 质量：`check.mjs` 11 项检查（typecheck/i18n/app-structure/code-habits 等）进 PR 门；桌面构建只在 `electron-notary-test` 分支或手动触发；apps/app 测试 205 个文件、desktop 20、server 74、packages 41。
- 评估报告已落盘：`docs/guide/desktop-capability-gap-review-2026-11-28.md`（含分层能力表、P0/P1/P2 清单、与阶段 0-4 对齐、三批次执行建议）。

## 工具使用与问题反馈

- 运行验证受限（见上），需在报告中标注为“未运行验证”。

## 中间产物与文档

- 本文件：任务状态文档。
- 已产出：`docs/guide/desktop-capability-gap-review-2026-11-28.md`（评估报告，含标点 4222 字）。