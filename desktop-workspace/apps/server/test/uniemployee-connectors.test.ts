import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

import { createUniEmployeeConnectorMcpHandler } from "../src/uniemployee-connectors.js";

const apiBaseUrl = "https://employee.example.test";

function connectorToolName(connectorId: string, toolName: string): string {
  const digest = createHash("sha256").update(`${connectorId}\u001f${toolName}`).digest("hex").slice(0, 8);
  const readable = toolName.replace(/[^a-zA-Z0-9_-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 44) || "tool";
  return `ue_${readable}_${digest}`;
}

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
}

test("personal connector MCP tools list and invoke through the signed-in user's platform session", async () => {
  const requests: Array<{ url: URL; init?: RequestInit }> = [];
  const handler = createUniEmployeeConnectorMcpHandler(
    () => ({ apiBaseUrl, refreshToken: "user-refresh-token" }),
    async (input, init) => {
      const url = new URL(String(input));
      requests.push({ url, init });
      if (url.pathname === "/api/auth/desktop/refresh") return jsonResponse({ token: "short-lived-access-token" });
      assert.equal(new Headers(init?.headers).get("authorization"), "Bearer short-lived-access-token");
      if (url.pathname === "/api/connectors/desktop") {
        return jsonResponse({ items: [
          { id: "notion", name: "Notion", status: "connected" },
          { id: "slack", name: "Slack", status: "disconnected" },
        ] });
      }
      if (url.pathname === "/api/connectors/notion/tools") {
        return jsonResponse({ tools: [{
          name: "search_pages",
          title: "Search pages",
          description: "Search the user's Notion pages.",
          read_only: true,
          input_schema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] },
        }] });
      }
      if (url.pathname === "/api/connectors/notion/tools/search_pages/invoke") {
        assert.deepEqual(JSON.parse(String(init?.body)), { arguments: { query: "project notes" } });
        return jsonResponse({ tool: "search_pages", result: "Found 3 pages." });
      }
      throw new Error(`Unexpected platform request: ${url.pathname}`);
    },
  );

  const listResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  }));
  const list = await listResponse.json() as { result: { tools: Array<{ name: string; inputSchema: unknown; description: string }> } };
  assert.equal(list.result.tools.length, 1);
  assert.equal(list.result.tools[0].name, connectorToolName("notion", "search_pages"));
  assert.equal((list.result.tools[0].inputSchema as { required: string[] }).required[0], "query");
  assert.match(list.result.tools[0].description, /连接器：Notion/);
  assert.equal(requests.some(({ url }) => url.pathname.includes("employees")), false);

  const callResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 2,
      method: "tools/call",
      params: { name: connectorToolName("notion", "search_pages"), arguments: { query: "project notes" } },
    }),
  }));
  const call = await callResponse.json() as { result: { isError: boolean; content: Array<{ text: string }> } };
  assert.equal(call.result.isError, false);
  assert.equal(call.result.content[0].text, "Found 3 pages.");
  assert.equal(requests.some(({ url }) => url.pathname === "/api/connectors/notion/tools/search_pages/invoke"), true);
});

test("desktop keeps a connector visible when its provider access token needs refresh", async () => {
  const tool = connectorToolName("notion", "search_pages");
  const requests: string[] = [];
  const handler = createUniEmployeeConnectorMcpHandler(
    () => ({ apiBaseUrl, refreshToken: "user-refresh-token" }),
    async (input) => {
      const url = new URL(String(input));
      requests.push(url.pathname);
      if (url.pathname === "/api/auth/desktop/refresh") return jsonResponse({ token: "fresh-platform-token" });
      if (url.pathname === "/api/connectors/desktop") {
        return jsonResponse({ items: [{ id: "notion", name: "Notion", status: "refresh_required" }] });
      }
      if (url.pathname === "/api/connectors/notion/tools") {
        return jsonResponse({ tools: [{ name: "search_pages", read_only: true, input_schema: { type: "object" } }] });
      }
      if (url.pathname === "/api/connectors/notion/tools/search_pages/invoke") {
        return jsonResponse({ result: "Fresh results.", is_error: false });
      }
      throw new Error(`Unexpected platform request: ${url.pathname}`);
    },
  );

  const listedResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  }));
  const listed = await listedResponse.json() as { result: { tools: Array<{ name: string }> } };
  assert.equal(listed.result.tools[0]?.name, tool);

  const callResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: tool, arguments: {} } }),
  }));
  const call = await callResponse.json() as { result: { isError: boolean; content: Array<{ text: string }> } };
  assert.equal(call.result.isError, false);
  assert.equal(call.result.content[0]?.text, "Fresh results.");
  assert.ok(requests.includes("/api/connectors/notion/tools"));
  assert.ok(requests.includes("/api/connectors/notion/tools/search_pages/invoke"));
});

