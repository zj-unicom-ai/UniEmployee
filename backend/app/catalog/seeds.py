"""种子数据：首次启动将现有员工/技能/工具等原样写入 catalog.db。"""

import hashlib
import json
import os
import re
import time
from pathlib import Path

from .db import _conn, ROOT
from .users import create_user, get_user_by_username, set_must_change_password, list_users
from .employees import list_employees_meta
from app.spec import load_spec
from app.demo_isolation import DEMO_CONNECTOR_IDS, is_production

_LEGACY_MARKET_INTEL_PERSONA_SHA256 = (
    "f06dff30035c9cea710392c4d54026e6fa86b851decfa8ba012b75ad5f1a40e7")


def _skill_desc(skill_dir: Path) -> str:
    md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    return next((l.split(":", 1)[1].strip() for l in md.splitlines()
                 if l.startswith("description:")), "")


# 内置连接器种子（crm 为 python stdio；newsnow 为 node/npx stdio，BASE_URL 指向本地 newsnow 容器）
CONNECTOR_SEEDS = [
    ("github", "GitHub MCP", "GitHub 官方远程 MCP：仓库、Issue、PR 和 CI 查询（默认只读）",
     {"transport": "http", "url": "https://api.githubcopilot.com/mcp/",
      "auth_type": "oauth2", "oauth_issuer": "https://github.com/login/oauth",
      "oauth_resource": "https://api.githubcopilot.com/mcp/",
      "oauth_scopes": "repo read:org read:user",
      "oauth_client_required": True,
      "allow_personal_access_token": True,
      "tool_policy": {"mode": "read_only"}}),
    ("notion", "Notion MCP", "Notion 官方远程 MCP：访问当前账号授权的页面、数据库和工作区内容",
     {"transport": "http", "url": "https://mcp.notion.com/mcp",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.notion.com/mcp"}),
    # OpenWork connector catalog 中可直接按远程 MCP 接入的 OAuth 服务。
    # Google Workspace / Microsoft 365 使用原生 provider adapter，不是 MCP preset，
    # UniEmployee 当前尚未实现对应 API adapter，因此不以 MCP 连接器名义播种。
    ("linear", "Linear MCP", "Linear 官方远程 MCP：读取项目、Issue 和迭代信息",
     {"transport": "http", "url": "https://mcp.linear.app/mcp",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.linear.app/mcp",
      "tool_policy": {"mode": "read_only"}}),
    ("stripe", "Stripe MCP", "Stripe 官方远程 MCP：查看支付、发票和订阅信息",
     {"transport": "http", "url": "https://mcp.stripe.com",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.stripe.com",
      "tool_policy": {"mode": "read_only"}}),
    ("sentry", "Sentry MCP", "Sentry 官方远程 MCP：查看发布记录与生产错误",
     {"transport": "http", "url": "https://mcp.sentry.dev/mcp",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.sentry.dev/mcp",
      "tool_policy": {"mode": "read_only"}}),
    ("granola", "Granola MCP", "Granola 官方远程 MCP：搜索会议笔记和转录",
     {"transport": "http", "url": "https://mcp.granola.ai/mcp",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.granola.ai/mcp",
      "tool_policy": {"mode": "read_only"}}),
    ("polar", "Polar MCP", "Polar 官方远程 MCP：查看产品、订阅、订单和账单",
     {"transport": "http", "url": "https://mcp.polar.sh/mcp/polar-mcp",
      "auth_type": "oauth2", "oauth_resource": "https://mcp.polar.sh/mcp/polar-mcp",
      "tool_policy": {"mode": "read_only"}}),
    ("slack", "Slack MCP", "Slack 官方远程 MCP：搜索频道、私信和消息",
     {"transport": "http", "url": "https://mcp.slack.com/mcp",
      "auth_type": "oauth2", "oauth_issuer": "https://mcp.slack.com",
      "oauth_resource": "https://mcp.slack.com/mcp",
      "oauth_scopes": "search:read.public search:read.private search:read.im search:read.mpim search:read.files channels:history groups:history im:history mpim:history users:read",
      "oauth_client_required": True,
      "tool_policy": {"mode": "read_only"}}),
    ("crm", "CRM 连接器", "订单查询 MCP（stdio）",
     {"transport": "stdio", "command": "${PYTHON_BIN}",
      "args": ["app/connectors/crm_server.py"]}),
    ("crm_lab", "CRM Lab（只读实验）", "读取同级目录独立 Docker CRM API 的合成客户与 Case",
     {"transport": "stdio", "command": "${PYTHON_BIN}",
      "args": ["app/connectors/crm_lab_server.py"]}),
    ("newsnow", "NewsNow 新闻连接器", "热点新闻抓取 MCP（stdio，npx）",
     {"transport": "stdio", "command": "npx",
      "args": ["-y", "newsnow-mcp-server"],
      # DOTENV_CONFIG_QUIET=true 屏蔽 dotenv 的 banner 输出，
      # 避免它在 stdout 打印非 JSON 日志污染 MCP 协议通道。
      "env": {"BASE_URL": "http://localhost:4444",
              "DOTENV_CONFIG_QUIET": "true"},
      # cwd 用无 .env 的中立目录，避免 dotenvx 把 banner 打到 stdout 污染 MCP 通道
      "cwd": "/tmp"}),
    # Playwright 浏览器自动化连接器（官方 @playwright/mcp，npx 型 stdio）。
    # 提供 navigate/click/fill/screenshot/extract 等浏览器操作工具，让员工能操作
    # 无 API 的老旧系统、采集网页信息、自动化填报。默认 headless + isolated 模式。
    # 首次使用需预装浏览器：npx playwright install --with-deps chromium
    ("playwright", "Playwright 浏览器连接器", "浏览器自动化 MCP（npx，headless）",
     {"transport": "stdio", "command": "npx",
      "args": ["-y", "@playwright/mcp@latest", "--headless", "--isolated"],
      "cwd": "/tmp"}),
]

# 内置连接器指派给员工（与 seeds dict 的 cons 保持一致，用于独立回填）
CONNECTOR_ASSIGN = {"crm": ["xiaoxiao", "hrbp"], "newsnow": ["xiaoshu", "market-intel"],
                    "playwright": ["net-ops", "market-intel"],
                    "github": ["biz-analyzer"],
                    "notion": ["biz-analyzer"]}

# 内置员工默认启用的本体查询工具（业务事实问答依赖，资源中心可见可开关）
ONTOLOGY_TOOLS = (
    "ontology_find_entities",
    "ontology_query_relations",
    "ontology_expand",
    "ontology_find_paths",
)

# 场景化只读工具：按岗位独立授权，避免把客户/网络场景工具无差别铺给所有员工。
ONTOLOGY_CUSTOMER_360_TOOL = "ontology_customer_360"
ONTOLOGY_FAULT_IMPACT_TOOL = "ontology_fault_impact"
ONTOLOGY_SCENARIO_ASSIGN = {
    ONTOLOGY_CUSTOMER_360_TOOL: ("xiaoxiao",),
    ONTOLOGY_FAULT_IMPACT_TOOL: ("net-ops",),
}

# 本体写回工具（对话中增改实体/建立关系）：独立授权，默认只给掌握业务事实
# 录入职责的员工（xiaoxiao 客户事实 / hrbp 员工事实）；资源中心可开关，
# 未授权员工编译时不注入该工具。
ONTOLOGY_WRITE_TOOL = "ontology_write"
ONTOLOGY_WRITE_EMPLOYEES = ("xiaoxiao", "hrbp")

# 数据分析专家 xiaoshu 的 SQL 工具集（agent/analyst 模块定义，登记进 tools 表
# 后资源中心可见可开关；老库由 backfill_analyst_sql_tools 幂等补缺）
ANALYST_SQL_TOOLS = {
    "sql_db_smart_search": ("智能表检索",
                            "BM25 检索最相关的表并返回 schema（数据分析首选工具）"),
    "sql_db_table_schema": ("表结构查询",
                             "获取指定表的字段/类型/注释/外键详情"),
    "sql_db_table_relationship": ("表关系查询",
                                   "查询表间外键关联，辅助多表 JOIN"),
    "sql_db_query": ("SQL 查询执行",
                      "执行 SELECT 查询并返回结果（只读，禁止写操作）"),
    "sql_db_query_checker": ("SQL 语法检查",
                              "检查 SQL 语法是否正确（不执行）"),
    "sql_db_profile": ("数据表画像",
                       "分析前检查表行数、字段非空率、数值范围和分类 Top 值"),
    "sql_db_quality_check": ("数据质量检查",
                             "检查分析 SQL 或目标表的空结果、样本量、缺失和重复风险"),
}

# 数据分析专家 xiaoshu 的表格问答工具集（上传 Excel/CSV → DuckDB 注册 → SQL 查询）
ANALYST_FILE_TOOLS = {
    "file_table_list": ("附件表格列表",
                        "列出用户上传注册的 Excel/CSV 数据表及其字段结构"),
    "file_table_query": ("附件表格查询",
                         "对上传的 Excel/CSV 表格执行 SELECT 查询（DuckDB 只读）"),
}


def _tools_with_ontology(tools: list[str], write: bool = False) -> list[str]:
    """种子员工统一追加本体查询工具，让新库播种时默认具备业务事实问答能力。

    write=True 时再追加 ontology_write（对话写回），仅业务事实录入岗使用。
    """
    out = tools + list(ONTOLOGY_TOOLS)
    if write:
        out.append(ONTOLOGY_WRITE_TOOL)
    return out


# 算网运营 SOP 种子（seed_if_empty 全量播种 / backfill_netops_upgrade 老库补缺共用）
NETOPS_SOPS = [
    ("sop_netops_emergency", "算网应急预案启动（刚性）",
     "基站退服/大面积断网/机房级故障时按本预案启动应急响应",
     "## 算网应急预案启动（刚性）\n"
     "适用场景：基站退服（P1/P2 告警）、大面积断网（≥1 个片区）、机房级故障。\n\n"
     "### 执行步骤（按顺序，不可跳过）\n\n"
     "#### 步骤 1：确认影响面\n"
     "- 查本体确认故障基站 → cover → 片区 → located_in → 受影响客户\n"
     "- 单独统计 VIP/政企客户（优先保障对象）\n\n"
     "#### 步骤 2：响应分级\n"
     "- P1 或机房级故障：15 分钟内上报值班长，启动重大故障升级流程\n"
     "  （见 sop_netops_escalation）\n"
     "- P2：30 分钟内通知片区装维工程师处置\n\n"
     "#### 步骤 3：通知责任人\n"
     "- 装维：查本体 maintain(入边) 关系，电话通知并确认接单\n\n"
     "#### 步骤 4：VIP 客户保障\n"
     "- 对受影响 VIP/政企客户主动告知故障与预计恢复时间\n\n"
     "#### 步骤 5：工单留痕\n"
     "- 预案启动后立即 create_ticket 登记应急工单（无论处置是否完成）\n\n"
     "### 注意事项\n"
     "- 应急场景先执行止损步骤再留痕，但两者都必须完成\n"
     "- 处置完成后 24 小时内输出复盘"),
    ("sop_netops_cutover", "网络割接操作规范（刚性）",
     "计划性割接/升级/扩容施工前按本规范执行",
     "## 网络割接操作规范（刚性）\n"
     "适用场景：计划性网络割接、基站升级、设备扩容施工。\n\n"
     "### 执行步骤（按顺序，不可跳过）\n\n"
     "#### 步骤 1：割接申请\n"
     "- 受理割接申请后 create_ticket 登记割接工单留痕\n\n"
     "#### 步骤 2：影响评估\n"
     "- 查本体：割接对象 → cover 关系展开受影响基站、片区、客户\n"
     "- 涉及 VIP/政企客户须提前 3 天单独告知\n\n"
     "#### 步骤 3：时间窗确认\n"
     "- 割接必须在业务低谷期（00:00-06:00）执行，节假日原则上禁止割接\n\n"
     "#### 步骤 4：回退预案\n"
     "- 必须制定回退方案并明确回退触发条件（如割接超 90 分钟未完成即回退）\n"
     "- 无回退预案的割接不得开工\n\n"
     "#### 步骤 5：执行监控\n"
     "- 割接期间持续监控告警流水与接通率，异常立即按预案处置\n\n"
     "#### 步骤 6：完工确认\n"
     "- 完工后次日核对运营指标是否恢复基线，未恢复按故障流程处理\n\n"
     "### 注意事项\n"
     "- 审批与客户告知步骤绝不跳过\n"
     "- 割接属计划性变更：执行动作由装维/机房人员实施，本流程只做评估与留痕"),
    ("sop_netops_escalation", "重大故障升级上报（刚性）",
     "P1 故障/VIP政企重大影响/处置超时按本规程升级上报",
     "## 重大故障升级上报（刚性）\n"
     "触发条件（满足其一即升级）：\n"
     "- P1 故障；VIP 或政企客户重大影响；处置超时（P1 超 2 小时 / P2 超 4 小时未恢复）\n\n"
     "### 执行步骤（按顺序，不可跳过）\n\n"
     "#### 步骤 1：判定升级条件\n"
     "- 核对告警等级（告警流水 severity）、影响客户等级（本体查询）、已处置时长\n\n"
     "#### 步骤 2：上报链路（逐级，不可越级跳过）\n"
     "- 装维工程师 → 网络监控值班长（李建国）→ 网络运营部负责人\n"
     "- 人员联系方式查本体 employee 实体 props\n\n"
     "#### 步骤 3：上报时限\n"
     "- 满足升级条件后 30 分钟内完成第一轮上报\n\n"
     "#### 步骤 4：工单留痕\n"
     "- create_ticket 登记升级工单，写明升级原因、已通知人员、当前处置进展\n\n"
     "#### 步骤 5：持续跟进\n"
     "- 每 30 分钟更新一次进展，直至故障闭环后输出复盘\n\n"
     "### 注意事项\n"
     "- 升级上报是刚性动作：宁可多报，不可瞒报漏报\n"
     "- 联系方式以本体为准，查不到时如实说明并建议人工确认"),
]

# 内置员工种子配置（seed_if_empty 全量播种 / backfill_employees_if_missing 幂等补缺共用）
EMPLOYEE_SEEDS = {
    "xiaoshu": dict(
        skills=["data-analysis", "sql-root-cause-analysis",
                "frontend-design", "report-generation"],
        tools=_tools_with_ontology([
            "sql_db_smart_search", "sql_db_table_schema",
            "sql_db_table_relationship", "sql_db_query", "sql_db_query_checker",
            "sql_db_profile", "sql_db_quality_check",
            "file_table_list", "file_table_query",
            # 知识库作为数据源：用户选了知识库时用 kb_search 检索
            "kb_search",
        ]),
        kbs=[], sops=[]),
    "xiaoxiao": dict(
        skills=["enterprise-sales", "customer-360", "renewal-scan"],
        tools=(_tools_with_ontology(
            ["kb_search", "bocha_search", "create_ticket", "generate_solution_doc"], write=True)
            + [ONTOLOGY_CUSTOMER_360_TOOL]),
        kbs=[]),
    "hrbp": dict(
        skills=["hr-assistant", "china-unicom-ppt"],
        tools=_tools_with_ontology(["kb_search", "create_ticket", "bocha_search",
                                    "generate_china_unicom_ppt"], write=True),
        kbs=[]),
    "biz-analyzer": dict(
        skills=["business-overview", "root-cause-analysis",
                "decision-analysis", "market-intelligence"],
        tools=_tools_with_ontology(["run_python", "bocha_search", "get_current_time"]),
        kbs=[], sops=[], cons=[]),
    "insurance-analyst": dict(
        skills=["insurance-operations-analysis", "frontend-design"],
        tools=_tools_with_ontology(["run_python", "get_current_time"]),
        kbs=[], sops=[], cons=[]),
    "net-ops": dict(
        skills=["fault-impact-analysis", "ops-metrics-analysis",
                "resource-capacity-analysis", "sop-execution", "security-practical"],
        tools=(_tools_with_ontology(
            ["kb_search", "create_ticket", "get_current_time"])
            + [ONTOLOGY_FAULT_IMPACT_TOOL, "run_security_python", "save_security_answer"]),
        kbs=[], sops=["sop_netops_emergency", "sop_netops_cutover",
                      "sop_netops_escalation"], cons=[]),
    "market-intel": dict(
        skills=["industry-deep-research", "market-daily-brief",
                "competitor-deep-dive", "market-alert-triage"],
        tools=_tools_with_ontology(["bocha_search", "get_current_time",
                                    "publish_briefing", "save_market_observation"]),
        kbs=[], sops=[], cons=["newsnow", "playwright"]),
    "unicom-presale": dict(
        skills=["unicom-presale-faq"],
        tools=["kb_search", "create_ticket"],
        kbs=[]),
}


def seed_if_empty():
    """把现有员工 + 目录种子进库（仅当 employees 为空时）。"""
    con = _conn()
    cur = con.cursor()
    if cur.execute("SELECT COUNT(*) FROM employees").fetchone()[0] > 0:
        con.close()
        return
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    # --- skills（扫描 skills/ 目录）---
    for sd in sorted((ROOT / "skills").glob("*/")):
        sid = sd.name
        cur.execute(
            "INSERT OR IGNORE INTO skills(id,name,description,dir) VALUES(?,?,?,?)",
                    (sid, sid, _skill_desc(sd), f"skills/{sid}"))

    # --- tools（本地工具注册表）---
    tools = [
        ("kb_search", "知识库检索", "基于 RAGFlow 向量检索知识库", "local", None),
        ("create_ticket", "工单登记", "登记客服工单（需人工审批）", "local",
         json.dumps(["approve", "reject"])),
        ("start_refund", "退款流程", "发起退款（需人工审批）", "local",
         json.dumps(["approve", "reject"])),
        ("bocha_search", "联网搜索", "联网搜索实时信息（博查）", "local", None),
        ("publish_briefing", "发布市场简报",
         "把生成的市场简报看板提交发布（需人工审批，批准后归档为 HTML 文件并外发）", "local",
         json.dumps(["approve", "reject"])),
        ("save_market_observation", "保存行业观察",
         "写入小察研究工作台；每条资讯必须先确定主题并指定唯一细分领域 category_id", "local", None),
        ("save_market_judgement", "保存趋势研判",
         "按主题或唯一细分领域保存带版本、来源和证据范围的行业趋势研判", "local", None),
        ("get_my_id", "获取用户ID", "返回当前登录用户的 ID", "local", None),
        ("get_current_time", "获取当前时间", "获取当前真实日期时间（东八区）", "local", None),
        ("generate_solution_doc", "生成方案文档",
         "根据客户信息和推荐产品生成 Word 解决方案文档", "local", None),
        ("generate_china_unicom_ppt", "生成中国联通 PPT",
         "根据主题和要点生成可编辑的中国联通风格 PowerPoint 并支持在线预览", "local", None),
        ("query_product_wiki", "查询产品知识库",
         "查询自研产品/解决方案/成功案例", "local", None),
        ("list_product_catalog", "查看产品目录",
         "列出自研产品的完整目录", "local", None),
        ("ontology_find_entities", "企业本体查询",
         "按实体类型/关键词查询企业业务实体（组织/员工/客户/项目/合同/订单等）", "local", None),
        ("ontology_query_relations", "企业本体关系查询",
         "查询企业实体间的业务关系（谁负责/跟进/下单/包含等）", "local", None),
        ("ontology_expand", "企业本体关系展开",
         "从实体出发做有限深度关系展开，返回节点、边和证据路径", "local", None),
        ("ontology_find_paths", "企业本体路径查询",
         "查找两个实体之间或实体到某类实体的有限业务路径", "local", None),
        ("ontology_customer_360", "企业本体客户 360",
         "一次汇总客户跟进人、联系人、项目、合同、订单、产品与关系路径", "local", None),
        ("ontology_fault_impact", "企业本体故障影响",
         "一次汇总基站覆盖片区、受影响客户、VIP、维护人和回传链路", "local", None),
        ("ontology_write", "企业本体写回",
         "对话中把用户确认的业务事实写回企业本体（新增/更新实体、建立关系，仅授权员工）",
         "local", None),
        # 数据分析专家 SQL 工具集（与 ANALYST_SQL_TOOLS 常量保持一致）
        ("sql_db_smart_search", "智能表检索",
         "BM25 检索最相关的表并返回 schema（数据分析首选工具）", "local", None),
        ("sql_db_table_schema", "表结构查询",
         "获取指定表的字段/类型/注释/外键详情", "local", None),
        ("sql_db_table_relationship", "表关系查询",
         "查询表间外键关联，辅助多表 JOIN", "local", None),
        ("sql_db_query", "SQL 查询执行",
         "执行 SELECT 查询并返回结果（只读，禁止写操作）", "local", None),
        ("sql_db_query_checker", "SQL 语法检查",
         "检查 SQL 语法是否正确（不执行）", "local", None),
        ("sql_db_profile", "数据表画像",
         "分析前检查表行数、字段非空率、数值范围和分类 Top 值", "local", None),
        ("sql_db_quality_check", "数据质量检查",
         "检查分析 SQL 或目标表的空结果、样本量、缺失和重复风险", "local", None),
    ]
    from app.security_tasks.catalog import SECURITY_TOOL_ROWS
    tools += SECURITY_TOOL_ROWS
    for t in tools:
        cur.execute(
            "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
            "VALUES(?,?,?,?,?)", t)

    # --- SOPs ---
    sops = [
        ("sop_refund", "退款流程（刚性）", "用户要求退款时调用 start_refund，自动进入人工审批",
         "## 退款流程（刚性）\n用户要求退款退货时，调用 start_refund 工具发起退款流程。"
         "固定三步：校验订单 → 计算金额 → 审批 → 生成退款单。\n\n"
         "### 执行路径\n"
         "1. **校验订单**：系统自动检查订单是否存在、已签收、签收 7 天内\n"
         "2. **计算金额**：按订单实际支付金额计算退款\n"
         "3. **人工审批**：流程卡在审批节点，等待管理员批准或拒绝\n"
         "4. **生成退款单**：审批通过后自动生成退款单号\n\n"
         "### 退款条件\n"
         "- 仅已签收订单可退款\n"
         "- 签收超过 7 天不可无理由退款（可走售后维修）\n"
         "- 运输中订单请先签收后再申请退款\n\n"
         "### 注意事项\n"
         "- 退款将原路返回，3-5 个工作日到账\n"
         "- 审批不可跳过，必须等待人工处理"),
        *NETOPS_SOPS,
    ]
    for s in sops:
        cur.execute(
            "INSERT OR IGNORE INTO sops(id,name,description,content) VALUES(?,?,?,?)", s)

    # --- connectors ---
    for cid, cname, cdesc, ccfg in CONNECTOR_SEEDS:
        if is_production() and cid in DEMO_CONNECTOR_IDS:
            continue
        cur.execute(
            "INSERT OR IGNORE INTO connectors(id,name,description,config) VALUES(?,?,?,?)",
            (cid, cname, cdesc, json.dumps(ccfg, ensure_ascii=False)))

    # --- employees ---
    for emp_id, sel in EMPLOYEE_SEEDS.items():
        spec = load_spec(str(ROOT / "employees" / f"{emp_id}.yaml"))
        model = re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), m.group(0)),
                       spec.model)
        cur.execute(
            "INSERT INTO employees(id,name,role,model,persona,backend,mcp_servers,"
            "interrupt_on,subagents,subagent_policy,created_at,updated_at,kind) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (emp_id, spec.name, spec.role, model, spec.persona, spec.backend,
             json.dumps(spec.mcp_servers, ensure_ascii=False),
             json.dumps(spec.interrupt_on, ensure_ascii=False),
             json.dumps(spec.subagents, ensure_ascii=False),
             spec.subagent_policy, now, now, spec.kind))
        for s in sel.get("skills", []):
            cur.execute("INSERT OR IGNORE INTO employee_skills VALUES(?,?)", (emp_id, s))
        for t in sel.get("tools", []):
            cur.execute("INSERT OR IGNORE INTO employee_tools VALUES(?,?)", (emp_id, t))
        for k in sel.get("kbs", []):
            cur.execute("INSERT OR IGNORE INTO employee_kbs VALUES(?,?)", (emp_id, k))
        for s in sel.get("sops", []):
            cur.execute("INSERT OR IGNORE INTO employee_sops VALUES(?,?)", (emp_id, s))
        for c in sel.get("cons", []):
            if is_production() and c in DEMO_CONNECTOR_IDS:
                continue
            cur.execute("INSERT OR IGNORE INTO employee_connectors VALUES(?,?)", (emp_id, c))
    con.commit()
    con.close()


