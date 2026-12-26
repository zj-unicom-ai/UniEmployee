"""Web 与 MCP 共用的会话单轮启动入口。调用方先验证会话归属及员工授权。"""
import logging

from fastapi import HTTPException

from app import agent_runs, attachments, conversations
from app.auth_context import AuthContext
from app.models import MessageIn
from app.skill_runtime import validate_pinned_skills

logger = logging.getLogger(__name__)


def start_turn(conv_id: str, emp: str, body: MessageIn, *, context: AuthContext,
               meta: dict | None, datasource_id: str = "", data_source: str = "",
               channel_id: str | None = None) -> dict:
    uid = context.user_id
    try:
        pinned_skills = validate_pinned_skills(emp, uid, body.pinned_skills)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # 附件只接受本用户上传目录内的路径，防止伪造 /data/ 任意路径
    atts = [a.model_dump() for a in body.attachments
            if attachments.validate_attachment_path(uid, a.path)]
    if len(atts) > attachments.MAX_ATTACHMENTS_PER_MESSAGE:
        raise HTTPException(400, f"单条消息最多 {attachments.MAX_ATTACHMENTS_PER_MESSAGE} 个附件")
    text = body.message.strip()
    if not text and not atts:
        raise HTTPException(400, "消息内容为空")
    title = text[:40] or f"附件：{atts[0]['name']}"[:40]
    preview = text[:60] or f"[附件] {atts[0]['name']}"
    # 模型选择：请求体 model > 会话绑定 model > 员工默认
    req_model = (body.model or "").strip()
    try:
        run = agent_runs.create(conv_id=conv_id, tenant_id=context.tenant_id,
                                user_id=uid, employee_id=emp)
    except agent_runs.ActiveRunError as exc:
        raise HTTPException(409, {"error": "active_run", "run_id": exc.run_id}) from exc
    try:
        if not meta:
            conversations.create(conv_id, emp, title=title, preview=preview,
                                 count=1, user_id=uid, model=req_model or None,
                                 tenant_id=context.tenant_id, channel_id=channel_id)
        else:
            if meta.get("user_id") == "default":
                conversations.claim(conv_id, uid)
            conversations.touch(conv_id, title=title, preview=preview, bump=1)
            if req_model:
                conversations.set_model(conv_id, req_model)
        content = attachments.compose_user_content(body.message, atts)
        # 数据分析员工：CSV/Excel 附件自动注册为 DuckDB 表（表格问答）。
        if emp == "xiaoshu":
            try:
                from app.agent.analyst.fileqa import manager as fileqa_manager
                reg_summary = fileqa_manager.register_attachments(atts, uid)
            except Exception:
                logger.warning("表格附件注册异常 conv=%s", conv_id, exc_info=True)
                reg_summary = ""
            if reg_summary:
                content = attachments.compose_user_content(
                    body.message, atts,
                    guidance="csv/xlsx 数据文件已自动注册为可查询数据表，"
                             "用 file_table_list 查看表结构，用 file_table_query "
                             "编写 SQL 查询分析（DuckDB 只读）。" + reg_summary)
        use_model = req_model or (meta or {}).get("model") or ""
        input_ = {"messages": [{"role": "user", "content": content}],
                  "pinned_skills": pinned_skills}
        agent_runs.launch(
            run["id"], input_, user_id=uid, role=context.role,
            datasource_id=datasource_id, data_source=data_source,
            model_override=use_model, tenant_id=context.tenant_id,
            auth_context=context.as_runtime_config(),
        )
    except Exception:
        agent_runs.finish(run["id"], "error", "运行启动前准备失败")
        raise
    return run
