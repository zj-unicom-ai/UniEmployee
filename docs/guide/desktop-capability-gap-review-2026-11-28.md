# UniEmployee 桌面 App 能力盘点与完善点评估

日期：2026-11-28
范围：`desktop-workspace/`（Electron 壳、React 界面、本地 server、packages）
方法：源码静态阅读 + 2026-11-22 验收记录 + 分阶段实施计划
限制：沙箱内 `bun` 与 esbuild 子进程均被拦截，本轮没有运行构建、测试或桌面应用。文中“可用性”判断来自源码与既有验收记录，未重新运行验证。

## 一、结论

1. 壳层与会话主链路是“上游成熟实现 + 本地化改造”，完成度最高；真正薄弱的是 UniEmployee 自研的四块：登录闸门、工作台、内嵌业务页（UniStudio/周报）、本地自动化。
2. 三个系统性缺口：分发与更新链路没有闭合；安全边界是“主帧即信任”；云端能力整域消失却没有任何界面说明。
3. 先做两个决定全局的选择：更新功能要么真正接通 feed 与签名，要么整体下线；通用 IPC 桥补来源校验与协议白名单。之后再处理云能力可见性、语言切换和浏览器权限策略。

## 二、能力分层全景

| 层 | 现有能力 | 成熟度 | 关键证据 |
|---|---|---|---|
| 桌面壳 | 窗口与窗口状态持久化、原生菜单、node-pty 终端、内置浏览器面板（独立 persist 分区、WebContentsView）、computer-use、自动化 runner、safeStorage 会话、退出编排、渲染崩溃恢复 | 成熟，缺产品化细节 | `apps/desktop/electron/main.mjs:3194-3258`、`browser-panel.mjs:33-51`、`main.mjs:3552-3601`、`quit-sequence.mjs:27-91` |
| 界面·会话核心 | 新建任务、多轮、流式、附件、分支/编辑重发、跳到最新、权限拒绝、置顶/归档、双栏、侧面板 | 成熟 | `shell/session-route.tsx`、`domains/session/chat/session-page.tsx` |
| 界面·工作台 | 场景卡片、搜索与分类、最近任务（上一轮已接真实会话） | 半成品 | `domains/workhub/workhub-main.tsx`、`shell/session-route.tsx:4181-4188` |
| 界面·内嵌业务页 | UniStudio 与周报 iframe、握手判定连接状态 | 基本可用，缺错误态 | `domains/workbench/workbench-page.tsx`、`weekly-report-page.tsx` |
| 界面·本地自动化 | 任务列表、立即运行、暂停/启用、运行历史 | 基本可用，缺删除 | `apps/desktop/electron/preload.mjs:162-170`、`domains/automations/local-automations-page.tsx` |
| 界面·资料库与连接 | 技能、MCP、插件的查看与管理，Provider API Key/OAuth 授权 | 成熟 | `domains/settings/pages/mcp-view.tsx`、`domains/connections/provider-auth/provider-auth-modal.tsx` |
| 界面·设置 | 12 个路由，应用自身文案已中文化 | 基本可用 | `shell/settings-route.tsx`、验收记录“设置模块逐页检查” |
| 界面·登录闸门 | 平台地址登录、企业 SSO 深链回调、会话续期、强制改密 | 闭环，但零 i18n | `domains/auth/uniemployee-auth-gate.tsx` |
| 本地服务 | 12 组路由、host token（兼容两种品牌头）、V1/V2 引擎、sidecar 版本管理 | 成熟 | `apps/server/src/server.ts:2387-2441`、`routes/`、`engine-v2-preview.ts` |
| 技能 / MCP | 本机技能发现与加载、MCP 注册、插件目录；云端分区默认隐藏 | 成熟 | `apps/server/src/skills.ts`、`mcp.ts`、`plugins.ts` |
| 企业能力接入 | 数字员工、审批、Trace 与本机任务的关联 | 未开始（阶段 3） | 实施计划分阶段表 |
| 质量与交付 | PR 门 quick-check、i18n 审计、夜间回归 | 部分覆盖 | `scripts/check.mjs`、`.github/workflows/quick-check.yml` |

## 三、需要完善清单

### P0：先决问题

**1. 更新链路在本仓库内不闭合**

- feed 只从 `UNIEMPLOYEE_RELEASE_BASE_URL` 读取（`apps/desktop/electron/updater.mjs:47-51`、`:206`、`:511`、`recovery.mjs:94`），仓库内没有任何写入点。
- 三个 electron-builder 配置都没有 `publish` 段（全文件 0 命中），构建不会产出 `latest*.yml` 与 blockmap。
- 公证默认关闭（`electron-builder.base.yml:70` `notarize: false`），Windows 签名缺省跳过（`scripts/windows-sign.cjs:30`）。
- 但界面始终显示更新入口，用户点“检查更新”只会拿到“不可用”。这是可见的坏体验，也意味着没有热修复通道。