def backfill_connectors():
    """幂等补齐内置连接器（含指派）。对新库由 seed_if_empty 写入；对已存在的库，
    这里用 INSERT OR IGNORE 补缺——不覆盖管理员在资源中心对连接器/指派的改动。"""
    con = _conn()
    cur = con.cursor()
    for cid, cname, cdesc, ccfg in CONNECTOR_SEEDS:
        if is_production() and cid in DEMO_CONNECTOR_IDS:
            continue
        cur.execute(
            "INSERT OR IGNORE INTO connectors(id,name,description,config) VALUES(?,?,?,?)",
            (cid, cname, cdesc, json.dumps(ccfg, ensure_ascii=False)))
    for cid, emps in CONNECTOR_ASSIGN.items():
        if is_production() and cid in DEMO_CONNECTOR_IDS:
            continue
        for e in emps:
            # 仅当该员工确实存在才指派
            if cur.execute("SELECT 1 FROM employees WHERE id=? AND deleted_at IS NULL",
                           (e,)).fetchone():
                cur.execute("INSERT OR IGNORE INTO employee_connectors VALUES(?,?)", (e, cid))
    con.commit()
    con.close()


def backfill_ontology_tools():
    """幂等补齐本体工具登记与内置员工指派。

    对新库由 seed_if_empty 写入；对已存在的库用 INSERT OR IGNORE 补缺。
    仅补缺不覆盖：管理员可在资源中心关闭某员工的本体工具，下次重启会补回
    （与 backfill_connectors 语义一致，针对内置员工）。
    """
    con = _conn()
    cur = con.cursor()
    _ONTOLOGY_DESC = {
        "ontology_find_entities": ("企业本体查询",
                                   "按实体类型/关键词查询企业业务实体（组织/员工/客户/项目/合同/订单等）"),
        "ontology_query_relations": ("企业本体关系查询",
                                     "查询企业实体间的业务关系（谁负责/跟进/下单/包含等）"),
        "ontology_expand": ("企业本体关系展开",
                            "从实体出发做有限深度关系展开，返回节点、边和证据路径"),
        "ontology_find_paths": ("企业本体路径查询",
                                "查找两个实体之间或实体到某类实体的有限业务路径"),
        ONTOLOGY_CUSTOMER_360_TOOL: (
            "企业本体客户 360",
            "一次汇总客户跟进人、联系人、项目、合同、订单、产品与关系路径"),
        ONTOLOGY_FAULT_IMPACT_TOOL: (
            "企业本体故障影响",
            "一次汇总基站覆盖片区、受影响客户、VIP、维护人和回传链路"),
        ONTOLOGY_WRITE_TOOL: ("企业本体写回",
                              "对话中把用户确认的业务事实写回企业本体（新增/更新实体、建立关系，仅授权员工）"),
    }
    for tid in (*ONTOLOGY_TOOLS, *ONTOLOGY_SCENARIO_ASSIGN, ONTOLOGY_WRITE_TOOL):
        name, desc = _ONTOLOGY_DESC[tid]
        cur.execute(
            "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
            "VALUES(?,?,?,?,?)",
            (tid, name, desc, "local", None))
    for e in ("xiaoshu", "xiaoxiao", "hrbp", "biz-analyzer", "net-ops",
              "market-intel", "unicom-presale"):
        if cur.execute("SELECT 1 FROM employees WHERE id=? AND deleted_at IS NULL",
                       (e,)).fetchone():
            for t in ONTOLOGY_TOOLS:
                cur.execute("INSERT OR IGNORE INTO employee_tools VALUES(?,?)", (e, t))
    for tool_id, employees in ONTOLOGY_SCENARIO_ASSIGN.items():
        for e in employees:
            if cur.execute("SELECT 1 FROM employees WHERE id=? AND deleted_at IS NULL",
                           (e,)).fetchone():
                cur.execute(
                    "INSERT OR IGNORE INTO employee_tools VALUES(?,?)",
                    (e, tool_id))
    # 写回是独立授权：只给业务事实录入岗（xiaoxiao/hrbp），其余内置员工不补。
    for e in ONTOLOGY_WRITE_EMPLOYEES:
        if cur.execute("SELECT 1 FROM employees WHERE id=? AND deleted_at IS NULL",
                       (e,)).fetchone():
            cur.execute(
                "INSERT OR IGNORE INTO employee_tools VALUES(?,?)",
                (e, ONTOLOGY_WRITE_TOOL))
    con.commit()
    con.close()