test("desktop preserves an explicit connector invocation error result", async () => {
  const tool = connectorToolName("notion", "search_pages");
  const handler = createUniEmployeeConnectorMcpHandler(
    () => ({ apiBaseUrl, refreshToken: "user-refresh-token" }),
    async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/api/auth/desktop/refresh") return jsonResponse({ token: "fresh-platform-token" });
      if (url.pathname === "/api/connectors/desktop") {
        return jsonResponse({ items: [{ id: "notion", name: "Notion", status: "connected" }] });
      }
      if (url.pathname === "/api/connectors/notion/tools") {
        return jsonResponse({ tools: [{ name: "search_pages", read_only: true, input_schema: { type: "object" } }] });
      }
      if (url.pathname === "/api/connectors/notion/tools/search_pages/invoke") {
        return jsonResponse({ result: "The provider rejected the query.", is_error: true });
      }
      throw new Error(`Unexpected platform request: ${url.pathname}`);
    },
  );

  const response = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: tool, arguments: {} } }),
  }));
  const call = await response.json() as { result: { isError: boolean; content: Array<{ text: string }> } };
  assert.equal(call.result.isError, true);
  assert.equal(call.result.content[0]?.text, "The provider rejected the query.");
});

test("signed-out desktop has no connector tools and cannot invoke a previously known tool", async () => {
  let platformRequestCount = 0;
  const handler = createUniEmployeeConnectorMcpHandler(
    () => null,
    async () => {
      platformRequestCount += 1;
      throw new Error("The signed-out desktop must not access the platform.");
    },
  );

  const listResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  }));
  const list = await listResponse.json() as { result: { tools: unknown[] } };
  assert.deepEqual(list.result.tools, []);

  const callResponse = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 2,
      method: "tools/call",
      params: { name: connectorToolName("notion", "search_pages"), arguments: {} },
    }),
  }));
  const call = await callResponse.json() as { result: { isError: boolean } };
  assert.equal(call.result.isError, true);
  assert.equal(platformRequestCount, 0);
});

test("MCP bridge rejects GET streams with the Streamable HTTP method response", async () => {
  const handler = createUniEmployeeConnectorMcpHandler(() => null);
  const response = await handler(new Request("http://127.0.0.1/uniemployee/connectors/mcp", { method: "GET" }));
  assert.equal(response.status, 405);
  assert.equal(response.headers.get("allow"), "POST");
});

