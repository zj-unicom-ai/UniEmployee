"""在现有 UniConnect 注册经营分析企业委托服务。凭证只写入受保护文件。"""

import json
import os
import secrets
import stat
import time
import uuid
from pathlib import Path

import httpx

PERMISSIONS = ["servers.read", "servers.use", "tools.read", "tools.execute"]
TOOLS = {"list_modules", "scope", "summary", "customers"}
NAME = "business-analysis-delegated"
UPSTREAM = "http://10.254.61.3:8765/enterprise/mcp"


def protected_json(path, data):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("状态文件必须为绝对路径")
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    state_path = Path(os.environ["BUSINESS_ANALYSIS_GATEWAY_TOKEN_FILE"])
    if state_path.exists():
        raise SystemExit("状态文件已存在，请先核对既有注册，避免重复创建。")
    session_path = Path(os.environ["UNICONNECT_SESSION_FILE"])
    if not session_path.is_absolute() or stat.S_IMODE(session_path.stat().st_mode) & 0o077:
        raise SystemExit("管理会话文件权限无效。")
    principal = "ue-business-analysis-" + uuid.uuid4().hex + "@example.com"
    base = os.environ.get("UNICONNECT_BASE_URL", "http://127.0.0.1:4444").rstrip("/")
    with httpx.Client(base_url=base + "/v1/", trust_env=False, timeout=60,
                      headers={"Authorization": "Bearer " + session_path.read_text().strip()}) as c:
        def post(path, body):
            r = c.post(path, json=body)
            if not r.is_success:
                raise RuntimeError(f"UniConnect {path.split('/')[0]} 返回 HTTP {r.status_code}")
            return r.json()

        role_id = os.environ["UNICONNECT_READER_ROLE_ID"]
        role = c.get("rbac/roles/" + role_id).raise_for_status().json()
        if role.get("scope") != "global" or role.get("inherits_from") or set(role.get("permissions", [])) != set(PERMISSIONS):
            raise SystemExit("网关角色权限不是预期的只读权限。")
        existing = c.get("gateways").raise_for_status().json()
        if any(x.get("name") == NAME for x in existing):
            raise SystemExit("同名网关已存在，请先核对。")
        post("auth/email/admin/users", {"email": principal, "full_name": "经营分析连接器",
             "password": secrets.token_bytes(20).hex("!") + "!Az9", "is_admin": False,
             "password_change_required": False})
        post("rbac/users/" + principal + "/roles", {"role_id": role_id, "scope": "global"})
        team = post("teams/", {"name": "Business Analysis Delegation", "visibility": "private"})
        team_id = team["id"]
        post("teams/" + team_id + "/members", {"email": principal, "role": "member"})
        gateway = post("gateways", {"name": NAME, "url": UPSTREAM, "transport": "STREAMABLEHTTP",
            "description": "经营分析企业委托，逐请求验证平台签名", "visibility": "team",
            "teamId": team_id, "passthroughHeaders": ["x-uniemployee-delegation"]})
        gateway_id = gateway["id"]
        tools = c.get("tools").raise_for_status().json()
        selected = [t["id"] for t in tools if t.get("gatewayId") == gateway_id
                    and t.get("originalName") in TOOLS and t.get("enabled")]
        if len(selected) != len(TOOLS):
            raise RuntimeError("网关工具发现不完整，请检查新建网关后重试。")
        server = post("servers", {"server": {"name": NAME, "description": "经营分析企业委托",
            "associated_tools": selected}, "visibility": "team", "team_id": team_id})
        server_id = server["id"]
        token = post("tokens", {"name": "business-analysis-" + uuid.uuid4().hex,
            "user_email": principal, "team_id": team_id, "expires_in_days": 7,
            "scope": {"server_id": server_id, "permissions": PERMISSIONS}})
        meta = token["token"]
        if meta["server_id"] != server_id or meta["user_email"] != principal:
            raise RuntimeError("网关令牌范围不匹配。")
        protected_json(state_path, {"principal": principal, "token_id": meta["id"],
            "access_token": token["access_token"], "server_id": server_id,
            "gateway_id": gateway_id, "team_id": team_id, "expires_at": int(time.time()) + 6 * 86400})
        print("已创建经营分析虚拟服务：", server_id)


if __name__ == "__main__":
    main()
