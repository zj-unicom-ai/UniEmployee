"""Disposable Docker Desktop gateway and isolated 知应 service for the opt-in test."""

import ipaddress
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn
from app.connectors.uniconnect import gateway_password
from app.connectors.zhiying_bridge import create_app


@contextmanager
def gateway():
    password = gateway_password()
    secret = secrets.token_hex(32)
    image = "ghcr.io/ibm/mcp-context-forge:v1.1.3"

    hosts = subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "getent",
            image,
            "ahostsv4",
            "host.docker.internal",
        ],
        text=True,
    )
    ip = str(ipaddress.IPv4Address(hosts.split()[0]))
    env = dict(
        DEFAULT_USER_PASSWORD=gateway_password(),
        BASIC_AUTH_PASSWORD=gateway_password(),
        PLATFORM_ADMIN_PASSWORD=password,
        JWT_SECRET_KEY=secrets.token_hex(40),
        AUTH_ENCRYPTION_SECRET=secrets.token_hex(32),
        IDENTITY_PROPAGATION_ENABLED="true",
        IDENTITY_SIGN_CLAIMS="true",
        IDENTITY_CLAIMS_SECRET=secret,
        SSRF_ALLOW_PRIVATE_NETWORKS="false",
        SSRF_ALLOWED_NETWORKS=f'["{ip}/32"]',
        DATABASE_URL="sqlite:////tmp/test.db",
        HOST="0.0.0.0",
        PORT="4444",
        GUNICORN_WORKERS="1",
        ADMIN_REQUIRE_PASSWORD_CHANGE_ON_BOOTSTRAP="false",
    )
    cid = subprocess.check_output(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "-p",
            "127.0.0.1::4444",
            *[arg for name in env for arg in ("-e", name)],
            image,
        ],
        env={**os.environ, **env},
        text=True,
    ).strip()
    try:
        address = subprocess.check_output(
            ["docker", "port", cid, "4444/tcp"], text=True
        ).strip()
        url = "http://" + address
        with httpx.Client(base_url=url, timeout=20, trust_env=False) as c:
            for i in range(90):
                try:
                    if c.get("/health").is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("gateway startup failed")
            r = c.post(
                "/v1/auth/login",
                json={"email": "admin@example.com", "password": password},
            )
            r.raise_for_status()
            c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
            yield c, secret, ip
    finally:
        subprocess.run(["docker", "stop", "-t", "2", cid], stdout=subprocess.DEVNULL)


def create_users(c, server_id):
    def post(path, body):
        r = c.post(path, json=body)
        r.raise_for_status()
        return r.json()

    role = post(
        "/v1/rbac/roles",
        dict(
            name="ticket_reader",
            scope="global",
            permissions=[
                "servers.read",
                "servers.use",
                "tools.read",
                "tools.execute",
                "tokens.create",
            ],
        ),
    )
    tokens = {}
    for name in ["linxiao", "lisi"]:
        email = name + "@example.com"
        creds = dict(email=email, password=gateway_password())
        post(
            "/v1/auth/email/admin/users",
            dict(
                **creds, full_name=name, is_admin=False, password_change_required=False
            ),
        )
        post(
            "/v1/rbac/users/" + email + "/roles",
            dict(role_id=role["id"], scope="global"),
        )
        r = httpx.post(
            str(c.base_url).rstrip("/") + "/v1/auth/login", json=creds, trust_env=False
        )
        r.raise_for_status()
        token = httpx.post(
            str(c.base_url).rstrip("/") + "/v1/tokens",
            headers={"Authorization": "Bearer " + r.json()["access_token"]},
            json={
                "name": "desk-lab",
                "expires_in_days": 1,
                "scope": {
                    "server_id": server_id,
                    "permissions": [
                        "servers.read",
                        "servers.use",
                        "tools.read",
                        "tools.execute",
                    ],
                },
            },
            trust_env=False,
        )
        token.raise_for_status()
        tokens[name] = token.json()["access_token"]
    return tokens


@contextmanager
def desk():
    path = (
        Path(os.getenv("ZHIYING_DIR", Path.home() / "coding/kefu--demo")) / "server.js"
    )
    with subprocess.Popen(
        ["node", Path(__file__).with_name("desk.mjs"), path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={"PATH": os.environ["PATH"]},
    ) as p:
        try:
            init = json.loads(p.stdout.readline())
            base = "http://127.0.0.1:" + str(init["port"])
            bindings = {}
            sessions = {}
            for account in init["accounts"]:
                name = account["username"]
                if name not in ("linxiao", "lisi"):
                    continue
                with httpx.Client(base_url=base, trust_env=False) as client:
                    client.post("/api/login", json=account).raise_for_status()
                    key = (
                        client.post("/api/keys", json={"label": "lab", "days": 1})
                        .raise_for_status()
                        .json()
                    )
                    client.post(
                        "/api/tickets",
                        json=dict(
                            title="lab-" + name,
                            description="隔离测试",
                            department="信息技术部",
                            key=str(uuid.uuid4()),
                        ),
                    ).raise_for_status()
                    bindings[name + "@example.com"] = dict(
                        username=name, token=key["token"]
                    )
                    sessions[name] = (client.cookies, key["id"])

            def revoke(name):
                cookies, k = sessions[name]
                httpx.post(
                    base + f"/api/keys/{k}/revoke",
                    cookies=cookies,
                    json={},
                    trust_env=False,
                ).raise_for_status()

            yield base, bindings, revoke
        finally:
            p.terminate()


@contextmanager
def bridge(base, secret, bindings, audiences, *, managed=False, workflow=False):
    app = create_app(
        base,
        secret,
        bindings if managed else lambda: bindings,
        audiences,
        managed=managed,
        publish_rest=workflow,
        publish_workflow=workflow,
    )
    with serve(app) as port:
        yield port


@contextmanager
def serve(app, lifespan="auto"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                app, log_level="warning", access_log=False, lifespan=lifespan
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            thread.join(10)


def register(c, base, aud):
    def post(path, body):
        r = c.post("/v1/" + path, json=body)

        r.raise_for_status()
        return r.json()

    rest = post(
        "tools",
        dict(
            tool=dict(
                name="desk_rest",
                description="My tickets",
                url=base + "/tickets",
                integration_type="REST",
                request_type="GET",
                inputSchema={"type": "object", "properties": {}},
                annotations={"readOnlyHint": True, "destructiveHint": False},
                visibility="public",
            )
        ),
    )
    aud["rest"] = rest["id"]
    gw = post(
        "gateways",
        dict(
            name="desk",
            url=base + "/mcp",
            transport="STREAMABLEHTTP",
            visibility="public",
        ),
    )
    aud["mcp"] = gw["id"]
    tools = c.get("/v1/tools").raise_for_status().json()
    ids = [t["id"] for t in tools if t.get("gatewayId") == gw["id"]]
    assert len(ids) == 2
    vs = post(
        "servers",
        dict(
            server={"name": "tickets", "associated_tools": [rest["id"], *ids]},
            visibility="public",
        ),
    )
    return str(c.base_url).rstrip("/") + "/servers/" + vs["id"] + "/mcp"
