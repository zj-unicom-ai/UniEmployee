"""编译层：EmployeeSpec → create_deep_agent 实例。

整个 demo 最关键的设计——员工的一切产品化配置（人设、技能、工具、
连接器、审批策略）最终收敛为一次 create_deep_agent 调用。
技能与记忆通过 Store 的虚拟路径挂载（/skills/、/memories/），
技能内容在启动时从本地目录播种进 Store。

多员工：本文件是纯函数（spec 进、agent 出），新增员工只需加一个
employees/*.yaml，编译层零改动。所有工具集中登记在 ALL_LOCAL_TOOLS。
"""
import asyncio
import re
import sys
import os
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend, LocalShellBackend, FilesystemBackend
from deepagents.middleware import FilesystemMiddleware
from deepagents.middleware.filesystem import FilesystemPermission
from deepagents.backends.utils import create_file_data, validate_path
from langchain.chat_models import init_chat_model
from langchain.tools import tool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.spec import EmployeeSpec
from app.subagent_budget import SubagentBudgetMiddleware, policy as subagent_budget_policy
from app.subagent_calls import SubagentCallMiddleware
from app.tools.kb import create_ticket
from app.tools.data_tools import get_my_id, run_python
from app.tools.search import bocha_search
from app.tools.time_tools import get_current_time
from app.tools.publish_tools import publish_briefing
from app.tools.market_research import save_market_observation, save_market_judgement
from app.tools.ppt_tools import generate_china_unicom_ppt
from app.tools.doc_tools import generate_solution_doc
from app.tools.wiki_tools import make_wiki_tools
from app.workflows.refund import make_start_refund
# 数据分析员工 SQL 工具集（从 Aix-DB 适配搬迁）
from app.agent.analyst.tools.sql_tools import ANALYST_SQL_TOOLS
from app.agent.analyst.fileqa.tools import ANALYST_FILE_TOOLS
from app.paths import PROJECT_ROOT, WORKSPACE_DATA
from app.sandbox_mgr import RoutingSandboxBackend, enabled as sandbox_enabled
from app.demo_isolation import ensure_connector_allowed, is_production
from app.security_tasks import policy as security_policy
from app.security_tasks.tools import TOOLS as SECURITY_TOOLS
from app.connectors.mcp_runtime import tool_policy_allows

ROOT = Path(__file__).resolve().parent.parent
VENV_BIN = str(ROOT / ".venv" / "bin")
# 全量本地工具注册表：每个员工按名挑选，编译层零改动即可扩展。
# 注意：分析师"小数"用 local_shell 后端，直接拿到 execute/read_file/ls/write_file
# 原生工具（参考官方 data-analysis 文档），不再需要 run_python 这类自定义子进程工具。
# kb_search 是"按员工所选知识库"的闭包工具，不在此注册（见 make_kb_search）。
# run_python：在数据目录直接跑 pandas/matplotlib，绕开 execute 在 virtual_mode 下
# /data/ 路径不映射的坑（模型用 pd.read_csv("/data/x.csv") 会失败）。
ALL_LOCAL_TOOLS = {
    **{tool.name: tool for tool in SECURITY_TOOLS},
    "create_ticket": create_ticket,
    "bocha_search": bocha_search,
    "get_my_id": get_my_id,
    "get_current_time": get_current_time,
    # 数据目录直接跑 pandas/matplotlib（biz-analyzer / insurance-analyst 依赖）
    "run_python": run_python,
    # 市场简报发布（需人工审批，interrupt_on 由 tools.needs_approval 自动派生）
    "publish_briefing": publish_briefing,
    "save_market_observation": save_market_observation,
    "save_market_judgement": save_market_judgement,
    "generate_china_unicom_ppt": generate_china_unicom_ppt,
    "generate_solution_doc": generate_solution_doc,
    # 数据分析员工 SQL 工具集
    "sql_db_smart_search": ANALYST_SQL_TOOLS[0],
    "sql_db_table_schema": ANALYST_SQL_TOOLS[1],
    "sql_db_table_relationship": ANALYST_SQL_TOOLS[2],
    "sql_db_query": ANALYST_SQL_TOOLS[3],
    "sql_db_query_checker": ANALYST_SQL_TOOLS[4],
    "sql_db_profile": ANALYST_SQL_TOOLS[5],
    "sql_db_quality_check": ANALYST_SQL_TOOLS[6],
    # 数据分析员工表格问答工具集（上传 Excel/CSV → DuckDB）
    "file_table_list": ANALYST_FILE_TOOLS[0],
    "file_table_query": ANALYST_FILE_TOOLS[1],
}
# start_refund 不在此表：它需要运行时 checkpointer 注入（支持 Point2 内层图
# interrupt），由 _assemble_tools 用 make_start_refund(checkpointer) 工厂装配。

# 所有数字员工默认具备的通用工具（不依赖其 tools 字段声明）。
# 编译期无条件注入，解决「对话时不知道当前时间」的普遍问题。
GLOBAL_TOOL_NAMES = ["get_current_time"]

FS_TOOLS_READONLY = ["ls", "read_file", "glob", "grep"]
FS_TOOLS_ALL = ["ls", "read_file", "write_file", "edit_file", "delete",
                "glob", "grep", "execute"]

