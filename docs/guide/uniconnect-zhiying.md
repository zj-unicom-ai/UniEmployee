# 通过 UniConnect 查询本人的知应工单

两人可以使用同一个数字员工和同一个 Virtual Server。用户在 UniEmployee 绑定自己的 **UniConnect 个人令牌**。UniConnect 使用专用密钥签发身份声明。只读适配器校验该声明，按签名中的 `id` 选取知应个人密钥，用 `/api/me` 核对用户名，再查询知应。最终数据权限由知应执行。

## 在本机复验

需要 Docker Desktop（容器可通过 host.docker.internal 访问宿主机回环地址）、Node.js 24+ 和已安装依赖的知应源码。在 UniEmployee 根目录执行

```sh
ZHIYING_DIR="$HOME/coding/kefu--demo" UE_ZHIYING_LAB=1 PYTHONPATH=backend \
  uv run python -m pytest tests/test_uniconnect_identity.py -v
```

测试使用临时 catalog、ContextForge v1.1.3 容器和知应的真实 `makeApp(":memory:")`，不加载日常工单。创建两名非管理员和两张虚构工单，签发限定到同一个虚拟服务的一天期网关令牌。通过个人令牌绑定处理函数和数字员工工具装配逻辑调用。测试将连接器 HTTPS 地址替换为临时回环端口，无需 LLM。临时服务只包含测试资源，使用 public 可见范围便于两个测试账号共享。勿将测试注册脚本用于已有网关。

核对以下结果

- 林晓和李四并发查询，REST 和 MCP 各自只返回本人的工单。
- 李四可以查询自己的详情，林晓查询该编号失败。误配另一人的知应密钥也失败。
- 未签名的用户头、错误签名、过期、错误受众和重复声明被拒绝。
- 撤销林晓的知应密钥后，两种查询都失败。李四继续正常使用。

## 接入独立的测试环境

1. 使用受控的 UniConnect 实例。配置 `IDENTITY_CLAIMS_SECRET` 为随机且独立于网关登录密钥的强密钥（例如 32 字节随机值的十六进制串），仅向受信任的验签服务分发。专用实例可设 `IDENTITY_PROPAGATION_ENABLED=true`、`IDENTITY_SIGN_CLAIMS=true`、`IDENTITY_PROPAGATION_MODE=headers`。共享实例应单独配置受信任的 Gateway，避免把身份发送给无关服务。独立 REST Tool 使用全局配置，共享实例未隔离时只接 MCP。
2. 在独立进程中注入相同签名密钥、`ZHIYING_URL`（如 http://127.0.0.1:3917）及 `ZHIYING_BINDINGS`（受保护的绝对路径）。绑定文件按网关签名中的稳定用户 ID 索引。测试实例的 ID 为账号邮箱。凭证由用户在知应「Agent 接入中心」单独签发。文件由密钥管理系统挂载，权限 0400 或 0600，放在代码库和员工工作区之外。每次调用重新读取，支持轮换。示意结构如下。

```json
{
  "alice@example.com": {"username": "linxiao", "token": "<林晓的知应个人密钥>"},
  "bob@example.com": {"username": "lisi", "token": "<李四的知应个人密钥>"}
}
```

3. 启动适配器。仅允许网关通过受保护的内网 TLS 代理访问，不公开服务端口。保留 SSRF 防护，只允许受控目的地址。

```sh
PYTHONPATH=backend uv run uvicorn app.connectors.zhiying_bridge:from_env \
  --factory --host 127.0.0.1 --port 9391 --workers 1
```

4. 在 UniConnect 注册指向适配器 `/mcp` 的 Streamable HTTP Gateway，以及可选的 GET `/tickets` REST Tool。REST 输入为空对象，标记 `readOnlyHint=true`。将 **Gateway ID** 填入 `ZHIYING_MCP_AUD`，独立 **REST Tool ID** 填入 `ZHIYING_REST_AUD`，重启适配器。两者均不是 Virtual Server ID。受众未配置时允许发现工具，拒绝数据调用。
5. 创建受限 Virtual Server，仅关联查询列表、查询详情和可选 REST 列表工具。按团队授权，并为每人签发限定到该服务的网关令牌。最小调用权限见 `scripts/uniconnect/lab.py` 的 scope。关闭共享结果缓存。
6. 配置 UniEmployee 的 `CONNECTOR_OAUTH_ENCRYPTION_KEY`（持久化 Fernet 密钥）。在「资源中心 → 连接器 → 自定义添加」填写 HTTPS 虚拟服务地址 `https://<网关>/servers/<虚拟服务ID>/mcp`，选择「个人访问令牌」，关联员工并分配给成员。成员在「连接器 → 详情 → 验证并连接」绑定本人的网关令牌。只把网关令牌交给 UniEmployee，知应密钥留在适配器侧。令牌失效后重新绑定。
7. 下线时解除连接器和员工的关联，撤销两侧令牌并移除绑定，停止专用适配器。不要删除共享实例上的其他资源。

## 范围

当前为只读试点。授权依据是用户持有的网关令牌，未做企业 SSO 自动换票或 UniEmployee 与网关账号同人校验。绑定表需由管理员维护，禁止多人共享同一网关令牌或知应密钥。不同租户使用独立实例、密钥与绑定表。防重放记录在单进程内存中，重启即丢失，水平扩容前需共享原子存储。工具仅开放列表和详情。其他第三方 API 的凭证格式、字段映射与权限校验需要相应适配。
