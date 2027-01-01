# 知应企业身份自动匹配

企业模式允许管理员分配知应连接器后，成员直接通过数字员工查询本人工单。启用工单工作流后，还可咨询、提交和验收。成员无需进入知应创建个人密钥。已发布的员工网关继续限制为只读。个人绑定模式仍可单独使用。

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
| `ZHIYING_IDENTITY_KIND` | 是 | 否 | 是 |
| `ZHIYING_IDENTITY_ISSUER` | OIDC 模式 | 否 | OIDC 模式 |
| `ZHIYING_PLATFORM_ISSUER` | 平台用户 ID 模式 | 否 | 平台用户 ID 模式 |

适配器校验调用者当前身份时，须与平台使用相同的身份类型和签发方配置，并配置相同的 `UNICONNECT_ZHIYING_MCP_URL`、`ZHIYING_URL` 与 `CONNECTOR_OAUTH_ENCRYPTION_KEY`。适配器无需目录管理密钥。缺少身份配置会导致工具目录可发现、实际调用被拒绝。

`ZHIYING_IDENTITY_KIND` 支持 `employee_number`、`phone_number`、`platform_user_id`，默认工号。OIDC 签发方必须与已验证的 ID token 的 `iss` 完全一致。身份字段在每次企业单点登录时刷新。工号来自签发方提供的 `employee_number`。手机号须为带国家区号的 E.164 格式，且签发方明确返回布尔值 `phone_number_verified=true`。启用手机号时，在 `OIDC_SCOPES` 中加入 `phone`。平台用户 ID 模式需要为本部署配置稳定且唯一的命名空间，例如 `urn:uniemployee:production`。

知应现有工程可安装仓库中的集成模块。先将 `UNIEMPLOYEE_DIR` 与 `ZHIYING_DIR` 设置为两个源码目录的绝对路径。

```sh
cp "$UNIEMPLOYEE_DIR/integrations/zhiying/enterprise.js" "$ZHIYING_DIR/enterprise.js"
cp "$UNIEMPLOYEE_DIR/integrations/zhiying/enterprise-workflow.js" "$ZHIYING_DIR/enterprise-workflow.js"
cd "$ZHIYING_DIR"
patch -p1 < "$UNIEMPLOYEE_DIR/integrations/zhiying/server.patch"
```

本机知应演示工程如已安装该变更，无需重复执行补丁。部署后重启知应、平台和适配器。使用 HTTPS 和受控网络。知应演示服务默认限制请求主机为回环地址，生产部署需按受信反向代理配置主机与访问控制。

### 启用指南中的工单工作流

1. 更新上述两个 JavaScript 文件，并在知应项目根目录应用 `workflow-knowledge.patch`。已包含 `app.locals.enterpriseConsult = consult` 的工程无需重复打补丁。
2. 在知应和托管适配器进程中设置 `ZHIYING_TICKET_WORKFLOW=1`，重启两者。开关默认关闭。刷新 UniConnect 的知应上游，把新发现的工具关联到原有 `tickets` 虚拟服务，并关闭跨用户结果缓存。保留逐请求签名身份传播。
3. 在 UniEmployee「资源中心 → 连接器 → 编辑」勾选「启用咨询、提交和验收，写入须经平台审批」，保存后重启平台以重新编译员工。配置 JSON 中对应 `tool_policy.mode=desk_workflow`。分配连接器及数字员工后，成员可直接使用。

| 能力 | 权限 |
| --- | --- |
| 核对身份、咨询知识和生成草稿 | 当前已匹配账号 |
| 查询列表和详情 | 仅本人提交的工单 |
| 提交工单 | 用户核对草稿并在平台审批后写入，复用草稿编号可防止重复提交 |
| 验收结果 | 仅本人「待确认」工单，平台审批后办结或填写原因退回 |
| 管理员查询 | 仅知应管理员可查询授权租户的全平台统计及详情 |

网页工作台负责人工接单和提交处理结果。外部员工网关不开放提交、验收和全平台查询。适配器要求与已批准记录的用户、租户、工具及参数一致，每条审批只能使用一次。提交超时后先查询工单，再决定是否重新提交。

隔离联调命令如下，需 Docker、Node.js 24+ 和已安装依赖的知应工程。

