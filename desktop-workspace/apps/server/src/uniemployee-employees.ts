import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

const names = new Set([
  "list_employees", "get_employee", "invoke_employee", "get_employee_run", "cancel_employee_run",
]);

type EmployeeAuth = { baseUrl: string; employeeToken?: string };
type FetchLike = (input: string | URL, init?: RequestInit) => Promise<Response>;

export function employeeTool(name: string) {
  return names.has(name);
}

async function withGateway<T>(
  auth: EmployeeAuth, fetchImpl: FetchLike, run: (client: Client) => Promise<T>,
): Promise<T> {
  if (!auth.employeeToken) throw new Error("当前平台未启用桌面数字员工，请检查版本或重新登录。");
  const client = new Client({ name: "UniEmployee Desktop", version: "1.0.0" });
  const transport = new StreamableHTTPClientTransport(new URL(auth.baseUrl + "/mcp/agent"), {
    requestInit: { headers: { Authorization: "Bearer " + auth.employeeToken }, redirect: "error" },
    fetch: (url, init) => {
      const timeout = AbortSignal.timeout(30_000);
      return fetchImpl(url, {
        ...init, redirect: "error", signal: init?.signal ? AbortSignal.any([timeout, init.signal]) : timeout,
      });
    },
  });
  try {
    await client.connect(transport);
    return await run(client);
  } catch {
    throw new Error("数字员工网关暂不可用。请检查登录及网络，已提交的任务请通过运行编号查询，避免重复提交。");
  } finally {
    await client.close();
  }
}

export async function listEmployeeTools(auth: EmployeeAuth, fetchImpl: FetchLike) {
  if (!auth.employeeToken) return [];
  return withGateway(auth, fetchImpl, async (client) => {
    const { tools } = await client.listTools();
    return tools.filter((tool) => employeeTool(tool.name)).map(({ name, description, inputSchema }) => ({
      name, inputSchema, description: "平台数字员工。" + (description ?? name),
      annotations: { readOnlyHint: name === "list_employees" || name.startsWith("get_") },
    }));
  });
}

export async function callEmployeeTool(
  auth: EmployeeAuth, fetchImpl: FetchLike, name: string, args: Record<string, unknown>,
) {
  if (!employeeTool(name)) throw new Error("不支持的数字员工操作。");
  return withGateway(auth, fetchImpl, async (client) => {
    const result = await client.callTool({ name, arguments: args });
    const data = result.structuredContent;
    const failed = data && typeof data === "object" && "error" in data;
    return { content: result.content, structuredContent: data, isError: result.isError === true || Boolean(failed) };
  });
}
