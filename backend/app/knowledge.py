"""运行时按用户有效绑定检索 WeKnora。"""

import logging

from app import catalog
from app.connectors import weknora_client

logger = logging.getLogger("app.knowledge")


def search(query: str, employee_id: str, user_id: str | None, top_k: int = 3) -> str:
    from app.agent.analyst.tools.sql_tools import _kb_id_var

    if not weknora_client.is_weknora_configured():
        return "【知识库未配置】请管理员检查 WeKnora MCP 地址、令牌和知识库白名单。"
    cfg = (catalog.get_effective_config(user_id, employee_id)
           if user_id else catalog.get_employee_config(employee_id))
    mapped = (cfg or {}).get("kb_weknora_ids") or {}
    selected = _kb_id_var.get()
    if selected and selected not in mapped:
        return "【知识库不可用】所选知识库未授权、未映射或已删除，请重新选择。"
    ids = [mapped[selected]] if selected else list(mapped.values())
    if not ids:
        return "【知识库未绑定】当前员工没有已映射的知识库，请勿假设已检索到资料。"
    try:
        hits = weknora_client.retrieve_weknora(query, dataset_ids=ids, top_k=top_k)
        if hits:
            return weknora_client.format_chunks(hits)
    except Exception as exc:
        logger.warning("WeKnora 检索失败 employee=%s error=%s", employee_id, type(exc).__name__)
        return "【知识库检索暂不可用】本次未取得知识库内容，请明确说明，勿假设命中或编造来源。"
    return "未在知识库中检索到相关条目。请换关键词重试，若仍无结果请人工核实。"