def backfill_market_intel_v2():
    """老库补齐 market-intel V2 能力：publish_briefing 发布审批工具（幂等）。

    对新库由 seed_if_empty 写入；对已存在的库用 INSERT OR IGNORE 补缺。
    needs_approval 使编译层自动派生 interrupt_on，简报发布前挂人工审批。
    不覆盖管理员在资源中心的自定义改动。"""
    con = _conn()
    cur = con.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
        "VALUES(?,?,?,?,?)",
        ("publish_briefing", "发布市场简报",
         "把生成的市场简报看板提交发布（需人工审批，批准后归档为 HTML 文件并外发）",
         "local", json.dumps(["approve", "reject"])))
    if cur.execute("SELECT 1 FROM employees WHERE id='market-intel' AND deleted_at IS NULL").fetchone():
        cur.execute("INSERT OR IGNORE INTO employee_tools VALUES('market-intel','publish_briefing')")
    con.commit()
    con.close()


def backfill_market_intel_research():
    """升级 market-intel 的行业研究能力与存量默认人设，不覆盖管理员自定义人设。"""
    con = _conn()
    cur = con.cursor()
    yaml_path = ROOT / "employees" / "market-intel.yaml"
    skill_dir = ROOT / "skills" / "industry-deep-research"
    if not yaml_path.is_file() or not (skill_dir / "SKILL.md").is_file():
        con.close()
        return

    spec = load_spec(str(yaml_path))
    cur.execute(
        "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
        "VALUES(?,?,?,?,?)",
        ("save_market_observation", "保存行业观察",
         "写入小察研究工作台；每条资讯必须先确定主题并指定唯一细分领域 category_id", "local", None))
    cur.execute(
        "UPDATE tools SET description=? WHERE id='save_market_observation' "
        "AND description='把核实后的研究摘要、正文与引用来源写入小察研究工作台'",
        ("写入小察研究工作台；每条资讯必须先确定主题并指定唯一细分领域 category_id",))
    cur.execute(
        "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
        "VALUES(?,?,?,?,?)",
        ("save_market_judgement", "保存趋势研判",
         "按主题或唯一细分领域保存带版本、来源和证据范围的行业趋势研判", "local", None))
    employee = cur.execute(
        "SELECT role, persona FROM employees "
        "WHERE id='market-intel' AND deleted_at IS NULL").fetchone()
    if employee:
        # 仅自动迁移未被管理员编辑过的旧默认人设。自定义人设保留，避免
        # 把目录库中已人工调整的员工配置重置为 YAML 种子。
        old_persona = str(employee["persona"] or "")
        updates = []
        values = []
        if hashlib.sha256(old_persona.encode("utf-8")).hexdigest() == (
                _LEGACY_MARKET_INTEL_PERSONA_SHA256):
            updates.append("persona=?")
            values.append(spec.persona)
        if employee["role"] == "市场情报分析师":
            updates.append("role=?")
            values.append(spec.role)
        if updates:
            updates.append("updated_at=?")
            values.extend([time.strftime("%Y-%m-%d %H:%M:%S"), "market-intel"])
            cur.execute(
                f"UPDATE employees SET {', '.join(updates)} WHERE id=?", values)

        cur.execute(
            "INSERT OR IGNORE INTO skills(id,name,description,dir) VALUES(?,?,?,?)",
            ("industry-deep-research", "industry-deep-research",
             _skill_desc(skill_dir), "skills/industry-deep-research"))
        cur.execute(
            "INSERT OR IGNORE INTO employee_skills VALUES('market-intel', "
            "'industry-deep-research')")
        cur.execute(
            "INSERT OR IGNORE INTO employee_tools VALUES('market-intel', "
            "'save_market_observation')")
        cur.execute(
            "INSERT OR IGNORE INTO employee_tools VALUES('market-intel', "
            "'save_market_judgement')")
        # Existing catalog resources and per-user overrides are runtime truth.
        # New installations omit the legacy KB tool in YAML, but this migration
        # only adds the research capability and never erases an administrator's
        # knowledge-base or assignment configuration.
    con.commit()
    con.close()


