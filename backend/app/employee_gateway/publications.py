"""按租户发布员工。显式配置（含关闭）优先于一期环境变量。"""
import json
import os
from contextlib import closing
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import catalog
from app.catalog.db import _conn
from app.mcp_gateway.db import now_str


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    enabled: bool
    description: str = Field(default="", max_length=500)
    audience: Literal["assigned", "selected"] = "assigned"
    user_ids: list[str] = Field(default_factory=list, max_length=1000)
    org_ids: list[str] = Field(default_factory=list, max_length=1000)
    skill_enabled: bool = False


def env_ids(tenant_id: str) -> set[str]:
    try:
        tenants = json.loads(os.environ.get("MCP_GATEWAY_EMPLOYEES", "{}"))
    except ValueError:
        return set()
    ids = tenants.get(tenant_id) if isinstance(tenants, dict) else None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return set()
    return set(ids)


def _parse(raw: str) -> Publication:
    try:
        return Publication.model_validate_json(raw)
    except ValidationError:
        # 配置损坏时不能回退环境变量重新开放。
        return Publication(enabled=False)


def settings(tenant_id: str, employee_id: str) -> dict:
    with closing(_conn()) as con:
        row = con.execute(
            "SELECT config, updated_at FROM employee_publications WHERE tenant_id=? AND employee_id=?",
            (tenant_id, employee_id),
        ).fetchone()
    if row:
        return {**_parse(row["config"]).model_dump(), "source": "catalog", "updated_at": row["updated_at"]}
    enabled = employee_id in env_ids(tenant_id)
    return {**Publication(enabled=enabled).model_dump(), "source": "environment" if enabled else "default"}


def audience_options(tenant_id: str, employee_id: str) -> dict:
    assigned = set(catalog.list_user_ids_with_emp(employee_id))
    users = [{"value": u["id"], "label": u["username"]} for u in catalog.list_users()
             if u["tenant_id"] == tenant_id and u["status"] == "active"
             and (u["id"] in assigned or u["role"] == "admin")]
    orgs = [{"value": o["id"], "label": o["name"]} for o in catalog.list_orgs()]
    return {"users": users, "orgs": orgs}


def save(tenant_id: str, employee_id: str, config: Publication, actor: str) -> None:
    if config.audience == "assigned":
        config = config.model_copy(update={"user_ids": [], "org_ids": []})
    elif config.enabled:
        if not (config.org_ids or config.user_ids):
            raise ValueError("请至少选择一个用户或部门")
        options = audience_options(tenant_id, employee_id)
        for ids, key in ((config.user_ids, "users"), (config.org_ids, "orgs")):
            if set(ids) - {item["value"] for item in options[key]}:
                raise ValueError("范围中有不可选的用户或部门，请刷新后重新选择")
    with closing(_conn()) as con:
        con.execute(
            "INSERT INTO employee_publications(tenant_id,employee_id,config,updated_by,updated_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(tenant_id,employee_id) DO UPDATE SET "
            "config=excluded.config, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (tenant_id, employee_id, config.model_dump_json(), actor, now_str()),
        )
        con.commit()


def for_tenant(tenant_id: str) -> dict[str, Publication]:
    result = {eid: Publication(enabled=True) for eid in env_ids(tenant_id)}
    with closing(_conn()) as con:
        rows = con.execute("SELECT employee_id,config FROM employee_publications WHERE tenant_id=?",
                           (tenant_id,)).fetchall()
    for row in rows:
        result[row["employee_id"]] = _parse(row["config"])
    return result


def available(user: dict) -> dict[str, Publication]:
    """指定用户与直属部门取并集，再与账号原有分配取交集。"""
    assigned = None if user["role"] == "admin" else set(catalog.assigned_employee_ids(user["id"]))
    return {
        eid: cfg for eid, cfg in for_tenant(user["tenant_id"]).items()
        if cfg.enabled and (assigned is None or eid in assigned)
        and (cfg.audience == "assigned" or user["id"] in cfg.user_ids
             or user.get("org_id") in cfg.org_ids)
    }
