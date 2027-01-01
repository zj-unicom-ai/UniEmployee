import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { createHmac, randomUUID } from "node:crypto";
import { installEnterpriseRoutes, installEnterpriseDirectory } from "./enterprise.js";

test("企业委托验证签名、租户、账号、用途、有效期与重放，且只返回本人工单", () => {
  const db = new DatabaseSync(":memory:");
  db.exec(`CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,name TEXT,department TEXT,enabled INTEGER,role TEXT DEFAULT 'employee');
    CREATE TABLE tickets(id INTEGER PRIMARY KEY,owner_id INTEGER,title TEXT,status TEXT,department TEXT,updated INTEGER,description TEXT,history TEXT);
    INSERT INTO users(id,username,name,department,enabled) VALUES(1,'alice','甲','一部',1),(2,'bob','乙','二部',1);
    INSERT INTO tickets VALUES(10,1,'甲工单','处理中','一部',1,'描述','[]'),(20,2,'乙工单','处理中','二部',2,'描述','[]');`);
  const routes = new Map();
  const app = Object.fromEntries(["get", "post", "delete"].map(method => [
    method, (path, ...handlers) => routes.set(method + " " + path, handlers),
  ]));
  const secret = "s".repeat(64);
  const cfg = installEnterpriseRoutes(app, db, {
    ZHIYING_DELEGATION_SECRET: secret, ZHIYING_DIRECTORY_SECRET: "d".repeat(64), ZHIYING_DELEGATION_TENANTS: "tenant-a",
  });
  installEnterpriseDirectory(app, db, cfg);
  function call(route, {token, body, personal = false, role = "admin", id} = {}) {
    const req = { get: () => token && "Bearer " + token, body, personal, user: { role }, params: { id } };
    let status = 200, value;
    const res = {
      status(n) { status = n; return this; },
      json(x) { value = x; return this; },
      sendStatus(n) { status = n; return this; },
    };
    const handlers = routes.get(route.replace(/^[A-Z]+/, m => m.toLowerCase()));
    let index = 0;
    function next() { if (index < handlers.length) handlers[index++](req, res, next); }
    next();
    return {status, value};
  }
  const identity = {tenant: "tenant-a", issuer: "https://idp.example", kind: "employee_number", value: "A001"};
  const directory = "POST /api/enterprise-directory";
  assert.equal(call(directory, {body: {...identity, account_id: 1}, personal: true}).status, 403);
  assert.equal(call(directory, {body: {...identity, account_id: 1}}).status, 201);
  assert.equal(call(directory, {body: {...identity, account_id: 2}}).status, 409);
  assert.equal(call(directory, {body: {...identity, tenant: "tenant-b", account_id: 2}}).status, 400);
  const identityB = {...identity, value: "B002"};
  assert.equal(call(directory, {body: {...identityB, account_id: 2}}).status, 201);
  function sign(purpose, overrides = {}, key = secret) {
    const now = Math.floor(Date.now() / 1000);
    const payload = {iss:"uniemployee",aud:purpose.startsWith("directory:") ? "zhiying-directory" : "zhiying-enterprise",iat:now,exp:now+30,
      jti:randomUUID().replaceAll("-",""),purpose,tenant:"tenant-a",identity, ...overrides};
    const head = Buffer.from(JSON.stringify({alg:"HS256",typ:"JWT"})).toString("base64url");
    const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
    const sig = createHmac("sha256",key).update(head+"."+body).digest("base64url");
    return head+"."+body+"."+sig;
  }
  const resolve = "GET /api/enterprise/resolve";
  const list = "GET /api/enterprise/tickets";
  const detail = "GET /api/enterprise/tickets/:id";
  const token = sign("resolve");
  assert.equal(call(resolve, {token}).value.id, "1");
  assert.equal(call(resolve, {token}).status, 403);
  for (const invalid of [
    sign("resolve", {}, "wrong"), sign("tickets"), sign("resolve", {aud:"other"}),
    sign("resolve", {exp:1}), sign("resolve", {identity:{...identity,tenant:"tenant-b"}}),
  ]) assert.equal(call(resolve, {token:invalid}).status, 403);
  assert.deepEqual(call(list, {token:sign("tickets",{account_id:"1"})}).value.map(x=>x.id), [10]);
  assert.deepEqual(call(list, {token:sign("tickets",{identity:identityB,account_id:"2"})}).value.map(x=>x.id), [20]);
  assert.equal(call(detail, {token:sign("ticket",{account_id:"1"}),id:"20"}).status, 404);
  assert.equal(call(list, {token:sign("tickets",{account_id:"2"})}).status, 403);
  const dir = "GET /api/enterprise/directory";
  assert.equal(call(dir, {token:sign("directory:list")}).status, 403);
  const entries = call(dir, {token:sign("directory:list", {}, "d".repeat(64))}).value;
  assert.equal(entries.length, 2);
  assert.equal(call("DELETE /api/enterprise/directory", {
    token:sign("directory:delete", {tenant:"tenant-b"}, "d".repeat(64)),
  }).status, 403);
  assert.equal(call("DELETE /api/enterprise/directory", {
    token:sign("directory:delete", {}, "d".repeat(64)),
  }).value.removed, true);
  assert.equal(call(resolve, {token:sign("resolve")}).status, 403);
  db.exec("UPDATE users SET enabled=0 WHERE id=2");
  assert.equal(call(list, {token:sign("tickets",{identity:identityB,account_id:"2"})}).status, 403);
  db.close();
});

