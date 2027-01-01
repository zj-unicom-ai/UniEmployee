"""SSE 流式响应核心逻辑：_stream_run 及其辅助函数。

从 main.py 拆出的独立模块，专注于"把 agent.astream 的事件翻译成 SSE 事件"。
"""

import asyncio
import json
import logging
import os
import re
import sqlite3
import time

from langchain_core.exceptions import ModelRefusalError
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from app import runtime, traces, catalog, approvals, conversations, guard
from app.artifact_storage import snapshot_artifact
from app.report_artifacts import archive_inline_reports
from app import db as dblayer
from app import model_admission
from app import subagent_budget
from app.compiler import _init_model
from app.security_tasks.records import SecurityRecorder
from app.security_tasks import policy as security_policy
from app.paths import WORKSPACE_DATA
# 数据分析专家 SQL 工具桥接：把 conv_id 注入工具执行上下文，
# 并在 sql_db_query 完成时取出结构化结果，翻译成 chart/sql SSE 事件。
# 延迟 import 失败时退化为无操作，避免分析师模块异常拖垮其他员工流。
try:
    from app.agent.analyst.tools.sql_tools import (
        set_conv_id as analyst_set_conv_id,
        clear_conv_id as analyst_clear_conv_id,
        set_datasource_id as analyst_set_datasource_id,
        clear_datasource_id as analyst_clear_datasource_id,
        set_kb_id as analyst_set_kb_id,
        clear_kb_id as analyst_clear_kb_id,
        set_connector_id as analyst_set_connector_id,
        clear_connector_id as analyst_clear_connector_id,
        set_user_ctx as analyst_set_user_ctx,
        clear_user_ctx as analyst_clear_user_ctx,
        pop_query_results as analyst_pop_query_results,
    )
    from app.agent.analyst.fileqa.manager import (
        set_user_id as fileqa_set_user_id,
        clear_user_id as fileqa_clear_user_id,
    )
    _ANALYST_HOOK = True
except Exception:  # noqa: BLE001  启动期容错：分析师模块尚未就绪时不影响其他员工
    _ANALYST_HOOK = False

logger = logging.getLogger("app.streaming")

# 会话 → 员工 映射（进程内存热路径；持久清单见 conversations.py）。
# 暴露给外部以便 routes 写入新会话映射。
conv_emp_map: dict[str, str] = {}
# 会话 → 属主 映射：新会话先落内存，首条消息时才写入 conversations.db。
# 用于发送消息前校验"该会话属于当前用户"，避免拿着 conv_id 越权操作。
conv_owner_map: dict[str, str] = {}
# 新会话在第一条消息前尚未持久化，同样要保留其租户归属供附件/消息入口校验。
conv_tenant_map: dict[str, str] = {}


def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _classify_error(exc: BaseException) -> tuple[str, str]:
    """把运行时异常映射为稳定的 error_code，避免把内部异常文本直接暴露给前端。"""
    name = type(exc).__name__
    text = str(exc).lower()
    if isinstance(exc, ModelRefusalError):
        return "model_refusal", "模型拒绝了该请求，请调整后重试"
    if "sandbox" in name.lower() or "sandbox" in text:
        return "sandbox_unavailable", "沙箱执行环境启动失败或不可达，请稍后重试"
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or "timed out" in text:
        return "timeout", "模型响应超时，请稍后重试"
    if "ratelimit" in name.lower() or "rate.li" in text or "429" in text:
        return "rate_limit", "请求过于频繁或触发限额，请稍后重试"
    if ("context_length" in text or "context length" in text or
            "context window" in text or "token limit" in text or "too many tokens" in text):
        return "context_length", "上下文过长，请缩减后重试"
    if ("remoteprotocolerror" in name.lower() or
            "peer closed connection" in text or
            "incomplete chunked read" in text or
            "incomplete message body" in text):
        return ("upstream_unavailable",
                "模型服务连接中断（响应未完整返回），研究未完成，请稍后重试；"
                "如持续发生，请管理员检查模型服务或网络代理")
    if ("authentication" in text or "api key" in text or "unauthorized" in text or
            "401" in text or "403" in text or "permission denied" in text or "access denied" in text):
        return "auth", "模型或工具鉴权失败，请联系管理员"
    if ("connection refused" in text or "connection reset" in text or
            "connection aborted" in text or "urlopen error" in text or
            "failed to connect" in text or "network unreachable" in text):
        return "upstream_unavailable", "上游服务连接失败（模型或知识库等服务不可达），请联系管理员检查"
    return "internal_error", "任务执行出错，请稍后重试"


def employee_of(conv_id: str) -> str:
    if conv_id in conv_emp_map:
        return conv_emp_map[conv_id]
    meta = conversations.get(conv_id)
    if meta:
        return meta["employee_id"]
    emps = runtime.discover_employees()
    return emps[0]["id"] if emps else ""


