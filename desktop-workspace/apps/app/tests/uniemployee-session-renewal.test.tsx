/** @jsxImportSource react */
import { afterAll, afterEach, beforeEach, expect, test } from "bun:test";
import { GlobalRegistrator } from "@happy-dom/global-registrator";
import { act } from "react";
import type { Root } from "react-dom/client";

const ownedDom = typeof window === "undefined";
if (ownedDom) GlobalRegistrator.register({ url: "http://localhost/" });
const { createRoot } = await import("react-dom/client");
const { PlatformProvider, createDefaultPlatform } = await import("../src/react-app/kernel/platform");
const { UniEmployeeAuthGate, useUniEmployeeSession } = await import("../src/react-app/domains/auth/uniemployee-auth-gate");
const originalBridge = window.__OPENWORK_ELECTRON__;
const originalAct = Reflect.get(globalThis, "IS_REACT_ACT_ENVIRONMENT");
const user = { id: "test", username: "tester", role: "user", tenant_id: "default" };
const base = "http://localhost:8787";
const session = { apiBaseUrl: base, token: "first", refreshToken: "refresh", user };
let saved: (Omit<typeof session, "refreshToken"> & { refreshToken?: string }) | null;
let root: Root;
let host: HTMLDivElement;
let offline: boolean;
let authorizedToken: string;
let renewals: number;
let signOuts: number;
let clearCount: number;
let refreshStatus: number;

function Workspace() {
  const account = useUniEmployeeSession();
  return <><span>Workspace</span><button onClick={() => void account.refreshEmployees()}>Refresh</button>
    <button onClick={() => void account.signOut()}>Sign out</button></>;
}

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  localStorage.setItem("uniemployee.desktop.selectedEmployee", "employee");
  saved = { ...session };
  offline = false;
  authorizedToken = "renewed";
  renewals = signOuts = clearCount = 0;
  refreshStatus = 200;
  host = document.createElement("div");
  root = createRoot(host);
  window.__OPENWORK_ELECTRON__ = {
    uniEmployeeSession: {
      read: async () => saved,
      write: async (value) => { saved = value; return true; },
      clear: async () => { clearCount++; saved = null; return true; },
    },
    invokeDesktop: async (command: string, url: unknown, init: unknown) => {
      expect(command).toBe("__fetch");
      const path = new URL(String(url)).pathname;
      const options = init as { headers: Record<string, string>; body?: string };
      let body: unknown;
      let status = 200;
      if (path.endsWith("/config")) body = { enabled: false };
      else if (path.endsWith("/refresh")) {
        renewals++;
        expect(JSON.parse(options.body!)).toEqual({ refresh_token: "refresh" });
        status = refreshStatus;
        body = { token: "renewed" };
      } else if (path.endsWith("/logout")) {
        signOuts++;
        status = 204;
      } else if (offline) throw new Error("connection unavailable");
      else if (new Headers(options.headers).get("Authorization") !== `Bearer ${authorizedToken}`) status = 401;
      else body = path.endsWith("/employees") ? [{ employee_id: "employee" }] : user;
      return { status, body: JSON.stringify(body ?? {}), headers: {} };
    },
  } as Window["__OPENWORK_ELECTRON__"];
});

afterEach(async () => {
  await act(async () => root.unmount());
  window.__OPENWORK_ELECTRON__ = originalBridge;
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", originalAct);
});
afterAll(async () => { if (ownedDom) await GlobalRegistrator.unregister(); });

async function start() {
  await act(async () => root.render(
    <PlatformProvider value={createDefaultPlatform()}><UniEmployeeAuthGate><Workspace /></UniEmployeeAuthGate></PlatformProvider>
  ));
}
async function click(label: string) {
  const button = [...host.querySelectorAll("button")].find(item => item.textContent === label);
  expect(button).toBeDefined();
  await act(async () => button!.click());
}

test("expired access on restart renews once for both requests and supports per-device logout", async () => {
  await start();
  expect(host.textContent).toContain("Workspace");
  expect(renewals).toBe(1);
  await click("Sign out");
  expect(saved).toBeNull();
  expect(signOuts).toBe(1);
  expect(host.textContent).toContain("Workspace");
});

test("connection errors preserve the session, keep the local workspace usable, and can retry", async () => {
  offline = true;
  await start();
  expect(host.textContent).toContain("Workspace");
  expect(host.textContent).toContain("重新连接");
  expect(clearCount).toBe(0);
  expect(renewals).toBe(0);
  offline = false;
  await click("重新连接");
  expect(host.textContent).toContain("Workspace");
  expect(renewals).toBe(1);
  expect(host.textContent).not.toContain("重新连接");
});

test("expiry while the workspace is open is renewed on demand", async () => {
  authorizedToken = "first";
  await start();
  expect(renewals).toBe(0);
  authorizedToken = "renewed";
  await click("Refresh");
  expect(renewals).toBe(1);
  expect(clearCount).toBe(0);
});

test("refresh service errors can be retried but a rejected credential prompts sign-in", async () => {
  refreshStatus = 503;
  await start();
  expect(host.textContent).toContain("重新连接");
  expect(clearCount).toBe(0);
  refreshStatus = 401;
  await click("重新连接");
  expect(host.textContent).toContain("登录 UniEmployee");
  expect(clearCount).toBe(1);
});

test("legacy sessions work until their access expires", async () => {
  delete saved!.refreshToken;
  authorizedToken = "first";
  await start();
  expect(host.textContent).toContain("Workspace");
  expect(renewals).toBe(0);
});
