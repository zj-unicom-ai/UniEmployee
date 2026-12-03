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
          revoked_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_mcp_gateway_tokens_user
          ON mcp_gateway_tokens(user_id, tenant_id);
        """
    )
    con.commit()
    _migrate_last_used(con)


def _migrate_last_used(con) -> None:
    """补 last_used_at 列，用于网关状态页展示"接入是否存活"。幂等。"""
    if "last_used_at" not in dblayer.table_columns(con, "mcp_gateway_tokens"):
        con.execute("ALTER TABLE mcp_gateway_tokens ADD COLUMN last_used_at TEXT")
    con.commit()


def now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
