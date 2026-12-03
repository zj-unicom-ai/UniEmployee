import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import { app, BrowserWindow, session } from "electron";

import { installBrowserAcceptLanguage } from "../../electron/browser-locale.mjs";

async function run() {
  app.commandLine.appendSwitch("disable-gpu");
  app.setPath("userData", process.env.OPENWORK_BROWSER_LOCALE_TEST_PROFILE);
  let phase = "waiting for Electron ready";
  const timeout = setTimeout(() => { console.error(`Browser locale integration timed out: ${phase}`); app.exit(1); }, 15000);
  await app.whenReady();
  if (process.platform === "darwin") app.dock.hide();
  const receivedLanguages = [];
  const server = createServer((request, response) => {
    receivedLanguages.push(request.headers["accept-language"] ?? null);
    response.setHeader("Content-Type", "text/html; charset=utf-8");
    response.end("<!doctype html><title>Locale proof</title><p>Loaded</p>");
  });
  phase = "waiting for local server";
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const browserSession = session.fromPartition("browser-locale-native-test");
  const setLanguage = installBrowserAcceptLanguage(browserSession.webRequest);
  const window = new BrowserWindow({
    show: false,
    webPreferences: { session: browserSession, sandbox: true, contextIsolation: true },
  });
  const origin = `http://127.0.0.1:${server.address().port}`;

  try {
    phase = "loading Chinese default";
    await window.loadURL(origin);
    assert.equal(receivedLanguages.at(-1), "zh-CN,zh;q=0.9,en;q=0.8");
    phase = "loading selected English";
    assert.equal(setLanguage("en"), true);
    await window.webContents.loadURL(`${origin}/en`);
    assert.equal(receivedLanguages.at(-1), "en-US,en;q=0.9");
    console.log(JSON.stringify({
      ok: true,
      electron: process.versions.electron,
      defaultAcceptLanguage: receivedLanguages[0],
      selectedAcceptLanguage: receivedLanguages.at(-1),
    }));
    clearTimeout(timeout);
    window.destroy();
    server.closeAllConnections();
    server.close();
    app.exit(0);
  } catch (error) {
    console.error(error);
    clearTimeout(timeout);
    window.destroy();
    server.closeAllConnections();
    server.close();
    app.exit(1);
  }
}

run().catch((error) => { console.error(error); app.exit(1); });
