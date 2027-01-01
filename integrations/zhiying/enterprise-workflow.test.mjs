import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { createHmac, randomUUID } from "node:crypto";
import { installEnterpriseRoutes } from "./enterprise.js";

test("企业工单流程校验身份、幂等提交、本人验收和管理员查询", async () => {
    const db = new DatabaseSync(":memory:");
    db.exec(`CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,name TEXT,department TEXT,enabled INTEGER,role TEXT);
    CREATE TABLE tickets(id INTEGER PRIMARY KEY,owner TEXT,request_key TEXT,title TEXT,description TEXT,department TEXT,status TEXT,updated INTEGER,history TEXT,owner_id INTEGER,UNIQUE(owner,request_key));
    INSERT INTO users VALUES(1,'alice','甲','信息技术部',1,'employee'),(2,'admin','管','综合客服',1,'admin'),(3,'bob','乙','财务部',1,'employee');`);
    const routes = new Map(),
        app = {
            locals: {
                enterpriseConsult: async (q) => ({
                    action: "draft",
                    draft: { title: q, description: q, department: "综合客服" },
                }),
            },
        };
    for (const method of ["get", "post", "delete"])
        app[method] = (path, ...handlers) =>
            routes.set(method + " " + path, handlers[0]);
    const secret = "s".repeat(64);
    const { tenants } = installEnterpriseRoutes(app, db, {
        ZHIYING_DELEGATION_SECRET: secret,
        ZHIYING_DELEGATION_TENANTS: "default",
        ZHIYING_TICKET_WORKFLOW: "1",
    });
    db.exec(
        "INSERT INTO enterprise_identities VALUES('default','issuer','platform_user_id','a',1),('default','issuer','platform_user_id','b',2),('default','issuer','platform_user_id','c',3)",
    );
    async function call(route, purpose, who, id, payload, tokenOverride) {
        const now = Math.floor(Date.now() / 1000),
            enc = (v) => Buffer.from(JSON.stringify(v)).toString("base64url");
        const identity = {
            tenant: "default",
            issuer: "issuer",
            kind: "platform_user_id",
            value: who,
        };
        const data =
            enc({ alg: "HS256", typ: "JWT" }) +
            "." +
            enc({
                iss: "uniemployee",
                aud: "zhiying-enterprise",
                iat: now,
                exp: now + 30,
                jti: randomUUID().replaceAll("-", ""),
                purpose,
                tenant: "default",
                identity,
                account_id: String(id),
                payload,
            });
        const token =
            tokenOverride ||
            data +
                "." +
                createHmac("sha256", secret).update(data).digest("base64url");
        let status = 200,
            value;
        const res = {
            status(n) {
                status = n;
                return this;
            },
            sendStatus(n) {
                status = n;
                return this;
            },
            json(x) {
                value = x;
                return this;
            },
        };
        await routes.get("post /api/enterprise/" + route)(
            { get: () => "Bearer " + token },
            res,
        );
        return { status, value };
    }
    const draft = await call("consult", "consult", "a", 1, {
        question: "电脑故障",
    });
    assert.equal(draft.value.action, "draft");
    const p = {
        key: draft.value.draft.key,
        title: "电脑故障",
        description: "无法开机",
        department: "信息技术部",
    };
    assert.equal((await call("submit", "submit", "a", 2, p)).status, 403);
    const created = await call("submit", "submit", "a", 1, p);
    assert.equal(created.status, 201);
    const id = created.value.id;
    assert.equal((await call("submit", "submit", "a", 1, p)).value.id, id);
    assert.equal(
        (await call("submit", "submit", "a", 1, { ...p, title: "改动" }))
            .status,
        409,
    );
    assert.equal(
        (
            await call("review", "review", "a", 1, {
                id,
                version: 1,
                action: "close",
            })
        ).status,
        409,
    );
    db.prepare("UPDATE tickets SET status='待确认' WHERE id=?").run(id);
    assert.equal(
        (
            await call("review", "review", "c", 3, {
                id,
                version: 1,
                action: "close",
            })
        ).status,
        404,
    );
    assert.equal(
        (
            await call("review", "review", "a", 1, {
                id,
                version: 1,
                action: "reopen",
            })
        ).status,
        400,
    );
    assert.equal(
        (
            await call("review", "review", "a", 1, {
                id,
                version: 1,
                action: "close",
            })
        ).value.status,
        "已办结",
    );
    assert.equal(
        (await call("system-tickets", "system", "a", 1, {})).status,
        403,
    );
    assert.equal(
        (await call("system-tickets", "system", "b", 2, {})).value.summary.总计,
        1,
    );
    assert.equal(
        (await call("system-tickets", "system", "b", 2, { id })).value.ticket
            .id,
        id,
    );
    const page = (
        await call("system-tickets", "system", "b", 2, {
            status: "已办结",
            department: "信息技术部",
            page: 1,
        })
    ).value;
    assert.equal(page.pages, 1);
    assert.equal(page.items[0].id, id);
    db.exec(`INSERT INTO enterprise_account_tenants VALUES(3,'other');
        INSERT INTO tickets(owner,request_key,title,description,department,status,updated,history,owner_id)
        VALUES('bob','other','其他租户','描述','财务部','待受理',1,'[]',3);`);
    assert.equal(
        (await call("system-tickets", "system", "b", 2, {})).value.summary.总计,
        1,
    );
    tenants.add("other");
    db.exec(
        "INSERT INTO enterprise_account_tenants VALUES(1,'default'),(2,'default')",
    );
    assert.equal(
        (await call("system-tickets", "system", "b", 2, {})).value.summary.总计,
        1,
    );
    assert.equal(
        (await call("system-tickets", "system", "b", 2, { id: id + 1 })).status,
        404,
    );
    assert.equal(
        (await call("submit", "submit", "a", 1, p, "invalid")).status,
        403,
    );
    db.close();
});