# 思考标签的成对块与未闭合开头（部分模型把思考过程内联在 content 里返回）。
# 刻意不含反引号对：真实数据里 136 处反引号全是合法 markdown 行内代码/代码块，
# 而标签型思考为 0 次——按无歧义标签集合过滤，避免误删正文代码。
_THINK_CLOSED = [
    r"<thinking\s*>.*?</thinking\s*>", r"<think\s*>.*?</think\s*>",
    r"\[thinking\].*?\[/thinking\]", r"\[think\].*?\[/think\]",
    r"\[思考\].*?\[/思考\]",
]
_THINK_OPEN_RE = re.compile(r"<thinking\s*>|<think\s*>|\[thinking\]|\[think\]|\[思考\]", re.IGNORECASE)


def _strip_thinking(text: str) -> str:
    """过滤 content 中内联的思考过程标签（标题生成/历史消息等场景）。

    覆盖三类：
    - 成对标签块：<thinking>...</thinking> / [think]...[/think] / [思考]...[/思考] 等
    - 未闭合的开头标签：思考被截断时从标签起整段丢弃
    - 连续 3+ 空行收敛为 1 空行

    刻意不做的事（与 PR #1 的差异，避免误伤正文）：
    - 不处理 ~~删除线~~（会误删合法 markdown 删除线）
    - 不处理反引号对（会误删合法行内代码；本库无反引号型思考的实证）
    """
    if not text:
        return ""
    for pat in _THINK_CLOSED:
        text = re.sub(pat, "", text, flags=re.DOTALL | re.IGNORECASE)
    m = _THINK_OPEN_RE.search(text)
    if m:
        text = text[:m.start()]
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def text_of(msg) -> str:
    c = getattr(msg, "content", "")
    if isinstance(c, str):
        return _strip_thinking(c)
    if isinstance(c, list):
        joined = "".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
        return _strip_thinking(joined)
    return _strip_thinking(str(c))


def reconstruct(messages: list) -> list[dict]:
    """把 LangGraph flatten 消息流重构成前端"轮次"格式。"""
    turns: list[dict] = []
    cur_ai: dict | None = None
    pending: list[dict] = []
    desk_tool = None
    question = ""
    for m in messages:
        tname = type(m).__name__
        if tname == "HumanMessage" and getattr(m, "additional_kwargs", {}).get("lc_source") == "pinned_skill":
            skill = m.additional_kwargs.get("skill", {})
            heading = re.search(r"^#\s+(.+)$", text_of(m), re.MULTILINE)
            label = heading.group(1) if heading else skill.get("name", "业务技能")
            user_turn = next((t for t in reversed(turns) if t["role"] == "user"), None)
            if user_turn is not None:
                user_turn.setdefault("skills", []).append(label)
            continue
        if tname == "HumanMessage":
            question = text_of(m)
            desk_tool = None
            turns.append({"role": "user", "content": question})
            cur_ai, pending = None, []
        elif tname == "AIMessage":
            tcs = [{"name": tc.get("name"), "args": tc.get("args"), "result": None}
                   for tc in (getattr(m, "tool_calls", None) or [])]
            for tc, raw in zip(tcs, (getattr(m, "tool_calls", None) or [])):
                tc["id"] = raw.get("id")
            txt = text_of(m)
            if tcs:
                if cur_ai is None:
                    cur_ai = {"role": "assistant", "content": "", "tool_calls": []}
                    turns.append(cur_ai)
                cur_ai["tool_calls"].extend(tcs)
                pending.extend(tcs)
                if txt.strip():
                    # 调工具前的开场白是过程叙述，进 trace 而非回答正文，
                    # 避免与最终回答开头重复；保留 pending 以便工具结果回填
                    cur_ai["think"] = (cur_ai.get("think", "") + "\n" + txt).strip()
            elif txt.strip():
                if cur_ai is not None and not cur_ai["content"]:
                    cur_ai["content"] = txt
                else:
                    cur_ai = {"role": "assistant", "content": txt, "tool_calls": []}
                    turns.append(cur_ai)
                metadata = getattr(m, "additional_kwargs", {})
                if metadata.get("desk_answer"):
                    payload = metadata.get("desk_result")
                    if payload is None and desk_tool is not None:
                        from app.connectors.zhiying_reader import list_payload
                        payload = list_payload(desk_tool, question)
                    if isinstance(payload, dict) and payload.get("kind") == "zhiying_ticket_list":
                        cur_ai["desk_result"] = payload
                pending = []
        elif tname == "ToolMessage":
            if getattr(m, "name", "") in ("desk-list-service-tickets", "desk-rest"):
                desk_tool = m
            tool_call_id = getattr(m, "tool_call_id", None)
            matched = False
            if tool_call_id:
                for tc in pending:
                    if tc.get("id") == tool_call_id:
                        tc["result"] = text_of(m)[:2000]
                        matched = True
                        break
            if not matched:
                for tc in pending:
                    if tc["result"] is None:
                        tc["result"] = text_of(m)[:2000]
                        break
    return [t for t in turns
            if t["role"] == "user" or t["content"].strip() or t["tool_calls"]]