test("desktop connector bridge speaks MCP Streamable HTTP to the OpenWork engine client", async () => {
  const tool = connectorToolName("github", "search_issues");
  const handler = createUniEmployeeConnectorMcpHandler(
    () => ({ apiBaseUrl, refreshToken: "user-refresh-token" }),
    async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/api/auth/desktop/refresh") return jsonResponse({ token: "short-lived-access-token" });
      if (url.pathname === "/api/connectors/desktop") {
        return jsonResponse({ items: [{ id: "github", name: "GitHub", status: "connected" }] });
      }
      if (url.pathname === "/api/connectors/github/tools") {
        return jsonResponse({ tools: [{ name: "search_issues", input_schema: { type: "object", properties: {} } }] });
      }
      if (url.pathname === "/api/connectors/github/tools/search_issues/invoke") {
        return jsonResponse({ result: "Found 2 issues." });
      }
      throw new Error(`Unexpected platform request: ${url.pathname}`);
    },
  );
  const transport = new StreamableHTTPClientTransport(new URL("http://127.0.0.1/uniemployee/connectors/mcp"), {
    fetch: async (input, init) => handler(new Request(input, init)),
  });
  const client = new Client({ name: "desktop-connector-test", version: "1.0.0" });
  try {
    await client.connect(transport);
    const catalog = await client.listTools();
    assert.equal(catalog.tools[0]?.name, tool);
    const result = await client.callTool({ name: tool, arguments: {} });
    assert.equal(result.isError, false);
    assert.equal(result.content[0]?.type, "text");
    assert.equal(result.content[0]?.text, "Found 2 issues.");
  } finally {
    await client.close();
  }
});

test("employee bridge renews per call, limits discovery and never forwards platform credentials", async () => {
  let refreshes = 0;
  const invoked: unknown[] = [];
  const handler = createUniEmployeeConnectorMcpHandler(
    () => ({ apiBaseUrl, refreshToken: "device-refresh" }),
    async (input, init) => {
      const url = new URL(input);
      if (url.pathname === "/api/auth/desktop/refresh") {
        assert.equal(url.searchParams.get("employee_gateway"), "true");
        return jsonResponse({ token: "platform", employee_token: "employee-" + ++refreshes });
      }
      if (url.pathname === "/api/connectors/desktop") return jsonResponse({}, 503);
      assert.equal(url.pathname, "/mcp/agent");
      assert.equal(new Headers(init?.headers).get("authorization"), "Bearer employee-" + refreshes);
      assert.equal(init?.redirect, "error");
      if (init?.method === "GET") return new Response(null, { status: 405 });
      const { id, method, params } = JSON.parse(String(init?.body));
      if (method === "notifications/initialized") return new Response(null, { status: 202 });
      function reply(result: unknown) { return jsonResponse({ jsonrpc: "2.0", id, result }); }
      if (method === "initialize") return reply({
        protocolVersion: params.protocolVersion, capabilities: { tools: {} },
        serverInfo: { name: "test", version: "1" },
      });
      if (method === "tools/list") return reply({ tools: [
        "list_employees", "get_employee", "invoke_employee", "get_employee_run", "cancel_employee_run",
        "execute_capability", "unknown",
      ].map(name => ({ name, inputSchema: { type: "object" } })) });
      assert.equal(method, "tools/call");
      invoked.push(params.arguments);
      const data = params.name === "invoke_employee"
        ? { status: "queued", run_id: "ar_1" } : { status: "done", answer: "已完成" };
      return reply({ content: [{ type: "text", text: JSON.stringify(data) }], structuredContent: data });
    },
  );
  const client = new Client({ name: "local-agent", version: "1" });
  try {
    await client.connect(new StreamableHTTPClientTransport(new URL("http://127.0.0.1/uniemployee/connectors/mcp"), {
      fetch: async (input, init) => handler(new Request(input, init)),
    }));
    const listed = await client.listTools();
    assert.deepEqual(listed.tools.map(t => t.name), [
      "list_employees", "get_employee", "invoke_employee", "get_employee_run", "cancel_employee_run",
    ]);
    const args = { employee_id: "helper", message: "分析", pinned_skills: ["summary"] };
    const run = await client.callTool({ name: "invoke_employee", arguments: args });
    assert.deepEqual(run.structuredContent, { status: "queued", run_id: "ar_1" });
    const result = await client.callTool({ name: "get_employee_run", arguments: { run_id: "ar_1" } });
    assert.deepEqual(result.structuredContent, { status: "done", answer: "已完成" });
    assert.deepEqual(invoked, [args, { run_id: "ar_1" }]);
    assert.equal(refreshes, 3);
  } finally {
    await client.close();
  }
});
