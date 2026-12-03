import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { createDesktopAuthSessionStore } from "./desktop-auth-session.mjs";

test("desktop auth session is persisted only through OS encryption", async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), "uniemployee-auth-"));
  const filePath = path.join(directory, "session.bin");
  const safeStorage = {
    isAsyncEncryptionAvailable: async () => true,
    getSelectedStorageBackend: () => "kwallet5",
    encryptStringAsync: async (value) => Buffer.from(value).toString("base64"),
    decryptStringAsync: async (value) => ({ result: Buffer.from(value.toString(), "base64").toString(), shouldReEncrypt: false }),
  };
  const store = createDesktopAuthSessionStore({ filePath, loadSafeStorage: () => safeStorage, platform: "linux" });
  const session = { token: "private-bearer", apiBaseUrl: "https://employee.example", user: { id: "u1", username: "alice", role: "user", tenant_id: "default" } };
  try {
    assert.equal(await store.read(), null);
    await store.write(session);
    assert.deepEqual(await store.read(), session);
    assert.equal((await readFile(filePath, "utf8")).includes("private-bearer"), false);
    await store.clear();
    assert.equal(await store.read(), null);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("desktop auth storage rejects insecure Linux keyring fallback", async () => {
  const store = createDesktopAuthSessionStore({
    filePath: "/tmp/unused-uniemployee-session",
    loadSafeStorage: () => ({
      isAsyncEncryptionAvailable: async () => true,
      getSelectedStorageBackend: () => "basic_text",
    }),
    platform: "linux",
  });
  await assert.rejects(store.write({ token: "x" }), /secure Linux password store/);
});