async def _persist_partial_response(agent, config: dict, conv_id: str, bot_text: str) -> None:
    """客户端断开时尽量保住已流出的回答，避免刷新后整段结果丢失。

    LangGraph 只有在本轮正常结束后才会把最终 AIMessage 稳定写进
    checkpoint。SSE 连接若在收尾前断开，前端已经看到的 token 可能只
    存在于传输流里。这里用 aupdate_state 追加一条 AIMessage 做兜底。
    """
    text = (bot_text or "").strip()
    if not text:
        return
    try:
        states = [s async for s in agent.aget_state_history(config, limit=1)]
        msgs = states[0].values.get("messages", []) if states else []
        for m in reversed(msgs):
            if isinstance(m, AIMessage):
                latest = text_of(m).strip()
                if latest and (latest == text or text in latest):
                    return
                break
    except Exception:
        # 读取失败不影响后续兜底写入。
        pass
    try:
        await agent.aupdate_state(config, {"messages": [AIMessage(content=text)]})
    except Exception:
        logger.warning("断流回答写入 checkpoint 失败 conv=%s", conv_id, exc_info=True)


async def recover_conversations(limit: int | None = None):
    """启动恢复：扫描 checkpointer 里 c_ 开头的历史线程，重建会话清单。

    默认只处理 ``CONV_RECOVER_LIMIT``（默认 2000）条，避免启动时全表扫描。
    """
    if limit is None:
        try:
            limit = int(os.environ.get("CONV_RECOVER_LIMIT", "2000"))
        except ValueError:
            limit = 2000
    limit = max(0, limit)
    # 方言差异：sqlite checkpointer 用 rowid 排序、metadata 为 msgpack blob；
    # postgres checkpointer 用 checkpoint_id 排序、metadata 为 JSONB（直接是 dict）。
    con = dblayer.connect("checkpoints")
    threads = [r[0] for r in con.execute(
        "SELECT DISTINCT thread_id FROM checkpoints WHERE thread_id LIKE 'c_%' LIMIT ?",
        (limit,)).fetchall()]
    con.close()

    emps = runtime.discover_employees()
    skill_index: dict[str, str] = {}
    for e in emps:
        for sk in e["skills"]:
            skill_index.setdefault(sk, e["id"])
    default_emp = emps[0]["id"] if emps else ""
    known = set(conversations.all_conv_ids())

    for tid in threads:
        if tid in known or tid.startswith("c_mcp_"):
            continue
        emp = ""
        con = dblayer.connect("checkpoints")
        if dblayer.is_pg():
            row = con.execute(
                "SELECT checkpoint, metadata FROM checkpoints "
                "WHERE thread_id=? ORDER BY checkpoint_id DESC LIMIT 1",
                (tid,)).fetchone()
        else:
            try:
                row = con.execute(
                    "SELECT checkpoint, metadata FROM checkpoints WHERE thread_id=? ORDER BY rowid DESC LIMIT 1",
                    (tid,)).fetchone()
            except sqlite3.OperationalError:
                row = con.execute(
                    "SELECT checkpoint, NULL FROM checkpoints WHERE thread_id=? ORDER BY rowid DESC LIMIT 1",
                    (tid,)).fetchone()
        con.close()

        # 优先读线程元数据：_stream_run 现在会把 employee_id 写进 configurable，
        # 这是最可靠的员工归属来源，不再从序列化 blob 里猜。
        if row and row[1]:
            try:
                if isinstance(row[1], dict):
                    # PostgreSQL checkpointer：metadata 为 JSONB
                    meta_emp = row[1].get("employee_id")
                else:
                    meta_bytes = row[1] if isinstance(row[1], bytes) else str(row[1]).encode("utf-8", "replace")
                    meta_emp = json.loads(meta_bytes.decode("utf-8", "replace")).get("employee_id")
                if meta_emp:
                    emp = meta_emp
            except Exception:
                emp = ""
        if not emp:
            try:
                emp = traces.employee_of_conv(tid) or ""
            except Exception:
                emp = ""
        if not emp and row and row[0]:
            # 遗留线程最后兜底：用技能名做近似匹配，只对老数据生效，不用于新会话。
            blob = row[0] if isinstance(row[0], bytes) else row[0].encode("utf-8", "replace")
            for skill, eid in skill_index.items():
                if skill.encode("utf-8") in blob:
                    emp = eid
                    break
        emp = emp or default_emp
        first = ""
        try:
            agent, _ = await runtime.get_agent(emp)
            states = [s async for s in agent.aget_state_history(
                {"configurable": {"thread_id": tid}}, limit=1)]
            msgs = states[0].values.get("messages", []) if states else []
            first = next((text_of(m) for m in msgs if type(m).__name__ == "HumanMessage"), "")
        except Exception:
            pass
        conversations.create(tid, emp, title=(first[:40] or "历史对话"), preview=first[:60])


