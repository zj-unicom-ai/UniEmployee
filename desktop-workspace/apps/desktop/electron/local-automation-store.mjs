import { randomUUID } from "node:crypto"
import Database from "better-sqlite3"
import { nextScheduledAt, validateSchedule } from "./local-automation-schedule.mjs"

function textField(value, name, max) {
  if (typeof value !== "string" || !value.trim() || value.length > max) throw new Error(`${name}不能为空或过长`)
  return value.trim()
}

function validateTask(value) {
  const schedule = validateSchedule(value?.schedule)
  const model = value?.model
  return {
    name: textField(value?.name, "名称", 120),
    instructions: textField(value?.instructions, "任务内容", 20000),
    workspaceId: textField(value?.workspaceId, "工作区", 256),
    model: { providerId: textField(model?.providerId, "模型提供商", 256), modelId: textField(model?.modelId, "模型", 256), variant: typeof model?.variant === "string" ? model.variant.slice(0, 256) : null },
    schedule,
  }
}

/** Persistent local task state. A run claimed before a crash is never retried automatically. */
export function createLocalAutomationStore(filename, now = Date.now) {
  const db = new Database(filename)
  db.pragma("journal_mode = WAL")
  if (db.pragma("user_version", { simple: true }) > 1) throw new Error("本地自动化数据库版本过新")
  db.exec(`CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, data TEXT NOT NULL, enabled INTEGER NOT NULL, next_at INTEGER, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, trigger TEXT NOT NULL, scheduled_at INTEGER, status TEXT NOT NULL, session_id TEXT, workspace_id TEXT, error TEXT, result TEXT, started_at INTEGER NOT NULL, finished_at INTEGER);
    CREATE UNIQUE INDEX IF NOT EXISTS runs_occurrence ON runs(task_id, scheduled_at) WHERE scheduled_at IS NOT NULL;
    CREATE INDEX IF NOT EXISTS runs_task ON runs(task_id, started_at DESC);`)
  db.pragma("user_version = 1")
  const taskFromRow = row => row ? { id: row.id, ...JSON.parse(row.data), enabled: !!row.enabled, nextAt: row.next_at, createdAt: row.created_at, updatedAt: row.updated_at } : null
  const runFromRow = row => ({ id: row.id, taskId: row.task_id, trigger: row.trigger, scheduledAt: row.scheduled_at, status: row.status, sessionId: row.session_id, workspaceId: row.workspace_id, error: row.error, result: row.result, startedAt: row.started_at, finishedAt: row.finished_at })
  const get = id => taskFromRow(db.prepare("SELECT * FROM tasks WHERE id = ?").get(id))
  const save = (input, id = null) => {
    const data = validateTask(input)
    const timestamp = now()
    if (data.schedule.kind === "once" && data.schedule.at <= timestamp) throw new Error("单次运行时间必须在未来")
    if (id) {
      const previous = get(id)
      if (!previous) throw new Error("任务不存在")
      const next = previous.enabled ? nextScheduledAt(data.schedule, timestamp) : null
      db.prepare("UPDATE tasks SET data=?, next_at=?, updated_at=? WHERE id=?").run(JSON.stringify(data), next, timestamp, id)
      return get(id)
    }
    const newId = randomUUID()
    db.prepare("INSERT INTO tasks VALUES (?, ?, 1, ?, ?, ?)").run(newId, JSON.stringify(data), nextScheduledAt(data.schedule, timestamp), timestamp, timestamp)
    return get(newId)
  }
  const setEnabled = (id, enabled) => {
    if (typeof enabled !== "boolean") throw new Error("启用状态无效")
    const task = get(id)
    if (!task) throw new Error("任务不存在")
    if (enabled && task.schedule.kind === "once" && task.schedule.at <= now()) throw new Error("单次运行时间已过，请先修改计划")
    db.prepare("UPDATE tasks SET enabled=?, next_at=?, updated_at=? WHERE id=?").run(enabled ? 1 : 0, enabled ? nextScheduledAt(task.schedule, now()) : null, now(), id)
    return get(id)
  }
  const claim = db.transaction((id, trigger) => {
    const task = get(id)
    if (!task) throw new Error("任务不存在")
    if (db.prepare("SELECT 1 FROM runs WHERE task_id=? AND status IN ('running','waiting')").get(id)) throw new Error("任务正在运行")
    const timestamp = now()
    const scheduledAt = trigger === "scheduled" ? task.nextAt : null
    if (trigger === "scheduled" && (!task.enabled || scheduledAt === null || scheduledAt > timestamp)) return null
    const runId = randomUUID()
    db.prepare("INSERT INTO runs (id, task_id, trigger, scheduled_at, status, workspace_id, started_at) VALUES (?, ?, ?, ?, 'running', ?, ?)").run(runId, id, trigger, scheduledAt, task.workspaceId, timestamp)
    if (trigger === "scheduled") {
      const next = nextScheduledAt(task.schedule, timestamp)
      db.prepare("UPDATE tasks SET next_at=?, enabled=?, updated_at=? WHERE id=?").run(next, next === null ? 0 : 1, timestamp, id)
    }
    return { id: runId, task }
  })
  return {
    list: () => db.prepare("SELECT * FROM tasks ORDER BY created_at DESC").all().map(taskFromRow),
    get, save, setEnabled,
    history: id => db.prepare("SELECT * FROM runs WHERE task_id=? ORDER BY started_at DESC LIMIT 100").all(id).map(runFromRow),
    due: () => db.prepare("SELECT id FROM tasks WHERE enabled=1 AND next_at IS NOT NULL AND next_at<=? ORDER BY next_at").all(now()).map(row => row.id),
    claim,
    session: (id, sessionId, workspaceId) => db.prepare("UPDATE runs SET session_id=?, workspace_id=? WHERE id=? AND status IN ('running','waiting')").run(sessionId, workspaceId, id),
    progress: (id, waiting) => db.prepare("UPDATE runs SET status=? WHERE id=? AND status IN ('running','waiting')").run(waiting ? "waiting" : "running", id),
    finish: (id, status, error = null, result = null) => db.prepare("UPDATE runs SET status=?, error=?, result=?, finished_at=? WHERE id=? AND status IN ('running','waiting')").run(status, error, result, now(), id),
    recover: () => db.prepare("UPDATE runs SET status='interrupted', error='应用退出时未记录会话，请检查工作区后再决定是否重试', finished_at=? WHERE status IN ('running','waiting') AND session_id IS NULL").run(now()),
    unsettled: () => db.prepare("SELECT * FROM runs WHERE status IN ('running','waiting') AND session_id IS NOT NULL").all().map(runFromRow),
    close: () => db.close(),
  }
}