# 内置变更类工具的审批闸门（issue #96）。
# deepagents 注入的 write_file/edit_file/delete/execute 不经过 ALL_LOCAL_TOOLS，
# catalog 里 needs_approval 派生的 interrupt_on 覆盖不到它们：模型读到外部内容里的
# 指令后可以绕过审批卡直接落盘（伪造已发布简报）或执行命令。
#
# 权限规则只做「拒绝」：技能与 SOP 仅在编译期播种进 Store，运行时改写等于持久投毒。
# 规则路径必须落在 CompositeBackend 的路由前缀内——deepagents 对支持命令执行的后端
# （local_shell / sandbox）会拒绝非路由范围的 permissions。
FS_WRITE_PERMISSIONS = [
    FilesystemPermission(operations=["write"], paths=["/skills/**", "/sops/**"], mode="deny"),
]
# 写类内置工具一律先审批，只有长期记忆目录除外（人设与技能要求把偏好写进
# /memories/AGENTS.md）。不用 permissions 的 interrupt 模式：它无法覆盖宿主机绝对
# 路径和状态文件，且带 shell 的后端不接受路由外的规则。
FS_WRITE_TOOLS = ("write_file", "edit_file", "delete")
# execute 走 shell、run_python 直接跑代码（可写 workspace/data 任意路径），
# 都不受文件权限约束，必须无条件挂审批。catalog 里它们的 needs_approval 为空时
# interrupt_on 会是 False，这里强制覆盖。
FORCE_APPROVAL_TOOLS = ("execute", "run_python")
MEMORY_PREFIX = "/memories/"


def _fs_write_needs_approval(request) -> bool:
    """写类内置工具的审批谓词：目标路径不在长期记忆目录内就挂人工审批。"""
    args = (getattr(request, "tool_call", None) or {}).get("args") or {}
    raw = args.get("file_path")
    if not isinstance(raw, str):
        return True
    try:
        normalized = validate_path(raw)
    except ValueError:
        return True
    return not normalized.startswith(MEMORY_PREFIX)

def make_kb_search(spec: EmployeeSpec, user_id: str | None):
    from app import knowledge

    @tool
    def kb_search(query: str) -> str:
        """按关键词或业务问题混合检索员工已授权的知识库，返回片段和来源。"""
        return knowledge.search(query, spec.id, user_id)

    return kb_search

def _extract_skill_triggers(skill_md: str) -> str:
    """从 SKILL.md 提取触发条件文本。

    优先级：
      1. 正文 `## 触发条件` 或 `## 适用范围` 段落（语义最精确）；
      2. 兜底 frontmatter `description`（所有 SKILL.md 都有，含"当…时"触发语义）。
    """
    m = re.search(r"^##\s+(?:触发条件|适用范围)\s*\n(.+?)(?=^##\s|\Z)",
                  skill_md, re.MULTILINE | re.DOTALL)
    if m:
        return m.group(1).strip()
    m = re.search(r"^description:\s*(.+)$", skill_md, re.MULTILINE)
    if m:
        return m.group(1).strip()
    return ""


def _build_skill_routing(skills: list[dict]) -> str:
    """生成确定性技能路由指令，拼进 system_prompt。

    让模型在 system_prompt 里就看到「什么情况调什么技能」，而不是靠
    skills=["/skills/"] 挂载后模型自觉 read_file——后者无程序化保证，
    模型可能跳过。本函数把触发条件展开成明确指令，满足条件必须先查阅规程。
    """
    if not skills:
        return ""
    lines = [
        "",
        "## 技能路由（确定性激活）",
        "以下是你已挂载的技能。当用户消息满足某技能的触发条件时，",
        "必须先 read_file 查阅完整规程再执行，不可凭记忆跳过：",
        "",
    ]
    for s in skills:
        lines.append(f"### {s['name']}")
        lines.append(f"触发条件：{s.get('triggers') or s.get('description', '（未指定）')}")
        lines.append(f"规程路径：/skills/{s.get('id', s['name'])}/SKILL.md")
        lines.append("")
    return "\n".join(lines)


def _extract_sop_preview(text: str) -> str:
    """提取 SOP 前 80 字作为清单摘要，避免全文进入 system_prompt。"""
    clean = " ".join(text.strip().splitlines())
    return clean[:80]


def _get_sop_text(spec, sop_id: str) -> str:
    """从 catalog 读取 SOP 内容；未找到返回空字符串。"""
    from app import catalog
    row = catalog.get_sop(sop_id)
    return (row.get("content") or "") if row else ""


def _build_sop_routing(sops: list[dict]) -> str:
    """生成 SOP 路由，只保留清单与摘要，完整 SOP 通过 /sops/ 运行时读取。"""
    if not sops:
        return ""
    lines = [
        "",
        "## SOP 路由（确定性激活）",
        "以下 SOP 已挂载。涉及对应流程时必须先 read_file 查阅完整规程再执行：",
        "",
    ]
    for s in sops:
        lines.append(f"- {s['id']}：{s.get('preview', '')}")
        lines.append(f"  规程路径：/sops/{s['id']}.md")
    lines.append("")
    return "\n".join(lines)