async def _gen_title(conv_id: str, user_text: str, bot_text: str):
    """用模型把首轮对话提炼成 ≤16 字标题。失败静默。"""
    try:
        # 标题生成不看思考过程：过滤 content 里内联的思考标签
        clean_bot = _strip_thinking(bot_text).strip() or bot_text
        m = _init_model(os.environ.get("MODEL_NAME", ""))
        prompt = ("请根据以下对话生成一个不超过16个字的中文标题，"
                  "直接输出标题文字，不要引号、不要解释、不要句号。\n"
                  f"用户：{user_text[:200]}\n助手：{clean_bot[:200]}")
        r = await m.ainvoke([HumanMessage(content=prompt)])
        # 先滤思考标签再剥引号：否则滤掉的思考块会露出其后的引号
        title = _strip_thinking(r.content)
        title = title.strip().strip('"').strip("“”").strip("《》")[:24]
        if title:
            conversations.set_title(conv_id, title)
    except Exception:
        pass


def _extract_interrupt(payload) -> tuple[str, dict, str | None]:
    it = payload[0] if isinstance(payload, (list, tuple)) else payload
    value = getattr(it, "value", it)
    if isinstance(value, dict):
        inner_thread = value.get("inner_thread") if isinstance(value.get("inner_thread"), str) else None
        reqs = value.get("action_requests") or []
        if reqs:
            return reqs[0].get("name", "unknown"), reqs[0].get("args", {}), inner_thread
        # refund_approval 新格式
        if value.get("type") == "refund_approval":
            return "start_refund", {"order_id": value.get("order_id"), "amount": value.get("amount")}, inner_thread
        return "unknown", {"raw": str(value)[:300]}, inner_thread
    return "unknown", {"raw": str(value)[:300]}, None


def kind_of(input_) -> str:
    """输入类型：新消息 message / 审批 resume。"""
    try:
        if isinstance(input_, dict) and input_.get("messages"):
            return "message"
    except Exception:
        pass
    return "resume"


def first_message_text(input_) -> str:
    """取输入中首条用户消息文本（敏感词检测用）。"""
    try:
        m0 = input_["messages"][0]
        if isinstance(m0, dict):
            return m0.get("content", "") or ""
        return str(getattr(m0, "content", "") or "")
    except Exception:
        return ""


class _WorkspaceFileWatcher:
    """探测 workspace/data 下回合内新增/修改的产物文件，供 SSE 推 file 事件。

    数字员工经 execute/write_file/generate_solution_doc 生成的 Word/纪要/CSV 等产物，此前只以文本路径
    出现在回答里，前端无法下载或预览。快照-对比目录（排除 uploads/ 与隐藏文件、
    超大与超量截断），由 _stream_run 在文件型工具完成后推 {"type":"file", ...}，
    前端渲染为可下载/可预览的文件卡片。
    """
    EXCLUDE_PARTS = {"uploads"}
    MAX_FILE_SIZE = 100 * 1024 * 1024   # 超过 100MB 的文件不推卡片
    MAX_PER_TURN = 10                    # 单回合最多推送 10 个文件

    def __init__(self, user_id: str | None = None):
        self.user_id = user_id or ""
        self._seen: dict[str, float] = {}
        self._emitted: set[str] = set()   # 本回合已推送过的文件，重复触碰不再推送
        self.snapshot()

    def _scan(self) -> dict[str, float]:
        out: dict[str, float] = {}
        root = WORKSPACE_DATA
        # 本地 shell 员工可能把产物直接写到 workspace/data 根目录；
        # 扫描根级文件，后续登记时会复制到创建者私有快照，并只递归当前用户目录。
        scan_roots = [root / self.user_id] if self.user_id else [root]
        if self.user_id:
            try:
                for p in root.iterdir():
                    if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
                        out[p.relative_to(root).as_posix()] = p.stat().st_mtime
            except OSError:
                pass
        for scan_root in scan_roots:
            try:
                for p in scan_root.rglob("*"):
                    if not p.is_file():
                        continue
                    if p.is_symlink():
                        continue
                    rel = p.relative_to(root)
                    if any(part in self.EXCLUDE_PARTS or part.startswith(".") for part in rel.parts):
                        continue
                    try:
                        out[rel.as_posix()] = p.stat().st_mtime
                    except OSError:
                        continue
            except OSError:
                pass
        return out

    def snapshot(self) -> None:
        self._seen = self._scan()

    def diff(self) -> list[dict]:
        """返回相对上次快照新增/修改的文件信息列表，并滚动快照。

        同一回合内同一文件只推送一次（后续触碰不再重复emit，前端/DB 均按 path 去重）。
        """
        cur = self._scan()
        fresh = [k for k, m in cur.items()
                 if k not in self._seen or m > self._seen[k] + 1e-6]
        self._seen = cur
        infos = []
        for rel in fresh[: self.MAX_PER_TURN]:
            if rel in self._emitted:
                continue
            p = WORKSPACE_DATA / rel
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size > self.MAX_FILE_SIZE:
                continue
            self._emitted.add(rel)
            infos.append({"name": p.name, "path": rel, "size": st.st_size})
        return infos


