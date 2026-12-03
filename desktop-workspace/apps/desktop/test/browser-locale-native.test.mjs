import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import electron from "electron";

test("the built-in Chromium session sends the selected app language", { timeout: 25000 }, async (t) => {
  const profile = await mkdtemp(path.join(tmpdir(), "uniemployee-browser-locale-"));
  t.after(() => rm(profile, { recursive: true, force: true }));
  const env = { ...process.env, OPENWORK_BROWSER_LOCALE_TEST_PROFILE: profile };
  delete env.ELECTRON_RUN_AS_NODE;
  const fixture = fileURLToPath(new URL("./fixtures/browser-locale-native.mjs", import.meta.url));
  const child = spawn(electron, [fixture], { env, stdio: ["ignore", "pipe", "pipe"] });
  t.after(() => { if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL"); });
  let stdout = "", stderr = "";
  child.stdout.setEncoding("utf8").on("data", (chunk) => { stdout += chunk; });
  child.stderr.setEncoding("utf8").on("data", (chunk) => { stderr += chunk; });
  const result = await new Promise((resolve, reject) => {
    child.once("error", reject);
    child.once("close", (code, signal) => resolve({ code, signal }));
  });
  assert.deepEqual(result, { code: 0, signal: null }, `${stdout}\n${stderr}`);
  const receipt = stdout.split("\n").find((line) => line.startsWith('{"ok":true'));
  assert.ok(receipt, stdout);
  const { electron: version, ...facts } = JSON.parse(receipt);
  assert.match(version, /^\d+\.\d+\.\d+/);
  assert.deepEqual(facts, {
    ok: true,
    defaultAcceptLanguage: "zh-CN,zh;q=0.9,en;q=0.8",
    selectedAcceptLanguage: "en-US,en;q=0.9",
  });
  t.diagnostic(`Electron ${version}: Chinese default and app language updates reached Chromium requests`);
});