def backfill_ticket_approval():
    """老库补齐 create_ticket 的审批标记（幂等）。

    轻量工单审批依赖 tools.needs_approval（运行时由 _build_interrupt_on 推导
    interrupt_on）。历史种子把 create_ticket 的 needs_approval 记为 NULL，
    导致全新库中 create_ticket 不被拦截、审批卡不出现，与文档行为不符。
    这里仅对未配置审批策略的记录补默认值 ["approve","reject"]，
    不覆盖管理员在资源中心自定义的策略。
    """
    con = _conn()
    cur = con.cursor()
    cur.execute(
        "UPDATE tools SET needs_approval=? "
        "WHERE id='create_ticket' AND (needs_approval IS NULL OR needs_approval='')",
        (json.dumps(["approve", "reject"]),))
    con.commit()
    con.close()


def backfill_analyst_sql_tools():
    """幂等补齐数据分析专家 SQL 工具集登记与 xiaoshu 员工指派。

    与 backfill_ontology_tools 语义一致：新库由 seed_if_empty 全量写入，
    老库（已有 xiaoshu 但缺 SQL 工具登记/指派）靠这里幂等补缺。
    仅补缺不覆盖：管理员在资源中心取消的 SQL 工具，下次重启会补回。

    设计动机：xiaoshu 的 SQL 工具集（agent/analyst 模块定义）在 EMPLOYEE_SEEDS
    里声明，但 seed_if_empty 只对空库生效。老库升级到带 SQL 工具的版本时，
    若没有此 backfill，xiaoshu 的 tools 字段会缺失 sql_db_* 工具，导致 LLM
    退化为调用文件系统工具（ls/glob/execute）而非 SQL 工具链。
    """
    con = _conn()
    cur = con.cursor()
    # SQL 工具与表格问答工具共用同一幂等补缺逻辑（登记 tools 表 + 指派 xiaoshu）
    all_analyst_tools = {**ANALYST_SQL_TOOLS, **ANALYST_FILE_TOOLS}
    for tid, (name, desc) in all_analyst_tools.items():
        cur.execute(
            "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
            "VALUES(?,?,?,?,?)",
            (tid, name, desc, "local", None))
    # 仅当 xiaoshu 员工存在时才指派（尊重删除态）
    if cur.execute("SELECT 1 FROM employees WHERE id='xiaoshu' AND deleted_at IS NULL").fetchone():
        for t in all_analyst_tools:
            cur.execute("INSERT OR IGNORE INTO employee_tools VALUES('xiaoshu', ?)", (t,))
        # kb_search 是闭包工具，不在 ANALYST_SQL_TOOLS/ANALYST_FILE_TOOLS 表中，
        # 但 xiaoshu 需要它来检索知识库（作为数据源）。只需 employee_tools 绑定记录，
        # 编译时 _assemble_tools 遇到 "kb_search" 会调 make_kb_search 装配。
        cur.execute("INSERT OR IGNORE INTO employee_tools VALUES('xiaoshu', 'kb_search')")
    con.commit()
    con.close()