def _build_ontology_routing(write_enabled: bool = False,
                            customer_360_enabled: bool = False,
                            fault_impact_enabled: bool = False) -> str:
    """企业业务本体使用指引：员工具备 ontology_* 工具时拼进 system_prompt。

    本体的价值是让数字员工基于真实业务关系作答（谁负责哪个项目、
    哪个客户下过哪些订单），而不是靠模型猜测。
    write_enabled=True 时额外挂载写回规程（仅授权 ontology_write 的员工）。
    """
    lines = [
        "",
        "## 企业业务本体（必须优先查询）",
        "你已具备企业业务本体查询能力，可查企业真实的人、部门、客户、项目、合同、订单、产品及其关系。",
        "回答涉及具体业务事实时，必须先查询本体再作答，禁止编造或凭记忆猜测：",
        "- 查实体：ontology_find_entities（实体类型：org/department/position/employee/customer/product/project/contract/order）",
        "- 查关系：ontology_query_relations（如谁负责某项目、某客户下过哪些订单、某订单包含哪些产品）",
        "- 展开周边：ontology_expand（实体周边多跳节点/边，适合快速建立上下文）",
        "- 查找路径：ontology_find_paths（两个实体间或实体到某类实体的证据路径）",
        "查询链路：先 ontology_find_entities 拿到实体 id，再 ontology_query_relations 沿关系展开。",
        "例如用户问「李晓芳负责哪些项目」：先查员工李晓芳，再用她的 id 查询 manage 关系。",
    ]
    if customer_360_enabled:
        lines += [
            "- 客户全景：ontology_customer_360（一次汇总客户跟进人、联系人、项目、合同、订单、产品与关系路径）",
        ]
    if fault_impact_enabled:
        lines += [
            "- 故障影响：ontology_fault_impact（一次汇总基站覆盖片区、受影响客户、VIP、维护人和回传链路）",
        ]
    if write_enabled:
        lines += [
            "",
            "### 业务事实写回（ontology_write，谨慎使用）",
            "用户明确要求「记一下/记录/更新/新增/把…录到本体/建立…关系」时，把确认无误的事实写回本体——",
            "本体是全企业共享的结构化事实，其他数字员工都会读到，写入纪律：",
            "1. 只写用户亲口陈述、语义明确的事实；禁止推测补全，信息不全先追问确认后再写；",
            "2. 写前先 ontology_find_entities 查重：已存在的实体用 update_entity（属性合并），不要重复新建；",
            "3. 关系端点优先用名称+类型让工具自动解析，解析歧义时按返回的候选列表向用户确认；",
            "4. 写回成功后明确告知用户「已记录」及具体内容；工具返回 ok=false 时不得谎称成功。",
        ]
    lines.append("")
    return "\n".join(lines)


def _build_subagent_routing(subagents: list[dict]) -> str:
    """把子代理清单拼进 system_prompt，让主 agent 知道何时委派。"""
    if not subagents:
        return ""
    lines = [
        "",
        "## 子代理委派",
        "以下是可用的子代理。当任务包含独立、耗时的调研/检索/计算环节时，",
        "优先调用 task 工具委派，不要在主对话里反复执行大量工具调用：",
        "调用 task 时只传 subagent_type 和 description。将完整任务、上下文和输出要求",
        "都写在 description 中，不要额外传入 task 等参数。",
        "",
    ]
    for s in subagents:
        lines.append(f"- {s['name']}：{s.get('description', '')}")
    lines.append("")
    return "\n".join(lines)


def _build_user_context(user_id: str | None) -> str:
    """把当前用户的个人画像拼进 system_prompt。

    用户在「个人中心」自述的称呼/职位/职责/偏好，让员工从第一轮对话起
    就了解对方，替代冷启动。仅普通用户路径（user_id 给定）注入。
    """
    if not user_id:
        return ""
    from app import catalog
    profile = catalog.get_profile(user_id)
    if not any(profile.get(k) for k in catalog.PROFILE_FIELDS):
        return ""
    labels = {"display_name": "称呼", "position": "职位",
              "duties": "职责背景", "preferences": "偏好与沟通风格"}
    lines = ["", "## 当前用户信息", "以下是你正在服务的用户的自述画像，回复时自然参考（称呼、详略程度、专业假设）：", ""]
    for k, label in labels.items():
        v = (profile.get(k) or "").strip()
        if v:
            lines.append(f"- {label}：{v}")
    lines.append("")
    return "\n".join(lines)


def _make_denied_tool(orig_tool, reason: str = "工具能力策略拒绝",
                      user_id: str = "", employee_id: str = ""):
    """生成与原工具同名同描述的「拒绝执行」替身（安全护栏）。

    场景：普通用户的员工声明了仅管理员可用的工具。替身保留原工具的
    name/description/args_schema（模型仍按原语义尝试调用），执行时抛
    PermissionError，LangGraph 会包装成 status='error' 的 ToolMessage
    返回给模型与前端，真实逻辑不执行。
    """
    name = orig_tool.name
    desc = (getattr(orig_tool, "description", "") or "") + \
        "（该工具当前对您的账号无权限）"

    @tool(name, description=desc, args_schema=getattr(orig_tool, "args_schema", None))
    def _denied(**kwargs):
        from app import guard
        guard.log("tool_denied", f"工具 {name} 被能力策略拒绝",
                  user_id=user_id, employee_id=employee_id,
                  extra={"tool": name, "reason": reason})
        raise PermissionError(
            f"工具 {name} 当前不可用：{reason}（安全护栏拦截）")
    return _denied