async def _stream_run(conv_id: str, input_, user_id: str = "default", role: str = "user",
                      datasource_id: str = "", data_source: str = "",
                      model_override: str = "", tenant_id: str = "default",
                      auth_context: dict | None = None):
    """一次执行的统一事件翻译（新消息或审批 resume 都走这里）。

    data_source 是新版数据源选择参数（JSON 字符串 '{"kind":"database","id":"ds:xxx"}'），
    支持三类数据源：database / knowledge_base / connector。
    兼容旧版 datasource_id（纯数据库 ID，无 kind 信息），旧格式按 database 处理。
    非数据问数会话留空即可。
    model_override 不为空时用指定模型编译 agent（会话级模型切换）。
    """
    emp_id = employee_of(conv_id)
    if not emp_id:
        yield sse({"type": "error", "error_code": "internal_error",
                   "message": "系统暂未配置数字员工，请管理员先配置员工"})
        return
    # 敏感词输入硬拦截：命中直接拒绝进入模型，记录护栏日志
    if guard.get_setting("sensitive_enabled", "1") == "1" and kind_of(input_) == "message":
        user_text = first_message_text(input_)
        hit = guard.check_text(user_text)
        if hit:
            guard.log("input_blocked",
                      f"输入命中敏感词「{hit['word']}」已拦截",
                      user_id=user_id, employee_id=emp_id, conversation_id=conv_id,
                      extra={"word": hit["word"], "category": hit["category"],
                             "preview": user_text[:200]})
            yield sse({"type": "error", "error_code": "sensitive_word_blocked",
                       "message": f"您的输入包含敏感词（{hit['category'] or '未分类'}），已被安全护栏拦截，请调整后重试"})
            return
    gateway = conv_id.startswith("c_mcp_")
    if gateway:
        role = "user"
    await runtime.ensure_user_memory(user_id, emp_id)
    from app.connectors.enterprise import DeskIdentityError
    try:
        if role == "admin":
            # admin 无分配时 get_agent 内部回退纯模板；传 user_id 让个人画像同样注入
            agent, stage_meta = await runtime.get_agent(emp_id, user_id, model_override=model_override or None)
            employee_cfg = catalog.get_employee_config(emp_id) or {}
            admission_model = model_override or employee_cfg.get("model") or "default"
        else:
            asg = catalog.get_assignment(user_id, emp_id)
            overrides = asg["overrides"] if asg else {}
            agent, stage_meta = await runtime.get_agent(
                emp_id, user_id, overrides, model_override=model_override or None, gateway=gateway)
            employee_cfg = catalog.get_employee_config(emp_id) or {}
            admission_model = model_override or overrides.get("model") or employee_cfg.get("model") or "default"
    except DeskIdentityError as exc:
        yield sse({"type": "error", "error_code": "desk_identity", "message": str(exc)})
        return
    for st in stage_meta:
        yield sse({"type": "stage", **st})

    input_preview, kind = "", "resume"
    try:
        if isinstance(input_, dict) and input_.get("messages"):
            kind = "message"
            m0 = input_["messages"][0]
            input_preview = m0.get("content", "") if isinstance(m0, dict) else str(m0)
    except Exception:
        pass
    trace_run_id = traces.start_run(conv_id, emp_id, user_id, tenant_id=tenant_id,
                                    input_preview=input_preview, kind=kind)
    yield sse({"type": "trace_started", "trace_run_id": trace_run_id})
    tracer = traces.TraceHandler(trace_run_id)
    pinned_skills = input_.get("pinned_skills", []) if isinstance(input_, dict) else []
    messages = input_.get("messages", []) if isinstance(input_, dict) else []
    user_text = "\n".join(str(item.get("content", "")) for item in messages
                          if isinstance(item, dict)).casefold()
    security_request = any(term in user_text for term in (
        "安全实操", "网络安全", "数据安全", "ai安全", "ai 安全", "人工智能安全",
        "ctf", "攻防", "渗透测试", "攻击日志", "异常登录", "数据脱敏", "比赛题",
    ))
    security_run = (emp_id == "net-ops" and
                    (security_policy.enabled(emp_id) or
                     isinstance(pinned_skills, list) and security_policy.SKILL_NAME in pinned_skills or
                     security_request))
    security_recorder = (SecurityRecorder(tenant_id, user_id, conv_id, trace_run_id, input_)
                         if security_run else None)
    security_status = "error"
    admission_lease = None
    subagent_budget_run = None
    pending_subagents: dict[str, str] = {}  # tool_call_id -> subagent name
    file_watcher = _WorkspaceFileWatcher(user_id=user_id)

    config = {"configurable": {"thread_id": conv_id, "user_id": user_id, "employee_id": emp_id,
                                 "auth_context": auth_context or {"user_id": user_id, "tenant_id": tenant_id,
                                                                   "role": role}},
              "callbacks": [tracer] + ([security_recorder] if security_recorder else [])}
    # 当前用户轮次（1-based）= checkpoint 中已有 HumanMessage 数 + 1。
    # 产物文件按轮次落库（conversation_files.turn_no），历史恢复时挂回生成它的那条回答；
    # 审批恢复路径 checkpoint 已含本轮 HumanMessage，U+1 仍指向同一轮。
    turn_no = None
    try:
        pre_states = [s async for s in agent.aget_state_history(config, limit=1)]
        pre_msgs = pre_states[0].values.get("messages", []) if pre_states else []
        turn_no = sum(1 for m in pre_msgs if isinstance(m, HumanMessage)
                      and m.additional_kwargs.get("lc_source") != "pinned_skill") + 1
    except Exception:
        turn_no = None
    bot_text = ""
    final_answer = None
    called_tool = False
    emitted_file = False

    # 数据分析专家桥接：把 conv_id 注入工具执行上下文，
    # 让 sql_db_query 工具能按会话隔离地把结构化结果写回缓冲。
    if _ANALYST_HOOK:
        analyst_set_conv_id(conv_id)
        is_admin = role == "admin"
        # 注入当前会话用户上下文，供 sql 工具做数据源归属的纵深校验。
        analyst_set_user_ctx(user_id, is_admin)
        # 解析前端传来的数据源选择，按类型注入对应 contextvar。
        # 新版 data_source 支持 database/knowledge_base/connector 三类；
        # 旧版 datasource_id 为纯数据库 ID，按 database 兜底。
        try:
            from app.agent.analyst.datasource.manager import (
                parse_data_source, get_datasource, can_access_datasource)
            src_str = data_source or datasource_id or ""
            ds_kind, ds_raw_id = parse_data_source(src_str)
            if ds_kind == "knowledge_base":
                analyst_set_kb_id(ds_raw_id)
            elif ds_kind == "connector":
                analyst_set_connector_id(ds_raw_id)
            else:
                # database 或旧格式纯 ID。注入前做归属校验：数据源存在但
                # 不属于当前用户（非 admin）则不注入，工具层另有 contextvar
                # 纵深校验，双保险防止越权访问他人数据源。
                target = ds_raw_id or src_str
                if target:
                    _ds = get_datasource(target)
                    if _ds is not None and not can_access_datasource(
                            _ds, user_id, is_admin):
                        logger.warning(
                            "数据源越权，已阻止注入: ds=%s user=%s", target, user_id)
                        target = ""
                analyst_set_datasource_id(target)
        except Exception:
            # 解析失败时退化为旧逻辑：直接注入 datasource_id
            analyst_set_datasource_id(datasource_id)
        # 表格问答（fileqa）工具按用户隔离 DuckDB 库，注入当前用户 ID。
        fileqa_set_user_id(user_id)

    try:
        try:
            admission_lease = await model_admission.acquire(admission_model)
        except model_admission.AdmissionRejected as e:
            error = f"{type(e).__name__}: {e}"
            traces.finish_run(trace_run_id, status="error", error=error)
            yield sse({"type": "error", "error_code": "model_capacity_exceeded",
                       "message": "模型当前请求较多，请稍后重试"})
            return
        if admission_lease["wait_ms"] > 0:
            yield sse({"type": "model_admission", "status": "admitted",
                       "model": admission_model, "wait_ms": admission_lease["wait_ms"]})
        subagent_budget_run = subagent_budget.begin_run()
        async for event in agent.astream(input_, config=config,
                                         stream_mode=["updates", "messages"], version="v2"):
            if isinstance(event, dict):
                mode, chunk = event["type"], event["data"]
            else:
                mode, chunk = event

            if mode == "messages":
                msg, _meta = chunk if isinstance(chunk, tuple) else (chunk, None)
                if isinstance(msg, AIMessageChunk) and isinstance(msg.content, str) and msg.content:
                    bot_text += msg.content
                    yield sse({"type": "token", "content": msg.content})
                continue

            for node, update in chunk.items():
                if node == "__interrupt__":
                    tool_name, tool_args, inner_thread = _extract_interrupt(update)
                    record = approvals.create(conv_id, emp_id, tool_name, tool_args,
                                              user_id=user_id, tenant_id=tenant_id, inner_thread=inner_thread)
                    # 自动任务收到审批事件就会关闭流，先终结 Trace。
                    tracer.flush_pending()
                    traces.finish_run(trace_run_id, status="interrupted")
                    security_status = "interrupted"
                    yield sse({"type": "approval_required", "approval_id": record["approval_id"],
                               "tool": tool_name, "args": tool_args})
                    return
                if not isinstance(update, dict):
                    continue

                rc = update.get("reasoning_content") or update.get("thinking")
                if rc and rc.strip():
                    yield sse({"type": "thinking", "content": rc})

                if update.get("todos"):
                    todos = [{"content": t.get("content", ""), "status": t.get("status", "")}
                             for t in update["todos"]]
                    yield sse({"type": "todos", "items": todos})

                for m in update.get("messages", []) or []:
                    if isinstance(m, ToolMessage):
                        name = m.name or "tool"
                        preview = (m.content if isinstance(m.content, str) else str(m.content))[:120]
                        # 透传工具真实执行状态：LangGraph 会把工具异常包装为
                        # status='error' 的 ToolMessage，前端据此显示失败标记。
                        tool_status = "error" if getattr(m, "status", None) == "error" else "end"
                        yield sse({"type": "tool", "id": getattr(m, "tool_call_id", "") or "",
                                   "name": name, "args": {}, "status": tool_status,
                                   "preview": preview})
                        # 数据分析专家：sql_db_query / file_table_query 工具执行后，
                        # 从会话缓冲取出 SQL 文本发 sql SSE 事件，让前端 SqlViewer 渲染。
                        # （chart 事件已停用：用户反馈与 AI 文字回复冗余，
                        # ChartRenderer 已从前端移除；item 仍按 conv_id push 以取 sql 字段。）
                        if name in ("sql_db_query", "file_table_query") and _ANALYST_HOOK:
                            for item in analyst_pop_query_results(conv_id):
                                yield sse({"type": "sql", "sql": item.get("sql", "")})
                        # 产物文件探测：文件型工具完成后
                        # 对比 workspace/data 快照，把新增/修改的产物推 file 事件，
                        # 前端渲染成可下载卡片（此前只以文本路径出现在回答里，无法下载）。
                        # 同步落库 conversation_files：file 事件是即时推送，
                        # 历史会话恢复走详情接口的 files 字段。
                        if name in ("write_file", "execute", "edit_file", "run_python",
                                    "publish_briefing", "generate_solution_doc",
                                    "generate_china_unicom_ppt",
                                    "run_security_python", "save_security_answer"):
                            for f in file_watcher.diff():
                                f = await asyncio.to_thread(
                                    snapshot_artifact, WORKSPACE_DATA, user_id,
                                    conv_id, turn_no, f)
                                if not f:
                                    continue
                                artifact_id = conversations.add_file(
                                    conv_id, f["name"], f["path"], f.get("size", 0), turn_no)
                                emitted_file = True
                                yield sse({"type": "file", **f, "artifact_id": artifact_id,
                                           "conv_id": conv_id, "turn_no": turn_no})
                        if name == "task" and getattr(m, "tool_call_id", None) in pending_subagents:
                            sub_name = pending_subagents.pop(m.tool_call_id)
                            yield sse({"type": "subagent", "name": sub_name,
                                       "status": "failed" if tool_status == "error" else "completed",
                                       "output": text_of(m)[:2000]})
                    elif isinstance(m, AIMessage) and not m.tool_calls:
                        desk_result = getattr(m, "additional_kwargs", {}).get("desk_result")
                        if isinstance(desk_result, dict) and desk_result.get("kind") == "zhiying_ticket_list":
                            yield sse({"type": "desk_result", "result": desk_result})
                        # 中间件和非流式模型可能只在 updates 中提供完整正文。
                        final_answer = text_of(m) or final_answer
                    elif getattr(m, "tool_calls", None):
                        # 与前端一致：工具开始时，之前的文字转为过程说明。
                        called_tool = True
                        bot_text = ""
                        final_answer = None
                        for tc in m.tool_calls:
                            name, args = tc.get("name", ""), tc.get("args", {})
                            yield sse({"type": "tool", "id": tc.get("id", ""),
                                       "name": name, "args": args, "status": "start"})
                            if name == "task" and isinstance(args, dict) and args.get("subagent_type"):
                                sub_name = args["subagent_type"]
                                pending_subagents[tc.get("id", "")] = sub_name
                                yield sse({"type": "subagent", "name": sub_name, "status": "started"})
        # 等所有分片到达再补发，避免 messages 和 updates 重复显示。
        if final_answer and not _strip_thinking(bot_text).strip():
            bot_text = final_answer
            yield sse({"type": "token", "content": bot_text})
        if called_tool and not _strip_thinking(bot_text).strip() and not emitted_file:
            security_status = "error"
            tracer.flush_pending()
            traces.finish_run(trace_run_id, status="error", error="empty_answer")
            yield sse({"type": "error", "error_code": "empty_answer",
                       "message": "工具调用已结束，但没有返回回答。请查看执行记录确认结果。"})
            return
        if gateway and final_answer is not None:
            bot_text = final_answer
        # 助手可将 HTML 看板直接内嵌在回复中。归档为受控 HTML 文件，
        # 让它同时保留对话内预览和产物工作区的下载/共享能力。
        inline_reports = await asyncio.to_thread(
            archive_inline_reports, bot_text, user_id, conv_id, turn_no)
        for report in inline_reports:
            yield sse({"type": "file", **report, "conv_id": conv_id,
                       "artifact_type": "inline_report"})
        tracer.flush_pending()
        traces.finish_run(trace_run_id, status="done")
        security_status = "done"
        # 输出敏感词检测：记录日志供审计（不打断已完成回复）
        if guard.get_setting("sensitive_enabled", "1") == "1" and bot_text:
            hit = guard.check_text(bot_text)
            if hit:
                guard.log("output_flagged",
                          f"回复命中敏感词「{hit['word']}」",
                          user_id=user_id, employee_id=emp_id, conversation_id=conv_id,
                          extra={"word": hit["word"], "category": hit["category"],
                                 "preview": bot_text[:300]})
        yield sse({"type": "stage", "stage": "report", "status": "done",
                   "detail_text": "运行已结束"})
        yield sse({"type": "message_end", "message_id": trace_run_id,
                    "run_id": trace_run_id, "employee_id": emp_id,
                    "conversation_id": conv_id,
                    **({"answer": _strip_thinking(bot_text)} if gateway else {})})
        meta = conversations.get(conv_id)
        if (meta and (meta.get("message_count") or 0) <= 1 and bot_text.strip()
                and not security_policy.enabled(emp_id)):
            user_text = ""
            try:
                msgs = input_.get("messages") if isinstance(input_, dict) else None
                if msgs:
                    user_text = msgs[0].get("content", "") if isinstance(msgs[0], dict) else str(msgs[0])
            except Exception:
                pass
            asyncio.create_task(_gen_title(conv_id, user_text, bot_text))
    except asyncio.CancelledError:
        security_status = "cancelled"
        tracer.flush_pending()
        # 客户端刷新/切页/中止请求时，服务端会取消 SSE 生成器。
        # 已经流给浏览器的 token 可能尚未进入 checkpoint；先尽力补写，
        # 再把 Trace 从 running 收尾为 cancelled，避免后续排障误判为仍在执行。
        try:
            await asyncio.shield(_persist_partial_response(agent, config, conv_id, bot_text))
        finally:
            traces.finish_run(trace_run_id, status="cancelled",
                              error="client disconnected before stream completed")
            logger.info("SSE 客户端断开 conv=%s emp=%s run=%s partial_chars=%d",
                        conv_id, emp_id, trace_run_id, len(bot_text or ""))
        raise
    except Exception as e:
        tracer.flush_pending()
        traces.finish_run(trace_run_id, status="error", error=f"{type(e).__name__}: {e}")
        error_code, user_message = _classify_error(e)
        logger.error("SSE 运行异常 conv=%s emp=%s code=%s: %s: %s",
                     conv_id, emp_id, error_code, type(e).__name__, e, exc_info=True)
        # 把错误提示写入 checkpoint：刷新/回看历史时错误可见，而不是凭空消失。
        try:
            await agent.aupdate_state(
                config, {"messages": [AIMessage(content=f"⚠ {user_message}")]})
        except Exception:
            logger.warning("错误提示写入 checkpoint 失败 conv=%s", conv_id, exc_info=True)
        yield sse({"type": "error", "error_code": error_code, "message": user_message})
    finally:
        if subagent_budget_run:
            budget, budget_token = subagent_budget_run
            budget_result = subagent_budget.snapshot(budget)
            subagent_budget.end_run(budget_token, budget)
            if budget_result["calls"] or budget_result["rejected"]:
                logger.info("子代理预算 trace=%s employee=%s calls=%s rejected=%s peak=%s wait_ms=%s",
                            trace_run_id, emp_id, budget_result["calls"], budget_result["rejected"],
                            budget_result["peak_concurrent"], budget_result["wait_ms_total"])
        if admission_lease:
            model_admission.release(admission_lease)
        # 始终清理分析师 contextvar，避免下次 astream 复用旧 conv_id
        if _ANALYST_HOOK:
            analyst_clear_conv_id()
            analyst_clear_datasource_id()
            analyst_clear_kb_id()
            analyst_clear_connector_id()
            analyst_clear_user_ctx()
            fileqa_clear_user_id()
        if security_recorder:
            security_recorder.write("run_finished", status=security_status, answer=bot_text)