def backfill_xiaoshu_skills():
    """幂等补齐 xiaoshu 新增技能绑定。

    设计动机：report-generation 报告生成技能是 v0.12.0 新增，frontend-design
    此前虽已在 skills/ 目录但未绑定 xiaoshu。backfill_employees_if_missing
    只对未存在的员工做全量绑定，已存在的 xiaoshu 不会自动获得新 skill 绑定。
    本函数仅 INSERT OR IGNORE，不覆盖管理员在资源中心取消的绑定。
    """
    con = _conn()
    cur = con.cursor()
    if not cur.execute(
        "SELECT 1 FROM employees WHERE id='xiaoshu' AND deleted_at IS NULL"
    ).fetchone():
        con.close()
        return
    # 目录扫描已在 backfill_employees_if_missing 兜底，确保 skills 表有这些行
    for s in ("sql-root-cause-analysis", "frontend-design", "report-generation"):
        cur.execute("INSERT OR IGNORE INTO employee_skills VALUES('xiaoshu', ?)", (s,))
    con.commit()
    con.close()


def backfill_hrbp_skills():
    """幂等补齐综合人力专员 HRBP 的联通 PPT 技能与生成工具。"""
    con = _conn()
    cur = con.cursor()
    if not cur.execute(
        "SELECT 1 FROM employees WHERE id='hrbp' AND deleted_at IS NULL"
    ).fetchone():
        con.close()
        return
    cur.execute(
        "INSERT OR IGNORE INTO tools(id,name,description,source,needs_approval) "
        "VALUES(?,?,?,?,?)",
        ("generate_china_unicom_ppt", "生成中国联通 PPT",
         "根据主题和要点生成可编辑的中国联通风格 PowerPoint 并支持在线预览",
         "local", None))
    cur.execute("INSERT OR IGNORE INTO employee_tools VALUES(?,?)",
                ("hrbp", "generate_china_unicom_ppt"))
    skill_dir = ROOT / "skills" / "china-unicom-ppt"
    if (skill_dir / "SKILL.md").is_file():
        cur.execute(
            "INSERT OR IGNORE INTO skills(id,name,description,dir) VALUES(?,?,?,?)",
            ("china-unicom-ppt", "china-unicom-ppt", _skill_desc(skill_dir),
             "skills/china-unicom-ppt"))
        cur.execute(
            "INSERT OR IGNORE INTO employee_skills VALUES('hrbp', 'china-unicom-ppt')")
    con.commit()
    con.close()


