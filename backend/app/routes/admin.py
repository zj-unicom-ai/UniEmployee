"""管理后台路由：员工/技能/工具/知识库/SOP/连接器/用户/组织 CRUD + 分配管理。"""

import asyncio
import io
import json
import os
import re
import shutil
import time
import uuid
import zipfile
import hashlib
import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile

from app.routes.mobile import normalize, Mobile, clear_challenge
from app.connectors.uniconnect import transaction
from app import audit, auth, catalog, runtime, traces
from app.employee_gateway import publications
from app.models import (UserCreateIn, UserUpdateIn, PasswordIn,
                        OrgCreateIn, OrgUpdateIn)
from app.paths import PROJECT_ROOT

router = APIRouter(prefix="/api/admin", dependencies=[Depends(auth.require_admin)])
logger = logging.getLogger("app.routes.admin")

SKILLS_CUSTOM_DIR = PROJECT_ROOT / "backend" / "skills-custom"


def _user_snap(user: dict | None) -> dict | None:
    """审计快照用的用户信息：剔除 password_hash，避免敏感字段入审计表。"""
    if not user:
        return user
    return {k: v for k, v in user.items() if k != "password_hash"}


# ---- 目录 + 默认值 ----

@router.get("/catalog")
async def admin_catalog():
    return catalog.catalog()


@router.get("/connector-presets")
async def admin_connector_presets():
    """返回 MCP 连接器预置目录，并标记哪些已被管理员添加到组织。"""
    from app.connectors.presets import CONNECTOR_PRESETS
    # 读取已有连接器的 id 集合，用于标记"已添加"
    existing_ids: set[str] = set()
    try:
        from app.catalog.db import _conn
        con = _conn()
        rows = con.execute("SELECT id FROM connectors WHERE deleted_at IS NULL").fetchall()
        con.close()
        existing_ids = {r[0] for r in rows}
    except Exception:
        pass
    return {
        "presets": [
            {**p, "config": None, "already_added": p["id"] in existing_ids}  # 不把完整 config 返回给前端列表
            for p in CONNECTOR_PRESETS
        ]
    }


@router.post("/connector-presets/{preset_id}/add")
async def admin_add_preset_connector(preset_id: str, request: Request,
                                     admin: dict = Depends(auth.require_admin)):
    """把预置连接器一键写入组织。已存在时返回 409。"""
    from app.connectors.presets import PRESET_MAP
    preset = PRESET_MAP.get(preset_id)
    if not preset:
        raise HTTPException(404, "预置不存在")
    from app.catalog import resources
    if resources.get_connector(preset["id"]):
        raise HTTPException(409, "此连接器已经添加过了")
    resources.create_connector(preset["id"], preset["name"], preset.get("description", ""), preset["config"])
    audit.log("create", "connector", preset["id"], admin, request,
              after={"name": preset["name"], "source": "preset"})
    return {"ok": True, "id": preset["id"], "name": preset["name"]}


@router.get("/defaults")
async def admin_defaults():
    return {"model": os.environ.get("MODEL_NAME", "openai:deepseek-v4-flash")}


# ---- 员工 CRUD ----

@router.get("/employees")
async def admin_list_employees(admin: dict = Depends(auth.require_admin)):
    published = {eid for eid, cfg in publications.for_tenant(admin["tenant_id"]).items() if cfg.enabled}
    return [{**catalog.get_full_employee(e["id"]), "mcp_published": e["id"] in published}
            for e in catalog.list_employees_meta()]


@router.get("/employees/{emp_id}")
async def admin_get_employee(emp_id: str):
    cfg = catalog.get_full_employee(emp_id)
    if not cfg:
        return {"error": "员工不存在"}
    return cfg


@router.get("/employees/{emp_id}/publication")
async def employee_publication(emp_id: str, admin: dict = Depends(auth.require_admin)):
    if not catalog.get_employee_config(emp_id):
        raise HTTPException(404, "员工不存在")
    tenant = admin["tenant_id"]
    return {"publication": publications.settings(tenant, emp_id),
            **publications.audience_options(tenant, emp_id)}


