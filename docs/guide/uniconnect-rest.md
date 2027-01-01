# 用 UniConnect 接入个人账号 REST 服务

已有 MCP 的服务可继续用平台的 OAuth 或个人访问令牌连接器。对于提供个人 Bearer 密钥、返回稳定账号 ID 的身份接口和只读 GET 接口的系统，运维人员可以登记 JSON 配置，复用同一套适配器代码。知应原有绑定、工单响应处理和配置入口保持独立，不自动迁移。

## 接入示例

以下为模拟 CRM，字段路径用点分隔。将文件放在员工及其工具不可写的受保护目录。配置文件不保存用户密钥。

```json
[
  {
    "name": "CRM 订单",
    "base": "https://crm.example.com",
    "identity": "/api/me",
    "id_field": "data.id",
    "username_field": "data.login",
    "endpoint": "https://connect.example.com/servers/orders/mcp",
    "audience": "替换为上游 Gateway ID",
    "tools": {
      "my_orders": {
        "description": "查询本人订单，可指定页码",
        "method": "GET",
        "path": "/api/orders",
        "params": {"page": "int"}
      }
    }
  }
]
```

- 同一部署共用一个 UniConnect 管理地址和读者角色。每项业务使用独立的虚拟服务、Gateway ID 和适配器进程。地址须为 HTTPS，本机测试允许 HTTP 127.0.0.1。base 只填源地址，无尾斜杠。endpoint 为完整虚拟服务地址。
- 仅支持固定路径、可选的字符串或整数查询参数（`str`、`int`）与 JSON 响应。业务服务必须按密钥执行数据授权。逐个审查 GET 的副作用、参数和返回字段，工具会将整个 JSON 结果交给调用方。不要开放可切换身份、任意转发或返回密钥的参数或接口。
- 需要签名认证、写入审批、复杂响应转换的系统仍需专用实现。每位成员须核对账号。凭据持有和账号确认不提供企业同人证明。

## 部署

1. 参照[知应部署指南](uniconnect-zhiying.md)准备专用网关，启用逐请求签名身份头，关闭跨用户结果缓存。先创建空虚拟服务或预留临时服务地址。平台和适配器均配置 `UNICONNECT_BASE_URL`（例如 `https://connect.example.com`）、`UNICONNECT_PROVIDERS_FILE`（上述 JSON 文件路径）、相同的 catalog 数据库和 `CONNECTOR_OAUTH_ENCRYPTION_KEY`。平台另配 `UNICONNECT_READER_ROLE_ID` 与可轮换的 `UNICONNECT_SESSION_FILE`。独立使用时无需知应配置。
2. 适配器单独配置 `UNICONNECT_PROVIDER_ENDPOINT`（与该项 endpoint 完全一致）与网关的 `IDENTITY_CLAIMS_SECRET`。不要挂载管理会话。首次发现工具时可将 audience 留空，此时拒绝数据调用。每项服务用独立端口启动。

```sh
PYTHONPATH=backend uv run uvicorn app.connectors.provider_bridge:create_app \
  --factory --host 127.0.0.1 --port 9392 --workers 1
```

3. 内网反向代理仅允许网关访问，转发至回环地址并设置 Host 为 `127.0.0.1:9392`，保留签名头。网关注册指向代理的 Streamable HTTP Gateway（路径 `/mcp`），将发现的只读工具加入对应虚拟服务。填写实际 endpoint 和 audience，重启适配器和平台。仅用单进程，防重放记录存在内存中。配置文件变更后重新检查工具目录，切换业务系统前解除原绑定。
4. 在资源中心添加远程 MCP，选择「UniConnect 业务账号」，选择预设服务并关联员工。成员在「连接器」验证个人密钥、核对返回的账号并确认绑定。桌面直接调用还需个人分配。自研客户端向 `POST /api/connectors/{id}/managed` 提交 token 预览，再提交同一 token 和字符串 confirm_id（预览 account.id）。通过 `DELETE /api/connectors/{id}/oauth` 解绑。
5. 绑定时创建独立网关身份，签发限定虚拟服务的 7 天令牌，满 6 天后按需换发。适配器校验签名、受众、绑定、当前授权和业务账号。解绑时本地映射先失效，远端回收失败由调度器重试。彻底作废业务密钥需由原系统撤销。

## 验证

在项目根运行 `PYTHONPATH=backend uv run python -m pytest tests/test_managed_rest.py`。测试使用模拟网关管理接口、本机 CRM 与实际 MCP 协议，验证两个账号分别查询、参数传递、签名重放拒绝和解绑。

已准备 Docker Desktop 时，可运行 `UE_REST_LAB=1 PYTHONPATH=backend uv run python -m pytest tests/test_managed_rest.py -v`。附加用例创建一次性 ContextForge 网关，先发现工具，再配置受众与虚拟服务，使用两个独立账号完成绑定、查询和解绑。实验使用公开可见的临时工具，生产环境应限制网络和可见范围。
