"""个人 MCP OAuth 授权与连接状态。"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, SecretStr
from typing import Any

from app import audit, auth, catalog, runtime
from app.auth_context import AuthContext
from app.catalog import resources
from app.connectors import oauth
from app.connectors import mcp_runtime, uniconnect

router = APIRouter(prefix="/api/connectors", tags=["connectors"])


class PersonalAccessTokenInput(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


class OAuthAppInput(BaseModel):
    client_id: str = Field(min_length=1, max_length=512)
    client_secret: str | None = Field(default=None, max_length=4096)


class McpToolTestInput(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


def _connector_oauth_redirect_uri() -> str:
    value = os.environ.get("CONNECTOR_OAUTH_REDIRECT_URI", "").strip()
    if not value:
        raise HTTPException(
            503,
            "OAuth 尚未配置 CONNECTOR_OAUTH_REDIRECT_URI，请设置公网回调地址后重试。",
        )
    parsed = urlparse(value)
    if (not parsed.scheme or not parsed.netloc or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        raise HTTPException(503, "CONNECTOR_OAUTH_REDIRECT_URI 格式无效。")
    try:
        parsed.port
    except ValueError as exc:
        raise HTTPException(503, "CONNECTOR_OAUTH_REDIRECT_URI 端口无效。") from exc
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(503, "OAuth 回调地址必须使用 HTTPS（本机开发除外）。")
    if parsed.path != "/api/connectors/oauth/callback":
        raise HTTPException(503, "OAuth 回调路径必须是 /api/connectors/oauth/callback。")
    return value


def _visible_oauth_connectors(context: AuthContext) -> dict[str, dict]:
    # Connector entitlements are now explicitly assignable to a person. Keep
    # employee-exposed OAuth connectors in this view for existing installations.
    directly_assigned = set(catalog.assigned_connector_ids(
        context.user_id, context.tenant_id))
    if context.allows("*"):
        employee_ids = [row["id"] for row in catalog.list_employees_meta()]
    else:
        employee_ids = catalog.assigned_employee_ids(context.user_id)

    found: dict[str, dict] = {}
    for employee_id in employee_ids:
        cfg = (catalog.get_employee_config(employee_id) if context.allows("*")
               else catalog.get_effective_config(context.user_id, employee_id)) or {}
        employee_name = str(cfg.get("name") or employee_id)
        for connector_id in cfg.get("connectors") or []:
            connector = catalog.get_connector(connector_id)
            if not connector:
                continue
            connector_config = connector.get("config") or {}
            auth_methods = (["enterprise"] if connector_config.get("auth_type") == uniconnect.ENTERPRISE
                            else ["zhiying"] if connector_config.get("auth_type") == uniconnect.MODE else [])
            if connector_config.get("auth_type") == uniconnect.GENERIC:
                auth_methods.append("managed")
            if oauth.is_oauth_config(connector_config):
                auth_methods.append("oauth")
            if oauth.uses_personal_token(connector_config):
                auth_methods.append("personal_access_token")
            direct_access = connector_id in directly_assigned
            if not auth_methods and not direct_access:
                continue
            item = found.setdefault(connector_id, {
                "id": connector_id,
                "name": connector.get("name") or connector_id,
                "description": connector.get("description") or "",
                "employees": [],
                "auth_methods": auth_methods,
                "oauth_client_required": connector_config.get("oauth_client_required") is True,
                "direct_access": direct_access,
                "desktop_available": direct_access and oauth.uses_user_credentials(connector_config),
            })
            item["direct_access"] = item["direct_access"] or direct_access
            item["desktop_available"] = item["desktop_available"] or (
                direct_access and oauth.uses_user_credentials(connector_config))
            item.setdefault("employee_ids", []).append(employee_id)
            if employee_name not in item["employees"]:
                item["employees"].append(employee_name)
    for connector_id in directly_assigned:
        if connector_id in found:
            continue
        connector = catalog.get_connector(connector_id)
        if not connector:
            continue
        connector_config = connector.get("config") or {}
        auth_methods = (["enterprise"] if connector_config.get("auth_type") == uniconnect.ENTERPRISE
                        else ["zhiying"] if connector_config.get("auth_type") == uniconnect.MODE else [])
        if connector_config.get("auth_type") == uniconnect.GENERIC:
            auth_methods.append("managed")
        if oauth.is_oauth_config(connector_config):
            auth_methods.append("oauth")
        if oauth.uses_personal_token(connector_config):
            auth_methods.append("personal_access_token")
        found[connector_id] = {
            "id": connector_id,
            "name": connector.get("name") or connector_id,
            "description": connector.get("description") or "",
            "employees": [],
            "auth_methods": auth_methods,
            "oauth_client_required": connector_config.get("oauth_client_required") is True,
            "direct_access": True,
            "desktop_available": oauth.uses_user_credentials(connector_config),
        }
    return found


@router.get("")
async def list_my_connectors(context: AuthContext = Depends(auth.get_auth_context)):
    """List user-scoped remote MCP connectors exposed by assigned employees."""
    items = []
    try:
        callback_url = _connector_oauth_redirect_uri()
    except HTTPException:
        callback_url = None
    visible = _visible_oauth_connectors(context)
    credential_ids = set(oauth.credential_connector_ids(context.user_id, context.tenant_id))
    for connector_id in credential_ids - visible.keys():
        visible[connector_id] = {
            "id": connector_id, "name": connector_id,
            "description": "访问已撤销，仅可移除本账号保存的凭据。",
            "employees": [], "auth_methods": [], "direct_access": False,
            "desktop_available": False, "access_revoked": True,
        }
    for connector_id, item in visible.items():
        status = (oauth.connection_status(connector_id, context.user_id, context.tenant_id)
                  if item["auth_methods"] or connector_id in credential_ids else {
                      "status": "available", "expires_at": None, "scopes": "",
                      "connected_at": None, "credential_type": "none",
                  })
        if "managed" in item["auth_methods"]:
            try:
                uniconnect.profile_for(connector_id)
                item["account"] = uniconnect.account((connector_id, context.user_id, context.tenant_id))
            except oauth.OAuthError:
                status["status"] = "reauthorization_required"
        if "zhiying" in item["auth_methods"]:
            try:
                item["account"] = uniconnect.account((connector_id, context.user_id, context.tenant_id))
                name = "ZHIYING_PUBLIC_URL" if os.getenv("ZHIYING_PUBLIC_URL") else "ZHIYING_URL"
                item["key_url"] = uniconnect.trusted_url(name) + "/#agent"
            except oauth.OAuthError:
                status["status"] = "reauthorization_required"
        if "enterprise" in item["auth_methods"]:
            from app.connectors import enterprise

            try:
                enterprise.identity(context.user_id, context.tenant_id)
                if status["status"] == "disconnected":
                    status["status"] = "available"
                elif status["status"] == "enterprise_suspended":
                    status["status"] = "reauthorization_required"
            except oauth.OAuthError:
                status["status"] = "reauthorization_required"
            item["automatic"] = True
        client_status = oauth.oauth_client_status(connector_id) if "oauth" in item["auth_methods"] else {}
        items.append({
            **item,
            **status,
            "has_credentials": connector_id in credential_ids,
            "oauth_app_configured": client_status.get("configured", False),
            "oauth_callback_url": callback_url,
        })
    items.sort(key=lambda item: (item["name"].lower(), item["id"]))
    return {"items": items}


@router.get("/desktop")
async def list_desktop_connectors(context: AuthContext = Depends(auth.get_auth_context)):
    """List the signed-in member's explicitly assigned OAuth MCP connectors.

    Desktop clients use their UniEmployee bearer session and call the invoke
    endpoint below. Provider credentials are never returned to the client.
    """
    items = []
    for connector_id in catalog.assigned_connector_ids(context.user_id, context.tenant_id):
        connector = catalog.get_connector(connector_id)
        if not connector:
            continue
        config = connector.get("config") or {}
        if not oauth.uses_user_credentials(config):
            continue
        status = oauth.connection_status(connector_id, context.user_id, context.tenant_id)
        items.append({
            "id": connector_id,
            "name": connector.get("name") or connector_id,
            "description": connector.get("description") or "",
            "status": status["status"],
            "credential_type": status.get("credential_type"),
            "scopes": status.get("scopes", ""),
            "connected_at": status.get("connected_at"),
        })
    items.sort(key=lambda item: (item["name"].lower(), item["id"]))
    return {"items": items}


@router.post("/{connector_id}/discover")
async def discover_connector(
    connector_id: str,
    admin: dict = Depends(auth.require_admin),
):
    """Run the OpenWork-style service-discovery check before OAuth setup."""
    connector = catalog.get_connector(connector_id)
    if not connector:
        raise HTTPException(404, "连接器不存在")
    try:
        return await oauth.discover_oauth_service(connector_id)
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{connector_id}/oauth-app")
async def get_connector_oauth_app(
    connector_id: str,
    admin: dict = Depends(auth.require_admin),
):
    connector = catalog.get_connector(connector_id)
    if not connector:
        raise HTTPException(404, "连接器不存在")
    client = oauth.oauth_client_status(connector_id)
    try:
        callback_url = _connector_oauth_redirect_uri()
    except HTTPException:
        callback_url = None
    return {**client, "callback_url": callback_url,
            "managed_rest": (connector.get("config") or {}).get("auth_type") == uniconnect.GENERIC,
            "managed_desk": (connector.get("config") or {}).get("auth_type") in (uniconnect.MODE, uniconnect.ENTERPRISE),
            "managed_enterprise": (connector.get("config") or {}).get("auth_type") == uniconnect.ENTERPRISE,
            "oauth_enabled": oauth.is_oauth_config(connector.get("config") or {})}


@router.put("/{connector_id}/oauth-app")
async def save_connector_oauth_app(
    connector_id: str,
    body: OAuthAppInput,
    admin: dict = Depends(auth.require_admin),
):
    connector = catalog.get_connector(connector_id)
    if not connector:
        raise HTTPException(404, "连接器不存在")
    try:
        result = await oauth.configure_oauth_client(
            connector_id, body.client_id, body.client_secret
        )
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        result["callback_url"] = _connector_oauth_redirect_uri()
    except HTTPException:
        result["callback_url"] = None
    return result


@router.post("/{connector_id}/personal-access-token")
async def connect_personal_access_token(
    connector_id: str,
    body: PersonalAccessTokenInput,
    context: AuthContext = Depends(auth.get_auth_context),
):
    if connector_id not in _visible_oauth_connectors(context):
        raise HTTPException(404, "没有找到当前用户可用的连接器。")
    connector = catalog.get_connector(connector_id) or {}
    config = connector.get("config") or {}
    if not oauth.uses_personal_token(config):
        raise HTTPException(422, "该连接器不支持 Personal Access Token。")
    try:
        _, discovered, policy = await mcp_runtime.connector_tools(
            connector_id, context.user_id, context.tenant_id,
            bearer_token=body.token,
        )
        tools = mcp_runtime.visible_tools(discovered, policy)
        if not tools:
            raise oauth.OAuthError("MCP 没有返回可用的只读工具。")
        oauth.store_personal_access_token(
            connector_id, context.user_id, context.tenant_id, body.token
        )
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            422,
            f"MCP 连接检查失败（{type(exc).__name__}），请确认 Token 有效且允许访问 MCP。",
        ) from exc
    await _invalidate_connector_runtime(connector_id, context.user_id)
    return {
        "ok": True,
        "status": "connected",
        "credential_type": "github_pat" if connector_id == "github" else "personal_access_token",
        "tools": [mcp_runtime.tool_summary(tool) for tool in tools],
    }


async def _prepare_enterprise(connector_id, context):
    config = (catalog.get_connector(connector_id) or {}).get("config") or {}
    if config.get("auth_type") != uniconnect.ENTERPRISE:
        return
    from app.connectors import enterprise

    key = (connector_id, context.user_id, context.tenant_id)
    try:
        await enterprise.ensure(key)
    except Exception as exc:
        enterprise.suspend(key)
        enterprise.prepare_error(exc)
        raise HTTPException(409, "企业身份匹配失败，请联系管理员检查知应账号映射。") from None


@router.get("/{connector_id}/tools")
async def discover_connector_tools(
    connector_id: str,
    context: AuthContext = Depends(auth.get_auth_context),
):
    if connector_id not in _visible_oauth_connectors(context):
        raise HTTPException(404, "没有找到当前用户可用的连接器。")
    await _prepare_enterprise(connector_id, context)
    status = oauth.connection_status(connector_id, context.user_id, context.tenant_id)
    if not oauth.runtime_connection_usable(status):
        raise HTTPException(409, "请先连接该 MCP 服务账号。")
    try:
        _, discovered, policy = await mcp_runtime.connector_tools(
            connector_id, context.user_id, context.tenant_id
        )
    except oauth.OAuthError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"MCP 工具目录读取失败（{type(exc).__name__}）。") from exc
    tools = mcp_runtime.visible_tools(discovered, policy)
    return {"count": len(tools), "tools": [mcp_runtime.tool_summary(tool) for tool in tools]}


def _check_desk_authorization(config, connector_id, context):
    if config.get("auth_type") in uniconnect.MODES:
        status = oauth.connection_status(connector_id, context.user_id, context.tenant_id)
        if not oauth.runtime_connection_usable(status):
            raise HTTPException(409, "业务授权已失效，请重新绑定。")


@router.post("/{connector_id}/tools/{tool_name}/test")
async def test_connector_tool(
    connector_id: str,
    tool_name: str,
    body: McpToolTestInput,
    context: AuthContext = Depends(auth.get_auth_context),
):
    if connector_id not in _visible_oauth_connectors(context):
        raise HTTPException(404, "没有找到当前用户可用的连接器。")
    await _prepare_enterprise(connector_id, context)
    status = oauth.connection_status(connector_id, context.user_id, context.tenant_id)
    if not oauth.runtime_connection_usable(status):
        raise HTTPException(409, "请先连接该 MCP 服务账号。")
    connector = catalog.get_connector(connector_id) or {}
    config = connector.get("config") or {}
    try:
        _, discovered, policy = await mcp_runtime.connector_tools(
            connector_id, context.user_id, context.tenant_id
        )
        tools = mcp_runtime.visible_tools(discovered, policy)
        tool = next((item for item in tools if item.name == tool_name), None)
        if tool is None:
            raise HTTPException(404, "工具不存在或未获连接器策略授权。")
        metadata = getattr(tool, "metadata", None) or {}
        if metadata.get("readOnlyHint") is not True:
            raise HTTPException(403, "工具测试仅开放 MCP 服务标记为只读的工具。")
        result = await tool.ainvoke(body.arguments)
    except HTTPException:
        raise
    except oauth.OAuthError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        _check_desk_authorization(config, connector_id, context)
        raise HTTPException(502, f"工具调用失败（{type(exc).__name__}）。") from exc
    _check_desk_authorization(config, connector_id, context)
    return {"tool": tool_name, "result": mcp_runtime.serialize_tool_result(result)}


@router.post("/{connector_id}/tools/{tool_name}/invoke")
async def invoke_assigned_connector_tool(
    connector_id: str,
    tool_name: str,
    body: McpToolTestInput,
    context: AuthContext = Depends(auth.get_auth_context),
):
    """Invoke a user-assigned MCP tool through the credential-holding server.

    This is the desktop app seam: the caller must hold the user's session,
    connector assignment and provider credentials stay server-side, and the
    connector's tool policy is applied before every call.
    """
    if not catalog.is_connector_assigned_to_user(
            connector_id, context.user_id, context.tenant_id):
        raise HTTPException(404, "没有找到分配给当前用户的连接器。")
    connector = catalog.get_connector(connector_id)
    if not connector:
        raise HTTPException(404, "连接器不存在或已停用。")
    config = connector.get("config") or {}
    if not oauth.uses_user_credentials(config):
        raise HTTPException(409, "该连接器尚未支持桌面端远程授权调用。")
    await _prepare_enterprise(connector_id, context)
    status = oauth.connection_status(connector_id, context.user_id, context.tenant_id)
    if not oauth.runtime_connection_usable(status):
        raise HTTPException(409, "请先在个人连接器页面完成授权。")
    try:
        _, discovered, policy = await mcp_runtime.connector_tools(
            connector_id, context.user_id, context.tenant_id)
        tools = mcp_runtime.visible_tools(discovered, policy)
        tool = next((item for item in tools if item.name == tool_name), None)
        if tool is None:
            raise HTTPException(404, "工具不存在或未获连接器策略授权。")
        result = await tool.ainvoke(body.arguments)
    except HTTPException:
        raise
    except oauth.OAuthError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        _check_desk_authorization(config, connector_id, context)
        raise HTTPException(502, f"工具调用失败（{type(exc).__name__}）。") from exc
    _check_desk_authorization(config, connector_id, context)
    return {
        "connector_id": connector_id,
        "tool": tool_name,
        "result": mcp_runtime.serialize_tool_result(result, max_chars=None),
        "is_error": False,
    }


@router.post("/{connector_id}/oauth/start")
async def start_connector_oauth(
    connector_id: str,
    context: AuthContext = Depends(auth.get_auth_context),
):
    if connector_id not in _visible_oauth_connectors(context):
        raise HTTPException(404, "没有找到当前用户可用的 OAuth 连接器。")
    try:
        authorization_url = await oauth.begin_authorization(
            connector_id,
            context.user_id,
            context.tenant_id,
            _connector_oauth_redirect_uri(),
        )
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"authorization_url": authorization_url}


async def _invalidate_connector_runtime(connector_id: str, user_id: str) -> None:
    for employee_id in resources.employees_using_connector(connector_id):
        await runtime.invalidate_user_runtime(employee_id, user_id)


@router.delete("/{connector_id}/oauth")
async def disconnect_connector_oauth(
    connector_id: str,
    context: AuthContext = Depends(auth.get_auth_context),
):
    # Deletion is scoped by credential ownership, independent of current grants.
    config = (catalog.get_connector(connector_id) or {}).get("config") or {}
    if config.get("auth_type") == uniconnect.ENTERPRISE:
        raise HTTPException(409, "企业连接器由管理员管理，无需个人解绑。")
    managed = uniconnect.binding((connector_id, context.user_id, context.tenant_id))
    removed = oauth.disconnect(connector_id, context.user_id, context.tenant_id)
    if removed:
        if managed:
            await uniconnect.drain()
        audit.log("disconnect", "connector", connector_id, admin={"id": context.user_id, "username": context.username})
        await _invalidate_connector_runtime(connector_id, context.user_id)
    return {"ok": True, "disconnected": removed}


@router.get("/oauth/callback", name="connector_oauth_callback")
async def connector_oauth_callback(
    code: str | None = Query(default=None, max_length=4096),
    state: str | None = Query(default=None, max_length=256),
    error: str | None = Query(default=None, max_length=128),
):
    """Consume the one-time server-side state and exchange the OAuth code."""
    if not state:
        return RedirectResponse("/app/my-connectors?oauth=failed&reason=missing_state", status_code=303)
    try:
        if error:
            oauth.consume_denied_authorization(state)
            return RedirectResponse("/app/my-connectors?oauth=denied", status_code=303)
        if not code:
            oauth.consume_denied_authorization(state)
            return RedirectResponse("/app/my-connectors?oauth=failed&reason=missing_code", status_code=303)
        details = await oauth.finish_authorization(code, state)
        await _invalidate_connector_runtime(details["connector_id"], details["user_id"])
        return RedirectResponse("/app/my-connectors?oauth=connected", status_code=303)
    except oauth.OAuthError:
        return RedirectResponse("/app/my-connectors?oauth=failed&reason=exchange", status_code=303)


@router.get("/managed/zhiying/settings")
async def desk_settings(admin: dict = Depends(auth.require_admin)):
    try:
        return {"url": uniconnect.endpoint()}
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from None


class EnterpriseResetInput(BaseModel):
    user_id: str = Field(min_length=1, max_length=100)


@router.post("/{connector_id}/enterprise/reset")
async def reset_enterprise(connector_id: str, body: EnterpriseResetInput, admin: dict = Depends(auth.require_admin)):
    tenant = admin["tenant_id"]
    user = catalog.get_user(body.user_id)
    config = (catalog.get_connector(connector_id) or {}).get("config") or {}
    if config.get("auth_type") != uniconnect.ENTERPRISE or not user or user["tenant_id"] != tenant:
        raise HTTPException(404, "当前租户的企业连接器或用户不存在。")
    key = (connector_id, body.user_id, tenant)
    with uniconnect.transaction() as con:
        uniconnect.detach(con, uniconnect.WHERE, key)
        con.execute("DELETE FROM connector_oauth_connections WHERE " + uniconnect.WHERE, key)
    await uniconnect.drain()
    await _invalidate_connector_runtime(connector_id, body.user_id)
    audit.log("reset", "zhiying_enterprise_grant", connector_id, admin=admin)
    return {"ok": True}


class EnterpriseDirectoryInput(BaseModel):
    value: str = Field(min_length=1, max_length=100)
    account_id: int = Field(gt=0, le=9007199254740991)


class EnterpriseDirectoryDelete(BaseModel):
    value: str = Field(min_length=1, max_length=100)


async def _directory(admin, action, value=None, account_id=None):
    from app.connectors import enterprise

    try:
        return await enterprise.directory(admin["tenant_id"], action, value, account_id)
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception as exc:
        enterprise.prepare_error(exc)
        raise HTTPException(502, "知应身份目录暂不可用，请检查服务配置。") from None


@router.get("/managed/zhiying/directory")
async def list_enterprise_directory(admin: dict = Depends(auth.require_admin)):
    return await _directory(admin, "list")


@router.post("/managed/zhiying/directory")
async def create_enterprise_directory(body: EnterpriseDirectoryInput, admin: dict = Depends(auth.require_admin)):
    result = await _directory(admin, "create", body.value, body.account_id)
    audit.log("create", "zhiying_enterprise_mapping", admin=admin)
    return result


class EnterpriseDirectoryImport(BaseModel):
    entries: list[EnterpriseDirectoryInput] = Field(min_length=1, max_length=200)


@router.post("/managed/zhiying/directory/import")
async def import_enterprise_directory(body: EnterpriseDirectoryImport, admin: dict = Depends(auth.require_admin)):
    import asyncio
    from app.connectors import enterprise

    # 先校验整批格式，避免明显错误导致部分写入。
    try:
        values = [enterprise._value(enterprise.source()[0], row.value) for row in body.entries]
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from None
    if len(set(values)) != len(values) or len({row.account_id for row in body.entries}) != len(values):
        raise HTTPException(422, "导入中存在重复身份或知应账号。")
    semaphore = asyncio.Semaphore(5)

    async def save(index, row):
        async with semaphore:
            try:
                await enterprise.directory(admin["tenant_id"], "create", row.value, row.account_id)
                return None
            except oauth.OAuthError as exc:
                return {"row": index + 1, "error": str(exc)}
            except Exception:
                return {"row": index + 1, "error": "知应目录暂不可用。"}

    tasks = [asyncio.create_task(save(i, row)) for i, row in enumerate(body.entries)]
    _, pending = await asyncio.wait(tasks, timeout=45)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    results = [
        {"row": i + 1, "error": "请求超时，请核对目录后重试。"} if task in pending else task.result()
        for i, task in enumerate(tasks)
    ]
    failures = [item for item in results if item]
    audit.log("import", "zhiying_enterprise_mapping", admin=admin,
              after={"created": len(results) - len(failures), "failed": len(failures)})
    return {"created": len(results) - len(failures), "failures": failures}


@router.delete("/managed/zhiying/directory")
async def delete_enterprise_directory(body: EnterpriseDirectoryDelete, admin: dict = Depends(auth.require_admin)):
    result = await _directory(admin, "delete", body.value)
    audit.log("delete", "zhiying_enterprise_mapping", admin=admin)
    return result


@router.get("/managed/providers")
async def managed_providers(admin: dict = Depends(auth.require_admin)):
    from app.connectors.providers import profiles
    try:
        return [{"label": p.name, "value": p.endpoint} for p in profiles().values()]
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from None


class DeskKeyInput(BaseModel):
    token: SecretStr
    confirm_id: str | None = None


@router.post("/{connector_id}/zhiying")
async def bind_desk(connector_id: str, body: DeskKeyInput,
                    context: AuthContext = Depends(auth.get_auth_context)):
    return await _bind(connector_id, body, context, "zhiying")


@router.post("/{connector_id}/managed")
async def bind_provider(connector_id: str, body: DeskKeyInput,
                        context: AuthContext = Depends(auth.get_auth_context)):
    return await _bind(connector_id, body, context, "managed")


async def _bind(connector_id, body, context, method):
    item = _visible_oauth_connectors(context).get(connector_id)
    if not item or method not in item["auth_methods"]:
        raise HTTPException(404, "未分配该业务服务。")
    key = (connector_id, context.user_id, context.tenant_id)
    token = body.token.get_secret_value().strip()
    try:
        if (catalog.get_connector(connector_id) or {}).get("config", {}).get("auth_type") == uniconnect.ENTERPRISE:
            raise oauth.OAuthError("企业连接器无需个人绑定。")
        if body.confirm_id is None:
            profile = uniconnect.profile_for(connector_id)
            return {"account": await profile.inspect(token) if profile else await uniconnect.inspect_key(token)}
        account = await uniconnect.bind(key, token, body.confirm_id)
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from None
    except PermissionError:
        raise HTTPException(422, "业务系统未接受该密钥。") from None
    except Exception as exc:
        # Never echo upstream bodies, credentials, management session or SQL parameters.
        import logging
        logging.getLogger(__name__).warning("业务绑定失败 %s", type(exc).__name__)
        raise HTTPException(502, "业务系统或网关暂时无法完成授权，请联系管理员检查服务配置。") from None
    await _invalidate_connector_runtime(connector_id, context.user_id)
    audit.log("bind", "connector", connector_id,
              admin={"id":context.user_id, "username":context.username})
    return {"account": account, "status": "connected"}