async def _assemble_tools(spec: EmployeeSpec, checkpointer=None,
                          user_id: str | None = None, *, gateway: bool = False) -> tuple[list, object]:
    """按员工配置装配工具列表，返回 (tools, mcp_client)。

    组成：
      1. 本地注册表按名挑选（spec.tools 中声明的）；
      2. kb_search 闭包（按本员工选中的知识库条目生成）；
      3. start_refund 工厂注入（需运行时 checkpointer，支持 Point2 内层图 interrupt）；
      4. **通用工具**：GLOBAL_TOOL_NAMES 对所有员工无条件注入
         （即使 spec.tools=[] 也自动具备，去重避免重复）——
         目前含 get_current_time，让所有员工都能回答时间类问题；
      5. MCP 连接器工具（spec.mcp_servers 非空时拉起 stdio/sse 客户端）。

    安全护栏：所有本地、闭包和 MCP 工具都经过统一 capability policy；
    被拒绝的工具保留 schema 但不执行真实逻辑，并写入 tool_denied 日志。
    """
    from app import guard as _guard
    from app.catalog import users as _users
    _role = "admin"
    if user_id:
        _u = _users.get_user(user_id)
        _role = (_u or {}).get("role") or "user"

    if gateway:
        _role = "user"

    def _guard_tool(tool_obj, source: str = "local",
                    connector_granted: bool = False):
        if _guard.tool_allowed(
                tool_obj.name, _role, source=source,
                connector_granted=connector_granted):
            return tool_obj
        return _make_denied_tool(
            tool_obj,
            reason=("MCP 工具未进入普通用户允许列表"
                    if source == "mcp" else "未通过工具 allow/deny 策略"),
            user_id=user_id or "",
            employee_id=spec.id,
        )

    tools = []
    for name in spec.tools:
        if name == "kb_search":
            # 按员工 / 用户视角动态生成检索工具（运行时读 catalog，不固化快照）
            tools.append(_guard_tool(make_kb_search(spec, user_id), "closure"))
        elif name in {"query_product_wiki", "list_product_catalog"}:
            tools.append(_guard_tool(make_wiki_tools(spec.id, user_id)[name], "local"))
        elif name == "start_refund":
            # 退款工具需注入运行时 checkpointer（支持后续 Point2 内层图 interrupt）
            tools.append(_guard_tool(make_start_refund(checkpointer, gateway=gateway), "closure"))
        elif name in ALL_LOCAL_TOOLS:
            t = ALL_LOCAL_TOOLS[name]
            tools.append(_guard_tool(t, "local"))

    # --- 通用工具：即使员工 tools=[] 也自动具备（去重避免重复）---
    have = {t.name for t in tools}
    for g in GLOBAL_TOOL_NAMES:
        if g in ALL_LOCAL_TOOLS and g not in have:
            tools.append(_guard_tool(ALL_LOCAL_TOOLS[g], "local"))

    # --- 企业业务本体闭包工具：spec.tools 声明了 ontology_* 才注入（按用户 tenant 隔离）。
    #     与 kb_search 同理，是闭包工具不进 ALL_LOCAL_TOOLS；声明任一通用查询工具即注入
    #     四个只读工具（find 拿 id → query / expand / find_paths 展开）。
    #     两个场景工具独立授权，避免把所有员工的工具集都铺满。
    #     ontology_write（企业本体写回）是独立授权：只有 spec.tools 显式声明才注入，
    #     未授权员工的工具集里不存在该工具（资源中心开关即授权）；授权写回时连带
    #     保证只读工具在场（写之前需要 find 定位实体）。---
    from app.tools.ontology_tools import make_ontology_tools
    onto_reads = any(n in (
        "ontology_find_entities", "ontology_query_relations",
        "ontology_expand", "ontology_find_paths",
    )
                     for n in spec.tools)
    onto_write = "ontology_write" in spec.tools
    onto_customer_360 = "ontology_customer_360" in spec.tools
    onto_fault_impact = "ontology_fault_impact" in spec.tools
    if onto_reads or onto_write or onto_customer_360 or onto_fault_impact:
        for t in make_ontology_tools(user_id,
                                     include_reads=(
                                         onto_reads or onto_write
                                         or onto_customer_360 or onto_fault_impact),
                                     include_write=onto_write,
                                     include_customer_360=onto_customer_360,
                                     include_fault_impact=onto_fault_impact):
            if t.name not in have:
                tools.append(_guard_tool(t, "closure"))

    # --- MCP 连接器工具 ---
    mcp_client = None
    # 临时运维开关：连接器 stdio 初始化有问题时，可先禁用 MCP，避免后台线程错误拖垮服务。
    # MCP Manager 落地重试/健康检查/进程回收后应移除该开关。
    if spec.mcp_servers and os.environ.get("MCP_DISABLED") != "1":
        servers = {}
        connector_tool_policies = {}
        for name, cfg in spec.mcp_servers.items():
            ensure_connector_allowed(name)
            cfg = dict(cfg)
            from app.connectors import oauth as connector_oauth
            if cfg.get("auth_type") == "uniconnect_business_analysis":
                from app.connectors import business_analysis
                try:
                    business_analysis.validate(cfg)
                except connector_oauth.OAuthError:
                    continue
                if not user_id:
                    continue
                from app import catalog
                tenant = (catalog.get_user(user_id) or {}).get("tenant_id") or "default"
                tools.append(business_analysis.status_tool(user_id, tenant))
            if cfg.get("auth_type") in ("uniconnect_zhiying", "uniconnect_rest", "uniconnect_zhiying_enterprise"):
                try:
                    connector_oauth.validate_connector_config(cfg)
                except connector_oauth.OAuthError:
                    continue
                if not user_id:
                    continue
                tenant = (_users.get_user(user_id) or {}).get("tenant_id")
                status = connector_oauth.connection_status(name, user_id, tenant)
                if not connector_oauth.runtime_connection_usable(status):
                    continue
            connector_tool_policies[name] = cfg.pop("tool_policy", None)
            if cfg.get("auth_type") == "personal_access_token":
                connector_oauth.validate_connector_config(cfg)
            cfg.pop("allow_personal_access_token", None)
            transport = (cfg.get("transport") or "stdio").lower()
            cfg["transport"] = transport
            if connector_oauth.uses_user_credentials(cfg):
                # Remote credentials are user-scoped. Admin/template warmup has no
                # user identity, so it must not compile this connector.
                if not user_id:
                    continue
                user = _users.get_user(user_id)
                if not user:
                    continue
                if transport not in ("http", "streamable-http", "streamable_http", "sse"):
                    print(f"[mcp] OAuth 连接器 {name} 仅支持 HTTP/SSE，已跳过")
                    continue
                cfg = {
                    key: value for key, value in cfg.items()
                    if key != "auth_type" and not key.startswith("oauth_")
                }
                cfg["auth"] = connector_oauth.runtime_auth(
                    name, user_id, user.get("tenant_id") or "default"
                )
            if transport == "stdio":
                if name == "crm_lab":
                    # MCP 子进程的 env 不继承应用进程的全部变量；仅传入此
                    # 连接器必需的地址与只读密钥，密钥不写入 catalog 配置。
                    cfg["env"] = {
                        **(cfg.get("env") or {}),
                        "CRM_LAB_API_URL": os.environ.get("CRM_LAB_API_URL", "http://127.0.0.1:18780"),
                        "CRM_LAB_READ_KEY": os.environ.get("CRM_LAB_READ_KEY", ""),
                    }
                # ${PYTHON_BIN} 模板 = 本项目 Python 解释器，args 按仓库相对路径补 ROOT
                # （保留旧的纯 Python 连接器兼容，如 crm）。其它 command（如 npx）原样透传，
                # env/args 由配置直接给 MultiServerMCPClient，支持 node 型 MCP 连接器。
                if cfg.get("command") == "${PYTHON_BIN}":
                    cfg["command"] = sys.executable
                    cfg["args"] = [str(ROOT / a) for a in cfg.get("args", [])]
            elif transport in ("http", "streamable-http", "streamable_http"):
                # HTTP 型 MCP server（Streamable HTTP）：连接器配置里 transport 写
                # "http"/"streamable-http"/"streamable_http" 均可，统一归一化为
                # langchain-mcp-adapters 要求的 "streamable_http"，url 原样透传。
                cfg["transport"] = "streamable_http"
            servers[name] = cfg
        try:
            mcp_client = MultiServerMCPClient(servers)
            # 按 server 获取工具，保留 connector_id 归属；不能把多连接器
            # 汇总后用最后一个 name 判断，否则会把未绑定连接器的工具误放行。
            timeout = max(0.1, float(os.getenv("MCP_DISCOVERY_TIMEOUT_SEC", "10")))

            async def discover(server_name):
                try:
                    async with asyncio.timeout(timeout):
                        try:
                            found = await mcp_client.get_tools(server_name=server_name)
                        except TypeError:
                            if len(servers) != 1:
                                raise
                            # 旧客户端不支持 server_name，仅单连接器时能确定工具归属。
                            found = await mcp_client.get_tools()
                    return [(server_name, t) for t in found]
                except Exception as exc:
                    print(f"[mcp] 连接器 {server_name} 初始化失败，已跳过：{type(exc).__name__}")
                    return []

            groups = await asyncio.gather(*(discover(name) for name in servers))
            server_tools = [entry for group in groups for entry in group]
            if gateway:
                from app.mcp_gateway.policy import is_destructive_name
                server_tools = [(server, tool) for server, tool in server_tools
                                if server in spec.connectors and tool.name != "desk-query-system-tickets"
                                and not is_destructive_name(tool.name)
                                and tool_policy_allows(tool, {"mode": "read_only"})]
            tools += [
                _guard_tool(
                    t, "mcp", connector_granted=(server_name in spec.connectors))
                for server_name, t in server_tools
                if tool_policy_allows(t, connector_tool_policies.get(server_name))
            ]
        except Exception as e:
            # MCP 连接器失败不应拖垮服务：先降级，仅保留本地工具。
            # 后续由 MCP Manager 补齐重试、健康检查与进程回收。
            print(f"[mcp] 连接器初始化失败，已跳过 MCP 工具：{type(e).__name__}: {e}")
            mcp_client = None
    return tools, mcp_client

