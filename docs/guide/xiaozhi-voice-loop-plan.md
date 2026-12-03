# 小智 ESP32 × UniEmployee 语音闭环

**状态：** 实验归档。ESP32 硬件联调未完成，语音 demo 的未提交接入代码已从当前分支清理；本文仅保留历史验证记录，原启动命令不再适用。  
**工作目录：** 原实验直接使用 UniEmployee 项目，曾在 `feat/xiaozhi-voice-loop` 分支开发。  
**边界：** 保留小智设备协议、ASR/TTS 与固件；把小智的 LLM 请求转交给 UniEmployee 的 Agent 运行时。

## 当前运行链路

```text
ESP32
  → xiaozhi-local-server（设备协议、ASR、TTS）
  → ChatGLMLLM OpenAI-compatible Provider
  → UniEmployee /v1/chat/completions（流式适配器）
  → 受限用户 xiaozhi-voice-demo
  → 员工 xiaozhi-demo（standard backend）
  → query_demo_ticket（只读固定演示数据）
  → UniEmployee 会话、运行事件与流式文本
  → 小智服务端 TTS
  → ESP32
```

小智容器通过 Docker 网络 `xiaozhi-server_default` 请求 `http://uniemployee:8787/v1`。UniEmployee 使用自己的 PostgreSQL 容器和现有 OpenSandbox 服务；为了避开本机 5432 端口上另一个数据库，UniEmployee PostgreSQL 只暴露在 Compose 内网。小智设备端口为 18000/18003；本机网络变更后，已把本地 Compose 的绑定从旧地址改为 `0.0.0.0`，当前 Mac 地址 `172.20.10.10` 上的端口可达。

## 已完成

- UniEmployee 增加受 Bearer API key 保护的 OpenAI Chat Completions 流式接口，以及 `/v1/health` 健康检查。
- 适配器只接收最后一条用户文本；用户身份、租户、员工与固定会话均由服务端配置，不能从设备请求覆盖。
- 创建低权限演示用户 `u_xiaozhi_voice`、员工 `xiaozhi-demo`，并只分配 `query_demo_ticket` 工具。该工具只返回固定的模拟工单 `DEMO-T-1001`，不会读写企业系统。
- 通过 `.env.voice` 单独保存适配器凭据；该文件被 Git 忽略。原项目 `.env` 未覆盖。小智原配置已先备份，然后切换到 `uniemployee-voice` 模型名和容器内适配器地址；小智服务端仍监听原来的 18000/18003 端口。
- UniEmployee、PostgreSQL、OpenSandbox 已运行，`/readyz` 与 `/v1/health` 通过。
- 2026-11-10：Mac 已枚举 USB 串口 `/dev/cu.usbserial-140`（USB Serial，VID 0x1a86 / PID 0x7523）。发现小智容器原来仍绑定旧电脑地址 `192.168.16.150`，导致端口未在当前网络发布；备份本地 Compose 后改为监听所有接口并重建容器，确认 18000/18003 从当前主机可达。
- 随后发现设备保存的自定义 OTA 地址仍为 `192.168.16.150:18003`。当前 Mac 的 Wi‑Fi 地址是 `172.20.10.10`；串口输出确认设备仍在尝试旧地址，因此尚未连上服务。Mac 的系统代理虽启用，但设备直接请求的是旧局域网 IP，当前证据指向设备 OTA 配置过期。
- 小智服务端配置已更新为 `ws://172.20.10.10:18000/xiaozhi/v1/`，并用本机 OTA 检查接口确认它会下发该地址。下一步在设备配网页面点“高级选项”，将自定义 OTA 地址改为 `http://172.20.10.10:18003/xiaozhi/ota/`，保存并重启；然后等待设备发出 WebSocket `hello`。这次需要更新的是设备保存的 OTA 地址，不需要重刷固件。
- 从小智容器向适配器发起真实流式请求，UniEmployee Agent 调用只读演示工具并返回工单状态；请求成功结束 SSE `[DONE]`。已在 PostgreSQL 核实会话归属为 `u_xiaozhi_voice` / `xiaozhi-demo`，Trace 状态为 done，工具调用次数为 1，工具名为 `query_demo_ticket`。
- `tests/test_voice_adapter.py`：5 项通过；`git diff --check` 通过。
- 按项目要求运行全量 `PYTHONPATH=backend uv run python -m pytest tests/ -q`：26 项失败、7 项错误。浏览器/HTTP 测试直接访问本机 `localhost:8787` 的运行服务；该服务要求先修改默认密码，测试仍按无需改密或旧登录路径断言，因此不能作为本次语音接口的验证结果。另有 `test_data_tools.py` 与 `test_market_sources.py` 失败，尚未做干净基线对照；它们不在本次语音改动路径中。
- 再运行隔离测试 `SANDBOX_ENABLED=0 PYTHONPATH=backend uv run python -m pytest tests/ -q -m 'not requires_live_server'`：除 `test_market_sources.py::test_initial_backfill_excludes_undated_and_out_of_window_items` 外，其余非 live-server 测试通过。`test_data_tools.py::test_run_python_valid_small_code` 单独验证在关闭沙箱开关后通过；market source 文件未被本功能修改，仍需单独修复或确认其月份边界预期。

## 主要改动

- `backend/app/routes/voice.py`：小智到 UniEmployee 的 OpenAI-compatible 流式适配器。
- `backend/app/setup_voice_demo.py`：幂等创建受限演示用户、员工和工具授权。
- `backend/app/tools/xiaozhi_demo.py`：只读固定演示工具。
- `docker-compose.voice.yml`：把 UniEmployee 接到小智与 OpenSandbox Docker 网络，并移除 UniEmployee PostgreSQL 的主机端口映射。
- `.env.voice.example`：本地适配器配置模板；真实 `.env.voice` 不入库。

## 待完成的硬件联调

1. 在设备配网页面的“高级选项”更新自定义 OTA 地址为 `http://172.20.10.10:18003/xiaozhi/ota/`，保存并重启。
2. 确认 ESP32 和 Mac/服务端处在可互访的网络中，检查服务日志出现设备 WebSocket `hello`。
3. 对设备说“查询演示工单 DEMO-T-1001”，确认拾音、ASR、Agent 工具调用、流式响应、TTS 播报都完成。
4. 在 UniEmployee 会话与运行记录中核对该请求，并确认员工仅持有演示查询权限。
5. 记录首段语音回复延迟、完整耗时、断网重连和重复请求表现；根据结果再设计设备到账号/会话的持久绑定。

## 本地启动与检查

先确保现有 OpenSandbox 容器在运行，然后从 UniEmployee 项目目录启动：

```bash
docker start opensandbox-server
docker compose -f docker-compose.yml -f docker-compose.voice.yml up -d
curl http://127.0.0.1:8787/readyz
curl http://127.0.0.1:8787/v1/health
```

XiaoZhi 服务端和 UniEmployee 必须连接到同一个 Docker 网络。`docker-compose.voice.yml` 复用本机现有网络，不复制或重建小智服务。

## 后续产品化工作

当前闭环用于验证接口与 Agent 运行路径，不等于可直接商用的多租户安全设计。下一阶段再设计设备注册与租户绑定、每台设备独立密钥、账户身份映射、多会话策略、权限/审批策略、审计留存、凭据轮换、限流和失败恢复。演示工单工具不能替代真实企业系统连接器。
