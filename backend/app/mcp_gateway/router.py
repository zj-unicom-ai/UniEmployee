"""`/mcp/agent` 对外网关：基于 FastMCP 构建，鉴权/能力分发走本模块。

项目里已经有一个入站 MCP 的参照实现——`app/mcp_servers/market_research.py`
用 FastMCP 的 `@mcp.tool` + `mcp.http_app(transport="streamable-http")`
挂载了一个面向外部采集智能体的 MCP server。本模块按同样的方式挂载，
但鉴权模型不同：market_research 是单一共享 Bearer token（一个租户一个
密钥），这里的网关是"每个用户自己签发/撤销令牌"（见 `tokens.py`），
连接器和数字员工均通过固定工具集合分发。

鉴权通过一个 ASGI 中间件完成（而不是 FastMCP 工具内部校验），这样
`tools/list`（协议自描述）也需要有效令牌才能访问，和 market_research
的 `BearerTokenASGI` 思路一致，只是校验逻辑换成 `tokens.verify_token`
的强制反查版本。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_request
from pydantic import BaseModel, Field

from app import auth, catalog
from app.employee_gateway import policy, publications
from app.employee_gateway.skill_export import build_skill
from app.mcp_gateway import capabilities, tokens

log = logging.getLogger("app.mcp.gateway")


def _resource_url(request: Request) -> str:
    """推导本次请求对应的 resource URL（RFC 8707 的 resource 值）。

    优先使用显式配置的公网地址；未配置时回退请求本身的 scheme+host。
    自托管部署场景下管理员应配置 `MCP_GATEWAY_PUBLIC_URL`，否则反向代理
    后面的 Host 头不一定可信。
    """
    import os

    configured = os.environ.get("MCP_GATEWAY_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return f"{configured}/mcp/agent"
    return str(request.base_url).rstrip("/") + "/mcp/agent"


def _current_principal() -> tokens.Principal:
    """从当前 FastMCP 请求上下文里取出已校验的调用身份。

    依赖 `GatewayAuthASGI` 中间件已经把校验结果塞进
    `request.state.mcp_gateway_principal`；工具函数内部直接读取，
    不重复做一遍令牌校验。
    """
    request = get_http_request()
    principal = getattr(request.state, "mcp_gateway_principal", None)
    if principal is None:
        raise PermissionError("网关未完成鉴权（中间件未生效），拒绝执行。")
    return principal


def build_gateway_mcp() -> tuple[FastMCP, Any]:
    mcp = FastMCP("UniEmployee Connect")

    @mcp.tool
    async def search_capabilities(query: str, limit: int = 5) -> dict:
        """按关键词检索当前可用的能力（已连接的外部连接器工具 + 开放的内部工具）。

        返回匹配的能力名称和摘要；真正执行请调用 execute_capability，
        name 参数必须是本工具返回过的精确值。
        """
        principal = _current_principal()
        if not principal.has_scope("mcp:read"):
            return {"error": "insufficient_scope", "message": "令牌缺少 mcp:read 权限。"}
        caps = await capabilities.list_capabilities(principal.user_id, principal.tenant_id)
        matches = capabilities.search(caps, query, limit)
        if not matches:
            return {"matches": [], "hint": "没有匹配的能力，换个关键词试试。"}
        return {"matches": matches}

    @mcp.tool
    async def execute_capability(name: str, arguments: dict | None = None) -> dict:
        """执行一个能力；name 必须是 search_capabilities 返回过的精确值。"""
        principal = _current_principal()
        if not principal.has_scope("mcp:write"):
            return {"error": "insufficient_scope", "message": "令牌缺少 mcp:write 权限，无法执行能力。"}
        try:
            return await capabilities.execute(
                name,
                arguments or {},
                user_id=principal.user_id,
                tenant_id=principal.tenant_id,
            )
        except PermissionError as exc:
            return {"error": "policy_blocked", "message": str(exc)}
        except LookupError as exc:
            return {"error": "unknown_capability", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001 - 网关对外，必须兜底不泄露堆栈
            return {"error": "execution_failed", "message": f"能力执行失败（{type(exc).__name__}）。"}

    from .employee_tools import register_employee_tools
    register_employee_tools(mcp, _current_principal)
    http_app = mcp.http_app(path="/agent", transport="streamable-http", stateless_http=True)
    return mcp, http_app


class GatewayAuthASGI:
    """用 `tokens.verify_token` 保护入站 MCP 请求的轻量 ASGI 包装。

    对标 market_research 的 `BearerTokenASGI`，但校验逻辑换成本网关
    的强制反查版本（撤销立即生效、用户状态反查），并把校验结果写进
    `request.state`，供工具函数通过 `_current_principal()` 读取，而
    不是让每个工具自己重新解析 Authorization 头。
    """

    def __init__(self, app, resource_url_builder):
        self.app = app
        self._resource_url_builder = resource_url_builder

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        authorization = next(
            (value.decode("latin-1") for key, value in scope.get("headers", [])
             if key.lower() == b"authorization"),
            None,
        )
        try:
            principal = tokens.verify_token(authorization)
        except tokens.GatewayTokenError as exc:
            resource = self._resource_url_builder(scope)
            response = JSONResponse(
                status_code=401,
                content={"error": "invalid_token", "message": str(exc)},
                headers={"WWW-Authenticate": f'Bearer resource_metadata="{resource}"'},
            )
            await response(scope, receive, send)
            return

        scope.setdefault("state", {})
        scope["state"]["mcp_gateway_principal"] = principal
        await self.app(scope, receive, send)


def _scope_resource_url(scope) -> str:
    import os

    configured = os.environ.get("MCP_GATEWAY_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return f"{configured}/mcp/agent"
    scheme = scope.get("scheme", "http")
    headers = dict(scope.get("headers") or [])
    host = headers.get(b"host", b"").decode("latin-1") or "localhost"
    return f"{scheme}://{host}/mcp/agent"


def mount_gateway_mcp(app) -> None:
    """挂载网关：`/mcp/agent` 这个路径本身承载 FastMCP 的 Streamable HTTP 端点。"""
    server, http_app = build_gateway_mcp()
    app.state.gateway_mcp_server = server
    app.state.gateway_mcp_http_app = http_app
    app.mount("/mcp", GatewayAuthASGI(http_app, _scope_resource_url), name="mcp-gateway")
    log.info("MCP 网关已启用：/mcp/agent")


@asynccontextmanager
async def gateway_mcp_lifespan(app):
    """Start the mounted FastMCP app's task group with the parent lifespan."""
    http_app = getattr(app.state, "gateway_mcp_http_app", None)
    if http_app is None:
        yield
        return
    async with http_app.lifespan(http_app):
        yield