@router.put("/employees/{emp_id}/publication")
async def publish_employee(emp_id: str, body: publications.Publication, request: Request,
                           admin: dict = Depends(auth.require_admin)):
    if not catalog.get_employee_config(emp_id):
        raise HTTPException(404, "员工不存在")
    tenant = admin["tenant_id"]
    before = publications.settings(tenant, emp_id)
    try:
        publications.save(tenant, emp_id, body, admin["id"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    after = publications.settings(tenant, emp_id)
    audit.log("update", "employee_publication", emp_id, admin, request,
              before={**before, "tenant_id": tenant}, after={**after, "tenant_id": tenant})
    return after


@router.put("/employees/{emp_id}/quick-prompts")
async def admin_update_employee_quick_prompts(emp_id: str, body: dict, request: Request,
                                              admin: dict = Depends(auth.require_admin)):
    prompts = body.get("prompts")
    if not isinstance(prompts, list):
        raise HTTPException(400, "prompts 必须是数组")
    if len(prompts) > 3:
        raise HTTPException(400, "每个员工最多配置 3 条快捷问题")
    normalized = []
    for item in prompts:
        if not isinstance(item, str):
            raise HTTPException(400, "快捷问题必须是文本")
        value = item.strip()
        if not value:
            continue
        if len(value) > 160:
            raise HTTPException(400, "每条快捷问题最多 160 个字符")
        if value not in normalized:
            normalized.append(value)
    before = catalog.get_full_employee(emp_id)
    if not before:
        raise HTTPException(404, "员工不存在")
    if not catalog.update_employee_quick_prompts(emp_id, normalized):
        raise HTTPException(404, "员工不存在")
    after = catalog.get_full_employee(emp_id)
    audit.log("update", "employee_quick_prompts", emp_id, admin, request,
              before={"prompts": before.get("quick_prompts", [])},
              after={"prompts": after.get("quick_prompts", [])})
    return {"employee_id": emp_id, "prompts": after.get("quick_prompts", [])}


async def _ensure_kbs(ids):
    if not isinstance(ids, list) or any(not isinstance(i, str) or not i for i in ids):
        raise HTTPException(400, "知识库绑定必须为 ID 列表")
    missing = [i for i in ids if not catalog.get_kb(i)]
    if missing:
        await asyncio.to_thread(catalog.backfill_weknora_knowledge_bases)
        if any(not catalog.get_kb(i) for i in missing):
            raise HTTPException(400, "知识库未同步或已删除，请刷新后重新选择")


@router.post("/employees")
async def admin_create_employee(body: dict, request: Request,
                                admin: dict = Depends(auth.require_admin)):
    await _ensure_kbs(body.get("kbs", []))
    emp_id = catalog.create_employee(body)
    runtime.invalidate(emp_id)
    # after 取落库后的完整配置（而非请求体），保证与 before 同口径可对比
    audit.log("create", "employee", emp_id, admin, request,
              after=catalog.get_full_employee(emp_id))
    return {"id": emp_id}


@router.put("/employees/{emp_id}")
async def admin_update_employee(emp_id: str, body: dict, request: Request,
                                admin: dict = Depends(auth.require_admin)):
    before = catalog.get_full_employee(emp_id)
    await _ensure_kbs(body.get("kbs", []))
    ok = catalog.update_employee(emp_id, body)
    if not ok:
        return {"error": "员工不存在"}
    if set(body) - {"kbs"}:
        runtime.invalidate(emp_id)
    audit.log("update", "employee", emp_id, admin, request,
              before=before, after=catalog.get_full_employee(emp_id))
    return {"id": emp_id}


@router.delete("/employees/{emp_id}")
async def admin_delete_employee(emp_id: str, request: Request,
                                admin: dict = Depends(auth.require_admin)):
    before = catalog.get_full_employee(emp_id)
    catalog.delete_employee(emp_id)
    runtime.invalidate(emp_id)
    audit.log("delete", "employee", emp_id, admin, request, before=before)
    return {"ok": True}


# ---- 技能上传/删除 ----

@router.post("/skills/upload")
async def upload_skill(file: UploadFile = File(...), request: Request = None,
                       admin: dict = Depends(auth.require_admin)):
    if not (file.filename or "").lower().endswith(".zip"):
        return {"error": "只支持 .zip 文件"}
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        return {"error": "zip 过大（>20MB）"}
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return {"error": "无效的 zip 文件"}

    names = [n for n in zf.namelist() if not n.startswith("__MACOSX") and not n.endswith("/")]
    skill_md_name = next((n for n in names if n.endswith("/SKILL.md")), None) \
        or next((n for n in names if n == "SKILL.md"), None)
    if not skill_md_name:
        zf.close()
        return {"error": "zip 内未找到 SKILL.md"}

    skill_md = zf.read(skill_md_name).decode("utf-8", "replace")
    name = description = ""
    for line in skill_md.splitlines():
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("description:"):
            description = line.split(":", 1)[1].strip()
        elif line.strip() == "" and name:
            break

    if not name:
        zf.close()
        return {"error": "SKILL.md frontmatter 缺少 name 字段"}
    if not description:
        zf.close()
        return {"error": "SKILL.md frontmatter 缺少 description 字段"}

    raw = name or Path(file.filename).stem
    skill_id = re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")
    if not skill_id:
        skill_id = "custom-skill"

    prefix = (skill_md_name.rsplit("/", 1)[0] + "/") if "/" in skill_md_name else ""
    target = SKILLS_CUSTOM_DIR / skill_id
    target.mkdir(parents=True, exist_ok=True)
    for child in target.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    base = str(target.resolve())
    for member in names:
        if prefix and not member.startswith(prefix):
            continue
        rel = member[len(prefix):]
        if not rel or rel.startswith("..") or Path(rel).is_absolute():
            continue
        dest = target / rel
        if not str(dest.resolve()).startswith(base):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(member))
    zf.close()

    catalog.upsert_skill(skill_id, name or skill_id, description, f"skills-custom/{skill_id}")
    # 技能文件更新后，只刷新 Store 中的技能内容，不重建已编译 agent。
    affected = catalog.employees_using_skill(skill_id)
    await runtime.refresh_skills_for_employees(affected)
    audit.log("create", "skill", skill_id, admin, request,
              after={**catalog.get_skill(skill_id), "affected_employees": affected})
    return {"id": skill_id, "name": name or skill_id, "description": description}


@router.put("/skills/{skill_id}/content")
async def update_skill_content(skill_id: str, body: dict, request: Request,
                               admin: dict = Depends(auth.require_admin)):
    """直接更新自定义技能 SKILL.md 内容，并只刷新 Store 中受影响的员工。"""
    content = body.get("content", "")
    before = catalog.get_skill_content(skill_id)
    if not isinstance(content, str) or not content.strip():
        return {"error": "SKILL.md 内容不能为空"}
    try:
        ok = catalog.update_skill_content(skill_id, content)
    except PermissionError:
        return {"error": "内置技能不允许直接修改内容"}
    if not ok:
        return {"error": "技能不存在"}
    affected = catalog.employees_using_skill(skill_id)
    await runtime.refresh_skills_for_employees(affected)
    audit.log("update", "skill", skill_id, admin, request,
              before={"content": before}, after={"content": catalog.get_skill_content(skill_id)})
    return {"ok": True, "invalidated": False, "refreshed_employees": affected}


@router.delete("/skills/{skill_id}")
async def delete_skill(skill_id: str, request: Request,
                       admin: dict = Depends(auth.require_admin)):
    info = catalog.get_skill(skill_id)
    if not info:
        return {"error": "技能不存在"}
    dir_ = info["dir"] or ""
    if not dir_.startswith("skills-custom/"):
        return {"error": "内置技能不允许删除"}
    affected = catalog.employees_using_skill(skill_id)
    catalog.delete_skill(skill_id)
    # 同步清理自定义技能磁盘目录（校验落在 SKILLS_CUSTOM_DIR 直下，防路径穿越；
    # 同 ID 再上传时 upload_skill 会重建目录，复活机制不受影响）
    target = (SKILLS_CUSTOM_DIR / skill_id).resolve()
    if target.parent == SKILLS_CUSTOM_DIR.resolve() and target.exists():
        shutil.rmtree(target, ignore_errors=True)
    for emp_id in affected:
        runtime.invalidate(emp_id)
    audit.log("delete", "skill", skill_id, admin, request,
              before={**info, "affected_employees": affected})
    return {"ok": True, "invalidated": affected}


@router.get("/skills/{skill_id}/content")
async def skill_content(skill_id: str):
    content = catalog.get_skill_content(skill_id)
    if content is None:
        return {"error": "技能不存在"}
    return {"content": content}


# ---- 资源中心 CRUD ----

@router.put("/tools/{tool_id}")
async def edit_tool(tool_id: str, body: dict, request: Request,
                    admin: dict = Depends(auth.require_admin)):
    def _tool_row():
        return next((t for t in catalog.catalog()["tools"] if t["id"] == tool_id), None)
    before = _tool_row()
    # update_tool 内部同步重算受影响员工的 interrupt_on（审批策略派生源）
    ok, affected = catalog.update_tool(tool_id, body.get("description", ""),
                                       body.get("needs_approval"))
    if not ok:
        return {"error": "工具不存在"}
    for e in affected:
        runtime.invalidate(e)
    audit.log("update", "tool", tool_id, admin, request,
              before=before,
              after={**(_tool_row() or {}), "affected_employees": affected})
    return {"ok": True, "invalidated": affected}


def _weknora_mapping(body: dict) -> str | None:
    from app.connectors.weknora_client import allowed_ids
    if "weknora_kb_id" not in body:
        return None
    value = body["weknora_kb_id"] or ""
    if not isinstance(value, str) or (value and value not in allowed_ids()):
        raise HTTPException(400, "请选择白名单内的 WeKnora 知识库")
    return value


@router.post("/knowledge-bases")
async def create_kb(body: dict, request: Request,
                    admin: dict = Depends(auth.require_admin)):
    kid = body.get("id") or ("kb_" + time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:6])
    catalog.create_kb(kid, body.get("name", kid), body.get("description", ""),
                      _weknora_mapping(body) or "")
    audit.log("create", "kb", kid, admin, request, after=catalog.get_kb(kid))
    return {"id": kid}