test("多租户知应账号须由知应管理员登记归属", () => {
  const db = new DatabaseSync(":memory:");
  db.exec("CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,name TEXT,department TEXT,enabled INTEGER,role TEXT DEFAULT 'employee'); INSERT INTO users(id,username,name,department,enabled) VALUES(1,'a','甲','一部',1);");
  const routes = new Map();
  const app = Object.fromEntries(["get", "post", "delete"].map(method => [
    method, (path, ...handlers) => routes.set(method + " " + path, handlers),
  ]));
  const secret = "d".repeat(64);
  const cfg = installEnterpriseRoutes(app, db, {
    ZHIYING_DIRECTORY_SECRET: secret, ZHIYING_DELEGATION_TENANTS: "a,b",
  });
  installEnterpriseDirectory(app, db, cfg);
  function call(route, body, token) {
    let status = 200, value, index = 0;
    const req = { body, get: () => token && "Bearer " + token, user: {role: "admin"} };
    const res = { status(n) {status=n; return this;}, json(x) {value=x; return this;} };
    const handlers = routes.get(route);
    function next() { if (index < handlers.length) handlers[index++](req,res,next); }
    next();
    return {status,value};
  }
  const identity = {tenant:"b", issuer:"https://idp.example", kind:"employee_number", value:"E1"};
  function sign() {
    const now = Math.floor(Date.now()/1000);
    const payload = {iss:"uniemployee", aud:"zhiying-directory", purpose:"directory:create",
      tenant:"b", identity, account_id:"1", iat:now, exp:now+30, jti:randomUUID().replaceAll("-","")};
    const h = Buffer.from(JSON.stringify({alg:"HS256",typ:"JWT"})).toString("base64url");
    const b = Buffer.from(JSON.stringify(payload)).toString("base64url");
    return h+"."+b+"."+createHmac("sha256",secret).update(h+"."+b).digest("base64url");
  }
  const directory = "post /api/enterprise/directory";
  assert.equal(call(directory, {}, sign()).status, 403);
  assert.equal(call("post /api/enterprise-accounts", {account_id:1,tenant:"b"}).status, 201);
  assert.equal(call(directory, {}, sign()).status, 201);
  assert.equal(call("post /api/enterprise-accounts", {account_id:1,tenant:"a"}).status, 409);
  assert.equal(call("delete /api/enterprise-accounts", {account_id:1,tenant:"b"}).value.removed, true);
  assert.equal(call(directory, {}, sign()).status, 403);
  db.close();
});

