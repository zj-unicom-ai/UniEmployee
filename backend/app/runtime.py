"""运行时：多员工 agent 缓存 + checkpointer + store。

- 每个员工独立编译、独立缓存（_agents[emp_id]），各自的 MCP stdio
  会话由各自的 mcp_client 保活（_mcp_clients[emp_id]）。
- thread_id = conversation_id，会话状态全在 checkpointer（sqlite/postgres 由
  DB_BACKEND 决定），人工审批可跨请求 resume。
- 长期记忆在 Store 的 /memories/ 路由，按 (user_id, emp_id) 命名空间隔离，
  记忆重启不丢。
- 员工配置来自 catalog 库（页面可配置）；discover_employees / get_agent 改读目录库，
  employees/*.yaml 仅作种子来源。
"""
import asyncio
from pathlib import Path

from app import catalog
from app.spec import EmployeeSpec
from app.compiler import compile_agent
from app.paths import WORKSPACE_DATA

ROOT = Path(__file__).resolve().parent.parent

_store = None          # 生命周期启动时由 lifespan 注入（AsyncSqliteStore / AsyncPostgresStore）
_checkpointer = None  # 生命周期启动时由 lifespan 注入（AsyncSqliteSaver / AsyncPostgresSaver）
_agents = {}          # emp_id -> (agent, stage_meta)
_skill_bindings = {}   # 编译时的技能工具绑定签名
_mcp_clients = {}     # emp_id -> mcp_client | None
_retired_mcp_clients = []  # 保留正在运行的旧图连接器，退出时统一关闭
_lock = asyncio.Lock()


def set_checkpointer(cp):
    global _checkpointer
    _checkpointer = cp


def set_store(store):
    global _store
    _store = store


def discover_employees() -> list[dict]:
    """返回精简元数据（含 skills/tools，供选择器与历史恢复匹配用），不编译。"""
    out = []
    for m in catalog.list_employees_meta():
        cfg = catalog.get_employee_config(m["id"]) or {}
        out.append({
            "id": m["id"],
            "name": m["name"],
            "role": m["role"],
            "model": m["model"],
            "kind": m.get("kind") or "composed",
            "quick_prompts": cfg.get("quick_prompts", [])[:3],
            "skills": cfg.get("skills", []),
            "tools": cfg.get("tools", []),
        })
    return out


def discover_assigned_employees(user_id: str) -> list[dict]:
    """返回某用户已分配员工的精简元数据（对话选择器用，只含已分配）。"""
    out = []
    for eid in catalog.assigned_employee_ids(user_id):
        m = next((x for x in catalog.list_employees_meta() if x["id"] == eid), None)
        if not m:
            continue
        cfg = catalog.get_employee_config(eid) or {}
        out.append({
            "id": eid,
            "name": m["name"],
            "role": m["role"],
            "model": m["model"],
            "kind": m.get("kind") or "composed",
            "quick_prompts": cfg.get("quick_prompts", [])[:3],
            "skills": cfg.get("skills", []),
            "tools": cfg.get("tools", []),
        })
    return out


def build_spec(cfg: dict, model_override: str | None = None) -> EmployeeSpec:
    """目录库配置 → EmployeeSpec（编译层输入）。

    model_override 不为空时，用它替代员工配置里的 model 字段（会话级模型切换）。
    """
    return EmployeeSpec(
        id=cfg["id"], name=cfg["name"], role=cfg.get("role", ""),
        model=model_override or cfg["model"],
        persona=cfg["persona"], backend=cfg.get("backend", "state"),
        interrupt_on=cfg.get("interrupt_on", {}),
        skills=cfg.get("skills", []), tools=cfg.get("tools", []),
        mcp_servers=cfg.get("mcp_servers", {}),
        kbs=cfg.get("kbs", []),
        sops=cfg.get("sops", []),
        sop_text=cfg.get("sop_text", ""), connectors=cfg.get("connectors", []),
        skill_dirs=cfg.get("skill_dirs", {}),
        subagents=cfg.get("subagents", []),
        subagent_policy=cfg.get("subagent_policy", ""),
        kind=cfg.get("kind", "composed"),
    )


def invalidate(employee_id: str):
    """配置变更后丢弃缓存，下次 get_agent 重新编译。
    同时清掉该员工的全部按用户变体（emp_id|user_id）。"""
    for key in list(_agents):
        if key == employee_id or key.startswith(employee_id + "|"):
            _retire_agent(key)


def _retire_agent(key: str):
    _agents.pop(key, None)
    _skill_bindings.pop(key, None)
    client = _mcp_clients.pop(key, None)
    if client is not None:
        _retired_mcp_clients.append(client)