@router.get("/weknora/datasets")
def admin_weknora_datasets():
    from app.connectors import weknora_client
    if not weknora_client.is_weknora_configured():
        return {"datasets": [], "configured": False, "error": "请配置 WeKnora MCP 地址、令牌和知识库白名单"}
    try:
        return {"datasets": weknora_client.list_datasets(), "configured": True}
    except Exception as e:
        return {"datasets": [], "configured": True,
                "error": f"WeKnora 连接失败（{type(e).__name__}）"}


@router.put("/knowledge-bases/{kb_id}")
async def edit_kb(kb_id: str, body: dict, request: Request,
                  admin: dict = Depends(auth.require_admin)):
    before = catalog.get_kb(kb_id)
    ok = catalog.update_kb(kb_id, body.get("name", ""), body.get("description", ""),
                           _weknora_mapping(body))
    audit.log("update", "kb", kb_id, admin, request,
              before=before, after=catalog.get_kb(kb_id) if ok else None)
    return {"ok": ok}


@router.delete("/knowledge-bases/{kb_id}")
async def del_kb(kb_id: str, request: Request,
                 admin: dict = Depends(auth.require_admin)):
    before = catalog.get_kb(kb_id)
    affected = catalog.delete_kb(kb_id)
    audit.log("delete", "kb", kb_id, admin, request, before=before)
    return {"ok": True, "invalidated": [], "affected_employees": affected}