# ---------------------------------------------------------------------------
# RFC 9728 发现端点 + 网关令牌自助管理（REST，走现有登录态）
# ---------------------------------------------------------------------------

discovery_router = APIRouter(tags=["mcp-gateway"])


@discovery_router.get("/.well-known/oauth-protected-resource/mcp/agent")
async def protected_resource_metadata(request: Request):
    """RFC 9728 发现端点：第三方 MCP 客户端据此找到鉴权方式。

    UniEmployee 当前网关令牌不是标准 OAuth2 access token（见
    `tokens.py` 的设计说明：不透明随机串 + 强制反查，不是完整的 OAuth2
    授权码流程），所以 `authorization_servers` 留空，改在
    `uniemployee_token_endpoint` 扩展字段里指向令牌自助发放页面。
    第三方客户端若严格要求标准 OAuth2 流程，需要后续补一条标准授权码
    端点——这是本阶段之外的工作。
    """
    resource = _resource_url(request)
    return JSONResponse(
        {
            "resource": resource,
            "authorization_servers": [],
            "scopes_supported": sorted(tokens.VALID_SCOPES),
            "bearer_methods_supported": ["header"],
            "uniemployee_token_endpoint": "/api/mcp-gateway/tokens",
        }
    )


gateway_tokens_router = APIRouter(prefix="/api/mcp-gateway", tags=["mcp-gateway"])


class _IssueTokenInput(BaseModel):
    client_name: str = Field(default="", max_length=128)
    employee_ids: list[str] = Field(default_factory=list, max_length=500)
    scopes: list[str] = Field(default_factory=lambda: ["mcp:read", "mcp:write"])


def _available(context) -> dict:
    try:
        return policy.owner_access(context.user_id, context.tenant_id)[1]
    except policy.GatewayError as exc:
        raise HTTPException(403, str(exc)) from exc


@gateway_tokens_router.get("/employees")
async def gateway_employees(request: Request, context=Depends(auth.require_permission("employee:use"))):
    allowed = _available(context)
    items = [{"id": row["id"], "name": row["name"],
              "description": allowed[row["id"]].description or row["role"],
              "skill_enabled": allowed[row["id"]].skill_enabled}
             for row in catalog.list_employees_meta() if row["id"] in allowed]
    return {"items": items, "endpoint": _resource_url(request)}


@gateway_tokens_router.get("/employees/{emp_id}/skill")
async def download_employee_skill(emp_id: str, context=Depends(auth.require_permission("employee:use"))):
    # 管理员可分发本租户发布包。执行时仍须持有本人有权使用该员工的令牌。
    configs = publications.for_tenant(context.tenant_id) if context.allows("*") else _available(context)
    config = configs.get(emp_id)
    employee = catalog.get_employee_config(emp_id) if config and config.enabled and config.skill_enabled else None
    if not employee:
        raise HTTPException(404, "该员工未开放 Skill 下载")
    filename, content = build_skill(emp_id, employee["name"], config.description or employee["role"])
    return Response(content, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store",
    })


@gateway_tokens_router.get("/approvals")
async def list_my_gateway_approvals(context=Depends(auth.require_permission("employee:use"))):
    from app import approvals
    return {"items": approvals.pending_gateway_approvals(context.user_id, context.tenant_id)}


@gateway_tokens_router.get("/tokens")
async def list_my_gateway_tokens(
    context=Depends(auth.require_permission("employee:use")),
):
    return {"items": tokens.list_tokens(context.user_id, context.tenant_id)}


@gateway_tokens_router.post("/tokens")
async def issue_my_gateway_token(
    body: _IssueTokenInput,
    context=Depends(auth.require_permission("employee:use")),
):
    try:
        issued = tokens.issue_token(
            context.user_id,
            context.tenant_id,
            client_name=body.client_name,
            scopes=body.scopes,
            employee_ids=body.employee_ids,
        )
    except tokens.GatewayTokenError as exc:
        raise HTTPException(422, str(exc)) from exc
    return issued


@gateway_tokens_router.delete("/tokens/{token_id}")
async def revoke_my_gateway_token(
    token_id: str,
    context=Depends(auth.require_permission("employee:use")),
):
    ok = tokens.revoke_token(token_id, context.user_id, context.tenant_id)
    return {"ok": ok}
