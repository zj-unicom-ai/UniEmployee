import { createHash } from "node:crypto";

import { callEmployeeTool, employeeTool, listEmployeeTools } from "./uniemployee-employees.js";

type PlatformAuth = { baseUrl: string; token: string; employeeToken?: string };

type DesktopSession = {
  refreshToken?: string;
  apiBaseUrl?: string;
};

type ConnectorSessionProvider = () => Promise<DesktopSession | null> | DesktopSession | null;
type FetchLike = (input: string | URL, init?: RequestInit) => Promise<Response>;

type Connector = {
  id: string;
  name: string;
  description?: string;
  status?: string;
};

type ConnectorTool = {
  name: string;
  title?: string;
  description?: string;
  read_only?: boolean;
  input_schema?: Record<string, unknown>;
};

type ToolEntry = {
  name: string;
  title: string;
  description: string;
  inputSchema: Record<string, unknown>;
  annotations: { readOnlyHint: boolean };
  connectorId: string;
  remoteToolName: string;
};

type JsonRpcRequest = {
  jsonrpc?: string;
  id?: string | number | null;
  method?: string;
  params?: Record<string, unknown>;
};

const MCP_PROTOCOL_VERSION = "2025-11-25";
const REQUEST_TIMEOUT_MS = 30_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function loopback(hostname: string): boolean {
  const value = hostname.toLowerCase();
  return value === "localhost" || value === "127.0.0.1" || value === "[::1]" || value === "::1";
}

function apiBaseUrl(value: unknown): string {
  if (typeof value !== "string") throw new Error("UniEmployee 桌面登录地址无效。");
  let parsed: URL;
  try { parsed = new URL(value.trim()); } catch { throw new Error("UniEmployee 桌面登录地址无效。"); }
  if (parsed.username || parsed.password || parsed.search || parsed.hash
    || (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && loopback(parsed.hostname)))) {
    throw new Error("UniEmployee API 地址不符合安全要求。");
  }
  return `${parsed.origin}${parsed.pathname.replace(/\/+$/, "")}`;
}

function apiUrl(baseUrl: string, path: string): string {
  return `${baseUrl.replace(/\/+$/, "")}${path}`;
}

async function readJson(response: Response): Promise<unknown> {
  return await response.json().catch(() => null);
}

function errorMessage(value: unknown, fallback: string): string {
  if (isRecord(value)) {
    const detail = typeof value.detail === "string" ? value.detail : value.message;
    if (typeof detail === "string" && detail.trim()) return detail.trim().slice(0, 500);
  }
  return fallback;
}

async function refreshPlatformToken(
  session: DesktopSession,
  fetchImpl: FetchLike,
  employees = false,
): Promise<PlatformAuth> {
  const baseUrl = apiBaseUrl(session.apiBaseUrl);
  if (typeof session.refreshToken !== "string" || !session.refreshToken.trim()) {
    throw new Error("桌面端 UniEmployee 登录已失效，请重新登录。");
  }
  const response = await fetchImpl(apiUrl(baseUrl, "/api/auth/desktop/refresh" + (employees ? "?employee_gateway=true" : "")), {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: session.refreshToken }),
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
  const body = await readJson(response);
  if (!response.ok || !isRecord(body) || typeof body.token !== "string") {
    throw new Error(response.status === 401
      ? "桌面端 UniEmployee 登录已过期，请重新登录。"
      : errorMessage(body, "无法续期 UniEmployee 桌面登录。"));
  }
  const employeeToken = typeof body.employee_token === "string" ? body.employee_token : undefined;
  return { baseUrl, token: body.token, employeeToken };
}