@router.post("/sops")
async def create_sop(body: dict, request: Request,
                     admin: dict = Depends(auth.require_admin)):
    sid = body.get("id") or ("sop_" + time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:6])
    catalog.create_sop(sid, body.get("name", sid), body.get("description", ""),
                       body.get("content", ""))
    audit.log("create", "sop", sid, admin, request, after=catalog.get_sop(sid))
    return {"id": sid}


@router.put("/sops/{sop_id}")
async def edit_sop(sop_id: str, body: dict, request: Request,
                   admin: dict = Depends(auth.require_admin)):
    before = catalog.get_sop(sop_id)
    ok = catalog.update_sop(sop_id, body.get("name", ""), body.get("description", ""),
                            body.get("content", ""))
    if ok:
        affected = catalog.employees_using_sop(sop_id)
        await runtime.refresh_sops_for_employees(affected)
    audit.log("update", "sop", sop_id, admin, request,
              before=before, after=catalog.get_sop(sop_id) if ok else None)
    return {"ok": ok}


@router.delete("/sops/{sop_id}")
async def del_sop(sop_id: str, request: Request,
                  admin: dict = Depends(auth.require_admin)):
    before = catalog.get_sop(sop_id)
    affected = catalog.delete_sop(sop_id)
    for e in affected:
        runtime.invalidate(e)
    audit.log("delete", "sop", sop_id, admin, request, before=before)
    return {"ok": True, "invalidated": affected}


@router.post("/connectors")
async def create_connector(body: dict, request: Request,
                           admin: dict = Depends(auth.require_admin)):
    cid = body.get("id") or ("conn_" + time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:6])
    before = catalog.get_connector(cid)
    config = body.get("config", {})
    from app.connectors import oauth as connector_oauth
    try:
        connector_oauth.validate_connector_config(config)
    except connector_oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc
    catalog.create_connector(cid, body.get("name", cid), body.get("description", ""), config)
    if before:
        if connector_oauth.configuration_signature(before.get("config")) != connector_oauth.configuration_signature(config):
            connector_oauth.clear_connector(cid)
            for employee_id in catalog._unlink_view("connector", cid):
                runtime.invalidate(employee_id)
    audit.log("create", "connector", cid, admin, request,
              after=catalog.get_connector(cid))
    return {"id": cid}


@router.get("/connectors/{conn_id}")
async def get_connector(conn_id: str):
    c = catalog.get_connector(conn_id)
    if not c:
        return {"error": "连接器不存在"}
    return c


@router.put("/connectors/{conn_id}")
async def edit_connector(conn_id: str, body: dict, request: Request,
                         admin: dict = Depends(auth.require_admin)):
    before = catalog.get_connector(conn_id)
    config = body.get("config", {})
    from app.connectors import oauth as connector_oauth
    try:
        connector_oauth.validate_connector_config(config)
    except connector_oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc
    ok = catalog.update_connector(conn_id, body.get("name", ""), body.get("description", ""), config)
    if ok and before:
        if connector_oauth.configuration_signature(before.get("config")) != connector_oauth.configuration_signature(config):
            connector_oauth.clear_connector(conn_id)
    for e in catalog._unlink_view("connector", conn_id):
        runtime.invalidate(e)
    audit.log("update", "connector", conn_id, admin, request,
              before=before, after=catalog.get_connector(conn_id) if ok else None)
    return {"ok": ok}


@router.delete("/connectors/{conn_id}")
async def del_connector(conn_id: str, request: Request,
                        admin: dict = Depends(auth.require_admin)):
    before = catalog.get_connector(conn_id)
    affected = catalog.delete_connector(conn_id)
    from app.connectors import oauth as connector_oauth
    connector_oauth.clear_connector(conn_id)
    for e in affected:
        runtime.invalidate(e)
    audit.log("delete", "connector", conn_id, admin, request, before=before)
    return {"ok": True, "invalidated": affected}


@router.get("/connectors/{conn_id}/assignments")
async def list_connector_assignments(conn_id: str,
                                     admin: dict = Depends(auth.require_admin)):
    connector = catalog.get_connector(conn_id)
    if not connector:
        raise HTTPException(404, "连接器不存在")
    tenant_id = str(admin.get("tenant_id") or "default")
    users = catalog.list_connector_user_assignments(conn_id, tenant_id)
    return {
        "connector_id": conn_id,
        "users": users,
        "user_ids": [user["user_id"] for user in users],
    }