def _init_model(model: str):
    """模型初始化：优先从 DB ai_models 表取 api_key/api_domain，
    没配置时回退到环境变量（兼容老库 / 未通过模型管理页配置的场景）。

    openai: 前缀模型在 deepagents 中默认走 Responses API，
    国内 MaaS 兼容端点只支持 /chat/completions，必须显式关掉，
    否则报 404。"""
    try:
        from app.catalog.ai_models import resolve_runtime_model
        cfg = resolve_runtime_model(model)
    except Exception:
        cfg = None
    request_timeout = max(0.0, float(os.environ.get("MODEL_REQUEST_TIMEOUT_SEC", "120")))
    if cfg:
        kwargs = {"use_responses_api": False}
        if request_timeout > 0:
            kwargs["timeout"] = request_timeout
        if cfg.get("api_key"):
            kwargs["api_key"] = cfg["api_key"]
        if cfg.get("api_domain"):
            kwargs["base_url"] = cfg["api_domain"]
        try:
            return init_chat_model(cfg["base_model"], **kwargs)
        except ValueError:
            # 自定义模型名（如 codex/gpt-6-luna）langchain 推断不出供应方；
            # DB 登记模型走 OpenAI 兼容协议，显式指定 provider 重试
            return init_chat_model(cfg["base_model"], model_provider="openai", **kwargs)
    # 回退到环境变量
    if model.startswith("openai:"):
        kwargs = {"use_responses_api": False}
        if request_timeout > 0:
            kwargs["timeout"] = request_timeout
        return init_chat_model(model, **kwargs)
    return model