test("手机号匹配只允许普通员工，固定账号和两端验证版本，撤销后拒绝重建", () => {
  const db = new DatabaseSync(":memory:");
  db.exec(`CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT, name TEXT, department TEXT, enabled INTEGER, role TEXT);
    INSERT INTO users VALUES(1,'admin','A','dept',1,'admin'),(2,'member','B','dept',1,'employee');`);
  const routes = new Map();
  const app = {get:(path,fn)=>routes.set(path,fn),post(){},delete(){}};
  const secret = "a".repeat(64), issuer = "urn:uniemployee:test";
  const env = {ZHIYING_DELEGATION_TENANTS:"default", ZHIYING_DELEGATION_SECRET:secret,
    ZHIYING_AUTO_MOBILE:"1", ZHIYING_PLATFORM_ISSUER:issuer};
  installEnterpriseRoutes(app,db,env);
  db.exec(`INSERT INTO verified_mobiles VALUES(1,'+8613800000001','first'),(2,'+8613800000002','second')`);
  function resolve(overrides={}) {
    const now = Math.floor(Date.now()/1000);
    const identity = {tenant:"default",issuer,kind:"platform_user_id",value:"alice",mobile:"+8613800000002",
      revision:"b".repeat(32),...overrides};
    const encode = x=>Buffer.from(JSON.stringify(x)).toString("base64url");
    const data = encode({alg:"HS256",typ:"JWT"})+"."+encode({iss:"uniemployee",aud:"zhiying-enterprise",
      jti:randomUUID().replaceAll("-",""),iat:now,exp:now+30,tenant:"default",purpose:"resolve",identity});
    const token = data+"."+createHmac("sha256",secret).update(data).digest("base64url");
    let status=200, result;
    routes.get("/api/enterprise/resolve")({get:()=>"Bearer "+token},
      {status(s){status=s;return this},json(x){result=x}});
    return status===200 ? result.id : status;
  }
  assert.equal(resolve({mobile:"+8613800000001"}),403);
  assert.equal(resolve({issuer:"urn:uniemployee:other"}),403);
  const register = db.prepare("UPDATE verified_mobiles SET revision=? WHERE account_id=2");
  const pending = "pending:" + "a".repeat(43);
  register.run(pending);
  assert.equal(resolve(),403);
  env.ZHIYING_TRUST_ADMIN_MOBILE = "1";
  assert.equal(resolve({revision:"pending:" + "a".repeat(32)}),403);
  assert.equal(resolve({mobile:"+8613800000001"}),403);
  register.run("pending:invalid");
  assert.equal(resolve(),403);
  register.run(pending);
  assert.equal(resolve(),"2");
  assert.equal(db.prepare("SELECT revision FROM verified_mobiles WHERE account_id=2").get().revision,pending);
  env.ZHIYING_TRUST_ADMIN_MOBILE = "0";
  assert.equal(resolve(),403);
  env.ZHIYING_TRUST_ADMIN_MOBILE = "1";
  register.run("pending:" + "b".repeat(43));
  assert.equal(resolve(),"2");
  register.run("confirmed:second");
  assert.equal(resolve(),"2");
  assert.equal(resolve({value:"bob"}),403);
  assert.equal(resolve({revision:"c".repeat(32)}),403);
  db.exec("UPDATE verified_mobiles SET revision='changed' WHERE account_id=2");
  assert.equal(resolve(),403);
  db.exec("UPDATE verified_mobiles SET revision='confirmed:second' WHERE account_id=2; UPDATE users SET enabled=0 WHERE id=2");
  assert.equal(resolve(),403);
  db.exec("UPDATE users SET enabled=1 WHERE id=2; DELETE FROM enterprise_identities");
  assert.equal(resolve(),403);
  db.close();
});
