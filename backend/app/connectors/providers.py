"""Server-owned UniConnect profiles. Never accept upstream URLs from tool arguments."""

import json
import keyword
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from typing import Literal

from app.connectors.oauth import OAuthError


class Tool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    description: str
    method: Literal["GET"] = "GET"
    params: dict[str, Literal["str", "int"]] = Field(default_factory=dict)


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    base: str
    endpoint: str
    audience: str = ""
    identity: str = "/api/me"
    id_field: str = "id"
    username_field: str = "username"
    tools: dict[str, Tool]

    @model_validator(mode="after")
    def check(self):
        for url in (self.base, self.endpoint):
            parsed = urlsplit(url)
            _ = parsed.port
            if (
                not parsed.hostname
                or parsed.username is not None
                or parsed.query
                or parsed.fragment
                or "\\" in url
                or any(c.isspace() for c in url)
                or not (
                    parsed.scheme == "https"
                    or (parsed.scheme == "http" and parsed.hostname == "127.0.0.1")
                )
            ):
                raise ValueError("invalid origin")
        if urlsplit(self.base).path or not re.fullmatch(
            r"/servers/[a-zA-Z0-9_-]+/mcp", urlsplit(self.endpoint).path
        ):
            raise ValueError("invalid URL")
        if (
            not self.name.strip()
            or not self.tools
            or any(
                not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,62}", k)
                or keyword.iskeyword(k)
                or k in {"ctx", "self"}
                for k in [*self.tools, *(p for t in self.tools.values() for p in t.params)]
            )
        ):
            raise ValueError("invalid tool schema")
        for path in [self.identity, *(t.path for t in self.tools.values())]:
            if not re.fullmatch(r"(/[a-zA-Z0-9_~-]+)+", path):
                raise ValueError("invalid path")
        return self

    async def get(self, token, path, params=None):
        async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
            response = await client.get(
                self.base + path, params=params, headers={"Authorization": "Bearer " + token}
            )
        if response.status_code in (401, 403):
            raise PermissionError
        response.raise_for_status()
        return response.json()

    async def inspect(self, token):
        if not re.fullmatch(r"[!-~]{1,4096}", token):
            raise OAuthError("个人密钥格式无效。")
        data = await self.get(token, self.identity)

        def field(name):
            value = data
            for part in name.split("."):
                value = value.get(part) if isinstance(value, dict) else None
            if type(value) not in (str, int) or not str(value).strip():
                raise OAuthError("业务系统未返回有效账号。")
            return str(value)

        return {"id": field(self.id_field), "username": field(self.username_field)}


def profiles():
    path = os.getenv("UNICONNECT_PROVIDERS_FILE")
    if not path:
        return {}
    try:
        raw = json.loads(Path(path).read_text())
        if not isinstance(raw, list):
            raise ValueError
        items = [Provider.model_validate(item) for item in raw]
        origin = os.environ["UNICONNECT_BASE_URL"].rstrip("/")
        for p in items:
            if p.endpoint.split("/servers/")[0] != origin or p.endpoint == os.getenv(
                "UNICONNECT_ZHIYING_MCP_URL", ""
            ).rstrip("/"):
                raise ValueError
        for values in ([p.endpoint for p in items], [p.audience for p in items if p.audience]):
            if len(set(values)) != len(values):
                raise ValueError
        return {p.endpoint: p for p in items}
    except (OSError, ValueError, ValidationError, KeyError):
        raise OAuthError("请检查 UniConnect 服务端业务配置。") from None


def resolve(url):
    profile = profiles().get(url) if isinstance(url, str) else None
    if profile is None:
        raise OAuthError("业务服务未登记。")
    return profile