async def invalidate_model_cache():
    """模型密钥、路由和默认模型可影响主员工及子代理，等待在途编译完成后统一失效。"""
    async with _lock:
        for key in list(_agents):
            _retire_agent(key)


def invalidate_user(employee_id: str, user_id: str):
    """丢弃指定用户的默认模型、切换模型和网关变体。"""
    prefix = f"{employee_id}|{user_id}"
    for key in list(_agents):
        if key in (prefix, prefix + "|gateway") or key.startswith(prefix + "|m:"):
            _retire_agent(key)


async def invalidate_user_runtime(employee_id: str, user_id: str):
    """Drop all cached model variants for one employee/user pair and close MCP."""
    prefix = f"{employee_id}|{user_id}"
    async with _lock:
        keys = [k for k in _agents if k in (prefix, prefix + "|gateway") or k.startswith(prefix + "|m:")]
        clients = []
        for key in keys:
            _agents.pop(key, None)
            _skill_bindings.pop(key, None)
            client = _mcp_clients.pop(key, None)
            if client is not None:
                clients.append(client)
    for client in clients:
        await _close_mcp_client(client)


def invalidate_user_agents(user_id: str):
    """丢弃某用户的全部 agent 变体（个人画像等用户级上下文变更后调用）。"""
    for k in list(_agents.keys()):
        parts = k.split("|", 2)
        if len(parts) > 1 and parts[1] == user_id:
            _retire_agent(k)


async def _close_mcp_client(client) -> None:
    if client is None:
        return
    close = getattr(client, "aclose", None)
    if close is not None:
        try:
            await close()
            return
        except Exception as e:
            print(f"[mcp] 关闭 MCP client 失败（aclose）：{type(e).__name__}: {e}")
    exit_method = getattr(client, "__aexit__", None)
    if exit_method is not None:
        try:
            await exit_method(None, None, None)
        except NotImplementedError:
            # Stateless MultiServerMCPClient versions retain a disabled context-manager API.
            return
        except Exception as e:
            print(f"[mcp] 关闭 MCP client 失败（__aexit__）：{type(e).__name__}: {e}")


async def shutdown_mcp() -> None:
    """应用退出时关闭全部 MCP client，并清空 agent 缓存。"""
    async with _lock:
        clients = [*list(_mcp_clients.values()), *_retired_mcp_clients]
        _retired_mcp_clients.clear()
        _mcp_clients.clear()
        _agents.clear()
        _skill_bindings.clear()
    for client in clients:
        await _close_mcp_client(client)


async def dump_store(employee_id: str = "unicom-presale") -> list[dict]:
    """调试用：导出 Store 里某员工的全部虚拟文件（记忆/技能的实体所在）。"""
    items = await _store.asearch((employee_id,))
    return [{"key": i.key, "value": i.value} for i in items]


async def dump_user_memory(user_id: str, employee_id: str) -> list[dict]:
    """调试用：导出某用户在某员工下的记忆（/memories namespace=(user_id, emp_id)）。"""
    items = await _store.asearch((user_id, employee_id))
    return [{"key": i.key, "value": i.value} for i in items]


async def ensure_user_memory(user_id: str, employee_id: str):
    """用户级记忆懒初始化：若 (user_id, emp_id) namespace 下还没有 AGENTS.md，
    播种一份空模板。记忆按用户隔离——不同用户问同一员工，记忆互不可见。
    同时建好看板目录 workspace/data/{user_id}/，供数据分析师按用户隔离生成看板。"""
    from deepagents.backends.utils import create_file_data
    ns = (user_id, employee_id)
    existing = [i.key for i in await _store.asearch(ns)]
    if "/AGENTS.md" not in existing:
        await _store.aput(ns, "/AGENTS.md",
                          create_file_data("## 用户档案\n（随着对话积累）\n"))
    # 用户专属看板目录（与 /api/dashboards 服务目录保持一致，统一在项目根 workspace/data 下）
    (WORKSPACE_DATA / user_id).mkdir(parents=True, exist_ok=True)