@router.put("/connectors/{conn_id}/assignments")
async def save_connector_assignments(conn_id: str, body: dict, request: Request,
                                     admin: dict = Depends(auth.require_admin)):
    connector = catalog.get_connector(conn_id)
    if not connector:
        raise HTTPException(404, "连接器不存在")
    user_ids = body.get("user_ids")
    if not isinstance(user_ids, list) or len(user_ids) > 500:
        raise HTTPException(422, "user_ids 必须是最多 500 人的数组")
    normalized_ids = list(dict.fromkeys(
        value.strip() for value in user_ids
        if isinstance(value, str) and value.strip()
    ))
    if len(normalized_ids) != len(user_ids):
        raise HTTPException(422, "user_ids 中包含无效用户 ID")

    tenant_id = str(admin.get("tenant_id") or "default")
    before = [user["user_id"] for user in
              catalog.list_connector_user_assignments(conn_id, tenant_id)]
    existing_user_ids = set(before)
    for user_id in normalized_ids:
        user = catalog.get_user(user_id)
        if not user:
            raise HTTPException(422, f"用户不存在：{user_id}")
        if str(user.get("tenant_id") or "default") != tenant_id:
            raise HTTPException(403, "只能为当前租户的用户分配连接器")
        if user.get("status") != "active" and user_id not in existing_user_ids:
            raise HTTPException(422, f"用户已停用：{user_id}")

    catalog.replace_connector_user_assignments(
        conn_id, tenant_id, normalized_ids, granted_by=admin["id"])
    after = [user["user_id"] for user in
             catalog.list_connector_user_assignments(conn_id, tenant_id)]
    audit.log("update", "connector_assignments", conn_id, admin, request,
              before={"user_ids": before}, after={"user_ids": after})
    return {"connector_id": conn_id, "user_ids": after}


# ---- 组织管理 ----

_ORG_ERRORS = {
    "not_found": "部门不存在",
    "cycle": "不能把部门移动到自身或其子部门下",
    "bad_parent": "父部门不存在",
    "has_children": "请先删除该部门的子部门",
    "has_members": "该部门下仍有用户，请先移出",
}


@router.get("/orgs")
async def list_orgs_api():
    return catalog.list_orgs()


@router.post("/orgs")
async def create_org_api(body: OrgCreateIn, request: Request,
                         admin: dict = Depends(auth.require_admin)):
    if not body.name.strip():
        return {"error": "部门名称不能为空"}
    oid = catalog.create_org(body.name.strip(), body.parent_id, body.sort_order)
    if not oid:
        return {"error": "父部门不存在"}
    audit.log("create", "org", oid, admin, request, after=catalog.get_org(oid))
    return {"id": oid, "name": body.name.strip()}


@router.put("/orgs/{oid}")
async def update_org_api(oid: str, body: OrgUpdateIn, request: Request,
                         admin: dict = Depends(auth.require_admin)):
    before = catalog.get_org(oid)
    err = catalog.update_org(oid, name=body.name.strip() if body.name else None,
                             parent_id=body.parent_id, sort_order=body.sort_order,
                             move=body.move)
    if err:
        return {"error": _ORG_ERRORS.get(err, err)}
    audit.log("update", "org", oid, admin, request,
              before=before, after=catalog.get_org(oid))
    return {"ok": True}


@router.delete("/orgs/{oid}")
async def delete_org_api(oid: str, request: Request,
                         admin: dict = Depends(auth.require_admin)):
    before = catalog.get_org(oid)
    err = catalog.delete_org(oid)
    if err:
        return {"error": _ORG_ERRORS.get(err, err)}
    audit.log("delete", "org", oid, admin, request, before=before)
    return {"ok": True}


# ---- 用户管理 ----

@router.get("/users")
async def list_users_api(page: int | None = None, page_size: int = 10,
                         org_id: str | None = None, admin: dict = Depends(auth.require_admin)):
    data = catalog.list_users_paged(page, page_size, org_id=org_id) if page else catalog.list_users(org_id=org_id)
    users = data["items"] if page else data
    if users:
        with transaction() as con:
            marks = ",".join("?" for _ in users)
            rows = con.execute(f"SELECT user_id,phone,revision FROM verified_mobiles WHERE tenant=? AND user_id IN ({marks})",
                               [admin["tenant_id"], *[u["id"] for u in users]]).fetchall()
        phones = {r["user_id"]: r for r in rows}
        for u in users:
            row = phones.get(u["id"])
            u["phone_suffix"] = row["phone"][-4:] if row else ""
            u["phone_verified"] = bool(row and not row["revision"].startswith("pending:"))
    return data


@router.put("/users/{uid}/mobile")
def maintain_mobile(uid: str, body: Mobile, request: Request, admin: dict = Depends(auth.require_admin)):
    phone = normalize(body.phone) if body.phone.strip() else ""
    try:
        with transaction() as con:
            if not con.execute("SELECT 1 FROM users WHERE id=? AND tenant_id=? AND deleted_at IS NULL",
                               (uid, admin["tenant_id"])).fetchone():
                raise HTTPException(404, "用户不存在")
            catalog.users.set_mobile(con, admin["tenant_id"], uid, phone)
    except ValueError as exc:
        raise HTTPException(409, "该号码已登记") from exc
    clear_challenge(admin["tenant_id"], uid)
    audit.log("update" if phone else "delete", "user_mobile", uid, admin, request)
    return {"ok": True}


