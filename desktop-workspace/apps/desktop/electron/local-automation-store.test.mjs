import { test } from "node:test"
import assert from "node:assert/strict"
import { createLocalAutomationStore } from "./local-automation-store.mjs"

const input = { name: "测试", instructions: "整理文件", workspaceId: "workspace", model: { providerId: "local", modelId: "model" }, schedule: { kind: "daily", timezone: "UTC", hour: 9, minute: 0 } }

test("claim persists one occurrence, advances from current time, and prevents concurrent runs", () => {
  let time = Date.parse("2026-11-22T08:00:00Z")
  const store = createLocalAutomationStore(":memory:", () => time)
  const task = store.save(input)
  time = Date.parse("2026-11-25T10:00:00Z")
  assert.deepEqual(store.due(), [task.id])
  const run = store.claim(task.id, "scheduled")
  assert.equal(new Date(store.get(task.id).nextAt).toISOString(), "2026-11-26T09:00:00.000Z")
  assert.throws(() => store.claim(task.id, "manual"), /正在运行/)
  store.session(run.id, "session", "workspace")
  store.progress(run.id, "permission")
  assert.equal(store.history(task.id)[0].status, "waiting")
  store.recover()
  assert.equal(store.history(task.id)[0].status, "waiting")
  assert.equal(store.unsettled()[0].sessionId, "session")
  assert.equal(store.history(task.id)[0].sessionId, "session")
  assert.equal(store.due().length, 0)
  store.close()
})

test("pause, edit, manual run and validation", () => {
  const time = Date.parse("2026-11-22T08:00:00Z")
  const store = createLocalAutomationStore(":memory:", () => time)
  assert.throws(() => store.save({ ...input, workspaceId: "" }))
  const task = store.save(input)
  store.setEnabled(task.id, false)
  assert.equal(store.get(task.id).nextAt, null)
  store.save({ ...input, name: "新名称" }, task.id)
  const run = store.claim(task.id, "manual")
  store.finish(run.id, "succeeded", null, "完成")
  assert.equal(store.history(task.id)[0].result, "完成")
  assert.equal(store.setEnabled(task.id, true).enabled, true)
  store.close()
})

test("a crash before recording a session is left uncertain, not retried", () => {
  const store = createLocalAutomationStore(":memory:")
  const task = store.save(input)
  store.claim(task.id, "manual")
  store.recover()
  assert.equal(store.history(task.id)[0].status, "interrupted")
  assert.equal(store.unsettled().length, 0)
  store.close()
})
