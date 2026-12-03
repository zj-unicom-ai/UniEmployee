/** @jsxImportSource react */
import { createContext, useCallback, useContext, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { desktopFetchViaMain } from "@/app/lib/desktop";
import { deepLinkBridgeEvent, takePendingDeepLinks, type DeepLinkBridgeDetail } from "@/app/lib/deep-link-bridge";
import { usePlatform } from "@/react-app/kernel/platform";
import { useWindowEvent } from "@/react-app/hooks/use-window-event";
import type { Employee, EmployeeAssistantContext, PlatformUser, UniEmployeeContextValue } from "../../kernel/uniemployee";
export type { Employee, UniEmployeeContextValue } from "../../kernel/uniemployee";

type StoredSession = { token: string; refreshToken?: string; apiBaseUrl: string; user: PlatformUser };
type LoginResult = { token: string; refresh_token?: string; user: PlatformUser; must_change_password?: boolean };
type GateStatus = "loading" | "signed_out" | "change_password" | "ready";
type RestoreSnapshot =
  | { revision: number; state: "loading" }
  | { revision: number; state: "signed_out" }
  | { revision: number; state: "error" }
  | { revision: number; state: "restored"; session: StoredSession };

const UniEmployeeContext = createContext<UniEmployeeContextValue | null>(null);
const STORED_SESSION_EMPLOYEES_KEY = "uniemployee.desktop.sessionEmployees";
const STORED_API_URL_KEY = "uniemployee.desktop.apiBaseUrl";
const DEFAULT_API_URL = (import.meta.env.VITE_UNIEMPLOYEE_API_URL || "http://127.0.0.1:8787").replace(/\/+$/, "");
const AUTH_CALLBACK = "uniemployee://auth/callback";

function isDesktopAuthCallback(rawUrl: string) {
  try {
    const url = new URL(rawUrl);
    return url.protocol === "uniemployee:" && url.hostname === "auth" && url.pathname === "/callback";
  } catch { return false; }
}

function apiPath(baseUrl: string, path: string) {
  return `${baseUrl.replace(/\/+$/, "")}${path}`;
}

function normalizeApiBaseUrl(value: string) {
  let parsed: URL;
  try { parsed = new URL(value.trim()); } catch { throw new Error("请输入有效的 UniEmployee 平台地址。"); }
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname);
  if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) {
    throw new Error("平台地址必须使用 HTTPS；本机开发可使用 localhost 的 HTTP 地址。");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("平台地址不能包含账号、密码、查询参数或片段。");
  }
  return `${parsed.origin}${parsed.pathname.replace(/\/+$/, "")}`;
}

function readSecureBridge() {
  return window.__OPENWORK_ELECTRON__?.uniEmployeeSession;
}

let restoreSnapshot: RestoreSnapshot = { revision: 0, state: "loading" };
let restoreRequest = 0;
let restoreStarted = false;
const restoreListeners = new Set<() => void>();

function publishRestoreSnapshot(snapshot: RestoreSnapshot) {
  restoreSnapshot = snapshot;
  for (const listener of restoreListeners) listener();
}

function startSessionRestore() {
  if (restoreStarted) return;
  restoreStarted = true;
  const request = ++restoreRequest;
  void Promise.resolve()
    .then(() => readSecureBridge()?.read())
    .then((saved) => {
      if (request !== restoreRequest) return;
      if (saved?.token && saved.apiBaseUrl) {
        publishRestoreSnapshot({ revision: request, state: "restored", session: saved });
      } else publishRestoreSnapshot({ revision: request, state: "signed_out" });
    })
    .catch(() => {
      if (request === restoreRequest) publishRestoreSnapshot({ revision: request, state: "error" });
    });
}

const sessionRestoreStore = {
  getSnapshot: () => restoreSnapshot,
  subscribe(listener: () => void) {
    restoreListeners.add(listener);
    startSessionRestore();
    return () => restoreListeners.delete(listener);
  },
  retry() {
    restoreStarted = false;
    publishRestoreSnapshot({ revision: ++restoreRequest, state: "loading" });
    startSessionRestore();
  },
  clear() {
    restoreStarted = true;
    publishRestoreSnapshot({ revision: ++restoreRequest, state: "signed_out" });
  },
};