@router.post("/users")
async def create_user_api(body: UserCreateIn, request: Request,
                          admin: dict = Depends(auth.require_admin)):
    if catalog.get_user_by_username(body.username):
        return {"error": "用户名已存在"}
    if body.role not in ("admin", "user"):
        return {"error": "role 必须是 admin 或 user"}
    if body.org_id and not catalog.get_org(body.org_id):
        return {"error": "归属部门不存在"}
    phone = normalize(body.phone) if body.phone.strip() else ""
    try:
        uid = catalog.create_user(body.username, auth.hash_password(body.password),
                                  role=body.role, org_id=body.org_id, tenant_id=admin["tenant_id"], phone=phone)
    except ValueError as exc:
        raise HTTPException(409, "创建失败，请检查账号和手机号是否重复") from exc
    audit.log("create", "user", uid, admin, request, after=_user_snap(catalog.get_user(uid)))
    return {"id": uid, "username": body.username, "role": body.role}


@router.put("/users/{uid}")
async def update_user_api(uid: str, body: UserUpdateIn, request: Request,
                          admin: dict = Depends(auth.require_admin)):
    if uid == admin["id"] and body.status == "disabled":
        return {"error": "不能禁用当前登录的管理员"}
    if body.set_org and body.org_id and not catalog.get_org(body.org_id):
        return {"error": "归属部门不存在"}
    before = _user_snap(catalog.get_user(uid))
    ok = catalog.update_user(uid, role=body.role, status=body.status,
                             org_id=body.org_id, set_org=body.set_org)
    audit.log("update", "user", uid, admin, request,
              before=before, after=_user_snap(catalog.get_user(uid)))
    return {"ok": ok}


@router.put("/users/{uid}/password")
async def reset_password_api(uid: str, body: PasswordIn, request: Request,
                             admin: dict = Depends(auth.require_admin)):
    ok = catalog.set_password(uid, auth.hash_password(body.password))
    if ok:
        # 密码本身不进审计，只记录动作与目标用户
        audit.log("update", "user_password", uid, admin, request)
    return {"ok": ok}


@router.delete("/users/{uid}")
async def delete_user_api(uid: str, request: Request,
                          admin: dict = Depends(auth.require_admin)):
    if uid == admin["id"]:
        return {"error": "不能删除当前登录的管理员"}
    admins = [u for u in catalog.list_users() if u["role"] == "admin" and u["status"] == "active"]
    target = catalog.get_user(uid)
    if target and target["role"] == "admin" and len(admins) <= 1:
        return {"error": "至少保留一个管理员"}
    audit.log("delete", "user", uid, admin, request,
              before=_user_snap(target))
    return {"ok": catalog.delete_user(uid)}


# ---- 用户-员工分配 ----

@router.get("/users/{uid}/employees")
async def admin_list_user_employees(uid: str):
    if not catalog.get_user(uid):
        return {"error": "用户不存在"}
    assigns = {a["employee_id"]: a["overrides"] for a in catalog.list_assignments(uid)}
    emps = catalog.list_employees_meta()
    return {
        "user_id": uid,
        "employees": [{
            "employee_id": e["id"], "name": e["name"], "role": e["role"],
            "granted": e["id"] in assigns, "overrides": assigns.get(e["id"], {}),
        } for e in emps],
    }


@router.post("/users/{uid}/employees")
async def admin_assign_employee(uid: str, body: dict, request: Request,
                                admin: dict = Depends(auth.require_admin)):
    if not catalog.get_user(uid):
        return {"error": "用户不存在"}
    emp_id = body.get("employee_id")
    if not catalog.get_employee_config(emp_id):
        return {"error": "员工不存在"}
    catalog.assign_employee(uid, emp_id, body.get("overrides"), granted_by=admin["id"])
    runtime.invalidate(emp_id)
    audit.log("create", "assignment", f"{uid}:{emp_id}", admin, request,
              after=catalog.get_assignment(uid, emp_id))
    return {"ok": True, "employee_id": emp_id}


@router.put("/users/{uid}/employees/{emp_id}")
async def admin_update_assignment(uid: str, emp_id: str, body: dict, request: Request,
                                  admin: dict = Depends(auth.require_admin)):
    if not catalog.get_assignment(uid, emp_id):
        return {"error": "该用户未分配此员工"}
    before = catalog.get_assignment(uid, emp_id)
    catalog.set_assignment_overrides(uid, emp_id, body.get("overrides", {}))
    runtime.invalidate(emp_id)
    audit.log("update", "assignment", f"{uid}:{emp_id}", admin, request,
              before=before, after=catalog.get_assignment(uid, emp_id))
    return {"ok": True}


@router.delete("/users/{uid}/employees/{emp_id}")
async def admin_unassign_employee(uid: str, emp_id: str, request: Request,
                                  admin: dict = Depends(auth.require_admin)):
    before = catalog.get_assignment(uid, emp_id)
    ok = catalog.unassign_employee(uid, emp_id)
    runtime.invalidate(emp_id)
    if ok:
        audit.log("delete", "assignment", f"{uid}:{emp_id}", admin, request,
                  before=before)
    return {"ok": ok}


# ── 运行评估 ──────────────────────────────────────────────────────

@router.get("/evaluation/stats")
async def admin_evaluation_stats(employee_id: str = "", period: str = "30d",
                                  context=Depends(auth.get_auth_context)):
    return traces.get_evaluation_stats(employee_id or None, period, context.tenant_id)