```sh
node --test integrations/zhiying/enterprise*.test.mjs
PYTHONPATH=backend uv run python -m pytest tests/test_desk_workflow.py -q
UE_ENTERPRISE_LAB=1 ZHIYING_DIR="$ZHIYING_DIR" PYTHONPATH=backend \
  uv run python -m pytest tests/test_desk_workflow_lab.py -q
```

联调使用知应内存库和一次性网关，不创建真实工单。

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

## 本地账号按手机号自动匹配

**只登录 UniEmployee**。在完成下方基础配置后，仅在知应端设置 `ZHIYING_TRUST_ADMIN_MOBILE=1` 并重启。该开关默认关闭，开启前须核对存量预登记号码及账号归属。管理员在知应「用户管理」为普通员工登记手机号，并在 UniEmployee 为同一人登记相同号码、分配知应数字员工。用户通过 UniEmployee 短信登录，首次查询时自动匹配，无需登录知应或绑定令牌。

知应仅将管理员接口写入的预登记记录作为新增可信来源，聊天输入和未验证的平台号码不能匹配。授权不改变知应本地短信验证状态。知应用户名密码、短信登录及原有已验证号码匹配继续可用。号码变更、禁用账号或关闭信任开关后，每次查询都会重新校验。关闭该开关后，仍待验证的预登记号码不再可用。已固定的关联不能因手机号转给他人而自动转移。

完成下方手机号补丁及 mobile-login.patch 后，更新 enterprise.js 并在知应工程根目录执行 `patch -p1 < "$UNIEMPLOYEE_DIR/integrations/zhiying/trusted-mobile.patch"`，重启知应。管理列表会对符合条件的预登记号码显示「管理员预登记（可匹配）」。该标记不表示已建立映射。

### 基础配置与默认双端验证

普通用户在 UniEmployee「个人档案」和知应「我的账号」分别验证本人手机号。国内 11 位手机号会加上 +86，其他号码使用包含国家区号的 E.164 格式。默认两侧都需要登录。知应个人 API 密钥不能管理手机号。手机号单独保存，平台按租户唯一，知应演示库按实例唯一。

1. 将新版 enterprise.js 复制到知应工程，首次接入时先安装上文 server.patch。再在知应工程根目录分别应用 `mobile-admin.patch` 和 `mobile-ui.patch`，例如 `patch -p1 < "$UNIEMPLOYEE_DIR/integrations/zhiying/mobile-admin.patch"`。已安装旧版 mobile-ui.patch 时先还原旧补丁，或按版本差异更新 public/account.js。已经安装的补丁无需重复执行。
2. 在平台和独立适配器设置 `ZHIYING_IDENTITY_KIND=platform_user_id`。平台、适配器和知应都配置相同的 `ZHIYING_PLATFORM_ISSUER` 和 `ZHIYING_AUTO_MOBILE=1`。未显式启用时沿用原来的人工映射。已有自动映射关闭开关后会被拒绝。
3. 平台与知应各自配置 `SMS_URL` 和 `SMS_TOKEN`，可用不同的密钥。服务通过 HTTPS POST 到企业短信发送接口，带 Bearer 认证，JSON 字段为 phone、code 和 app（uniemployee 或 zhiying）。接口成功接收须返回 2xx，禁止记录明文请求体。仅本机测试允许使用 HTTP 回环地址。重启三项服务。
4. 管理员分配已接入企业连接器的数字员工。普通平台用户第一次使用时，知应按平台已验证号码、知应可信预登记或已验证号码、受信平台命名空间和租户查找启用的 employee 账号。自动匹配仅对没有现存映射的账号生效，保留人工映射优先级。平台管理员、知应管理员和部门处理人不能通过手机号自动取得权限。
5. 在「资源中心 → 连接器 → 身份映射」查看结果。自动绑定记录平台 ID、知应 ID 和双方号码记录版本。后续调用均重新核对，删除映射后保留撤销记录，避免下一次调用自动恢复。没有自助改号或解除撤销的入口，需要人工核查后处理。手机号验证与网关授权重置相互独立。