def backfill_employees_if_missing():
    """幂等补齐内置种子员工：新库由 seed_if_empty 全量写入；老库升级新增的
    员工（如 net-ops）靠这里补种。已存在（含软删除）的员工不覆盖，
    尊重管理员在资源中心的改动与删除。"""
    con = _conn()
    cur = con.cursor()
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    # 老库可能缺新技能目录（如 fault-impact-analysis），扫描 skills/ 补登记
    for sd in sorted((ROOT / "skills").glob("*/")):
        cur.execute(
            "INSERT OR IGNORE INTO skills(id,name,description,dir) VALUES(?,?,?,?)",
            (sd.name, sd.name, _skill_desc(sd), f"skills/{sd.name}"))

    added = []
    for emp_id, sel in EMPLOYEE_SEEDS.items():
        if cur.execute("SELECT 1 FROM employees WHERE id=?", (emp_id,)).fetchone():
            continue  # 已存在（含软删除）：不覆盖
        yaml_path = ROOT / "employees" / f"{emp_id}.yaml"
        if not yaml_path.exists():
            continue
        spec = load_spec(str(yaml_path))
        model = re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), m.group(0)),
                       spec.model)
        cur.execute(
            "INSERT INTO employees(id,name,role,model,persona,backend,mcp_servers,"
            "interrupt_on,subagents,subagent_policy,created_at,updated_at,kind) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (emp_id, spec.name, spec.role, model, spec.persona, spec.backend,
             json.dumps(spec.mcp_servers, ensure_ascii=False),
             json.dumps(spec.interrupt_on, ensure_ascii=False),
             json.dumps(spec.subagents, ensure_ascii=False),
             spec.subagent_policy, now, now, spec.kind))
        for s in sel.get("skills", []):
            cur.execute("INSERT OR IGNORE INTO employee_skills VALUES(?,?)", (emp_id, s))
        for t in sel.get("tools", []):
            cur.execute("INSERT OR IGNORE INTO employee_tools VALUES(?,?)", (emp_id, t))
        for k in sel.get("kbs", []):
            cur.execute("INSERT OR IGNORE INTO employee_kbs VALUES(?,?)", (emp_id, k))
        for s in sel.get("sops", []):
            cur.execute("INSERT OR IGNORE INTO employee_sops VALUES(?,?)", (emp_id, s))
        for c in sel.get("cons", []):
            if is_production() and c in DEMO_CONNECTOR_IDS:
                continue
            cur.execute("INSERT OR IGNORE INTO employee_connectors VALUES(?,?)", (emp_id, c))
        added.append(emp_id)

    # 新补种的员工授予所有现有用户（管理员之后可在用户管理里回收）
    if added:
        for u in list_users():
            for emp_id in added:
                cur.execute(
                    "INSERT OR IGNORE INTO user_employee_assignments"
                    "(user_id,employee_id,granted_by,overrides,created_at) VALUES(?,?,?,?,?)",
                    (u["id"], emp_id, "u_admin", "{}", now))
    con.commit()
    con.close()
    if added:
        print(f"[seed] 已为老库补种内置员工：{', '.join(added)}")


# net-ops 升级前后 persona 的特征句：用于判断老库中的 persona 是否被管理员改过
# （旧版首句 / 新版特征句，与 backend/employees/net-ops.yaml 保持一致）
_NETOPS_OLD_PERSONA_MARKER = "负责基站运维、装维调度与客户网络保障"
_NETOPS_NEW_PERSONA_MARKER = "围绕四项核心能力开展工作"