function isDeepLinkBridgeEvent(event: Event): event is CustomEvent<DeepLinkBridgeDetail> {
  if (!(event instanceof CustomEvent)) return false;
  const detail: unknown = event.detail;
  if (!detail || typeof detail !== "object" || Array.isArray(detail) || !("urls" in detail)) return false;
  return Array.isArray(detail.urls) && detail.urls.every((url) => typeof url === "string");
}

function randomToken(bytes = 32) {
  const data = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...data)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function pkceChallenge(verifier: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return btoa(String.fromCharCode(...new Uint8Array(digest))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

class PlatformError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) { super(message); }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await desktopFetchViaMain(url, { ...init, redirect: "error", headers: { "Content-Type": "application/json", ...init?.headers } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new PlatformError(response.status, body.detail || body.message || `请求失败（${response.status}）`, body.error);
  return body as T;
}

// Only the encrypted login record needs to survive restart. The renewable access
// token is shared by requests in this process and can always be obtained again.
class DesktopSession {
  private token: string;
  private renewing?: Promise<void>;

  constructor(readonly saved: StoredSession, private expired: () => Promise<void>) {
    this.token = saved.token;
  }

  private async renew() {
    const result = await requestJson<{ token: string }>(apiPath(this.saved.apiBaseUrl, "/api/auth/desktop/refresh"), {
      method: "POST", body: JSON.stringify({ refresh_token: this.saved.refreshToken }),
    });
    this.token = result.token;
  }

  async get<T>(path: string): Promise<T> {
    const send = (token: string) => requestJson<T>(apiPath(this.saved.apiBaseUrl, path), {
      headers: { Authorization: `Bearer ${token}` },
    });
    const token = this.token;
    try {
      try {
        return await send(token);
      } catch (cause) {
        if (!(cause instanceof PlatformError && cause.status === 401 && this.saved.refreshToken)) throw cause;
      }
      if (token === this.token) {
        this.renewing ??= this.renew().finally(() => { this.renewing = undefined; });
        await this.renewing;
      }
      return await send(this.token);
    } catch (cause) {
      if (cause instanceof PlatformError && (cause.status === 401 || cause.code === "must_change_password")) {
        await this.expired();
      }
      throw cause;
    }
  }
}

function LoginSurface({
  apiBaseUrl,
  setApiBaseUrl,
  error,
  busy,
  ssoEnabled,
  onPasswordLogin,
  onSsoLogin,
}: {
  apiBaseUrl: string;
  setApiBaseUrl: (value: string) => void;
  error: string | null;
  busy: boolean;
  ssoEnabled: boolean;
  onPasswordLogin: (username: string, password: string) => Promise<void>;
  onSsoLogin: () => Promise<void>;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-10 text-foreground">
      <section className="w-full max-w-md rounded-2xl border border-border bg-card p-7 shadow-sm">
        <h1 className="text-xl font-semibold">登录 UniEmployee</h1>
        <p className="mt-2 text-sm text-muted-foreground">登录后可在桌面端使用你在 UniEmployee Web 端分配并授权的个人连接器；不登录也可直接使用本地工作区。</p>
        <label className="mt-6 block text-sm font-medium" htmlFor="ue-api-url">平台地址</label>
        <input id="ue-api-url" className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm" value={apiBaseUrl} onChange={(event) => setApiBaseUrl(event.target.value)} placeholder="https://employee.example.com" autoComplete="url" />
        {ssoEnabled ? (
          <Button className="mt-5 w-full" disabled={busy} onClick={() => void onSsoLogin()}>
            {busy ? "正在打开企业登录…" : "使用企业单点登录"}
          </Button>
        ) : (
          <form className="mt-5 space-y-3" onSubmit={(event) => { event.preventDefault(); void onPasswordLogin(username, password); }}>
            <label className="block text-sm font-medium" htmlFor="ue-username">用户名</label>
            <input id="ue-username" className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required />
            <label className="block text-sm font-medium" htmlFor="ue-password">密码</label>
            <input id="ue-password" type="password" className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />
            <Button className="w-full" disabled={busy || !apiBaseUrl.trim()} type="submit">{busy ? "正在登录…" : "登录"}</Button>
          </form>
        )}
        {error ? <p role="alert" className="mt-4 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p> : null}
      </section>
    </main>
  );
}

function PasswordChangeSurface({ error, busy, onSubmit, onSignOut }: {
  error: string | null;
  busy: boolean;
  onSubmit: (password: string) => Promise<void>;
  onSignOut: () => void;
}) {
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-10 text-foreground">
      <form className="w-full max-w-md rounded-2xl border border-border bg-card p-7 shadow-sm" onSubmit={(event) => { event.preventDefault(); if (password === confirmation) void onSubmit(password); }}>
        <h1 className="text-xl font-semibold">先更新平台密码</h1>
        <p className="mt-2 text-sm text-muted-foreground">此账号要求首次登录后修改密码，完成后即可同步你在 Web 端授权的个人连接器。</p>
        <label className="mt-6 block text-sm font-medium" htmlFor="ue-next-password">新密码</label>
        <input id="ue-next-password" type="password" className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" minLength={8} required />
        <label className="mt-3 block text-sm font-medium" htmlFor="ue-confirm-password">确认新密码</label>
        <input id="ue-confirm-password" type="password" className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} autoComplete="new-password" minLength={8} required />
        {confirmation && password !== confirmation ? <p className="mt-2 text-xs text-destructive">两次输入的密码不一致。</p> : null}
        <div className="mt-5 flex gap-2"><Button className="flex-1" disabled={busy || password.length < 8 || password !== confirmation} type="submit">{busy ? "正在更新…" : "更新密码"}</Button><Button type="button" variant="outline" onClick={onSignOut}>退出</Button></div>
        {error ? <p role="alert" className="mt-4 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p> : null}
      </form>
    </main>
  );
}

export function useUniEmployeeSession() {
  const value = useOptionalUniEmployeeSession();
  if (!value) throw new Error("useUniEmployeeSession must be used inside UniEmployeeAuthGate");
  return value;
}

export function useOptionalUniEmployeeSession() {
  return useContext(UniEmployeeContext);
}

export function UniEmployeeAuthGate({ children }: { children: ReactNode }) {
  const platform = usePlatform();
  const [status, setStatus] = useState<GateStatus>("loading");
  const [session, setSession] = useState<StoredSession | null>(null);
  const [passwordChangeSession, setPasswordChangeSession] = useState<(StoredSession & { oldPassword: string }) | null>(null);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [employeeBySession, setEmployeeBySession] = useState<Record<string, string>>({});
  const [apiBaseUrl, setApiBaseUrlState] = useState(() => localStorage.getItem(STORED_API_URL_KEY) || DEFAULT_API_URL);
  const [error, setError] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loginOpen, setLoginOpen] = useState(false);
  const [canRetryRestore, setCanRetryRestore] = useState(false);

  const current = useRef<DesktopSession | null>(null);
  const employeeBySessionRef = useRef<Record<string, string>>({});
  const restoreHandledRevision = useRef(0);
  const ssoConfig = useQuery({
    queryKey: ["uniemployee-desktop-sso", apiBaseUrl],
    queryFn: async () => (await requestJson<{ enabled: boolean }>(apiPath(apiBaseUrl, "/api/auth/sso/config"))).enabled === true,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
  const ssoEnabled = ssoConfig.data === true;
  const ssoReady = ssoConfig.isFetched;

  const signIn = useCallback(() => {
    setError(null);
    setLoginOpen(true);
  }, []);

  const closeLogin = useCallback(() => {
    setLoginOpen(false);
    setPasswordChangeSession(null);
    if (status === "change_password") setStatus("signed_out");
  }, [status]);

  const retryRestore = useCallback(() => {
    setError(null);
    setCanRetryRestore(false);
    sessionRestoreStore.retry();
  }, []);

  const signOut = useCallback(async () => {
    const previous = current.current?.saved;
    current.current = null;
    sessionRestoreStore.clear();
    setStatus("loading");
    setSessionNotice(null);
    setSession(null);
    setPasswordChangeSession(null);
    setEmployees([]);
    employeeBySessionRef.current = {};
    setEmployeeBySession({});
    setCanRetryRestore(false);
    localStorage.removeItem(STORED_SESSION_EMPLOYEES_KEY);
    sessionStorage.removeItem("uniemployee.desktop.pendingSso");
    if (previous?.refreshToken) {
      void requestJson(apiPath(previous.apiBaseUrl, "/api/auth/desktop/logout"), {
        method: "POST", body: JSON.stringify({ refresh_token: previous.refreshToken }),
      }).catch(() => undefined);
    }
    try {
      await readSecureBridge()?.clear();
      setLoginOpen(false);
      setStatus("signed_out");
    } catch {
      setError("无法清除本机凭证，请重试退出登录。");
      setStatus("signed_out");
    }
  }, []);

  const openSession = useCallback(async (saved: StoredSession, remember: boolean, source?: "restore") => {
    const client: DesktopSession = new DesktopSession(saved, async () => {
      if (current.current !== client) return;
      setError("桌面登录已失效，请重新登录。");
      await signOut();
      setLoginOpen(true);
    });
    current.current = client;
    let persistenceNotice: string | null = null;
    try {
      if (remember) {
        try {
          const bridge = readSecureBridge();
          if (!bridge) throw new Error("桌面安全凭证存储不可用。");
          await bridge.write(saved);
        } catch (cause) {
          console.warn("[uniemployee] Secure session persistence failed; keeping this session in memory only.", cause);
          persistenceNotice = "登录已成功，但系统未能安全保存登录状态；关闭应用后需要重新登录。";
        }
      }
      const user = await client.get<PlatformUser>("/api/auth/me");
      if (current.current !== client) return;
      // Desktop connector access belongs to the signed-in user and must not
      // depend on whether that user has any digital employees assigned.
      setSession({ ...saved, user });
      setEmployees([]);
      employeeBySessionRef.current = {};
      setEmployeeBySession({});
      setStatus("ready");
      setLoginOpen(false);
      setError(null);
      setCanRetryRestore(false);
      setSessionNotice(persistenceNotice);
      // Employee context remains available to the desktop workhub, but it is
      // loaded in the background and can never block connector sign-in.
      void client.get<Employee[]>("/api/me/employees").then((list) => {
        if (current.current !== client) return;
        setEmployees(list);
        const assigned = new Set(list.map((employee) => employee.employee_id));
        let stored: Record<string, string> = {};
        try {
          const parsed = JSON.parse(localStorage.getItem(STORED_SESSION_EMPLOYEES_KEY) || "{}");
          if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
            stored = Object.fromEntries(Object.entries(parsed).filter(([sessionId, employeeId]) => (
              sessionId.trim().length > 0 && typeof employeeId === "string" && assigned.has(employeeId)
            ))) as Record<string, string>;
          }
        } catch { /* Ignore stale or malformed local employee context. */ }
        employeeBySessionRef.current = stored;
        setEmployeeBySession(stored);
        localStorage.setItem(STORED_SESSION_EMPLOYEES_KEY, JSON.stringify(stored));
      }).catch(() => undefined);
    } catch (cause) {
      if (current.current !== client) return;
      current.current = null;
      setError(cause instanceof Error ? cause.message : "无法连接 UniEmployee。");
      setStatus("signed_out");
      if (source === "restore") setCanRetryRestore(true);
    }
  }, [signOut]);

  const processRestoreSnapshot = useCallback((snapshot: RestoreSnapshot) => {
    if (snapshot.revision === 0 || restoreHandledRevision.current === snapshot.revision) return;
    restoreHandledRevision.current = snapshot.revision;
    if (snapshot.state === "loading") {
      setStatus("loading");
      return;
    }
    if (snapshot.state === "signed_out") {
      setStatus("signed_out");
      return;
    }
    if (snapshot.state === "error") {
      setError("无法读取本机登录凭证，请重新登录。");
      setStatus("signed_out");
      return;
    }
    setApiBaseUrlState(snapshot.session.apiBaseUrl);
    void openSession(snapshot.session, false, "restore");
  }, [openSession]);

  const subscribeToRestore = useCallback((onStoreChange: () => void) => {
    const update = () => {
      onStoreChange();
      processRestoreSnapshot(sessionRestoreStore.getSnapshot());
    };
    const unsubscribe = sessionRestoreStore.subscribe(update);
    processRestoreSnapshot(sessionRestoreStore.getSnapshot());
    return unsubscribe;
  }, [processRestoreSnapshot]);

  useSyncExternalStore(subscribeToRestore, sessionRestoreStore.getSnapshot, sessionRestoreStore.getSnapshot);

  const refreshEmployees = useCallback(async () => {
    const client = current.current;
    if (!client) return;
    const list = await client.get<Employee[]>("/api/me/employees");
    if (current.current !== client) return;
    setEmployees(list);
    const assigned = new Set(list.map((employee) => employee.employee_id));
    const valid = Object.fromEntries(Object.entries(employeeBySessionRef.current).filter(([, employeeId]) => assigned.has(employeeId)));
    employeeBySessionRef.current = valid;
    setEmployeeBySession(valid);
    localStorage.setItem(STORED_SESSION_EMPLOYEES_KEY, JSON.stringify(valid));
  }, []);

  const getEmployeeAssistantContext = useCallback(async (employeeId: string) => {
    const client = current.current;
    if (!client) throw new Error("尚未登录 UniEmployee 平台，登录后才能使用企业数字员工。");
    if (!employees.some((employee) => employee.employee_id === employeeId)) {
      throw new Error("该数字员工未分配给当前账号，请刷新员工列表后重试。");
    }
    const result = await client.get<EmployeeAssistantContext>(`/api/employees/${encodeURIComponent(employeeId)}/assistant-context`);
    if (current.current !== client) throw new Error("登录状态已变更");
    return result;
  }, [employees]);

  const setApiBaseUrl = useCallback((value: string) => {
    setApiBaseUrlState(value);
    localStorage.setItem(STORED_API_URL_KEY, value.trim().replace(/\/+$/, ""));
  }, []);

  const handlePasswordLogin = useCallback(async (username: string, password: string) => {
    setBusy(true); setError(null); setSessionNotice(null);
    try {
      const base = normalizeApiBaseUrl(apiBaseUrl);
      const result = await requestJson<LoginResult>(apiPath(base, "/api/auth/login?desktop=true"), {
        method: "POST", body: JSON.stringify({ username, password }),
      });
      const loggedIn = { token: result.token, refreshToken: result.refresh_token, apiBaseUrl: base, user: result.user };
      if (result.must_change_password) {
        setPasswordChangeSession({ ...loggedIn, oldPassword: password });
        setStatus("change_password");
      } else await openSession(loggedIn, true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "登录失败");
    } finally { setBusy(false); }
  }, [apiBaseUrl, openSession]);

  const handlePasswordChange = useCallback(async (nextPassword: string) => {
    if (!passwordChangeSession) return;
    setBusy(true); setError(null);
    try {
      await requestJson(apiPath(passwordChangeSession.apiBaseUrl, "/api/auth/change-password"), {
        method: "POST",
        headers: { Authorization: `Bearer ${passwordChangeSession.token}` },
        body: JSON.stringify({ old_password: passwordChangeSession.oldPassword, new_password: nextPassword }),
      });
      setPasswordChangeSession(null);
      setStatus("signed_out");
      await handlePasswordLogin(passwordChangeSession.user.username, nextPassword);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "密码更新失败");
    } finally { setBusy(false); }
  }, [handlePasswordLogin, passwordChangeSession]);

  const handleSsoLogin = useCallback(async () => {
    setBusy(true); setError(null); setSessionNotice(null);
    try {
      const base = normalizeApiBaseUrl(apiBaseUrl);
      const verifier = randomToken(48);
      const stateValue = randomToken();
      const nonce = randomToken();
      const challenge = await pkceChallenge(verifier);
      sessionStorage.setItem("uniemployee.desktop.pendingSso", JSON.stringify({ verifier, state: stateValue, apiBaseUrl: base }));
      localStorage.setItem(STORED_API_URL_KEY, base);
      const url = new URL(apiPath(base, "/api/auth/sso/desktop/login"));
      url.searchParams.set("state", stateValue);
      url.searchParams.set("nonce", nonce);
      url.searchParams.set("code_challenge", challenge);
      platform.openLink(url.toString());
      setBusy(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "无法启动企业登录");
      setBusy(false);
    }
  }, [apiBaseUrl, platform]);

  const handleDesktopCallback = useCallback(async (rawUrl: string) => {
    let url: URL;
    try { url = new URL(rawUrl); } catch { return; }
    if (`${url.protocol}//${url.host}${url.pathname}` !== AUTH_CALLBACK) return;
    const pendingText = sessionStorage.getItem("uniemployee.desktop.pendingSso");
    sessionStorage.removeItem("uniemployee.desktop.pendingSso");
    if (!pendingText) { setError("登录请求已失效，请重新开始。"); return; }
    let pending: { verifier: string; state: string; apiBaseUrl: string };
    try { pending = JSON.parse(pendingText); } catch { setError("登录状态无效，请重新开始。"); return; }
    if (!url.searchParams.get("state") || url.searchParams.get("state") !== pending.state) {
      setError("企业登录 state 校验失败，请重新开始。"); return;
    }
    const code = url.searchParams.get("code");
    if (!code) { setError("企业登录没有返回授权码。"); return; }
    setBusy(true); setError(null);
    try {
      const result = await requestJson<LoginResult>(apiPath(pending.apiBaseUrl, "/api/auth/sso/desktop/exchange?desktop=true"), {
        method: "POST", body: JSON.stringify({ code, code_verifier: pending.verifier }),
      });
      await openSession({ token: result.token, refreshToken: result.refresh_token, apiBaseUrl: pending.apiBaseUrl, user: result.user }, true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "企业登录失败");
    } finally { setBusy(false); }
  }, [openSession]);

  const onDeepLink = useCallback((event: Event) => {
    if (!isDeepLinkBridgeEvent(event)) return;
    for (const value of event.detail.urls) void handleDesktopCallback(value);
  }, [handleDesktopCallback]);

  const processPendingDeepLinks = useCallback(() => {
    for (const value of takePendingDeepLinks(window, isDesktopAuthCallback)) void handleDesktopCallback(value);
  }, [handleDesktopCallback]);

  useWindowEvent(deepLinkBridgeEvent, onDeepLink, processPendingDeepLinks);

  const getEmployeeIdForSession = useCallback((sessionId: string) => {
    return employeeBySession[sessionId] ?? null;
  }, [employeeBySession]);

  const setEmployeeForSession = useCallback((sessionId: string, employeeId: string | null) => {
    const key = sessionId.trim();
    if (!key) return;
    if (employeeId && !employees.some((employee) => employee.employee_id === employeeId)) return;
    const next = { ...employeeBySessionRef.current };
    if (employeeId) next[key] = employeeId;
    else delete next[key];
    employeeBySessionRef.current = next;
    localStorage.setItem(STORED_SESSION_EMPLOYEES_KEY, JSON.stringify(next));
    setEmployeeBySession(next);
  }, [employees]);

  const contextValue = useMemo<UniEmployeeContextValue>(() => ({
    user: session?.user ?? null, employees, employeeBySession, getEmployeeIdForSession, setEmployeeForSession,
    refreshEmployees, getEmployeeAssistantContext, signIn, signOut,
  }), [employeeBySession, employees, getEmployeeAssistantContext, getEmployeeIdForSession, refreshEmployees, session?.user, setEmployeeForSession, signIn, signOut]);

  const showLoginSurface = loginOpen && status !== "ready";

  return (
    <UniEmployeeContext.Provider value={contextValue}>
      {sessionNotice ? <div role="status" className="fixed bottom-4 right-4 z-[121] max-w-md rounded-md border border-border bg-muted px-4 py-2 text-sm text-foreground">{sessionNotice}</div> : null}
      {error && !loginOpen ? (
        <div role="alert" className="fixed bottom-4 right-4 z-[121] flex max-w-md items-center gap-3 rounded-md bg-destructive px-4 py-2 text-sm text-destructive-foreground">
          <span className="min-w-0 flex-1">{error}</span>
          {canRetryRestore ? (
            <Button type="button" size="xs" variant="outline" className="shrink-0" onClick={retryRestore}>重新连接</Button>
          ) : null}
        </div>
      ) : null}
      {children}
      {showLoginSurface ? (
        <div className="fixed inset-0 z-[200] overflow-y-auto bg-background/85 backdrop-blur-sm">
          <div className="absolute right-4 top-4 z-[201]">
            <Button type="button" variant="ghost" size="icon" aria-label="暂不登录" onClick={closeLogin}>
              <span aria-hidden className="text-lg leading-none">×</span>
            </Button>
          </div>
          {status === "loading" ? (
            <main className="flex min-h-screen items-center justify-center bg-transparent text-sm text-muted-foreground">正在连接 UniEmployee…</main>
          ) : status === "change_password" ? (
            <PasswordChangeSurface error={error} busy={busy} onSubmit={handlePasswordChange} onSignOut={() => void signOut()} />
          ) : status === "signed_out" && !ssoReady ? (
            <main className="flex min-h-screen items-center justify-center bg-transparent text-sm text-muted-foreground">正在检查登录方式…</main>
          ) : (
            <LoginSurface apiBaseUrl={apiBaseUrl} setApiBaseUrl={setApiBaseUrl} error={error} busy={busy} ssoEnabled={ssoEnabled} onPasswordLogin={handlePasswordLogin} onSsoLogin={handleSsoLogin} />
          )}
        </div>
      ) : null}
    </UniEmployeeContext.Provider>
  );
}