async def _assemble_subagents(spec: EmployeeSpec, checkpointer, backend=None,
                              user_id: str | None = None, *, gateway: bool = False) -> list[dict]:
    """按员工配置装配子代理列表，传给 create_deep_agent(subagents=...)。

    子代理的 tools 一旦指定就完全覆盖主 agent 的工具继承，因此这里为每个
    子代理单独装配工具（含通用 get_current_time）。skills/permissions 暂按
    配置原样透传，后续再补齐子代理技能隔离。
    """
    subagents = []
    for cfg in spec.subagents:
        tools, _ = await _assemble_tools(
            EmployeeSpec(
                # 子代理名不是 catalog 身份，知识检索和审计归属父员工。
                id=spec.id,
                name=cfg.get("name", cfg["name"]),
                role="",
                model=spec.model,
                persona="",
                tools=cfg.get("tools", []),
            ),
            checkpointer,
            user_id=user_id, gateway=gateway,
        )
        budget_cfg = subagent_budget_policy()
        budget_middleware = ([SubagentBudgetMiddleware(enforce_concurrency=False)]
                             if budget_cfg["max_calls_per_run"] or budget_cfg["max_concurrent_per_run"]
                             else [])
        subagent_middleware = []
        if backend is not None:
            subagent_middleware.append(FilesystemMiddleware(
                backend=backend, tools=_fs_tools_for_subagent(cfg)))
        subagent_middleware.extend(budget_middleware)
        subagents.append({
            "name": cfg["name"],
            "description": cfg.get("description", ""),
            "system_prompt": cfg.get("system_prompt", ""),
            "tools": tools,
            "model": _init_model(cfg.get("model") or spec.model),
            "permissions": cfg.get("permissions", []),
            "middleware": subagent_middleware,
        })
    return subagents

def memory_namespace(user_id: str | None, emp_id: str) -> tuple[str, ...]:
    """记忆 Store 命名空间：(user_id, emp_id)。

    必须在**编译期**就由 get_agent 把 user_id 闭包捕获进来——因为
    get_agent 本就按 (emp_id, user_id) 缓存 agent，编译期 user_id 已知。

    绝不能像早期实现那样在运行时调 get_config()["configurable"]["user_id"]：
    abefore_agent（加载记忆）阶段 langgraph 的 config 上下文尚未就绪，
    get_config() 取不到 → 回退 "default" → 读不到该用户的记忆
    （但工具调用「写记忆」时 get_config() 可取 → 能写入，造成「写进、读不出」）。
    技能路由用同款闭包写法（lambda rt: (spec.id,)）一直正常，即此理。
    """
    return (user_id or "default", emp_id)


def skills_namespace(user_id: str | None, emp_id: str) -> tuple[str, ...]:
    """技能 Store 命名空间：(user_id or "default", emp_id)。

    技能内容按用户视角隔离。不同用户即使共享同一员工模板，
    也可能因为 overrides 拥有不同的有效技能集合，因此 /skills/ 存储
    需要按用户级命名空间挂载，避免互相覆盖。
    """
    return (user_id or "default", emp_id)


def sops_namespace(user_id: str | None, emp_id: str) -> tuple[str, ...]:
    """SOP Store 命名空间：(user_id or "default", emp_id)，与技能保持一致。"""
    return (user_id or "default", emp_id)