建议：二选一。要么把 feed 基线编译进构建、补 `publish` 与清单、签名与公证设为发布必过；要么下线更新入口并告知用户。

**2. 通用 IPC 桥没有来源校验，外部链接没有协议白名单**

- `main.mjs:3455` 注册 `ipcMain.handle("openwork:desktop", handleDesktopInvoke)`；`handleDesktopInvoke`（`:3174-3190`）只做激活门禁与 handler 查找。
- 同文件 `:3456-3460` 已定义 `isMainWindowFrame`，却只用在本品牌会话读取（`:3461`）上。
- `openwork:shell:openExternal`（`:3487-3491`）不校验来源，也不校验协议。

影响：主渲染帧一旦被注入（渲染层要处理大量 Markdown、链接和外部内容），可触达任意路径打开、主进程任意 URL 请求、启动交互式终端。建议统一加 `isMainWindowFrame` 校验，`openExternal` 限定 http/https/mailto，高危命令改为显式确认。

### P1：明显缺陷

**3. 设置被禁 tab 会回落到同样被禁的 `cloud-account`**

- `apps/app/src/app/cloud/desktop-app-restrictions.ts:45-47` 定义 `SETTINGS_TAB_WITHOUT_CONTROL = "cloud-account"`，而该 tab 本身在禁用集合中。
- `shell/settings-route.tsx:2266-2276` 把被禁 tab 重定向到它。

影响：直接访问 `/settings/cloud-account`、`usage`、`devices` 会反复跳转到被禁地址，没有出口。应回落 `general`，或给出“当前版本不可用”的空态页。

**4. 云能力整域消失且没有任何说明**

- `apps/app/src/app/lib/runtime-env.ts:9`：`CLOUD_FEATURES_ENABLED` 默认 false。
- `shell/shell-config.tsx:82`：云关闭时强制 `notifications: false`；`shell/session-route.tsx:536-537` 据此关闭活动域入口。
- `shell/session-route.tsx:527-534`、`:573-576` 关闭 Artifacts/Dashboard；`desktop-app-restrictions.ts:49` 隐藏云设置组。

影响：活动、Artifacts、云设置、设备、云端自动化全部不可达，代码仍在。用户会把“没有入口”当成功能缺失或应用损坏。建议在首启或设置页给一处“本地版能力边界”说明，或改为可见置灰加原因。

**5. 内置浏览器分区没有权限策略，也不走系统 CA**

- `browser-panel.mjs:33` 使用独立 `persist:` 分区；全文件没有 `setPermissionRequestHandler` / `setPermissionCheckHandler`（0 命中）。
- `main.mjs:3679` 的媒体权限处理器只装给 `defaultSession`；`:3677-3678` 的系统 CA 追加同样只作用于 `defaultSession`。

影响：agent 浏览任意站点时，摄像头、麦克风、定位、通知、剪贴板请求没有应用层策略；企业 TLS 拦截环境下内嵌浏览可能整体打不开。

**6. API Key 写入 `process.env` 并被终端继承**

- `main.mjs:367` 把元景 Key 写入 `process.env`；`:3565-3570` 终端 env 直接继承 `process.env`。

影响：agent 在内置终端执行 `env` 即可读到密钥。建议密钥只经引擎内联配置传递，终端 env 做白名单裁剪。

**7. 无托盘，非 macOS 关窗即退出**

- `apps/desktop/electron` 全目录没有 `Tray` 引用（0 命中）；`main.mjs:3804-3808` 在 `window-all-closed` 时直接 `app.quit()`。

影响：Windows/Linux 用户关窗即终止本地服务、引擎与自动化 runner，与“桌面常驻执行任务”的定位冲突。

**8. 语言切换只改变量，不触发重渲染**

- `apps/app/src/i18n/index.ts:74-93` 的 `setLocale` 只更新模块变量并派发事件；全仓唯一订阅者是 `domains/session/panel/use-browser-presentation.ts:89`。
- `domains/settings/pages/general-view.tsx:35-48` 在模块级调用 `t()`，语言被冻结在首次加载时。

影响：在设置里切换 English，当前界面不变，部分文案永久冻结。用户会判断“语言切换失效”。

**9. 简体中文文案缺口**

- `zh.ts` 3142 键，`en.ts` 3751 键，缺 609 条；缺键时回落英文（`i18n/index.ts:97-101`）。
- 已确认 `activity.filter_all` 等在 zh 不存在（grep 0 命中）。
- `scripts/check.mjs` 的 i18n 审计以 en 为准，因此 CI 不会报 zh 漂移。

**10. 自研页面全部硬编码中文**

涉及 `uniemployee-auth-gate.tsx`、`workhub-main.tsx`（含固定 `zh-CN` 日期格式）、`local-automations-page.tsx`、`workbench-page.tsx`、`weekly-report-page.tsx`，以及 `session-route.tsx:419-497` 的应用注册表与预填 prompt。英文界面里会出现整页中文。

**11. 工作台仍有未接线 props**

