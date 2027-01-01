# 知应企业身份自动匹配

企业模式允许管理员分配知应连接器后，成员直接通过数字员工或已发布的员工网关查询本人工单。成员无需进入知应创建个人密钥。个人绑定模式仍可单独使用。

## 身份如何传递

1. UniEmployee 从已验证的 OIDC 登录身份读取工号，或读取 `phone_number_verified=true` 的手机号。也可以显式选择平台用户 ID，由管理员维护本地账号映射。
2. 首次使用时，平台以独立的短时签名请求查询知应目录，核对租户和账号，并为该用户创建只读 UniConnect 网关身份。网关令牌由服务端保存。
3. UniConnect 向适配器发送带签名的调用者身份。适配器核对受众、有效期和当前平台授权，再用独立委托密钥请求知应。
4. 知应校验签名、用途、租户、一次性标识、目录和账号状态，仅查询该账号拥有的工单。列表和详情均按账号 ID 限制，管理员账号也不会因此获得全平台队列权限。

目录删除、账号停用或租户归属变化后，知应立即拒绝对应请求。平台每轮重新核验目录，匹配变化时重建网关身份。服务异常时拒绝授权，不会回退到共享账号。

## 部署

先按[知应接入指南](uniconnect-zhiying.md)准备启用逐请求签名身份传播的 ContextForge、只读角色、管理会话及适配器。企业模式使用同一套只读网关角色和虚拟服务。关闭跨用户工具结果缓存。网关和适配器的 `IDENTITY_CLAIMS_SECRET` 必须一致，适配器需配置正确的 `ZHIYING_MCP_AUD` 和 `ZHIYING_REST_AUD`。

分别生成两个独立随机密钥，例如各运行一次 `openssl rand -hex 32`。通过密钥管理系统注入环境，禁止提交真实密钥。

| 配置 | UniEmployee | 知应 | 独立适配器 |
| --- | --- | --- | --- |
| `ZHIYING_DELEGATION_SECRET` | 是 | 是 | 是 |
| `ZHIYING_DIRECTORY_SECRET` | 是 | 是 | 否 |
| `ZHIYING_DELEGATION_TENANTS` | 否 | 是，逗号分隔租户 ID | 否 |
| `ZHIYING_IDENTITY_KIND` | 是 | 否 | 否 |
| `ZHIYING_IDENTITY_ISSUER` | OIDC 模式 | 否 | 否 |
| `ZHIYING_PLATFORM_ISSUER` | 平台用户 ID 模式 | 否 | 否 |

`ZHIYING_IDENTITY_KIND` 支持 `employee_number`、`phone_number`、`platform_user_id`，默认工号。OIDC 签发方必须与已验证的 ID token 的 `iss` 完全一致。身份字段在每次企业单点登录时刷新。工号来自签发方提供的 `employee_number`。手机号须为带国家区号的 E.164 格式，且签发方明确返回布尔值 `phone_number_verified=true`。启用手机号时，在 `OIDC_SCOPES` 中加入 `phone`。平台用户 ID 模式需要为本部署配置稳定且唯一的命名空间，例如 `urn:uniemployee:production`。

知应现有工程可安装仓库中的集成模块。先将 `UNIEMPLOYEE_DIR` 与 `ZHIYING_DIR` 设置为两个源码目录的绝对路径。

```sh
cp "$UNIEMPLOYEE_DIR/integrations/zhiying/enterprise.js" "$ZHIYING_DIR/enterprise.js"
cd "$ZHIYING_DIR"
patch -p1 < "$UNIEMPLOYEE_DIR/integrations/zhiying/server.patch"
```

本机知应演示工程如已安装该变更，无需重复执行补丁。部署后重启知应、平台和适配器。使用 HTTPS 和受控网络。知应演示服务默认限制请求主机为回环地址，生产部署需按受信反向代理配置主机与访问控制。

## 管理与使用

在资源中心添加「知应工单（企业身份自动匹配）」，选择「身份映射」维护当前租户的身份值与知应数字账号 ID。可逐条添加，也可粘贴每行 `身份值,知应账号ID` 的数据批量导入，每批最多 200 行。导入不会覆盖已有映射，失败行会单独列出。账号 ID 可由知应管理员在用户接口 `GET /api/users` 查询。为企业目录准备好映射后，在连接器中分配成员，或将连接器配置给已分配的数字员工。

若知应启用多个租户，知应管理员还须通过登录会话调用 `POST /api/enterprise-accounts`，提交 `{"tenant":"租户ID","account_id":1}` 登记账号归属。单租户部署默认将知应账号归属于唯一租户。通过 `DELETE /api/enterprise-accounts` 提交相同字段可撤销显式归属，并清除对应映射。租户管理员无法自行认领其他租户的知应账号。

如果网关明确拒绝已有令牌，管理员可在「分配成员」中重置该用户的网关授权。平台会在下一次使用时重新核验身份。

平台不从用户填写的聊天文本、个人资料或未验证手机号读取身份。业务目录需要由管理员或可信的人事同步流程维护。第三方系统若不支持委托身份，仍需采用其 OAuth 或个人密钥模式。部署者须为该系统单独实现可信委托和数据范围校验。

## 验证

```sh
node --test integrations/zhiying/enterprise.test.mjs
PYTHONPATH=backend uv run python -m pytest tests/test_enterprise_identity.py -q
UE_ENTERPRISE_LAB=1 ZHIYING_DIR="$HOME/coding/kefu--demo" PYTHONPATH=backend \
  uv run python -m pytest tests/test_enterprise_identity.py -q
```

最后一项需要 Docker、Node.js 24+、已安装依赖的知应工程。测试使用临时数据库和一次性网关，覆盖两个用户经数字员工查询、跨用户隔离和删除映射后的拒绝访问。