def _local_shell_backend() -> LocalShellBackend:
    """宿主机本地 shell backend（local_shell 员工，或 sandbox 开关未开时的回退）。

    virtual_mode=False：execute 是真实 shell（cwd=PROJECT_ROOT），输出会暴露真实绝对路径；
    若 virtual_mode=True，模型用这些绝对路径调用 write_file 会被 _resolve_path 当成虚拟路径
    拼到 root_dir 下，产生 PROJECT_ROOT/<主机绝对路径> 镜像目录（曾引发文件落错位置的线上事故）。
    关掉后绝对路径按字面落位，与 execute 语义一致。/data/ 等虚拟路由不受影响。
    """
    return LocalShellBackend(
        root_dir=str(PROJECT_ROOT),
        virtual_mode=False,
        env={"PATH": f"{VENV_BIN}:{os.environ.get('PATH', '/usr/bin:/bin')}"},
        inherit_env=False,
    )


def _production_mode() -> bool:
    return is_production() or os.environ.get("REQUIRE_SANDBOX", "") == "1"


def _fs_tools_for_user(user_id: str | None) -> list[str] | str:
    """返回主 agent 可见的 deepagents 内置文件工具白名单。"""
    if user_id:
        try:
            from app.catalog import users as _users
            user = _users.get_user(user_id) or {}
            if user.get("role") == "admin":
                return FS_TOOLS_ALL
        except Exception:
            pass
        return FS_TOOLS_READONLY
    return FS_TOOLS_ALL


def _fs_tools_for_subagent(cfg: dict) -> list[str]:
    configured = cfg.get("fs_tools")
    if configured == "all":
        return FS_TOOLS_ALL
    if isinstance(configured, list):
        allowed = [x for x in configured if x in FS_TOOLS_ALL]
        if "read_file" not in allowed:
            allowed.insert(0, "read_file")
        return allowed
    return FS_TOOLS_READONLY


def build_backends(spec: EmployeeSpec, store, user_id: str | None = None, *, gateway=False):
    """构造 CompositeBackend：默认后端 + /data、/skills、/memories、/sops 路由。"""
    if spec.backend == "local_shell":
        if _production_mode():
            if not sandbox_enabled():
                raise RuntimeError("生产模式的执行型员工需要启用沙箱，禁止使用宿主机 LocalShellBackend")
            default_backend = RoutingSandboxBackend()
        else:
            default_backend = _local_shell_backend()
    elif spec.backend == "sandbox":
        # sandbox 员工：execute/fs 工具进 OpenSandbox 沙箱（按会话路由，见 sandbox_mgr）。
        # 开关未置 1（测试/开发/未部署 server）回退宿主机 LocalShellBackend，零行为变化。
        if sandbox_enabled():
            default_backend = RoutingSandboxBackend()
        elif _production_mode():
            raise RuntimeError("sandbox 后端未启用，生产模式禁止回退宿主机 LocalShellBackend")
        else:
            default_backend = _local_shell_backend()
    else:
        default_backend = StateBackend()
    return CompositeBackend(
        default=default_backend,
        routes={
            **({} if gateway else {
                "/data/": FilesystemBackend(root_dir=str(WORKSPACE_DATA), virtual_mode=True),
            }),
            "/memories/": StoreBackend(namespace=lambda rt: memory_namespace(user_id, spec.id)),
            "/skills/": StoreBackend(namespace=lambda rt: skills_namespace(user_id, spec.id)),
            "/sops/": StoreBackend(namespace=lambda rt: sops_namespace(user_id, spec.id)),
        },
    )


