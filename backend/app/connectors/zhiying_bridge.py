"""UniConnect → 知应企业身份桥接。工单写入需要平台审批。"""

import json
import os
from typing import Literal
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.connectors.gateway_identity import HEADER, ISSUER, IdentityVerifier


def create_app(base, secret, bindings, audiences, *, managed=False, publish_rest=False, publish_workflow=False):
    url = urlsplit(base)
    if (
        url.scheme != "https"
        and not (url.scheme == "http" and url.hostname == "127.0.0.1")
        or url.username
        or url.query
        or url.fragment
    ):
        raise ValueError("Use a trusted HTTPS desk URL or loopback")
    verifier = IdentityVerifier(secret)
    server = FastMCP(
        "zhiying-read", stateless_http=True, json_response=True, host="0.0.0.0"
    )
    readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False)

    def resolve(request, route):
        principal = verifier.verify(request.headers.get(HEADER), audiences.get(route))
        entry = bindings(principal) if managed else bindings().get(principal)
        if not entry or not (entry.get("identity") or (entry.get("username") and entry.get("token"))):
            raise PermissionError
        return principal, entry

    async def query(request, route, tool=None, arguments=None, *, audience_route=None):
        principal, entry = resolve(request, audience_route or route)
        if entry.get("identity"):
            from app.connectors import enterprise

            purpose = "tickets" if route == "rest" or tool == "list_service_tickets" else "ticket"
            try:
                return await enterprise.request(
                    entry["identity"], purpose, entry["id"],
                    (arguments or {}).get("id") if purpose == "ticket" else None,
                )
            except (ValueError, httpx.HTTPError):
                raise PermissionError("知应企业授权不可用。") from None
        async with httpx.AsyncClient(
            headers={"Authorization": "Bearer " + entry["token"]},
            trust_env=False,
            timeout=10,
        ) as client:
            me = await client.get(base + "/api/me")
            if me.status_code not in (200, 401, 403):
                me.raise_for_status()
            if (
                me.status_code != 200
                or me.json().get("username") != entry["username"]
                or (managed and str(me.json().get("id")) != entry["id"])
            ):
                if managed:
                    from app.connectors.uniconnect import invalidate

                    invalidate(principal)
                raise PermissionError("知应授权已失效，请在连接器中重新绑定。")
            if route == "rest":
                result = await client.get(base + "/api/tickets")
                result.raise_for_status()
                return result.json()
            async with streamable_http_client(base + "/mcp", http_client=client) as (
                rx,
                tx,
                _,
            ):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    result = await session.call_tool(tool, arguments or {})
            if result.isError:
                raise PermissionError
            return json.loads(result.content[0].text)

    @server.custom_route("/tickets", methods=["GET"])
    async def tickets(request: Request):
        try:
            return JSONResponse(await query(request, "rest"))
        except PermissionError:
            return JSONResponse({"error": "未授权访问知应"}, status_code=403)

    @server.tool(annotations=readonly)
    async def list_service_tickets(ctx: Context):
        """查询当前用户在知应的工单。"""
        rows = await query(ctx.request_context.request, "mcp", "list_service_tickets")
        if not isinstance(rows, list):
            raise ValueError("知应未返回工单列表")
        # FastMCP flattens native lists into separate blocks and drops empty lists.
        # One JSON block preserves the difference between [] and missing content.
        return json.dumps(rows, ensure_ascii=False)

    if managed and publish_rest:
        # 共享网关只对该 MCP 上游传递签名身份，不开启全局 REST 身份转发。
        @server.tool(name="rest", annotations=readonly)
        async def rest(ctx: Context):
            """通过知应 REST 接口查询本人工单。"""
            request = ctx.request_context.request
            rows = await query(request, "rest", audience_route="mcp")
            if not isinstance(rows, list):
                raise ValueError("知应未返回工单列表")
            return json.dumps(rows, ensure_ascii=False)

    @server.tool(annotations=readonly)
    async def get_service_ticket(id: int, ctx: Context):
        """按数字编号查询本人工单详情。"""
        return await query(
            ctx.request_context.request, "mcp", "get_service_ticket", {"id": id}
        )

    if managed and publish_workflow:
        from app.connectors import desk_workflow, enterprise

        async def workflow(ctx, purpose, payload, *, write=False):
            _, entry = resolve(ctx.request_context.request, "mcp")
            if not entry.get("identity"):
                raise PermissionError("仅企业身份可以使用工单工作流。")
            if write and not desk_workflow.approved(entry, purpose, payload):
                raise PermissionError("请先在 UniEmployee 确认此工单操作。")
            payload = dict(payload)
            payload.pop("confirmed", None)
            try:
                return await enterprise.workflow_request(entry["identity"], entry["id"], purpose, payload)
            except (ValueError, httpx.HTTPError) as exc:
                raise PermissionError(str(exc)) from None

        @server.tool(annotations=readonly)
        async def get_current_user(ctx: Context):
            """核对当前知应账号、姓名和部门。"""
            _, entry = resolve(ctx.request_context.request, "mcp")
            if not entry.get("identity"):
                raise PermissionError
            return await enterprise.request(entry["identity"], "resolve")

        @server.tool(annotations=readonly)
        async def consult_service_desk(question: str, ctx: Context):
            """查询知应已发布的 FAQ，未命中时返回工单草稿。展示草稿并等待用户确认。"""
            return await workflow(ctx, "consult", {"question": question})

        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
        async def submit_service_ticket(
            confirmed: Literal[True], key: str, title: str, description: str,
            department: desk_workflow.Department, ctx: Context,
        ):
            """用户确认草稿并通过平台审批后提交。重试沿用草稿 key。"""
            args = desk_workflow.SubmitArgs(
                confirmed=confirmed, key=key, title=title, description=description, department=department,
            ).model_dump(mode="json")
            return await workflow(ctx, "submit", args, write=True)

        @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
        async def review_service_ticket(
            id: int, version: int, action: Literal["close", "reopen"],
            confirmed: Literal[True], ctx: Context, note: str = "",
        ):
            """先查询详情，用户明确确认后验收本人待确认工单。退回时填写原因。"""
            args = desk_workflow.ReviewArgs(
                id=id, version=version, action=action, confirmed=confirmed, note=note,
            ).model_dump(mode="json")
            return await workflow(ctx, "review", args, write=True)

        @server.tool(annotations=readonly)
        async def query_system_tickets(
            ctx: Context, id: int | None = None, status: str | None = None,
            department: str | None = None, page: int | None = None,
        ):
            """知应管理员查询全平台工单统计或分页列表。仅知应管理员可用。"""
            payload = {k: v for k, v in dict(id=id, status=status, department=department, page=page).items()
                       if v is not None}
            return await workflow(ctx, "system", payload)

    return server.streamable_http_app()


def managed_app():
    """Dedicated adapter process with catalog access and no management session."""
    from app.connectors import uniconnect

    return create_app(
        uniconnect.trusted_url("ZHIYING_URL"),
        os.environ["IDENTITY_CLAIMS_SECRET"],
        uniconnect.lookup,
        {k: os.getenv("ZHIYING_" + k.upper() + "_AUD") for k in ("rest", "mcp")},
        managed=True,
        publish_rest=os.getenv("ZHIYING_PUBLISH_REST_TOOL") == "1",
        publish_workflow=os.getenv("ZHIYING_TICKET_WORKFLOW") == "1",
    )


def from_env():
    bindings = Path(os.environ["ZHIYING_BINDINGS"])

    def read_bindings():
        if bindings.stat().st_mode & 0o077:
            raise PermissionError
        return json.loads(bindings.read_text())

    return create_app(
        os.environ["ZHIYING_URL"].rstrip("/"),
        os.environ["IDENTITY_CLAIMS_SECRET"],
        read_bindings,
        {k: os.getenv("ZHIYING_" + k.upper() + "_AUD") for k in ("rest", "mcp")},
    )
