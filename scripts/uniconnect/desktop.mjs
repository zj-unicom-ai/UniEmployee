// Run the desktop app's real connector handler with an ephemeral login from stdin.
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
const requireServer = createRequire(new URL("../../desktop-workspace/apps/server/package.json", import.meta.url))
const { tsImport } = await import(requireServer.resolve("tsx/esm/api"))
const { createUniEmployeeConnectorMcpHandler } = await tsImport(
  "../../desktop-workspace/apps/server/src/uniemployee-connectors.ts", import.meta.url
)

const session = JSON.parse(readFileSync(0, "utf8"))
const handler = createUniEmployeeConnectorMcpHandler(() => session)
async function rpc(method, params = {}) {
  const request = new Request("http://127.0.0.1/uniemployee/connectors/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  })
  const { result } = await (await handler(request)).json()
  if (!result || result.isError) throw new Error("Desktop MCP request failed")
  return result
}
const { tools } = await rpc("tools/list")
const tool = tools.find(t => t.name.startsWith("ue_desk-list-service-tickets_"))
if (!tool?.annotations.readOnlyHint) throw new Error("Missing read-only desk tool")
const result = await rpc("tools/call", { name: tool.name, arguments: {} })
process.stdout.write(JSON.stringify(result.content))
