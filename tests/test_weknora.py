import httpx
import pytest

from app import catalog, knowledge
from app.agent.analyst.tools.sql_tools import _kb_id_var
from app.connectors import weknora_client as wk
from app.tools.wiki_tools import make_wiki_tools


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("WEKNORA_MCP_URL", "https://example.invalid/mcp/test")
    monkeypatch.setenv("WEKNORA_MCP_TOKEN", "secret")
    monkeypatch.setenv("WEKNORA_KB_IDS", "allowed, other")
    calls = []

    def post(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer secret"
        params = kwargs["json"]["params"]
        calls.append(params)
        if params["name"] == "list_knowledge_bases":
            data = {"knowledge_bases": [{"id": i, "name": i} for i in ("allowed", "demo")]}
        else:
            data = {"results": [{"knowledge_base_id": i, "knowledge_title": "产品手册",
                                 "chunk_index": 8, "content": i}
                                for i in ("allowed", "other", "demo")]}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"result": {"structuredContent": data}})

    monkeypatch.setattr(wk.httpx, "post", post)
    return calls


def test_scope_on_both_request_and_response(endpoint):
    assert [kb["id"] for kb in wk.list_datasets()] == ["allowed"]
    catalog.create_kb("alias", "产品", "", "allowed")
    catalog.create_kb("blocked", "演示", "", "demo")
    catalog.create_employee({"id": "e", "name": "销售", "kbs": ["alias", "blocked"]})
    result = knowledge.search("产品", "e", None)
    assert "产品手册 · 片段 8" in result and "allowed" in result
    assert "demo" not in result and "other" not in result
    assert endpoint[-1] == {"name": "search_knowledge", "arguments": {
        "query": "产品", "knowledge_base_ids": ["allowed"], "limit": 3, "mode": "hybrid"}}


def test_unbound_removed_or_unmapped_never_search_all(endpoint):
    catalog.create_kb("legacy", "旧库")
    catalog.create_kb("alias", "产品", "", "allowed")
    catalog.create_employee({"id": "e", "name": "销售", "kbs": ["legacy", "alias"]})
    catalog.assign_employee("u", "e", granted_by="admin", overrides={"remove": {"kbs": ["alias"]}})
    assert "未绑定" in knowledge.search("产品", "e", "u")
    token = _kb_id_var.set("alias")
    try:
        assert "未授权" in make_wiki_tools("e", "u")["list_product_catalog"].invoke({})
    finally:
        _kb_id_var.reset(token)
    assert not endpoint


def test_outage_does_not_disclose_credentials(endpoint, monkeypatch, caplog):
    catalog.create_kb("alias", "产品", "", "allowed")
    catalog.create_employee({"id": "e", "name": "销售", "kbs": ["alias"]})

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("secret")

    monkeypatch.setattr(wk.httpx, "post", timeout)
    reply = knowledge.search("产品", "e", None)
    assert "暂不可用" in reply
    assert "secret" not in caplog.text + reply


def test_analyst_sources_match_user_bindings(endpoint):
    from app.agent.analyst.datasource.manager import list_all_data_sources

    catalog.create_kb("default", "默认", "", "allowed")
    catalog.create_kb("addon", "增配", "", "other")
    catalog.create_employee({"id": "xiaoshu", "name": "小数", "kbs": ["default"]})
    catalog.assign_employee("u", "xiaoshu", granted_by="admin", overrides={
        "remove": {"kbs": ["default"]}, "add": {"kbs": ["addon"]}})
    sources = list_all_data_sources(user_id="u")
    assert [s["id"] for s in sources if s["kind"] == "knowledge_base"] == ["kb:addon"]


def test_subagent_name_cannot_select_another_employee_kb(endpoint):
    import asyncio
    from app import compiler, runtime

    catalog.create_kb("alias", "产品", "", "allowed")
    catalog.create_employee({"id": "research", "name": "独立员工", "kbs": ["alias"]})
    catalog.create_employee({"id": "parent", "name": "主员工", "model": "dummy-model",
                             "subagents": [{"name": "research", "tools": ["kb_search"]}]})
    spec = runtime.build_spec(catalog.get_employee_config("parent"))
    child, = asyncio.run(compiler._assemble_subagents(spec, None))
    tool = next(t for t in child["tools"] if t.name == "kb_search")
    assert "未绑定" in tool.invoke({"query": "产品"})
    assert not endpoint
