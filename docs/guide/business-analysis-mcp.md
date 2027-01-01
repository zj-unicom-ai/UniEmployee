# 经营分析接入数据分析专家

经营分析平台的三清单和智联制造通过现有 UniConnect 实例提供 MCP。小数使用 `list_modules`、`scope`、`summary`、`customers` 查询当前账号获准的模块。`summary` 生成看板并返回 UniEmployee 登录态保护的链接。智联制造为模拟数据。

## 身份和授权

- UniEmployee 校验用户有效、已分配小数、连接器已绑定，以及预留手机号已验证。服务端签发 30 秒委托凭证，包含租户、用户和已验证手机号。
- UniConnect 只向指定上游转发委托头。经营分析校验签名、租户、用途、有效期和重放，按预登记手机号唯一匹配业务账号。数据范围由经营分析自身执行。
- 看板按业务账号与生成时的数据范围校验。平台代理再次检查当前权限，前端在沙箱中展示。
- 默认仅开放查询与生成看板。修改默认模板和个人自定义配置的工具尚未开放。
- `LOCAL_SMS_TEST=1` 时必须显式设置 `BUSINESS_ANALYSIS_ALLOW_TEST_IDENTITIES=1` 才能委托。此开关仅供回环测试。上线前关闭测试短信，清除测试验证状态并通过真实短信重新验证。

## 部署

1. 在经营分析服务配置 `SANQING_DELEGATION_KEY_FILE` 指向权限为 0600 的密钥文件，配置 `SANQING_TENANT_ID` 和对用户可访问的 `SANQING_REPORT_BASE_URL`。本机 Compose 示例位于 `businessAnalysis/compose.yaml`。
2. UniConnect 启用 `ENABLE_HEADER_PASSTHROUGH=true`，默认转发名单设为空，仅对经营分析上游配置 `x-uniemployee-delegation`。保持网关和业务网络受限，公网使用 HTTPS。
3. 平台配置 `BUSINESS_ANALYSIS_DELEGATION_KEY_FILE`、`BUSINESS_ANALYSIS_GATEWAY_TOKEN_FILE`、`BUSINESS_ANALYSIS_MCP_URL`、`BUSINESS_ANALYSIS_URL`、`BUSINESS_ANALYSIS_TENANT`。密钥和网关令牌文件使用绝对路径与 0600 权限。管理会话使用已有 `UNICONNECT_SESSION_FILE` 和只读角色。
4. 初次创建虚拟服务时，通过受保护的环境配置运行 `PYTHONPATH=backend uv run python scripts/uniconnect/register_business_analysis.py`。脚本使用现有网关管理会话创建专用团队、服务身份和限域令牌。配置实际的 MCP URL 后运行 `PYTHONPATH=backend uv run python scripts/uniconnect/bind_business_analysis.py`，重启平台。
5. 管理员在员工管理中确认小数已绑定经营分析，并将小数分配给需要的用户。用户手机号需要与经营分析中预登记的唯一账号一致。经营分析继续控制模块和数据范围。

网关令牌按需自动续签。撤销用户的小数分配或手机号验证后，新的调用和看板读取立即拒绝。业务数据快照更新和手机号维护仍在经营分析平台完成。