验证码有效期 5 分钟，最多尝试 5 次，每个账号和号码 60 秒内限发一次，每小时最多 5 次。挑战与频控使用进程内存，重启会清空。公网多进程部署前应接入共享频控、短信预算限制和号码回收复核流程。已验证号码存储在业务库，需限制访问并保护备份。签名委托中含手机号，须使用受控网络和 HTTPS，不记录请求头。

隔离测试使用临时短信接收器、两个本地账号、临时数据库及 Docker 网关。测试接收器只在 pytest 运行期间可用，不写入常驻服务，也不会发送真实短信。

```sh
UE_ENTERPRISE_LAB=1 PYTHONPATH=backend uv run python -m pytest tests/test_enterprise_identity.py -m slow -k mobile -q
```

默认使用确定性测试模型。如需本地模型，另设 UE_LIVE_MODEL=1、MODEL_NAME 和 OpenAI 兼容的本地服务地址及凭据。


### 管理员维护手机号

- UniEmployee「用户管理」可以在新建用户时预登记号码，已有用户点击手机号列进行修改或清除。
- 知应「用户管理」在新增用户或管理弹窗中设置手机号。编辑时留空保留原号码，清除需勾选确认。当前管理员只可维护本人的手机号。
- 列表只展示尾号和验证状态。预登记后，用户可在两边分别用预留号码完成验证码登录，也可用密码登录后在个人页面完成号码验证。换号会立即暂停基于手机号的匹配。原账号对在两端号码重新一致、变更侧满足当前验证策略后可继续使用。清空后如要恢复旧关联，请先由管理员重新登记。已删除的目录映射不能通过此流程恢复。手动授权和 OIDC 目录独立维护。

### 手机号登录

两端网页默认显示手机号登录。先点击「获取验证码」，再输入验证码登录。首次成功登录自动验证该端的预留号码。未登记号码可切换到「密码登录」。两端分别登录验证后，跨系统匹配仍受原有权限约束。

知应安装完原有服务和手机号管理补丁后，更新 enterprise.js，在知应项目根目录用 `patch -p1 < /path/to/UniEmployee/integrations/zhiying/mobile-login.patch` 一次性更新登录接口及页面，重启服务。已安装的本机项目无需重复应用。

仅在隔离的本机环境设置 `APP_ENV=development`、`LOCAL_SMS_TEST=1` 并留空 `SMS_URL` 和 `SMS_TOKEN`，知应还要求 NODE_ENV 非 production。通过回环地址直接访问，测试码为 `123456`，仍需先获取验证码。禁止对外开放测试服务。

上线时关闭 LOCAL_SMS_TEST，设置 APP_ENV=production，为两端配置 SMS_URL 和 SMS_TOKEN。测试验证状态不能证明号码归属，请隔离测试数据或清除测试验证状态并通过真实短信重新验证。

## 接入已有的共享 UniConnect

1. 为共享实例单独生成并保管 `IDENTITY_CLAIMS_SECRET`，仅向受信的知应适配服务提供同一签名密钥。在上游 `desk` 的 `identity_propagation` 中启用 `enabled=true`、`sign_claims=true`、`mode=headers`，不要为无关上游开启全局身份转发。写入后重新读取实际配置并验证签名调用。
2. 在托管适配服务设置 `ZHIYING_MCP_AUD` 为 desk 的网关 ID，`ZHIYING_PUBLISH_REST_TOOL=1`。这样查询 REST 列表的能力也通过 MCP 发现，沿用同一上游签名和用户范围。未使用独立 REST 路由时留空 `ZHIYING_REST_AUD`。旧模式默认不额外发布工具。
3. 刷新 desk 后，在虚拟服务器 tickets 关联 desk-list-service-tickets、desk-get-service-ticket、desk-rest。不要在同一上游另建同名 REST 工具，刷新时手工工具可能被移除。
4. 平台及适配服务的 `UNICONNECT_ZHIYING_MCP_URL` 与资源中心的连接器 URL 一起改为共享实例的 `/servers/<虚拟服务器 ID>/mcp`。更新平台专用管理会话文件、续期任务和只读角色 ID。按用户重新签发仅限该虚拟服务器的凭证，验证双用户查询、详情越权拒绝和匿名拒绝，再回收原网关授权并停用旧实例。
