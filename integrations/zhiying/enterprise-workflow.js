import { randomUUID } from "node:crypto";
// 企业委托的工单操作。调用者必须先由 enterprise.js 校验签名及账号。
const departments = new Set([
    "信息技术部",
    "综合行政部",
    "财务部",
    "人力资源部",
    "综合客服",
]);
const statuses = ["待受理", "处理中", "待确认", "已办结"];
const groups = { 待处理: statuses.slice(0, 2), 未办结: statuses.slice(0, 3) };
const text = (v, n) =>
    typeof v === "string" && v.trim().length > 0 && v.trim().length <= n;
const uuid = (v) =>
    typeof v === "string" &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(
        v,
    );
const positive = (v) => Number.isSafeInteger(v) && v > 0;

export function installTicketWorkflow(app, db, authorize, tenants) {
    const deny = (res) => res.status(403).json({ error: "无权执行此工单操作" });
    const bad = (res) => res.status(400).json({ error: "工单参数无效" });
    const unpack = ({ history, request_key, ...row }) => {
        const owner = db
            .prepare("SELECT name,department FROM users WHERE id=?")
            .get(row.owner_id);
        return {
            ...row,
            owner: owner?.name || row.owner,
            ownerDepartment: owner?.department,
            history:
                typeof history === "string" ? JSON.parse(history) : history,
        };
    };
    app.post("/api/enterprise/consult", async (req, res) => {
        const u = authorize(req, "consult"),
            p = u?.payload;
        if (!u) return deny(res);
        if (!p || !text(p.question, 2000) || !app.locals.enterpriseConsult)
            return bad(res);
        const result = await app.locals.enterpriseConsult(p.question.trim());
        res.json({ ...result, draft: { ...result.draft, key: randomUUID() } });
    });
    app.post("/api/enterprise/submit", (req, res) => {
        const u = authorize(req, "submit"),
            p = u?.payload;
        if (!u) return deny(res);
        if (
            !p ||
            !uuid(p.key) ||
            !text(p.title, 100) ||
            !text(p.description, 2000) ||
            !departments.has(p.department)
        )
            return bad(res);
        const title = p.title.trim(),
            description = p.description.trim(),
            now = Date.now();
        db.exec("BEGIN IMMEDIATE");
        try {
            const old = db
                .prepare(
                    "SELECT * FROM tickets WHERE owner=? AND request_key=?",
                )
                .get(u.username, p.key);
            if (
                old &&
                (old.owner_id !== u.id ||
                    old.title !== title ||
                    old.description !== description ||
                    old.department !== p.department)
            ) {
                db.exec("ROLLBACK");
                return res
                    .status(409)
                    .json({ error: "提交内容已变更，请核对后重新确认" });
            }
            if (old) {
                db.exec("COMMIT");
                return res.json(unpack(old));
            }
            const history = JSON.stringify([
                {
                    actor: u.name,
                    uid: u.id,
                    label: "提交工单",
                    note: "",
                    time: now,
                },
            ]);
            const id = db
                .prepare(
                    "INSERT INTO tickets(owner,request_key,title,description,department,status,updated,history,owner_id) VALUES(?,?,?,?,?,?,?,?,?)",
                )
                .run(
                    u.username,
                    p.key,
                    title,
                    description,
                    p.department,
                    "待受理",
                    now,
                    history,
                    u.id,
                ).lastInsertRowid;
            const row = db.prepare("SELECT * FROM tickets WHERE id=?").get(id);
            db.exec("COMMIT");
            res.status(201).json(unpack(row));
        } catch (e) {
            db.exec("ROLLBACK");
            throw e;
        }
    });
    app.post("/api/enterprise/review", (req, res) => {
        const u = authorize(req, "review"),
            p = u?.payload;
        if (!u) return deny(res);
        if (
            !p ||
            !positive(p.id) ||
            !positive(p.version) ||
            !["close", "reopen"].includes(p.action) ||
            (p.note !== undefined &&
                (typeof p.note !== "string" || p.note.trim().length > 2000)) ||
            (p.action === "reopen" && !text(p.note, 2000))
        )
            return bad(res);
        const row = db
            .prepare("SELECT * FROM tickets WHERE id=? AND owner_id=?")
            .get(p.id, u.id);
        if (!row) return res.sendStatus(404);
        const history = JSON.parse(row.history);
        if (row.status !== "待确认" || history.length !== p.version)
            return res
                .status(409)
                .json({ error: "工单状态已更新，请重新查询" });
        const now = Date.now(),
            status = p.action === "close" ? "已办结" : "处理中";
        history.push({
            actor: u.name,
            uid: u.id,
            label: p.action === "close" ? "确认解决" : "退回继续处理",
            note: (p.note || "").trim(),
            time: now,
        });
        const changed = db
            .prepare(
                "UPDATE tickets SET status=?,updated=?,history=? WHERE id=? AND owner_id=? AND history=?",
            )
            .run(
                status,
                now,
                JSON.stringify(history),
                row.id,
                u.id,
                row.history,
            );
        if (!changed.changes)
            return res
                .status(409)
                .json({ error: "工单状态已更新，请重新查询" });
        res.json(unpack({ ...row, status, updated: now, history }));
    });
    app.post("/api/enterprise/system-tickets", (req, res) => {
        const u = authorize(req, "system"),
            p = u?.payload || {};
        if (!u || u.role !== "admin") return deny(res);
        const { id, status, department, page } = p;
        if (
            (id !== undefined &&
                (!positive(id) ||
                    status !== undefined ||
                    department !== undefined ||
                    page !== undefined)) ||
            (status !== undefined &&
                ![...statuses, ...Object.keys(groups)].includes(status)) ||
            (department !== undefined && !departments.has(department)) ||
            (page !== undefined && (!positive(page) || page > 1000000))
        )
            return bad(res);
        const clauses = [],
            params = [];
        if (tenants.size > 1) {
            clauses.push(
                "EXISTS (SELECT 1 FROM enterprise_account_tenants e WHERE e.account_id=t.owner_id AND e.tenant=?)",
            );
            params.push(u.tenant);
        } else {
            clauses.push(
                "NOT EXISTS (SELECT 1 FROM enterprise_account_tenants e WHERE e.account_id=t.owner_id AND e.tenant<>?)",
            );
            params.push(u.tenant);
        }
        const where = () =>
            clauses.length ? " WHERE " + clauses.join(" AND ") : "";
        if (id !== undefined) {
            clauses.push("t.id=?");
            params.push(id);
            const row = db
                .prepare("SELECT t.* FROM tickets t" + where())
                .get(...params);
            return row
                ? res.json({
                      scope: "全平台人工队列",
                      ticket: unpack(row),
                  })
                : res.sendStatus(404);
        }
        const selected = groups[status] || (status ? [status] : statuses);
        clauses.push("t.status IN (" + selected.map(() => "?").join(",") + ")");
        params.push(...selected);
        if (department) {
            clauses.push("t.department=?");
            params.push(department);
        }
        const rows = db
            .prepare(
                "SELECT t.department,t.status,COUNT(*) AS count FROM tickets t" +
                    where() +
                    " GROUP BY t.department,t.status ORDER BY t.department",
            )
            .all(...params);
        const counts = () =>
            Object.fromEntries(
                [...statuses, ...Object.keys(groups), "总计"].map((s) => [
                    s,
                    0,
                ]),
            );
        const summary = counts(),
            byDepartment = {};
        for (const r of rows) {
            const bucket = (byDepartment[r.department] ||= counts());
            for (const b of [summary, bucket]) {
                b[r.status] += r.count;
                b.总计 += r.count;
                for (const [name, states] of Object.entries(groups))
                    if (states.includes(r.status)) b[name] += r.count;
            }
        }
        const result = {
            scope: "全平台人工队列",
            filters: { status, department },
            summary,
            byDepartment,
        };
        if (page !== undefined)
            Object.assign(result, {
                page,
                pages: Math.ceil(summary.总计 / 20),
                items: db
                    .prepare(
                        "SELECT t.id,t.title,t.status,t.department,t.updated FROM tickets t" +
                            where() +
                            " ORDER BY t.updated DESC,t.id DESC LIMIT 20 OFFSET ?",
                    )
                    .all(...params, (page - 1) * 20),
            });
        res.json(result);
    });
}