@router.get("/evaluation/feedback")
async def admin_evaluation_feedback(employee_id: str = "", rating: int = None,
                                     limit: int = 50, offset: int = 0, period: str = "30d",
                                     reason: str = "", status: str = "",
                                     context=Depends(auth.get_auth_context)):
    return traces.get_feedback_list(employee_id or None, rating, limit, offset,
                                    period, reason or None, status or None, context.tenant_id)


@router.patch("/evaluation/feedback/{feedback_id}")
async def admin_update_evaluation_feedback(feedback_id: int, body: dict, request: Request,
                                          admin: dict = Depends(auth.require_admin),
                                          context=Depends(auth.get_auth_context)):
    status = body.get("status")
    if status not in {"open", "investigating", "resolved"}:
        raise HTTPException(400, "status 必须是 open、investigating 或 resolved")
    note = body.get("resolution_note", "")
    if not isinstance(note, str) or len(note) > 1000:
        raise HTTPException(400, "resolution_note 最多 1000 个字符")
    ok = traces.update_feedback_status(feedback_id, status, note, context.tenant_id)
    if not ok:
        raise HTTPException(404, "反馈记录不存在")
    audit.log("update", "evaluation_feedback", str(feedback_id), admin, request,
              after={"status": status, "resolution_note": note})
    return {"ok": True}


def _validate_eval_text(value, name: str, max_length: int, required: bool = False) -> str:
    if not isinstance(value, str):
        raise HTTPException(400, f"{name} 必须是文本")
    value = value.strip()
    if required and not value:
        raise HTTPException(400, f"{name} 不能为空")
    if len(value) > max_length:
        raise HTTPException(400, f"{name} 最多 {max_length} 个字符")
    return value


