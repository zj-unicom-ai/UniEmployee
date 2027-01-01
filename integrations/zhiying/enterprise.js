// 知应企业身份委托。工单工作流按账号角色及显式开关授权。
import { installTicketWorkflow } from "./enterprise-workflow.js";
import { randomInt, randomUUID, createHmac, timingSafeEqual } from "node:crypto";

const issuer = "uniemployee";
const audience = "zhiying-enterprise";
const kinds = new Set(["employee_number", "phone_number", "platform_user_id"]);
const validText = (v, max) =>
  typeof v === "string" && v.length > 0 && v.length <= max && !/[\x00-\x1f\x7f]/.test(v);

function validIdentity(x, tenants) {
  if (!x || !tenants.has(x.tenant) || !validText(x.issuer, 200) || !kinds.has(x.kind))
    return false;
  const patterns = {
    employee_number: /^[A-Za-z0-9._-]{1,80}$/,
    phone_number: /^\+[1-9][0-9]{7,14}$/,
    platform_user_id: /^[A-Za-z0-9_-]{1,100}$/,
  };
  return typeof x.value === "string" && patterns[x.kind].test(x.value);
}

// 单租户服务默认归属唯一租户。多租户服务要求知应管理员登记账号归属。
function belongsToTenant(db, tenants, accountId, tenant) {
  if (!tenants.has(tenant)) return false;
  const row = db.prepare("SELECT tenant FROM enterprise_account_tenants WHERE account_id=?").get(accountId);
  return row ? row.tenant === tenant : tenants.size === 1;
}

