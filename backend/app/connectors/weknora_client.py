"""WeKnora 无状态 HTTP MCP 端点。仅使用只读目录、混合检索两个工具。"""

import os

import httpx


def allowed_ids() -> set[str]:
    return {v.strip() for v in os.getenv("WEKNORA_KB_IDS", "").split(",") if v.strip()}


def is_weknora_configured() -> bool:
    return bool(os.getenv("WEKNORA_MCP_URL", "").strip()
                and os.getenv("WEKNORA_MCP_TOKEN", "").strip() and allowed_ids())


def _call(name: str, arguments: dict) -> dict:
    if not is_weknora_configured():
        raise RuntimeError("WeKnora 配置不完整")
    response = httpx.post(
        os.environ["WEKNORA_MCP_URL"].strip(),
        headers={"Authorization": "Bearer " + os.environ["WEKNORA_MCP_TOKEN"].strip(),
                 "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": name, "arguments": arguments}},
        timeout=httpx.Timeout(12, connect=3), trust_env=False,
    )
    response.raise_for_status()
    payload = response.json()
    result = payload.get("result") or {}
    data = result.get("structuredContent")
    if payload.get("error") or result.get("isError") or not isinstance(data, dict):
        raise RuntimeError("WeKnora 工具调用失败")
    return data


def list_datasets() -> list[dict]:
    ids = allowed_ids()
    rows = _call("list_knowledge_bases", {})["knowledge_bases"]
    return [{"id": row["id"], "name": row["name"], "description": row.get("description"),
             "capabilities": row.get("capabilities", [])}
            for row in rows if row["id"] in ids]


def retrieve_weknora(question: str, dataset_ids: list[str], top_k: int = 3) -> list[dict]:
    allowed = allowed_ids()
    ids = list(dict.fromkeys(i for i in dataset_ids if i in allowed))
    if not ids:
        raise ValueError("没有允许检索的知识库")
    limit = max(1, min(30, top_k))
    data = _call("search_knowledge", {"query": question, "knowledge_base_ids": ids,
                                      "mode": "hybrid", "limit": limit})
    return [r for r in data["results"] if r.get("knowledge_base_id") in ids
            and (r.get("content") or r.get("match_snippet"))][:limit]


def format_chunks(chunks: list[dict], max_chars: int = 4000) -> str:
    lines = []
    for n, row in enumerate(chunks, 1):
        title = row.get("knowledge_title") or row.get("knowledge_filename") or row.get("knowledge_id")
        content = row.get("content") or row.get("match_snippet") or ""
        lines.append(f"[{n}] 来源：{title or 'WeKnora'} · 片段 {row.get('chunk_index', n)}\n{content.strip()}")
    return "\n\n".join(lines)[:max_chars]