async def sync_skills_to_store(employee_id: str, user_id: str | None = None,
                                skill_dirs: dict[str, str] | None = None,
                                desired_skills: list[str] | None = None):
    """把某员工当前技能写入 Store namespace=(employee_id,)。

    技能动态加载的第一层：技能内容不再是 compile_agent 独有的副作用，
    而是 get_agent 每次运行前都会同步的运行时资源。

    - skill_dirs / desired_skills 未提供时从 catalog 自动取
      （普通用户视角取 effective 技能，管理员/模板视角取员工模板技能）。
    - 精确回收取消挂载的技能文件，不影响同 namespace 下的记忆/SOP。
    """
    from deepagents.backends.utils import create_file_data
    if _store is None:
        return

    if skill_dirs is None or desired_skills is None:
        effective_dirs = catalog.get_skill_dirs_for_employee(employee_id, user_id)
        if skill_dirs is None:
            skill_dirs = effective_dirs
        if desired_skills is None:
            desired_skills = list(effective_dirs.keys())

    namespace = (user_id or "default", employee_id)
    existing = {}
    offset = 0
    while True:
        batch = await _store.asearch(namespace, limit=100, offset=offset)
        existing.update({i.key: i for i in batch})
        if len(batch) < 100:
            break
        offset += len(batch)
    desired_keys = set()
    for skill_name in desired_skills:
        sdir = skill_dirs.get(skill_name) or f"skills/{skill_name}"
        skill_dir = Path(sdir) if Path(sdir).is_absolute() else ROOT / sdir
        md_path = skill_dir / "SKILL.md"
        if not md_path.exists():
            continue
        skill_md = md_path.read_text(encoding="utf-8")
        key = f"/{skill_name}/SKILL.md"
        desired_keys.add(key)
        cur = existing.get(key)
        if cur is not None and _item_data_equals(cur, skill_md):
            continue
        await _store.aput(namespace, key, create_file_data(skill_md))

    for key in existing:
        if key.endswith("/SKILL.md") and key not in desired_keys:
            await _store.adelete(namespace, key)


async def refresh_skills_for_employees(employee_ids: list[str]):
    """技能内容变更后只刷新 Store，不重建 agent。

    - 对每个员工只触发 sync_skills_to_store（模板技能路径）。
    - 不调用 invalidate，避免无谓重编译。
    - 用户级覆盖技能由 get_agent 编译前自动同步。
    """
    for emp_id in employee_ids or []:
        try:
            await refresh_skills(emp_id)
        except Exception as e:
            print(f"[skills] 刷新员工 {emp_id} 技能失败：{type(e).__name__}: {e}")


async def refresh_skills(employee_id: str, user_id: str | None = None):
    """技能资源统一刷新入口。

    - user_id 为空：刷新员工模板技能 Store，保持已编译 agent 不变。
    - user_id 指定：刷新该用户技能视图，并只清该用户变体缓存。
    """
    await sync_skills_to_store(employee_id, user_id)
    if user_id:
        invalidate_user(employee_id, user_id)


async def sync_sops_to_store(employee_id: str, user_id: str | None = None,
                             sops: list[str] | None = None):
    """把某员工当前 SOP 写入 Store（/sops/<id>.md）。

    - sops 未提供时从 catalog 自动取 effective config。
    - 与技能一致：内容变化才写盘，避免重复写。
    """
    from deepagents.backends.utils import create_file_data
    if _store is None:
        return
    if sops is None:
        cfg = (catalog.get_effective_config(user_id, employee_id)
               if user_id else catalog.get_employee_config(employee_id)) or {}
        sops = cfg.get("sops") or []

    namespace = (user_id or "default", employee_id)
    existing = {i.key: i for i in await _store.asearch(namespace)}
    for sop_id in sops:
        row = catalog.get_sop(sop_id)
        if not row or not row.get("content"):
            continue
        text = row["content"]
        key = f"/{sop_id}.md"
        cur = existing.get(key)
        if cur is not None and _item_data_equals(cur, text):
            continue
        await _store.aput(namespace, key, create_file_data(text))


async def refresh_sops_for_employees(employee_ids: list[str], user_id: str | None = None):
    """SOP 内容变更后刷新 Store，不重建 agent。"""
    for emp_id in employee_ids or []:
        try:
            await sync_sops_to_store(emp_id, user_id)
        except Exception as e:
            print(f"[sops] 刷新员工 {emp_id} SOP 失败：{type(e).__name__}: {e}")


def _item_data_equals(item, text: str) -> bool:
    """判断 Store item 是否已经是文本内容，避免每次 get_agent 都重复写盘。"""
    try:
        value = item.value
        if not isinstance(value, dict):
            return False
        data = value.get("data") or value.get("content") or ""
        if isinstance(data, bytes):
            return data.decode("utf-8", "replace") == text
        return str(data) == text
    except Exception:
        return False


async def resume_refund(inner_thread: str, approved: bool) -> str:
    """恢复挂起的退款内层图，返回最终 summary（供审批 decision 端点调用）。"""
    from app.workflows.refund import resume_refund as _resume_refund
    return await _resume_refund(inner_thread, approved, _checkpointer)


