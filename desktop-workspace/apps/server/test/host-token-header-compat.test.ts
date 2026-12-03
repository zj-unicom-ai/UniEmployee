import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import type { ServerConfig } from "../src/types.js";

test("the server accepts both UniEmployee and legacy OpenWork host-token headers", { timeout: 30_000 }, async () => {
  const root = await mkdtemp(join(tmpdir(), "host-token-header-compat-"));
  const previousRuntimeDb = process.env.OPENWORK_RUNTIME_DB;
  process.env.OPENWORK_RUNTIME_DB = join(root, "runtime.sqlite");

  const config: ServerConfig = {
    host: "127.0.0.1",
    port: 0,
    token: "fixture-client-token",
    hostToken: "fixture-host-token",
    configPath: join(root, "server.json"),
    approval: { mode: "auto", timeoutMs: 1_000 },
    corsOrigins: [],
    workspaces: [],
    authorizedRoots: [root],
    readOnly: false,
    startedAt: Date.now(),
    tokenSource: "generated",
    hostTokenSource: "generated",
    logFormat: "json",
    logRequests: false,
  };

  let server: Awaited<ReturnType<(typeof import("../src/server.js"))["startServer"]>> | undefined;
  try {
    const { startServer } = await import("../src/server.js");
    server = await startServer(config, { deferManagedEngineStartup: true });

    for (const header of ["x-uniemployee-host-token", "x-openwork-host-token"]) {
      const response = await fetch(`http://127.0.0.1:${server.port}/env/status`, {
        headers: { [header]: config.hostToken },
      });
      assert.equal(response.status, 200, `${header} should authorize local settings requests`);
      assert.deepEqual(await response.json(), { runtimeKey: "default", pendingChanges: false });
    }

    const rejected = await fetch(`http://127.0.0.1:${server.port}/env/status`, {
      headers: { "x-uniemployee-host-token": "wrong-host-token" },
    });
    assert.equal(rejected.status, 401);
  } finally {
    await server?.stop();
    if (previousRuntimeDb === undefined) delete process.env.OPENWORK_RUNTIME_DB;
    else process.env.OPENWORK_RUNTIME_DB = previousRuntimeDb;
    await rm(root, { recursive: true, force: true });
  }
});