`workhub-main.tsx` 声明了 `onManageApps`、`onViewAllRuns`、`onOpenRun`、`onRetry`、`loading`、`error`，而 `session-route.tsx:4181-4188` 只传 `apps`、`runs`、`recentTasks`、`onOpenApp`、`onOpenTask`、`onCreateTask`。结果是“管理应用”“查看全部”“重试”永不出现，骨架屏与错误态是死代码。

**12. 周报内嵌页没有加载、错误与离线态**

`weekly-report-page.tsx:36` 把 `127.0.0.1:8766` 与“start.sh”直接写给用户；页面只有 `postMessage` 监听，没有 `onLoad`、超时或重试。服务未启动时是一块浏览器错误页。

**13. 本地自动化缺删除，首帧空白**

`preload.mjs:162-170` 只暴露 `enabled/list/save/setEnabled/history/run/cancel`，没有删除；列表在首帧 `isLoading` 时为空且不给骨架。

**14. 桌面壳没有进入 PR 级门**

`build-electron-desktop.yml` 只在 push `electron-notary-test` 分支或手动触发时运行；`scripts/check.mjs` 里与桌面相关的只有 5 个 browser-secrets/computer-requests 测试文件；`apps/desktop` 的更新器测试未纳入任何门。

### P2：改进项（静态核对，未逐条运行）

- 死参数与空 handler：`workhub-types.ts` 的 `artifactsCount`；`settings-route.tsx:2629`、`:2648`、`:2651-2658`；`session-route.tsx:3572` 的 `onAssignGroup`、`:4344` 的 `canUndo`；`recentFiles: []`。
- 通知与深链：通知缺授权回读与失败回退（`main.mjs:1163-1194`）；帮助菜单在 `UNIEMPLOYEE_DOCS_URL` 为空时打开空地址；深链接受任意 http(s) argv（`:1754-1767`）。
- 三个发行版共用 `appId` `com.uniemployee.desktop`（`electron-builder.cloud.yml:2`、`electron-builder.enterprise.yml:2`、`electron-builder.yml:2`），Squirrel 与协议注册会互相覆盖。
- 跨平台 sidecar：仓库内只有 macOS 二进制，Windows/Linux 打包依赖现场下载；`packaging/` 只有服务端配方（aur/docker/helm），没有桌面分发包。
- 交互一致性：4 处原生 `window.confirm`；内嵌页用 `window.open` 而非平台桥；错误串直接展示给用户。
- 细节：浏览器新标签页固定 `google.com`（`browser-panel.mjs:37`）；Windows 开始菜单目录靠 `split("AppData")` 推导（`main.mjs:966-968`）。

## 四、与既有路线图对齐

| 阶段 | 现状 | 与本次盘点的关系 |
|---|---|---|
| 0 源码基础 | 开发版通过，正式安装包与升级未验收 | P0-1、P1-7、P1-14 都是这一阶段没有收口的部分 |
| 1 本地模型与任务 | 已验收 | 稳定，无需返工 |
| 2 会话能力继承 | 大部分验收；语音录制与真实 ask 审批卡未验 | 建议把这两项并入阶段 2 收口 |
| 3 企业能力接入 | 未开始 | 开工前需先解决 P1-4（云能力可见性）与 P0-2（信任边界） |
| 4 发布运维 | 未开始 | 与 P0-1 本质是同一件事 |

## 五、建议执行顺序

批次 A（先决，约 1-2 天）：更新链路决策与落地；IPC 桥来源校验与协议白名单；设置回落改 general。

批次 B（可见性与语言，约 2-3 天）：云能力边界说明；`setLocale` 触发全局重渲染并把模块级 `t()` 改为渲染期；补齐 zh 在用缺键并在 CI 增加 zh 漂移检查；自研四页接入 i18n。

批次 C（桌面产品化）：托盘与关闭行为策略；浏览器分区权限策略与 CA 一致；内嵌页错误态与重试；工作台剩余接线与自动化删除；终端 env 白名单。

每批都以“真实桌面操作”验收，不以构建通过代替。

## 六、证据与限制

- 主要证据：`apps/desktop/electron/{main.mjs,updater.mjs,browser-panel.mjs,preload.mjs}`；`apps/app/src/react-app/shell/{session-route.tsx,settings-route.tsx}`、`domains/{workhub,workbench,auth}`、`apps/app/src/i18n/{index.ts,locales}`；`apps/server/src/{server.ts,routes/}`；`scripts/check.mjs`、`.github/workflows`。
- 既有文档：`docs/guide/desktop-app-capability-guide.md`、`desktop-core-verification-2026-11-22.md`、`desktop-opencode-app-implementation-plan.md`。
- 未运行验证：`bun`、esbuild 子进程返回 EPERM，`vite build`、`bun test` 与桌面应用都无法启动。
- 盘点期间本地服务层与质量交付层两个子任务因模型异常中断，这两部分由主任务直接核对源码补全；P2 条目属静态核对，未逐条运行确认。