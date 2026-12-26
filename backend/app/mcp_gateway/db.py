"""MCP 网关自己的数据表：对外签发的网关 token + 撤销记录。

与 `app/connectors/oauth.py` 的表是两套独立体系，职责不同：
- connector_oauth_*：UniEmployee 作为 MCP **客户端**去连接外部服务时的
  用户级授权存储（出站方向，已有实现）。
- mcp_gateway_tokens / mcp_gateway_revocations：UniEmployee 作为 MCP
  **服务端**被第三方客户端接入时签发的网关令牌（入站方向，本模块新增）。

参照 OpenWork `OAuthAccessTokenTable` 的思路：令牌本身只存哈希，权限
范围（scopes）落库而不是全部塞进 JWT claims，这样"撤销"可以是一次
UPDATE，不需要等待令牌自身过期。
"""

from __future__ import annotations

import json
import time

from app import db as dblayer


def init_tables(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS mcp_gateway_tokens(
          id TEXT PRIMARY KEY,
          token_hash TEXT NOT NULL UNIQUE,
          user_id TEXT NOT NULL,
          tenant_id TEXT NOT NULL,
          client_name TEXT,
          scopes TEXT NOT NULL DEFAULT 'mcp:read',
          created_at TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          revoked_at TEXT,
          employee_ids TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS employee_publications(
          tenant_id TEXT NOT NULL,
          employee_id TEXT NOT NULL,
          config TEXT NOT NULL,
          updated_by TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          PRIMARY KEY (tenant_id,employee_id)
        );
        CREATE INDEX IF NOT EXISTS idx_mcp_gateway_tokens_user
          ON mcp_gateway_tokens(user_id, tenant_id);
        """
    )
    con.commit()
    _migrate_last_used(con)
    if "employee_ids" not in dblayer.table_columns(con, "mcp_gateway_tokens"):
        # 一期令牌升级时固定原环境名单，避免之后在页面发布的员工自动授权。
        from app.employee_gateway.publications import env_ids
        con.execute("ALTER TABLE mcp_gateway_tokens ADD COLUMN employee_ids TEXT NOT NULL DEFAULT '[]'")
        owners = con.execute(
            "SELECT DISTINCT t.tenant_id,t.user_id,u.role FROM mcp_gateway_tokens t "
            "JOIN users u ON u.id=t.user_id AND u.tenant_id=t.tenant_id "
            "WHERE t.scopes LIKE ? OR t.scopes LIKE ?", ("%employee:read%", "%employee:invoke%"),
        ).fetchall()
        existing = {row[0] for row in con.execute("SELECT id FROM employees WHERE deleted_at IS NULL")}
        for owner in owners:
            tenant, uid = owner["tenant_id"], owner["user_id"]
            ids = env_ids(tenant) & existing
            if owner["role"] != "admin":
                ids &= {row[0] for row in con.execute(
                    "SELECT employee_id FROM user_employee_assignments WHERE user_id=?", (uid,))}
            con.execute("UPDATE mcp_gateway_tokens SET employee_ids=? WHERE tenant_id=? AND user_id=? "
                        "AND (scopes LIKE ? OR scopes LIKE ?)",
                        (json.dumps(sorted(ids)), tenant, uid, "%employee:read%", "%employee:invoke%"))
        con.commit()


def _migrate_last_used(con) -> None:
    """补 last_used_at 列，用于网关状态页展示"接入是否存活"。幂等。"""
    if "last_used_at" not in dblayer.table_columns(con, "mcp_gateway_tokens"):
        con.execute("ALTER TABLE mcp_gateway_tokens ADD COLUMN last_used_at TEXT")
    con.commit()


def now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