def backfill_netops_upgrade():
    """net-ops「算网运营专家」老库一次性升级（幂等）。

    补齐三类升级缺口（新库由 seed_if_empty 直接写入，无需本函数）：
      1. 算网 SOP 种子行（INSERT OR IGNORE，不覆盖管理员改过的 SOP 内容）；
      2. net-ops 的新技能 / SOP 绑定（INSERT OR IGNORE，不覆盖管理员增删）；
      3. persona/role 同步：仅当库中 persona 仍是旧版特征句（未被管理员改过）
         才更新为新版 yaml 内容；管理员改过则保留并打印提示。
    """
    from app.security_tasks.catalog import upgrade as upgrade_security
    upgrade_security()
    con = _conn()
    cur = con.cursor()

    # 1. SOP 种子行补缺
    for s in NETOPS_SOPS:
        cur.execute("INSERT OR IGNORE INTO sops(id,name,description,content) "
                    "VALUES(?,?,?,?)", s)

    if not cur.execute(
        "SELECT 1 FROM employees WHERE id='net-ops' AND deleted_at IS NULL"
    ).fetchone():
        con.commit()
        con.close()
        return

    # 2. 技能/SOP 绑定补齐（skills 表行由 backfill_employees_if_missing 的
    #    目录扫描保证，这里再兜底扫描一次，保持本函数自包含）
    for sd in sorted((ROOT / "skills").glob("*/")):
        cur.execute(
            "INSERT OR IGNORE INTO skills(id,name,description,dir) VALUES(?,?,?,?)",
            (sd.name, sd.name, _skill_desc(sd), f"skills/{sd.name}"))
    sel = EMPLOYEE_SEEDS["net-ops"]
    for s in sel.get("skills", []):
        cur.execute("INSERT OR IGNORE INTO employee_skills VALUES(?,?)", ("net-ops", s))
    for s in sel.get("sops", []):
        cur.execute("INSERT OR IGNORE INTO employee_sops VALUES(?,?)", ("net-ops", s))

    # 3. persona/role 同步（仅未改过时）
    row = cur.execute(
        "SELECT persona FROM employees WHERE id='net-ops' AND deleted_at IS NULL"
    ).fetchone()
    persona = (row["persona"] if row else "") or ""
    if _NETOPS_OLD_PERSONA_MARKER in persona:
        spec = load_spec(str(ROOT / "employees" / "net-ops.yaml"))
        cur.execute(
            "UPDATE employees SET role=?, persona=?, updated_at=? WHERE id='net-ops'",
            (spec.role, spec.persona, time.strftime("%Y-%m-%d %H:%M:%S")))
        print("[seed] net-ops 已升级为「算网运营专家」（persona 同步为新版）")
    elif _NETOPS_NEW_PERSONA_MARKER in persona:
        pass  # 已是新版
    else:
        print("[seed] net-ops persona 已被管理员修改，跳过自动升级（技能/SOP 绑定已补齐）")

    con.commit()
    con.close()


# net-ops 切沙箱后的特征句：用于判断老库 persona 是否仍是沙箱前的版本，
# 决定是否同步 persona（管理员改过则保留）。
_NETOPS_PRE_SANDBOX_MARKER = "所有文件在 workspace/data/ 目录下"


def backfill_sandbox_backend():
    """net-ops 切沙箱后端 + persona 路径同步（幂等）。

    设计动机：v0.13.0 把 net-ops 的 backend 从 local_shell 切到 sandbox，
    并把数据集路径从裸文件名（workspace/data/）改到 /datasets/（沙箱只读
    挂载点）。新库由 seed_if_empty 直接写入；老库靠这里幂等补缺：
      - backend 字段强制对齐为 sandbox（与 yaml 一致，不可被页面误改）；
      - persona 仅当库中仍是沙箱前的旧版特征句时同步为新版 yaml 内容。
    """
    con = _conn()
    cur = con.cursor()
    if not cur.execute(
        "SELECT 1 FROM employees WHERE id='net-ops' AND deleted_at IS NULL"
    ).fetchone():
        con.close()
        return
    # backend 强制对齐（沙箱开关由环境变量控制，yaml/库一致即可）
    cur.execute(
        "UPDATE employees SET backend='sandbox', updated_at=? "
        "WHERE id='net-ops' AND deleted_at IS NULL",
        (time.strftime("%Y-%m-%d %H:%M:%S"),))
    # persona 同步：仅当旧版特征句存在（未改过）才更新
    row = cur.execute(
        "SELECT persona FROM employees WHERE id='net-ops' AND deleted_at IS NULL"
    ).fetchone()
    persona = (row["persona"] if row else "") or ""
    if _NETOPS_PRE_SANDBOX_MARKER in persona:
        spec = load_spec(str(ROOT / "employees" / "net-ops.yaml"))
        cur.execute(
            "UPDATE employees SET persona=?, updated_at=? WHERE id='net-ops'",
            (spec.persona, time.strftime("%Y-%m-%d %H:%M:%S")))
        print("[seed] net-ops persona 已同步为沙箱版（/datasets/ 路径）")
    elif "/datasets/" in persona:
        pass  # 已是新版
    else:
        print("[seed] net-ops persona 已被管理员修改，跳过路径同步（backend 已切 sandbox）")
    con.commit()
    con.close()


def backfill_workspace_paths():
    """workspace 数据目录迁移钩子（幂等，best-effort，不删源）。

    v0.13.0 把数据布局改为：
      - 旧：workspace/data/uploads/<uid>/... → 新：workspace/data/<uid>/uploads/...
      - 旧：workspace/data/netops_*.csv     → 新：workspace/datasets/netops_*.csv
        （沙箱模式下 /datasets 是只读 hostPath 挂载点）

    迁移策略：best-effort 移动文件（不删源目录），目标已存在则跳过；
    失败仅打印告警，不阻断启动。开发/测试环境（WORKSPACE_DATA 被替换为
    tmp 目录）不会触发迁移（旧目录不存在）。
    """
    import shutil
    from app.paths import WORKSPACE_DATA, WORKSPACE_DATASETS
    data_root = WORKSPACE_DATA
    # 1. uploads 子目录重构
    old_uploads = data_root / "uploads"
    if old_uploads.exists() and old_uploads.is_dir():
        for uid_dir in old_uploads.iterdir():
            if not uid_dir.is_dir():
                continue
            new_dir = data_root / uid_dir.name / "uploads"
            try:
                new_dir.mkdir(parents=True, exist_ok=True)
                # 移动 uid_dir 下的所有内容到新目录（同名覆盖跳过）
                for item in uid_dir.iterdir():
                    target = new_dir / item.name
                    if target.exists():
                        continue
                    shutil.move(str(item), str(target))
            except Exception as e:
                print(f"[migrate] uploads 迁移 {uid_dir.name} 失败（忽略）："
                      f"{type(e).__name__}: {e}")
        # 旧 uploads 目录留着（已空则清理，非空保留以备排查）
        try:
            old_uploads.rmdir()
        except OSError:
            pass
    # 2. netops 数据集迁到 datasets/
    datasets_dir = WORKSPACE_DATASETS
    datasets_dir.mkdir(parents=True, exist_ok=True)
    for csv_name in ("netops_alerts.csv", "netops_kpi.csv", "netops_resources.csv"):
        src = data_root / csv_name
        dst = datasets_dir / csv_name
        if src.exists() and not dst.exists():
            try:
                shutil.move(str(src), str(dst))
            except Exception as e:
                print(f"[migrate] {csv_name} 迁移失败（忽略）："
                      f"{type(e).__name__}: {e}")