async def get_agent(employee_id: str, user_id: str | None = None,
                     overrides: dict | None = None,
                     model_override: str | None = None, *, gateway: bool = False):
    """按员工懒编译 + 进程内缓存。

    - 管理员 / 模板路径：user_id=None → 缓存键为 emp_id，用纯模板配置。
    - 普通用户路径：user_id 给定 → 缓存键为 f"{emp_id}|{user_id}"，
      用 get_effective_config（模板 + 该用户覆盖合并）编译，A/B 互不影响。
    overrides 由调用方传入（来自该用户的分配行），避免在编译层再查库。
    model_override 不为空时用指定模型编译，缓存键追加模型名以隔离不同模型的 agent。
    """
    # 企业连接器在每轮使用前校验目录。网络请求在编译缓存锁外执行。
    enterprise_changed = False
    desk_error = None
    if user_id:
        import os
        from app.connectors import enterprise, uniconnect

        user = catalog.get_user(user_id) or {}
        cfg_for_identity = catalog.get_effective_config(user_id, employee_id) or {}
        if os.getenv("MCP_DISABLED") != "1":
            for cid, config in cfg_for_identity.get("mcp_servers", {}).items():
                if config.get("auth_type") != uniconnect.ENTERPRISE:
                    continue
                key_for_identity = (cid, user_id, user.get("tenant_id") or "default")
                try:
                    enterprise_changed |= await enterprise.ensure(key_for_identity)
                except Exception as exc:
                    enterprise.suspend(key_for_identity)
                    enterprise.prepare_error(exc)
                    if employee_id == "desk-reader":
                        desk_error = (str(exc) if isinstance(exc, enterprise.DeskIdentityError) else
                                      "知应授权校验失败，请联系管理员检查连接器配置和授权。")
                    enterprise_changed = True
    async with _lock:
        if enterprise_changed and user_id:
            invalidate_user(employee_id, user_id)
            if desk_error:
                raise enterprise.DeskIdentityError(desk_error)
        if user_id:
            key = f"{employee_id}|{user_id}"
            cfg = catalog.get_effective_config(user_id, employee_id)
            if not cfg:  # 兜底：分配缺失时用纯模板
                cfg = catalog.get_employee_config(employee_id)
        else:
            key = employee_id
            cfg = catalog.get_employee_config(employee_id)
        if not cfg:
            raise KeyError(f"未知员工：{employee_id}")
        if gateway:
            if not user_id or model_override:
                raise ValueError("外部调用必须使用本人身份和员工预设模型")
            key += "|gateway"
        if model_override:
            key = f"{key}|m:{model_override}"
        # 编译前先同步当前有效技能到 Store，让技能成为运行时资源，
        # compile_agent 只负责把技能挂进 deepagents，不再承担“唯一播种入口”。
        await sync_skills_to_store(employee_id, user_id)
        # SOP 同样运行时同步：即使 agent 已缓存，也先把最新 SOP 刷新进 /sops/。
        await sync_sops_to_store(employee_id, user_id)
        from app.skill_runtime import binding_signature
        from app import guard
        # 知识绑定和正文在调用时读取。编译时固定的工具、审批、连接器及护栏需重新比较。
        static = {k: v for k, v in cfg.items()
                  if k not in {"kbs", "kb_weknora_ids", "quick_prompts", "sop_text"}}
        if user_id and any(c.get("auth_type") == "uniconnect_business_analysis"
                           for c in cfg.get("mcp_servers", {}).values()):
            from app.connectors import business_analysis
            tenant = (catalog.get_user(user_id) or {}).get("tenant_id") or "default"
            static["business_analysis_identity"] = business_analysis.identity_signature(user_id, tenant)
        role = "admin" if not user_id else "user"
        if user_id and not gateway:
            role = (catalog.get_user(user_id) or {}).get("role") or "user"
        signature = (binding_signature(employee_id, user_id), static, role, guard.get_settings())
        if key in _skill_bindings and _skill_bindings[key] != signature:
            _retire_agent(key)
        if key not in _agents:
            agent, stage_meta, mcp_client = await compile_agent(
                build_spec(cfg, model_override=model_override),
                _checkpointer, _store, user_id=user_id, gateway=gateway)
            _agents[key] = (agent, stage_meta)
            _skill_bindings[key] = signature
            _mcp_clients[key] = mcp_client
    return _agents[key]


async def warmup_all():
    """生命周期启动时预热所有员工，切换即时可用。
    单个员工配置错误（如模型名写错）不应拖垮整个服务——记录后跳过。"""
    for emp in discover_employees():
        try:
            await get_agent(emp["id"])
        except Exception as e:
            print(f"[warmup] 跳过员工 {emp['id']}（编译失败）：{type(e).__name__}: {e}")
