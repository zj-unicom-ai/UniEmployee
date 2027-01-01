"""One stateless MCP endpoint per configured REST provider."""

import inspect
import json
import os

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from app.connectors import providers, uniconnect
from app.connectors.gateway_identity import HEADER, IdentityVerifier


async def execute(profile, principal, tool, params):
    entry = uniconnect.lookup(principal, profile)
    if not entry:
        raise PermissionError
    try:
        account = await profile.inspect(entry["token"])
        if any(account[k] != entry[k] for k in ("id", "username")):
            raise PermissionError
    except PermissionError:
        uniconnect.invalidate(principal)
        raise
    return await profile.get(entry["token"], tool.path, params)


def create_app():
    profile = providers.resolve(os.environ["UNICONNECT_PROVIDER_ENDPOINT"])
    verifier = IdentityVerifier(os.environ["IDENTITY_CLAIMS_SECRET"])
    server = FastMCP(profile.name, stateless_http=True, json_response=True)

    def register(name, tool):
        async def invoke(ctx: Context, **kwargs):
            try:
                principal = verifier.verify(
                    ctx.request_context.request.headers.get(HEADER), profile.audience
                )
                params = {k: kwargs[k] for k in tool.params if kwargs.get(k) is not None}
                return json.dumps(
                    await execute(profile, principal, tool, params), ensure_ascii=False
                )
            except Exception:
                raise ValueError("业务查询失败，请检查账号授权及服务状态。") from None

        param = inspect.Parameter
        invoke.__signature__ = inspect.Signature(
            [
                param("ctx", param.POSITIONAL_OR_KEYWORD, annotation=Context),
                *(
                    param(
                        k,
                        param.KEYWORD_ONLY,
                        annotation={"str": str, "int": int}[typ] | None,
                        default=None,
                    )
                    for k, typ in tool.params.items()
                ),
            ]
        )
        server.add_tool(
            invoke,
            name=name,
            description=tool.description,
            annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
        )

    for name, tool in profile.tools.items():
        register(name, tool)
    return server.streamable_http_app()