def backfill_ragflow_knowledge_bases():
    """从 RAGFlow 同步真实知识库列表到 catalog。

    catalog 中只保留真实存在于 RAGFlow 的 dataset。旧本地逻辑库或演示库
    会软删除；若旧库已映射到某个 RAGFlow dataset，会先迁移员工绑定。
    """
    from app.connectors import ragflow_client
    if not ragflow_client.is_ragflow_configured():
        return
    try:
        datasets = ragflow_client.list_datasets()
    except Exception as e:
        print(f"[seed] RAGFlow 知识库同步失败，已跳过：{type(e).__name__}: {e}")
        return
    dataset_ids = [d["id"] for d in datasets if d.get("id")]
    if not dataset_ids:
        return

    con = _conn()
    cur = con.cursor()
    for d in datasets:
        dataset_id = d.get("id")
        if not dataset_id:
            continue
        cur.execute(
            "INSERT OR IGNORE INTO knowledge_bases(id,name,description,ragflow_dataset_id) "
            "VALUES(?,?,?,?)",
            (dataset_id, d.get("name") or dataset_id, d.get("description") or "", dataset_id))
        cur.execute(
            "UPDATE knowledge_bases SET name=?, description=?, ragflow_dataset_id=?, deleted_at=NULL "
            "WHERE id=?",
            (d.get("name") or dataset_id, d.get("description") or "", dataset_id, dataset_id))

    # 旧 catalog 知识库如果已映射到真实 RAGFlow dataset，先把员工绑定迁移过去。
    for row in cur.execute(
        "SELECT id, ragflow_dataset_id FROM knowledge_bases "
        "WHERE deleted_at IS NULL AND ragflow_dataset_id IS NOT NULL AND ragflow_dataset_id != ''"
    ).fetchall():
        old_id = row["id"]
        dataset_id = row["ragflow_dataset_id"]
        if old_id == dataset_id or dataset_id not in dataset_ids:
            continue
        cur.execute(
            "INSERT OR IGNORE INTO employee_kbs(employee_id,kb_id) "
            "SELECT employee_id, ? FROM employee_kbs WHERE kb_id=?",
            (dataset_id, old_id))
        cur.execute("DELETE FROM employee_kbs WHERE kb_id=?", (old_id,))

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    placeholders = ",".join("?" for _ in dataset_ids)
    cur.execute(
        f"UPDATE knowledge_bases SET deleted_at=? WHERE deleted_at IS NULL "
        f"AND (ragflow_dataset_id IS NULL OR ragflow_dataset_id='' "
        f"OR ragflow_dataset_id NOT IN ({placeholders}) OR id != ragflow_dataset_id)",
        (now, *dataset_ids))
    cur.execute(
        "DELETE FROM employee_kbs WHERE kb_id NOT IN "
        "(SELECT id FROM knowledge_bases WHERE deleted_at IS NULL)")
    con.commit()
    con.close()


# 内置员工知识库指派：按 RAGFlow 数据集名称绑定（dataset id 随环境变化，
# 名称是稳定约定；只在数据集存在时补绑，不覆盖管理员手动增删）。
EMPLOYEE_KB_ASSIGN = {
    "xiaoxiao": ["浙江联通自研产品Wiki", "产品知识库", "客户档案"],
    "unicom-presale": ["浙江联通业务知识库"],
    "net-ops": ["算网运营知识库"],
}


def backfill_employee_kb_assignments():
    """把内置员工按数据集名称绑定到已同步的 RAGFlow 知识库（幂等补缺）。"""
    con = _conn()
    cur = con.cursor()
    for emp_id, kb_names in EMPLOYEE_KB_ASSIGN.items():
        if not cur.execute(
            "SELECT 1 FROM employees WHERE id=? AND deleted_at IS NULL", (emp_id,)
        ).fetchone():
            continue
        for name in kb_names:
            row = cur.execute(
                "SELECT id FROM knowledge_bases "
                "WHERE name=? AND deleted_at IS NULL AND ragflow_dataset_id IS NOT NULL "
                "AND ragflow_dataset_id != ''",
                (name,)).fetchone()
            if row:
                cur.execute(
                    "INSERT OR IGNORE INTO employee_kbs(employee_id,kb_id) VALUES(?,?)",
                    (emp_id, row["id"]))
    con.commit()
    con.close()


def backfill_subagents_if_empty():
    """给已有 DB 的种子员工补子代理配置（仅当 subagents 为空时写入，不覆盖管理员配置）。"""
    from .db import _conn
    for emp in list_employees_meta():
        yaml_path = ROOT / "employees" / f"{emp['id']}.yaml"
        if not yaml_path.exists():
            continue
        spec = load_spec(str(yaml_path))
        if not spec.subagents:
            continue
        con = _conn()
        cur = con.cursor()
        row = cur.execute(
            "SELECT subagents, subagent_policy FROM employees WHERE id=? AND deleted_at IS NULL",
            (emp["id"],)).fetchone()
        if row and (not row["subagents"] or row["subagents"] == "[]" or not row["subagent_policy"]):
            new_subagents = json.loads(row["subagents"]) \
                if row["subagents"] and row["subagents"] != "[]" else spec.subagents
            new_policy = row["subagent_policy"] or spec.subagent_policy
            cur.execute("UPDATE employees SET subagents=?, subagent_policy=? WHERE id=?",
                        (json.dumps(new_subagents, ensure_ascii=False), new_policy, emp["id"]))
            con.commit()
            print(f"[seed] 已为员工 {emp['id']} 补种子子代理配置/策略")
        con.close()


def seed_assignments_if_empty():
    """启动一次性种子：若某已有用户 0 分配，则授予全部现有员工。"""
    users = list_users()
    emps = list_employees_meta()
    if not users or not emps:
        return
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    con = _conn()
    cur = con.cursor()
    for u in users:
        cnt = cur.execute(
            "SELECT COUNT(*) FROM user_employee_assignments WHERE user_id=?",
            (u["id"],)).fetchone()[0]
        if cnt == 0:
            for e in emps:
                cur.execute(
                    "INSERT OR IGNORE INTO user_employee_assignments"
                    "(user_id,employee_id,granted_by,overrides,created_at) VALUES(?,?,?,?,?)",
                    (u["id"], e["id"], "u_admin", "{}", now))
    con.commit()
    con.close()


def seed_admin_if_empty():
    """确保默认管理员账号可用（.env ADMIN_USER/ADMIN_PASS，默认 admin/admin123）。

    只负责空库时创建；已存在用户绝不重置密码，避免每次重启把用户改过的
    密码打回默认值（旧实现会无条件对齐 ADMIN_PASS）。"""
    from app.auth import hash_password
    username = os.environ.get("ADMIN_USER", "admin")
    password = os.environ.get("ADMIN_PASS", "admin123")

    if get_user_by_username(username):
        return
    uid = create_user(username, hash_password(password), role="admin", user_id="u_admin",
                      is_emergency_admin=True)
    print(f"[seed] 已创建初始管理员：{username} / {password}（首次登录须修改密码）")
    if password == "admin123":
        set_must_change_password(uid, True)


def flag_default_admin_password():
    """启动检查：若 admin 仍在用默认密码 admin123，标记首登强制改密。"""
    from app.auth import verify_password
    u = get_user_by_username(os.environ.get("ADMIN_USER", "admin"))
    if u and not u.get("must_change_password") and verify_password("admin123", u["password_hash"]):
        set_must_change_password(u["id"], True)
        print("[security] admin 仍为默认密码，已标记首登强制改密")