export function installEnterpriseRoutes(app, db, env = process.env) {
  db.exec(`
    CREATE TABLE IF NOT EXISTS enterprise_identities(
      tenant TEXT NOT NULL, issuer TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL,
      account_id INTEGER NOT NULL REFERENCES users(id),
      PRIMARY KEY(tenant,issuer,kind,value),
      UNIQUE(tenant,issuer,kind,account_id));
    CREATE TABLE IF NOT EXISTS enterprise_account_tenants(
      account_id INTEGER PRIMARY KEY REFERENCES users(id), tenant TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS verified_mobiles(
      account_id INTEGER PRIMARY KEY REFERENCES users(id), phone TEXT NOT NULL UNIQUE, revision TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS mobile_pins(
      tenant TEXT, issuer TEXT, value TEXT, account_id INTEGER, platform_rev TEXT, desk_rev TEXT,
      PRIMARY KEY(tenant,issuer,value), UNIQUE(account_id));
    CREATE TRIGGER IF NOT EXISTS mobile_unlink AFTER DELETE ON enterprise_identities
      WHEN OLD.kind='platform_user_id' BEGIN
        UPDATE mobile_pins SET platform_rev=NULL WHERE tenant=OLD.tenant AND issuer=OLD.issuer AND value=OLD.value;
      END;
    CREATE TABLE IF NOT EXISTS enterprise_nonces(
      jti TEXT PRIMARY KEY, expires INTEGER NOT NULL);
  `);
  const tenants = new Set((env.ZHIYING_DELEGATION_TENANTS || "").split(",").map(s => s.trim()).filter(Boolean));
  const secret = env.ZHIYING_DELEGATION_SECRET || "";
  const consume = db.prepare("INSERT OR IGNORE INTO enterprise_nonces(jti,expires) VALUES(?,?)");
  const prune = db.prepare("DELETE FROM enterprise_nonces WHERE expires<=?");

  function verify(req, purpose, directory = false) {
    const key = directory ? env.ZHIYING_DIRECTORY_SECRET || "" : secret;
    const aud = directory ? "zhiying-directory" : audience;
    if (Buffer.byteLength(key) < 32 || !tenants.size ||
        (directory && key === secret)) return null;
    try {
      const token = req.get("Authorization")?.match(/^Bearer ([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)$/)?.[1];
      if (!token || token.length > 16384) return null;
      const [head, body, sig] = token.split(".");
      const header = JSON.parse(Buffer.from(head, "base64url").toString());
      if (header.alg !== "HS256" || header.typ !== "JWT") return null;
      const expected = createHmac("sha256", key).update(head + "." + body).digest();
      const provided = Buffer.from(sig, "base64url");
      if (provided.toString("base64url") !== sig || provided.length !== expected.length ||
          !timingSafeEqual(expected, provided)) return null;
      const c = JSON.parse(Buffer.from(body, "base64url").toString());
      const now = Math.floor(Date.now() / 1000);
      if (c.iss !== issuer || c.aud !== aud || c.purpose !== purpose ||
          !Number.isInteger(c.iat) || !Number.isInteger(c.exp) ||
          c.iat > now + 5 || c.exp <= now || c.exp <= c.iat || c.exp - c.iat > 30 ||
          typeof c.jti !== "string" || !/^[a-f0-9]{32}$/.test(c.jti) ||
          !tenants.has(c.tenant)) return null;
      if (purpose !== "directory:list" &&
          (!validIdentity(c.identity, tenants) || c.identity.tenant !== c.tenant)) return null;
      prune.run(now);
      if (!consume.run(c.jti, c.exp).changes) return null;
      return c;
    } catch {
      return null;
    }
  }

  function authorize(req, purpose) {
    const c = verify(req, purpose);
    if (!c || (purpose !== "resolve" && !/^[1-9][0-9]*$/.test(c.account_id || ""))) return null;
    const i = c.identity;
    if (i.kind === "platform_user_id") {
      const keys = [i.tenant,i.issuer,i.value];
      const pin = db.prepare("SELECT * FROM mobile_pins WHERE tenant=? AND issuer=? AND value=?").get(...keys);
      const mapped = db.prepare("SELECT account_id FROM enterprise_identities WHERE tenant=? AND issuer=? AND kind='platform_user_id' AND value=?").get(...keys);
      if (pin || !mapped) {
        if (env.ZHIYING_AUTO_MOBILE !== "1" || i.issuer !== env.ZHIYING_PLATFORM_ISSUER ||
            !/^\+[1-9][0-9]{7,14}$/.test(i.mobile) || !/^(?:confirmed:)?[a-f0-9]{32}$/.test(i.revision)) return null;
        const match = db.prepare(`SELECT m.account_id,m.revision FROM verified_mobiles m JOIN users u
          ON u.id=m.account_id WHERE m.phone=? AND u.enabled=1 AND u.role='employee'`).get(i.mobile);
        if (!match || !belongsToTenant(db, tenants, match.account_id, i.tenant)) return null;
        // 只有管理员 /api/users 写入 pending: + 32 字节 base64url。
        // 自助验证直接写 UUID。委托不修改知应本地登录验证状态。
        const trustedRegistration = env.ZHIYING_TRUST_ADMIN_MOBILE === "1" &&
          /^pending:[A-Za-z0-9_-]{43}$/.test(match.revision);
        if (/^pending:/i.test(match.revision) && !trustedRegistration) return null;
        if (pin) {
          if (!mapped || !pin.platform_rev || mapped.account_id!==pin.account_id ||
              pin.account_id!==match.account_id) return null;
          // 仅允许同一对账号在管理员预登记、本人重新验证后更新版本。
          if (pin.platform_rev!==i.revision || pin.desk_rev!==match.revision) {
            if (purpose!=="resolve" ||
                (pin.platform_rev!==i.revision && !i.revision.startsWith("confirmed:")) ||
                (pin.desk_rev!==match.revision && !trustedRegistration && !match.revision.startsWith("confirmed:"))) return null;
            db.prepare("UPDATE mobile_pins SET platform_rev=?, desk_rev=? WHERE tenant=? AND issuer=? AND value=?")
              .run(i.revision, match.revision, ...keys);
          }
        } else {
          if (purpose!=="resolve") return null;
          db.exec("BEGIN IMMEDIATE");
          try {
            db.prepare("INSERT INTO mobile_pins VALUES(?,?,?,?,?,?)").run(...keys,match.account_id,i.revision,match.revision);
            db.prepare("INSERT INTO enterprise_identities(tenant,issuer,kind,value,account_id) VALUES(?,?,'platform_user_id',?,?)")
              .run(...keys,match.account_id);
            db.exec("COMMIT");
          } catch {
            db.exec("ROLLBACK");
            return null;
          }
        }
      }
    }
    const account = db.prepare(`SELECT u.id,u.username,u.name,u.department,u.enabled,u.role
      FROM enterprise_identities i JOIN users u ON u.id=i.account_id
      WHERE i.tenant=? AND i.issuer=? AND i.kind=? AND i.value=?`)
      .get(i.tenant, i.issuer, i.kind, i.value);
    return account?.enabled && belongsToTenant(db, tenants, account.id, i.tenant) &&
      (purpose === "resolve" || String(account.id) === c.account_id)
      ? {...account, payload:c.payload, tenant:i.tenant} : null;
  }

  const denied = res => res.status(403).json({ error: "企业身份未获授权" });
  app.get("/api/enterprise/directory", (req, res) => {
    const c = verify(req, "directory:list", true);
    if (!c) return denied(res);
    res.json(db.prepare(`SELECT i.*,u.username,u.name FROM enterprise_identities i
      JOIN users u ON u.id=i.account_id WHERE i.tenant=? ORDER BY i.issuer,i.kind,i.value`).all(c.tenant));
  });
  app.post("/api/enterprise/directory", (req, res) => {
    const c = verify(req, "directory:create", true);
    if (!c) return denied(res);
    if (!/^[1-9][0-9]*$/.test(c.account_id || "") || !Number.isSafeInteger(Number(c.account_id)))
      return res.status(400).json({ error: "知应账号编号无效" });
    if (!db.prepare("SELECT id FROM users WHERE id=? AND enabled=1").get(c.account_id))
      return res.status(404).json({ error: "知应账号不存在或已停用" });
    const i = c.identity;
    if (!belongsToTenant(db, tenants, c.account_id, c.tenant)) return denied(res);
    const result = db.prepare(`INSERT OR IGNORE INTO enterprise_identities
      (tenant,issuer,kind,value,account_id) VALUES(?,?,?,?,?)`)
      .run(i.tenant, i.issuer, i.kind, i.value, c.account_id);
    if (!result.changes) return res.status(409).json({ error: "映射已存在，请先删除旧映射" });
    res.status(201).json({ ok: true });
  });
  app.delete("/api/enterprise/directory", (req, res) => {
    const c = verify(req, "directory:delete", true);
    if (!c) return denied(res);
    const i = c.identity;
    const result = db.prepare("DELETE FROM enterprise_identities WHERE tenant=? AND issuer=? AND kind=? AND value=?")
      .run(i.tenant, i.issuer, i.kind, i.value);
    res.json({ removed: Boolean(result.changes) });
  });
  app.get("/api/enterprise/resolve", (req, res) => {
    const u = authorize(req, "resolve");
    if (!u) return denied(res);
    res.json({ id: String(u.id), username: u.username, name: u.name, department: u.department });
  });
  app.get("/api/enterprise/tickets", (req, res) => {
    const u = authorize(req, "tickets");
    if (!u) return denied(res);
    const rows = db.prepare(
      "SELECT id,title,status,department,updated FROM tickets WHERE owner_id=? ORDER BY updated DESC,id DESC",
    ).all(u.id);
    res.json(rows);
  });
  app.get("/api/enterprise/tickets/:id", (req, res) => {
    const u = authorize(req, "ticket");
    if (!u) return denied(res);
    if (!/^[1-9][0-9]{0,14}$/.test(req.params.id)) return res.sendStatus(404);
    const row = db.prepare(
      "SELECT id,title,status,department,updated,description,history FROM tickets WHERE id=? AND owner_id=?",
    ).get(req.params.id, u.id);
    if (!row) return res.sendStatus(404);
    const history = JSON.parse(row.history);
    res.json({ ...row, history, version: history.length });
  });
  if (env.ZHIYING_TICKET_WORKFLOW === "1") installTicketWorkflow(app, db, authorize, tenants);
  return { tenants, env };
}

export function installEnterpriseDirectory(app, db, { tenants, env }) {
  installMobile(app, db, env);
  const admin = (req, res, next) =>
    !req.personal && req.user?.role === "admin" ? next() :
      res.status(403).json({ error: "需要登录管理员账号" });
  app.get("/api/enterprise-accounts", admin, (_req, res) => {
    res.json(db.prepare("SELECT * FROM enterprise_account_tenants ORDER BY tenant,account_id").all());
  });
  app.post("/api/enterprise-accounts", admin, (req, res) => {
    const { account_id, tenant } = req.body || {};
    if (!Number.isSafeInteger(account_id) || account_id < 1 || !tenants.has(tenant))
      return res.status(400).json({ error: "账号或租户无效" });
    if (!db.prepare("SELECT id FROM users WHERE id=? AND enabled=1").get(account_id))
      return res.status(404).json({ error: "知应账号不存在或已停用" });
    const result = db.prepare("INSERT OR IGNORE INTO enterprise_account_tenants(account_id,tenant) VALUES(?,?)")
      .run(account_id, tenant);
    if (!result.changes) return res.status(409).json({ error: "账号已登记租户" });
    res.status(201).json({ ok: true });
  });
  app.delete("/api/enterprise-accounts", admin, (req, res) => {
    const { account_id, tenant } = req.body || {};
    if (!Number.isSafeInteger(account_id) || account_id < 1 || !tenants.has(tenant))
      return res.status(400).json({ error: "账号或租户无效" });
    db.exec("BEGIN");
    try {
      const result = db.prepare("DELETE FROM enterprise_account_tenants WHERE account_id=? AND tenant=?")
        .run(account_id, tenant);
      if (result.changes)
        db.prepare("DELETE FROM enterprise_identities WHERE account_id=? AND tenant=?").run(account_id, tenant);
      db.exec("COMMIT");
      res.json({ removed: Boolean(result.changes) });
    } catch (e) {
      db.exec("ROLLBACK");
      throw e;
    }
  });
  app.get("/api/enterprise-directory", admin, (_req, res) => {
    res.json(db.prepare("SELECT * FROM enterprise_identities ORDER BY tenant,issuer,kind,value").all());
  });
  app.post("/api/enterprise-directory", admin, (req, res) => {
    const x = req.body;
    if (!validIdentity(x, tenants) || !Number.isSafeInteger(x.account_id) || x.account_id < 1)
      return res.status(400).json({ error: "身份映射格式无效或租户未启用" });
    if (!db.prepare("SELECT id FROM users WHERE id=? AND enabled=1").get(x.account_id))
      return res.status(404).json({ error: "知应账号不存在或已停用" });
    if (!belongsToTenant(db, tenants, x.account_id, x.tenant))
      return res.status(403).json({ error: "知应账号不属于该租户" });
    const result = db.prepare(
      "INSERT OR IGNORE INTO enterprise_identities(tenant,issuer,kind,value,account_id) VALUES(?,?,?,?,?)",
    ).run(x.tenant, x.issuer, x.kind, x.value, x.account_id);
    if (!result.changes) return res.status(409).json({ error: "映射已存在，请先删除旧映射" });
    res.status(201).json({ ok: true });
  });
  app.delete("/api/enterprise-directory", admin, (req, res) => {
    const x = req.body;
    if (!validIdentity(x, tenants)) return res.status(400).json({ error: "身份映射格式无效" });
    const result = db.prepare(
      "DELETE FROM enterprise_identities WHERE tenant=? AND issuer=? AND kind=? AND value=?",
    ).run(x.tenant, x.issuer, x.kind, x.value);
    res.json({ removed: Boolean(result.changes) });
  });
}

function installMobile(app, db, env) {
  const pending = new Map(), sent = new Map();
  app.locals ??= {};
  app.locals.clearMobileChallenge = uid => { pending.delete(uid); pending.delete("login:"+uid); };
  const testMode = req => env.APP_ENV==="development" && env.LOCAL_SMS_TEST==="1" &&
    env.NODE_ENV!=="production" && !env.SMS_URL && !env.SMS_TOKEN &&
    ["127.0.0.1","::1","::ffff:127.0.0.1"].includes(req.socket.remoteAddress) &&
    ["localhost","127.0.0.1"].includes(req.hostname) &&
    !Object.keys(req.headers).some(k => /^(forwarded$|via$|x-real-ip$|x-forwarded-)/.test(k));
  const requests = new Map();
  app.locals.mobileLogin = (req,res,send,issue) => {
    const phone = normalizeMobile(req.body?.phone);
    if (!phone) return res.status(400).json({error:"手机号格式无效"});
    const now = Date.now();
    if (send) {
      for (const [ip,times] of requests) if (times.at(-1)<=now-60000) requests.delete(ip);
      const times = (requests.get(req.ip)||[]).filter(t=>t>now-60000);
      if (times.length>=5) return res.status(429).json({error:"发送过于频繁"});
      requests.set(req.ip,[...times,now]);
    }
    const user = db.prepare("SELECT u.id FROM users u JOIN verified_mobiles m ON m.account_id=u.id WHERE u.enabled=1 AND m.phone=?").get(phone);
    if (!user) return send ? res.json({ok:true}) : res.status(400).json({error:"手机号或验证码无效"});
    return send ? sendCode(req,res,user.id,true) : verifyCode(req,res,user.id,issue);
  };
  const normalize = normalizeMobile;
  const registration = uid => db.prepare("SELECT phone,revision FROM verified_mobiles WHERE account_id=?").get(uid);
  app.get("/api/mobile", (req,res) => {
    const row = registration(req.user.id);
    const pending = row?.revision.startsWith("pending:");
    res.json({suffix: row && !pending ? row.phone.slice(-4) : "",
      pending_suffix: pending ? row.phone.slice(-4) : "", enabled: testMode(req) || !!(env.SMS_URL && env.SMS_TOKEN)});
  });
  app.post("/api/mobile/send", (req,res) => sendCode(req,res,req.user.id,false));
  async function sendCode(req,res,uid,login) {
    const phone = normalize(req.body?.phone);
    if (!phone) return res.status(400).json({error:"手机号格式无效"});
    const row = registration(uid);
    if (!login && row && (row.phone !== phone || !row.revision.startsWith("pending:")))
      return res.status(409).json({error:"请核对预留号码或联系管理员重置"});
    const now = Date.now();
    for (const [key, times] of sent) if (now-times.at(-1)>=3600000) sent.delete(key);
    for (const [key, item] of pending) if (item.expires<=now) pending.delete(key);
    for (const key of [uid, phone]) {
      const times = (sent.get(key) || []).filter(t => now-t<3600000);
      if (times.length>=5 || now-times.at(-1)<60000)
        return res.status(429).json({error:"发送过于频繁，请稍后再试"});
      sent.set(key, times);
    }
    for (const key of [uid, phone]) sent.get(key).push(now);
    const local = testMode(req);
    const code = local ? "123456" : (app.locals.mobileCodeGenerator ?? (() => String(randomInt(1000000)).padStart(6,"0")))();
    const item = {phone, code, local, revision:row?.revision, expires: now+300000, attempts:5};
    pending.set(login ? "login:"+uid : uid,item);
    if (local) { item.sent=true; return res.json({ok:true}); }
    try {
      const url = new URL(env.SMS_URL);
      if (!env.SMS_TOKEN || !(url.protocol==="https:" || (url.protocol==="http:" && url.hostname==="127.0.0.1")))
        throw new Error();
      const response = await fetch(url,{method:"POST", redirect:"error", signal:AbortSignal.timeout(8000),
        headers:{"Content-Type":"application/json", Authorization:"Bearer "+env.SMS_TOKEN},
        body:JSON.stringify({phone,code,app:"zhiying"})});
      if (!response.ok) throw new Error();
      item.sent=true;
      res.json({ok:true});
    } catch {
      res.status(503).json({error:"短信发送失败"});
    }
  }
  app.post("/api/mobile/verify", (req,res) => verifyCode(req,res,req.user.id,null));
  function verifyCode(req,res,uid,issue) {
    const key=issue ? "login:"+uid : uid;
    const item=pending.get(key), phone=normalize(req.body?.phone);
    if (!item?.sent || item.local!==testMode(req) || item.expires<=Date.now()) return res.status(400).json({error:"请重新获取验证码"});
    const code=req.body?.code;
    const valid = phone===item.phone && typeof code==="string" && /^[0-9]{6}$/.test(code) &&
      timingSafeEqual(Buffer.from(code),Buffer.from(item.code));
    if (--item.attempts===0 || valid) pending.delete(key);
    if (!valid) return res.status(400).json({error:"验证码无效"});
    if (issue) {
      const row = registration(uid);
      if (!row || row.revision!==item.revision || row.phone!==phone)
        return res.status(400).json({error:"请重新获取验证码"});
      if (!row.revision.startsWith("pending:")) return issue({id:uid},res);
    }
    const result = item.revision
      ? db.prepare("UPDATE verified_mobiles SET revision=? WHERE account_id=? AND phone=? AND revision=?")
          .run("confirmed:"+randomUUID(),uid,phone,item.revision)
      : db.prepare("INSERT OR IGNORE INTO verified_mobiles(account_id,phone,revision) VALUES(?,?,?)")
          .run(uid,phone,randomUUID());
    if (!result.changes)
      return res.status(409).json({error:"已有绑定，请联系管理员核验"});
    if (issue) return issue({id:uid},res);
    res.json({ok:true});
  }
}

export function normalizeMobile(raw) {
  if (typeof raw !== "string") return "";
  const n = raw.trim();
  if (/^1[3-9][0-9]{9}$/.test(n)) return "+86" + n;
  return /^\+[1-9][0-9]{7,14}$/.test(n) ? n : "";
}
