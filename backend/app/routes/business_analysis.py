"""登录态保护的经营分析看板转发。"""

import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse

from app import auth
from app.auth_context import AuthContext
from app.connectors import business_analysis

router = APIRouter(prefix="/api/business-analysis", tags=["business-analysis"])


@router.get("/reports/{filename}", response_class=HTMLResponse)
async def report(filename: str, context: AuthContext = Depends(auth.get_auth_context)):
    if not re.fullmatch(r"[a-z0-9_~-]+-\d{8}-\d{6}-[0-9a-f]{16}\.html", filename):
        raise HTTPException(404, "看板不存在或无权访问")
    try:
        token = business_analysis.assertion(context.user_id, context.tenant_id, "report", filename)
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            response = await client.get(business_analysis.base_url() + "/enterprise/reports/" + filename,
                                        headers={business_analysis.HEADER: token})
        if response.status_code in (403, 404):
            raise HTTPException(404, "看板不存在或无权访问")
        response.raise_for_status()
        if len(response.content) > 16 * 1024 * 1024:
            raise HTTPException(502, "看板内容过大")
    except business_analysis.BusinessIdentityError:
        raise HTTPException(403, "当前账号无权访问经营分析") from None
    except httpx.HTTPError:
        raise HTTPException(502, "经营分析服务暂时不可用") from None
    return HTMLResponse(response.text, headers={"Cache-Control": "no-store",
        "Content-Security-Policy": "sandbox allow-scripts allow-modals allow-downloads; "
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'",
        "X-Content-Type-Options": "nosniff"})