async def compile_agent(spec: EmployeeSpec, checkpointer, store, user_id: str | None = None, *, gateway=False):
    """返回 (agent, stage_meta, mcp_client)。
    mcp_client 由调用方按员工缓存保活；本函数不再持有模块级全局。
    user_id 由调用方（get_agent）传入并在编译期闭包进记忆命名空间。"""
    spec = security_policy.apply(spec)
    if gateway:
        from app.employee_gateway.policy import restrict_spec
        spec = restrict_spec(spec)
    namespace = skills_namespace(user_id, spec.id)

    # --- 播种技能到 Store（注意：key 不带路由前缀，
    #     CompositeBackend 会把 /skills/xxx 解析为 key /xxx）---
    skill_summaries = []
    for skill_name in spec.skills:
        # 目录可来自项目内 skills/，也可为外部绝对路径（如 ~/.agents/skills/...）
        sdir = spec.skill_dirs.get(skill_name) or f"skills/{skill_name}"
        skill_dir = Path(sdir) if Path(sdir).is_absolute() else ROOT / sdir
        skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        await store.aput(namespace, f"/{skill_name}/SKILL.md", create_file_data(skill_md))
        desc = next((l.split(":", 1)[1].strip() for l in skill_md.splitlines()
                     if l.startswith("description:")), "")
        triggers = _extract_skill_triggers(skill_md)
        skill_summaries.append({"name": skill_name, "description": desc, "triggers": triggers})

    # --- 播种 SOP 到 Store（/sops/<id>.md）---
    sop_summaries = []
    for sop_id in spec.sops:
        text = _get_sop_text(spec, sop_id)
        if not text:
            continue
        await store.aput(sops_namespace(user_id, spec.id), f"/{sop_id}.md",
                         create_file_data(text))
        sop_summaries.append({"id": sop_id, "preview": _extract_sop_preview(text)})

    # --- 记忆文件不在编译期播种：改为运行时按 (user_id, emp_id) 懒初始化
    #     （见 runtime.ensure_user_memory），实现用户级记忆隔离 ---

    # --- 工具：本地注册表按名挑选 + 知识库闭包 + 通用工具 + MCP 连接器 ---
    tools, mcp_client = await _assemble_tools(spec, checkpointer, user_id=user_id, gateway=gateway)
    tool_names = [t.name for t in tools]
    from app.skill_runtime import BusinessSkillsMiddleware, skill_snapshot, split_skill_tools
    tools, skill_tools = split_skill_tools(tools, skill_snapshot(spec.id, user_id), spec.interrupt_on or {})
    backend = build_backends(spec, store, user_id, gateway=gateway)
    subagents = await _assemble_subagents(spec, checkpointer, backend=backend,
                                          user_id=user_id, gateway=gateway)

    system_prompt = spec.persona
    desk_workflow_enabled = (
        not gateway and (spec.mcp_servers.get("desk") or {}).get("tool_policy", {}).get("mode") == "desk_workflow"
    )
    if desk_workflow_enabled:
        from app.connectors.desk_workflow import AGENT_GUIDANCE
        system_prompt += "\n" + AGENT_GUIDANCE
    system_prompt += _build_user_context(user_id)
    system_prompt += _build_sop_routing(sop_summaries)
    if any(n in (
        "ontology_find_entities", "ontology_query_relations", "ontology_expand",
        "ontology_find_paths", "ontology_customer_360", "ontology_fault_impact",
        "ontology_write",
    )
           for n in spec.tools):
        system_prompt += _build_ontology_routing(
            write_enabled="ontology_write" in spec.tools,
            customer_360_enabled="ontology_customer_360" in spec.tools,
            fault_impact_enabled="ontology_fault_impact" in spec.tools)
    system_prompt += _build_subagent_routing(subagents)
    if spec.subagent_policy:
        system_prompt += "\n" + spec.subagent_policy.strip()
    sop_detail = spec.sop_text.strip() if spec.sop_text else "（无刚性 SOP，按技能规程执行）"

    budget_cfg = subagent_budget_policy()
    budget_middleware = ([SubagentBudgetMiddleware()]
                         if budget_cfg["max_calls_per_run"] or budget_cfg["max_concurrent_per_run"]
                         else [])
    interrupt_on = dict(spec.interrupt_on or {})
    fs_permissions = None
    if not gateway:
        # 网关外部调用已被 restrict_spec 收成只读，无需再叠一层审批。
        fs_permissions = list(FS_WRITE_PERMISSIONS)
        for name in FS_WRITE_TOOLS:
            interrupt_on[name] = {"allowed_decisions": ["approve", "reject"],
                                  "when": _fs_write_needs_approval}
        for name in FORCE_APPROVAL_TOOLS:
            interrupt_on[name] = {"allowed_decisions": ["approve", "reject"]}
    if desk_workflow_enabled:
        from app.connectors.mcp_runtime import DESK_WRITE_TOOLS
        for name in DESK_WRITE_TOOLS:
            interrupt_on[name] = {"allowed_decisions": ["approve", "reject"]}
    desk_middleware = []
    if desk_workflow_enabled or (spec.id == "desk-reader" and len(spec.mcp_servers) == 1 and any(
        config.get("auth_type") in ("uniconnect_zhiying", "uniconnect_zhiying_enterprise") for config in spec.mcp_servers.values()
    )):
        from app.connectors.zhiying_reader import DeskReaderMiddleware
        desk_middleware.append(DeskReaderMiddleware(available_tools=[*tools, *skill_tools],
                                                    employee_name=spec.name))
    agent = create_deep_agent(
        model=(security_policy.official_model() if security_policy.enabled(spec.id)
               else _init_model(spec.model)),
        tools=tools,
        system_prompt=system_prompt,
        skills=["/skills/"],
        memory=["/memories/AGENTS.md"],
        subagents=subagents or None,
        middleware=[FilesystemMiddleware(backend=backend,
                                         tools=["read_file"] if gateway else _fs_tools_for_user(user_id)),
                    BusinessSkillsMiddleware(employee_id=spec.id, user_id=user_id,
                                             backend=backend, tools=skill_tools),
                    *desk_middleware, SubagentCallMiddleware(), *budget_middleware],
        backend=backend,
        permissions=fs_permissions,
        interrupt_on=interrupt_on,
        checkpointer=checkpointer,
        store=store,
    )

    stage_meta = [
        {"stage": "employee", "status": "configured",
         "detail_text": f"{spec.name}（{spec.role}）· {spec.model} · 工具 {len(tool_names)} 个"},
        {"stage": "sop", "status": "configured", "detail_text": sop_detail},
        {"stage": "skills", "status": "configured",
         "detail_text": "\n".join(f"· {s['name']}" for s in skill_summaries) or "（无）"},
    ]
    return agent, stage_meta, mcp_client