@router.get("/evaluation/suites")
async def admin_list_evaluation_suites(employee_id: str = "",
                                      context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    return evaluation_sets.list_suites(context.tenant_id, employee_id or None)


@router.post("/evaluation/suites")
async def admin_create_evaluation_suite(body: dict, request: Request,
                                        admin: dict = Depends(auth.require_admin),
                                        context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    employee_id = _validate_eval_text(body.get("employee_id"), "employee_id", 100, True)
    if not catalog.get_employee_config(employee_id):
        raise HTTPException(404, "数字员工不存在")
    name = _validate_eval_text(body.get("name"), "name", 100, True)
    description = _validate_eval_text(body.get("description", ""), "description", 1000)
    suite = evaluation_sets.create_suite(context.tenant_id, employee_id, name, description, admin["id"])
    audit.log("create", "evaluation_suite", suite["id"], admin, request,
              after={"employee_id": employee_id, "name": name})
    return suite


@router.get("/evaluation/suites/{suite_id}")
async def admin_get_evaluation_suite(suite_id: str, context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    suite = evaluation_sets.get_suite(suite_id, context.tenant_id)
    if not suite:
        raise HTTPException(404, "评测集不存在")
    return suite


@router.put("/evaluation/suites/{suite_id}")
async def admin_update_evaluation_suite(suite_id: str, body: dict, request: Request,
                                        admin: dict = Depends(auth.require_admin),
                                        context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    name = _validate_eval_text(body.get("name"), "name", 100, True)
    description = _validate_eval_text(body.get("description", ""), "description", 1000)
    if not evaluation_sets.update_suite(suite_id, context.tenant_id, name, description):
        raise HTTPException(404, "评测集不存在")
    audit.log("update", "evaluation_suite", suite_id, admin, request,
              after={"name": name, "description": description})
    return {"ok": True}


@router.delete("/evaluation/suites/{suite_id}")
async def admin_delete_evaluation_suite(suite_id: str, request: Request,
                                        admin: dict = Depends(auth.require_admin),
                                        context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    if not evaluation_sets.delete_suite(suite_id, context.tenant_id):
        raise HTTPException(404, "评测集不存在")
    audit.log("delete", "evaluation_suite", suite_id, admin, request)
    return {"ok": True}


@router.post("/evaluation/suites/{suite_id}/cases")
async def admin_save_evaluation_case(suite_id: str, body: dict, request: Request,
                                     admin: dict = Depends(auth.require_admin),
                                     context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    prompt = _validate_eval_text(body.get("prompt"), "prompt", 4000, True)
    criteria = _validate_eval_text(body.get("criteria"), "criteria", 2000, True)
    tags = body.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 10 or any(not isinstance(t, str) or len(t) > 40 for t in tags):
        raise HTTPException(400, "tags 必须是最多 10 个、每个不超过 40 字符的文本数组")
    case_id = body.get("id")
    if case_id is not None and not isinstance(case_id, str):
        raise HTTPException(400, "id 必须是文本")
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        raise HTTPException(400, "enabled 必须是布尔值")
    case = evaluation_sets.save_case(suite_id, context.tenant_id, prompt, criteria,
                                     [t.strip() for t in tags if t.strip()], enabled, case_id)
    if not case:
        raise HTTPException(404, "评测集或用例不存在")
    audit.log("update" if case_id else "create", "evaluation_case", case["id"], admin, request,
              after={"suite_id": suite_id, "enabled": case["enabled"]})
    return case


@router.delete("/evaluation/cases/{case_id}")
async def admin_delete_evaluation_case(case_id: str, request: Request,
                                       admin: dict = Depends(auth.require_admin),
                                       context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    if not evaluation_sets.delete_case(case_id, context.tenant_id):
        raise HTTPException(404, "评测用例不存在")
    audit.log("delete", "evaluation_case", case_id, admin, request)
    return {"ok": True}


async def _execute_evaluation_benchmark(run_id: str, suite: dict, context_data: dict):
    """在隔离会话中调用真实员工；用例由管理员显式创建并触发。"""
    from app import evaluation_sets, conversations, traces
    from app.streaming import _stream_run
    evaluation_sets.mark_benchmark_running(run_id)
    had_errors = False
    for index, case in enumerate(suite["cases"]):
        conv_id = f"c_eval_{run_id}_{index}"
        answer, trace_run_id, state = "", "", "completed"
        started = time.perf_counter()
        try:
            conversations.create(conv_id, suite["employee_id"], title=f"基准评测：{suite['name']}",
                                 preview=case["prompt"][:60], count=1,
                                 user_id=context_data["user_id"], tenant_id=context_data["tenant_id"])
            input_ = {"messages": [{"role": "user", "content": case["prompt"]}]}
            async for raw in _stream_run(conv_id, input_, user_id=context_data["user_id"],
                                         role="admin", tenant_id=context_data["tenant_id"],
                                         auth_context=context_data):
                if not raw.startswith("data: "):
                    continue
                try:
                    event = json.loads(raw[6:].strip())
                except (ValueError, TypeError):
                    continue
                if event.get("type") == "token":
                    answer += event.get("content", "")
                elif event.get("type") == "error":
                    state = "error"
                elif event.get("type") == "message_end":
                    trace_run_id = event.get("run_id", "")
        except Exception:
            logger.exception("基准评测用例执行失败 suite_run=%s case=%s", run_id, case["id"])
            state = "error"
        duration_ms = int((time.perf_counter() - started) * 1000)
        trace = traces.get_run(trace_run_id, tenant_id=context_data["tenant_id"]) if trace_run_id else None
        try:
            evaluation_sets.save_benchmark_result(
                run_id, case["id"], trace_run_id, conv_id, answer[:12000],
                state, duration_ms, (trace or {}).get("total_tokens", 0),
            )
        except Exception:
            logger.exception("基准评测结果写入失败 suite_run=%s case=%s", run_id, case["id"])
            had_errors = True
        had_errors = had_errors or state == "error"
    evaluation_sets.finish_benchmark_run(run_id, "completed_with_errors" if had_errors else "completed")


@router.post("/evaluation/suites/{suite_id}/runs")
async def admin_run_evaluation_suite(suite_id: str, background_tasks: BackgroundTasks,
                                     request: Request, admin: dict = Depends(auth.require_admin),
                                     context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    suite = evaluation_sets.suite_for_run(suite_id, context.tenant_id)
    if not suite:
        raise HTTPException(404, "评测集不存在")
    if not suite["cases"]:
        raise HTTPException(400, "评测集里还没有启用的用例")
    if len(suite["cases"]) > 25:
        raise HTTPException(400, "单次最多运行 25 个启用用例")
    config = catalog.get_full_employee(suite["employee_id"]) or {}
    config_hash = hashlib.sha256(json.dumps(config, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]
    run_id = evaluation_sets.create_benchmark_run(suite, context.tenant_id, context.user_id,
                                                  config_hash, len(suite["cases"]))
    background_tasks.add_task(_execute_evaluation_benchmark, run_id, suite, context.as_runtime_config())
    audit.log("create", "evaluation_benchmark_run", run_id, admin, request,
              after={"suite_id": suite_id, "case_count": len(suite["cases"]), "config_hash": config_hash})
    return {"id": run_id, "status": "queued", "total_cases": len(suite["cases"]),
            "config_hash": config_hash}


@router.get("/evaluation/suites/{suite_id}/runs")
async def admin_list_evaluation_runs(suite_id: str, context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    if not evaluation_sets.get_suite(suite_id, context.tenant_id):
        raise HTTPException(404, "评测集不存在")
    return evaluation_sets.list_benchmark_runs(suite_id, context.tenant_id)


@router.get("/evaluation/runs/{run_id}")
async def admin_get_evaluation_run(run_id: str, context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    result = evaluation_sets.get_benchmark_run(run_id, context.tenant_id)
    if not result:
        raise HTTPException(404, "评测运行不存在")
    return result


@router.patch("/evaluation/runs/{run_id}/results/{result_id}")
async def admin_grade_evaluation_result(run_id: str, result_id: str, body: dict,
                                        request: Request, admin: dict = Depends(auth.require_admin),
                                        context=Depends(auth.get_auth_context)):
    from app import evaluation_sets
    grade = body.get("grade", "")
    if grade not in {"", "pass", "fail", "needs_review"}:
        raise HTTPException(400, "grade 必须是 pass、fail、needs_review 或空值")
    note = _validate_eval_text(body.get("review_note", ""), "review_note", 1000)
    if not evaluation_sets.grade_benchmark_result(result_id, run_id, context.tenant_id, grade, note):
        raise HTTPException(404, "评测结果不存在")
    audit.log("update", "evaluation_benchmark_result", result_id, admin, request,
              after={"grade": grade, "review_note": note})
    return {"ok": True}
