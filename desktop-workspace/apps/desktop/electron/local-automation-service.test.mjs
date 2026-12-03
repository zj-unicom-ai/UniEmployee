import { test } from "node:test"
import assert from "node:assert/strict"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createLocalAutomationService } from "./local-automation-service.mjs"

const input = { name: "本地任务", instructions: "执行任务", workspaceId: "local-workspace", model: { providerId: "local", modelId: "model" }, schedule: { kind: "daily", timezone: "UTC", hour: 9, minute: 0 } }
const wait = async condition => { for (let n = 0; n < 100; n++) { if (condition()) return; await new Promise(resolve => setTimeout(resolve, 10)) } throw new Error("timed out") }

test("manual execution tracks the local session, waiting and result", async () => {
  const dir = mkdtempSync(join(tmpdir(), "local-automation-"))
  let finish
  const service = createLocalAutomationService({ filename: join(dir, "tasks.db"), getLocalRuntime: async () => ({ baseUrl: "http://127.0.0.1", token: "local" }), execute: async (assignment, options) => {
    assert.equal(assignment.workspaceId, "local-workspace")
    options.onSessionCreated("session-1", "local-workspace")
    options.onWaiting("permission")
    await new Promise(resolve => { finish = resolve })
    return { resultSummary: "完成" }
  } })
  try {
    const task = service.save(input)
    const runId = service.run(task.id)
    await wait(() => service.history(task.id)[0].status === "waiting")
    assert.equal(service.history(task.id)[0].sessionId, "session-1")
    assert.throws(() => service.run(task.id), /正在运行/)
    finish()
    await wait(() => service.history(task.id)[0].status === "succeeded")
    assert.equal(service.history(task.id)[0].result, "完成")
    assert.equal(service.history(task.id)[0].id, runId)
  } finally { service.stop(); rmSync(dir, { recursive: true, force: true }) }
})

test("a stopped run is recorded as cancelled", async () => {
  const dir = mkdtempSync(join(tmpdir(), "local-automation-"))
  const service = createLocalAutomationService({ filename: join(dir, "tasks.db"), getLocalRuntime: async () => ({ baseUrl: "http://127.0.0.1", token: "local" }), execute: async (_, options) => new Promise((_, reject) => options.signal.addEventListener("abort", () => reject(new Error("cancelled")), { once: true })) })
  try {
    const task = service.save(input)
    const id = service.run(task.id)
    await new Promise(resolve => setTimeout(resolve, 10))
    service.cancel(id)
    await wait(() => service.history(task.id)[0].status === "cancelled")
  } finally { service.stop(); rmSync(dir, { recursive: true, force: true }) }
})


test("a missed schedule waits for the runtime and runs once after wake", async () => {
  const dir = mkdtempSync(join(tmpdir(), "local-automation-"))
  let time = Date.parse("2026-11-22T08:00:00Z")
  let ready = false
  let calls = 0
  const service = createLocalAutomationService({ filename: join(dir, "tasks.db"), now: () => time, getLocalRuntime: async () => ready ? { baseUrl: "http://127.0.0.1", token: "local" } : null, execute: async () => { calls++; return { resultSummary: "完成" } } })
  try {
    const task = service.save(input)
    time = Date.parse("2026-11-25T10:00:00Z")
    service.start()
    await new Promise(resolve => setTimeout(resolve, 20))
    assert.equal(service.history(task.id).length, 0)
    ready = true
    service.wake()
    await wait(() => service.history(task.id)[0]?.status === "succeeded")
    service.wake()
    await new Promise(resolve => setTimeout(resolve, 20))
    assert.equal(calls, 1)
    assert.equal(service.history(task.id).length, 1)
  } finally { service.stop(); rmSync(dir, { recursive: true, force: true }) }
})

test("restart observes an existing session without starting a new one", async () => {
  const dir = mkdtempSync(join(tmpdir(), "local-automation-"))
  const filename = join(dir, "tasks.db")
  const { createLocalAutomationStore } = await import("./local-automation-store.mjs")
  const original = createLocalAutomationStore(filename)
  const task = original.save(input)
  const run = original.claim(task.id, "manual")
  original.session(run.id, "existing-session", "local-workspace")
  original.close()
  let observed = null
  const service = createLocalAutomationService({ filename, getLocalRuntime: async () => ({ baseUrl: "http://127.0.0.1", token: "local" }), execute: async (assignment, options) => {
    observed = { sessionId: options.resumeSessionId, workspaceId: assignment.workspaceId }
    return { resultSummary: "原会话完成" }
  } })
  try {
    service.start()
    await wait(() => service.history(task.id)[0].status === "succeeded")
    assert.deepEqual(observed, { sessionId: "existing-session", workspaceId: "local-workspace" })
    assert.equal(service.history(task.id).length, 1)
  } finally { service.stop(); rmSync(dir, { recursive: true, force: true }) }
})

test("an unreadable session remains uncertain on restart", async () => {
  const dir = mkdtempSync(join(tmpdir(), "local-automation-"))
  const filename = join(dir, "tasks.db")
  const { createLocalAutomationStore } = await import("./local-automation-store.mjs")
  const original = createLocalAutomationStore(filename)
  const task = original.save(input)
  const run = original.claim(task.id, "manual")
  original.session(run.id, "existing-session", "local-workspace")
  original.close()
  const service = createLocalAutomationService({ filename, getLocalRuntime: async () => ({ baseUrl: "http://127.0.0.1", token: "local" }), execute: async () => { throw new Error("会话不可读取") } })
  try {
    service.start()
    await wait(() => service.history(task.id)[0].status === "interrupted")
    assert.match(service.history(task.id)[0].error, /无法确认/)
    assert.equal(service.history(task.id).length, 1)
  } finally { service.stop(); rmSync(dir, { recursive: true, force: true }) }
})
