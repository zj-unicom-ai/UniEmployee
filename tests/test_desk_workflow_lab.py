"""隔离的真实知应、UniConnect 和平台审批联调。"""
import asyncio
import json
import os
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet

from app import approvals, catalog
from app.connectors import enterprise, mcp_runtime, uniconnect


@pytest.mark.slow
@pytest.mark.skipif(os.getenv("UE_ENTERPRISE_LAB") != "1", reason="需要隔离 Docker 和知应源码")
def test_workflow_via_shared_gateway(monkeypatch, tmp_path):
    from scripts.uniconnect.lab import bridge, gateway

    desk = Path(os.getenv("ZHIYING_DIR", Path.home() / "coding/kefu--demo"))
    secret = secrets.token_hex(32)
    directory_secret = secrets.token_hex(32)
    for key, value in {
        "ZHIYING_DELEGATION_SECRET": secret,
        "ZHIYING_DIRECTORY_SECRET": directory_secret,
        "ZHIYING_DELEGATION_TENANTS": "default",
        "ZHIYING_IDENTITY_KIND": "platform_user_id",
        "ZHIYING_PLATFORM_ISSUER": "urn:uniemployee:workflow-lab",
        "ZHIYING_TICKET_WORKFLOW": "1",
        "ZHIYING_AUTO_MOBILE": "0",
        "CONNECTOR_OAUTH_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    }.items():
        monkeypatch.setenv(key, value)

    def unpack(raw):
        if isinstance(raw, list):
            return json.loads(raw[0]["text"])
        return json.loads(raw) if isinstance(raw, str) else raw

    async def denied(tool, args):
        try:
            raw = await tool.ainvoke(args)
        except Exception:
            return
        assert "error" in str(raw).lower() or "拒绝" in str(raw) or "授权" in str(raw) or "审批" in str(raw), str(raw)

    with subprocess.Popen(
        ["node", "scripts/uniconnect/desk.mjs", str(desk / "server.js")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ),
    ) as process:
        try:
            init = json.loads(process.stdout.readline())
            base = "http://127.0.0.1:" + str(init["port"])
            monkeypatch.setenv("ZHIYING_URL", base)
            accounts = {a["username"]: a for a in init["accounts"]}
            with httpx.Client(base_url=base, trust_env=False) as desk_admin:
                desk_admin.post("/api/login", json=accounts["admin"]).raise_for_status()
                users = desk_admin.get("/api/users").raise_for_status().json()
                desk_ids = {u["username"]: u["id"] for u in users}
                with gateway() as (admin, claims_secret, ip):
                    role = admin.post("/v1/rbac/roles", json={
                        "name": "workflow_reader", "scope": "global",
                        "permissions": uniconnect.PERMISSIONS,
                    }).raise_for_status().json()
                    session = tmp_path / "session"
                    session.touch(mode=0o600)
                    session.write_text(admin.headers["Authorization"].split()[1])
                    monkeypatch.setenv("UNICONNECT_SESSION_FILE", str(session))
                    monkeypatch.setenv("UNICONNECT_READER_ROLE_ID", role["id"])
                    monkeypatch.setenv("UNICONNECT_BASE_URL", str(admin.base_url).rstrip("/"))
                    monkeypatch.setenv("IDENTITY_CLAIMS_SECRET", claims_secret)
                    audiences = {}
                    with bridge(base, claims_secret, uniconnect.lookup, audiences,
                                managed=True, workflow=True) as port:
                        gw = admin.post("/v1/gateways", json={
                            "name": "desk", "url": f"http://{ip}:{port}/mcp",
                            "transport": "STREAMABLEHTTP", "visibility": "public",
                        }).raise_for_status().json()
                        audiences["mcp"] = gw["id"]
                        tools = [t["id"] for t in admin.get("/v1/tools").raise_for_status().json()
                                 if t.get("gatewayId") == gw["id"]]
                        assert len(tools) == 8
                        virtual = admin.post("/v1/servers", json={"server": {
                            "name": "tickets", "associated_tools": tools,
                        }, "visibility": "public"}).raise_for_status().json()
                        endpoint = str(admin.base_url).rstrip("/") + "/servers/" + virtual["id"] + "/mcp"
                        monkeypatch.setenv("UNICONNECT_ZHIYING_MCP_URL", endpoint)
                        catalog.create_connector("desk", "知应", config={
                            "transport": "http", "url": endpoint, "auth_type": uniconnect.ENTERPRISE,
                            "tool_policy": {"mode": "desk_workflow"},
                        })
                        a = catalog.users.create_user("alice", "unused", user_id="alice")
                        b = catalog.users.create_user("bob", "unused", user_id="bob")
                        m = catalog.users.create_user("manager", "unused", role="admin", user_id="manager")
                        catalog.replace_connector_user_assignments("desk", "default", [a, b, m])

                        async def run():
                            for user, name in [(a, "linxiao"), (b, "lisi"), (m, "admin")]:
                                await enterprise.directory("default", "create", user, desk_ids[name])
                                await enterprise.ensure(("desk", user, "default"))

                            async def tools_for(user):
                                _, ts, policy = await mcp_runtime.connector_tools(
                                    "desk", user, "default", managed=True)
                                return {t.name: t for t in mcp_runtime.visible_tools(ts, policy)}

                            alice, bob, manager = [await tools_for(u) for u in (a, b, m)]
                            assert set(alice) == mcp_runtime.DESK_WORKFLOW_TOOLS
                            draft = unpack(await alice["desk-consult-service-desk"].ainvoke(
                                {"question": "802会议室投影仪无法开机"}))
                            assert draft["action"] == "draft"
                            args = dict(confirmed=True, key=draft["draft"]["key"],
                                        title="隔离测试投影仪", description="无法开机", department="综合行政部")
                            await denied(alice["desk-submit-service-ticket"], args)
                            ap = approvals.create("test", "desk-reader", "desk-submit-service-ticket",
                                                  args, user_id=a, tenant_id="default")
                            approvals.decide(ap["approval_id"], "approve", "default", decided_by=a)
                            created = unpack(await alice["desk-submit-service-ticket"].ainvoke(args))
                            ticket = created["id"]
                            assert created["status"] == "待受理"
                            rows = unpack(await alice["desk-list-service-tickets"].ainvoke({}))
                            assert any(row["id"] == ticket for row in rows)
                            assert not any(row["id"] == ticket for row in
                                           unpack(await bob["desk-list-service-tickets"].ainvoke({})))
                            await denied(bob["desk-get-service-ticket"], {"id": ticket})
                            await denied(alice["desk-query-system-tickets"], {})
                            summary = unpack(await manager["desk-query-system-tickets"].ainvoke({"id": ticket}))
                            assert summary["ticket"]["id"] == ticket
                            for action, note, version in [("accept", "", 1), ("resolve", "已修复", 2)]:
                                desk_admin.post(f"/api/tickets/{ticket}/actions", json={
                                    "action": action, "note": note, "version": version,
                                }).raise_for_status()
                            detail = unpack(await alice["desk-get-service-ticket"].ainvoke({"id": ticket}))
                            assert detail["status"] == "待确认" and detail["version"] == 3
                            review = dict(confirmed=True, id=ticket, version=detail["version"],
                                          action="close", note="")
                            ap = approvals.create("test", "desk-reader", "desk-review-service-ticket",
                                                  review, user_id=a, tenant_id="default")
                            approvals.decide(ap["approval_id"], "approve", "default", decided_by=a)
                            closed = unpack(await alice["desk-review-service-ticket"].ainvoke(review))
                            assert closed["status"] == "已办结"

                        asyncio.run(run())
        finally:
            process.terminate()
