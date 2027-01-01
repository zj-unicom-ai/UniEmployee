"""Single-worker, read-only UniConnect → 知应 bridge. No shared business credential."""

import json
import os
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


def create_app(base, secret, bindings, audiences, *, managed=False, publish_rest=False):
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