async function platformRequest(
  baseUrl: string,
  token: string,
  path: string,
  fetchImpl: FetchLike,
  body?: Record<string, unknown>,
): Promise<unknown> {
  const response = await fetchImpl(apiUrl(baseUrl, path), {
    method: body ? "POST" : "GET",
    redirect: "error",
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
  const payload = await readJson(response);
  if (!response.ok) throw new Error(errorMessage(payload, `UniEmployee connector request failed (${response.status}).`));
  return payload;
}

function toolName(connectorId: string, name: string): string {
  const digest = createHash("sha256").update(`${connectorId}\u001f${name}`).digest("hex").slice(0, 8);
  const readable = name.replace(/[^a-zA-Z0-9_-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 44) || "tool";
  return `ue_${readable}_${digest}`;
}

async function connectorTools(
  auth: PlatformAuth,
  fetchImpl: FetchLike,
): Promise<{ baseUrl: string; token: string; tools: ToolEntry[] }> {
  const payload = await platformRequest(auth.baseUrl, auth.token, "/api/connectors/desktop", fetchImpl);
  const connectors = isRecord(payload) && Array.isArray(payload.items)
    ? payload.items.filter((item): item is Connector => isRecord(item)
      && typeof item.id === "string" && typeof item.name === "string"
      && (item.status === "connected" || item.status === "refresh_required"))
    : [];

  const results = await Promise.all(connectors.map(async (connector) => {
    try {
      const result = await platformRequest(
        auth.baseUrl,
        auth.token,
        `/api/connectors/${encodeURIComponent(connector.id)}/tools`,
        fetchImpl,
      );
      if (!isRecord(result) || !Array.isArray(result.tools)) return [];
      return result.tools.flatMap((raw): ToolEntry[] => {
        if (!isRecord(raw) || typeof raw.name !== "string" || !raw.name.trim()) return [];
        const tool = raw as ConnectorTool;
        const inputSchema = isRecord(tool.input_schema) && tool.input_schema.type === "object"
          ? tool.input_schema
          : { type: "object", properties: {} };
        return [{
          name: toolName(connector.id, tool.name),
          title: `${tool.title || tool.name} · ${connector.name}`,
          description: [
            `连接器：${connector.name}`,
            `工具：${tool.name}`,
            tool.description || "",
          ].filter(Boolean).join("\n"),
          inputSchema,
          annotations: { readOnlyHint: tool.read_only === true },
          connectorId: connector.id,
          remoteToolName: tool.name,
        }];
      });
    } catch {
      // An unavailable connector must not hide tools from other assigned connections.
      return [];
    }
  }));
  return { ...auth, tools: results.flat() };
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function rpcError(request: JsonRpcRequest, code: number, message: string): Record<string, unknown> {
  return { jsonrpc: "2.0", id: request.id ?? null, error: { code, message } };
}

async function handleRpcRequest(
  request: JsonRpcRequest,
  sessionProvider: ConnectorSessionProvider,
  fetchImpl: FetchLike,
): Promise<Record<string, unknown> | null> {
  if (request.jsonrpc !== "2.0" || typeof request.method !== "string") {
    return rpcError(request, -32600, "Invalid JSON-RPC request.");
  }
  if (!Object.hasOwn(request, "id")) {
    if (request.method.startsWith("notifications/")) return null;
    return rpcError(request, -32600, "A request id is required.");
  }

  if (request.method === "initialize") {
    const requestedVersion = isRecord(request.params) && typeof request.params.protocolVersion === "string"
      ? request.params.protocolVersion
      : MCP_PROTOCOL_VERSION;
    return {
      jsonrpc: "2.0",
      id: request.id,
      result: {
        protocolVersion: requestedVersion,
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "UniEmployee personal connectors", version: "1.0.0" },
      },
    };
  }
  if (request.method === "ping") return { jsonrpc: "2.0", id: request.id, result: {} };
  if (request.method === "tools/list") {
    try {
      const session = await sessionProvider();
      if (!session) return { jsonrpc: "2.0", id: request.id, result: { tools: [] } };
      const auth = await refreshPlatformToken(session, fetchImpl, true);
      const [connectors, employees] = await Promise.allSettled([
        connectorTools(auth, fetchImpl), listEmployeeTools(auth, fetchImpl),
      ]);
      if (connectors.status === "rejected" && (employees.status === "rejected" || !employees.value.length)) {
        throw connectors.reason;
      }
      const tools = connectors.status === "fulfilled"
        ? connectors.value.tools.map(({ connectorId: _id, remoteToolName: _name, ...tool }) => tool)
        : [];
      return {
        jsonrpc: "2.0",
        id: request.id,
        result: { tools: [...tools, ...(employees.status === "fulfilled" ? employees.value : [])] },
      };
    } catch (error) {
      return rpcError(request, -32603, error instanceof Error ? error.message : "读取个人连接器失败。");
    }
  }
  if (request.method === "tools/call") {
    const params = request.params;
    const name = params && typeof params.name === "string" ? params.name : "";
    const args = params && isRecord(params.arguments) ? params.arguments : {};
    try {
      const session = await sessionProvider();
      if (!session) throw new Error("请先登录 UniEmployee。");
      const auth = await refreshPlatformToken(session, fetchImpl, employeeTool(name));
      if (employeeTool(name)) {
        const result = await callEmployeeTool(auth, fetchImpl, name, args);
        return { jsonrpc: "2.0", id: request.id, result };
      }
      const listed = await connectorTools(auth, fetchImpl);
      const tool = listed.tools.find((item) => item.name === name);
      if (!tool) throw new Error("连接器已撤销或工具已不可用，请刷新工具目录后重试。");
      const result = await platformRequest(
        listed.baseUrl,
        listed.token,
        `/api/connectors/${encodeURIComponent(tool.connectorId)}/tools/${encodeURIComponent(tool.remoteToolName)}/invoke`,
        fetchImpl,
        { arguments: args },
      );
      const text = isRecord(result) && typeof result.result === "string"
        ? result.result
        : JSON.stringify(result);
      return {
        jsonrpc: "2.0",
        id: request.id,
        result: {
          content: [{ type: "text", text }],
          isError: isRecord(result) && result.is_error === true,
        },
      };
    } catch (error) {
      return {
        jsonrpc: "2.0",
        id: request.id,
        result: {
          content: [{ type: "text", text: error instanceof Error ? error.message : "连接器调用失败。" }],
          isError: true,
        },
      };
    }
  }
  if (request.method === "resources/list") return { jsonrpc: "2.0", id: request.id, result: { resources: [] } };
  if (request.method === "prompts/list") return { jsonrpc: "2.0", id: request.id, result: { prompts: [] } };
  return rpcError(request, -32601, `Method not found: ${request.method}`);
}

export function createUniEmployeeConnectorMcpHandler(
  sessionProvider: ConnectorSessionProvider,
  fetchImpl: FetchLike = fetch,
): (request: Request) => Promise<Response> {
  return async (request) => {
    if (request.method !== "POST") {
      return new Response("Method Not Allowed", { status: 405, headers: { Allow: "POST" } });
    }
    let payload: unknown;
    try { payload = await request.json(); } catch {
      return jsonResponse({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } }, 400);
    }
    const batch = Array.isArray(payload) ? payload : [payload];
    if (!batch.length || batch.some((item) => !isRecord(item))) {
      return jsonResponse({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "Invalid JSON-RPC request." } }, 400);
    }
    const responses = await Promise.all(batch.map((item) =>
      handleRpcRequest(item as JsonRpcRequest, sessionProvider, fetchImpl)));
    const visible = responses.filter((item): item is Record<string, unknown> => item !== null);
    if (!visible.length) return new Response(null, { status: 202, headers: { "Cache-Control": "no-store" } });
    return jsonResponse(Array.isArray(payload) ? visible : visible[0]);
  };
}
