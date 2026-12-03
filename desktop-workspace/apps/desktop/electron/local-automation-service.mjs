import { createLocalAutomationStore } from "./local-automation-store.mjs"
import { executeDesktopAutomation } from "./automation-runner.mjs"
import { connectionBlockerMessage } from "@openwork/headless-threads"

export function createLocalAutomationService(options) {
  const store = createLocalAutomationStore(options.filename, options.now)
  const active = new Map()
  let timer = null
  let stopped = false
  let ticking = false
  let recoveryStarted = false
  store.recover()
  const execute = options.execute ?? executeDesktopAutomation
  const launch = (claimed, resumeSessionId = null, originalWorkspaceId = null) => {
    const { task } = claimed
    const controller = new AbortController()
    active.set(claimed.id, controller)
    const assignment = { automationName: task.name, instructions: task.instructions, workspaceId: originalWorkspaceId ?? task.workspaceId, model: task.model, timeoutMs: 60 * 60 * 1000 }
    void Promise.resolve().then(() => execute(assignment, {
      getLocalRuntime: options.getLocalRuntime,
      signal: controller.signal,
      ...(resumeSessionId ? { resumeSessionId } : {}),
      onSessionCreated: (sessionId, workspaceId) => store.session(claimed.id, sessionId, workspaceId),
      onWaiting: waiting => store.progress(claimed.id, waiting),
    })).then(result => {
      store.finish(claimed.id, result.connectionBlocker ? "failed" : "succeeded", result.connectionBlocker ? connectionBlockerMessage(result.connectionBlocker) : null, result.resultSummary ?? null)
    }).catch(error => {
      if (typeof error?.sessionId === "string") store.session(claimed.id, error.sessionId, error.workspaceId ?? task.workspaceId)
      const status = controller.signal.aborted ? (stopped ? "interrupted" : "cancelled") : resumeSessionId ? "interrupted" : "failed"
      const message = resumeSessionId && status === "interrupted" ? `无法确认已有会话的状态，请检查会话：${String(error?.message ?? error)}` : String(error?.message ?? error)
      store.finish(claimed.id, status, message.slice(0, 4000))
    }).finally(() => { active.delete(claimed.id) })
    return claimed.id
  }
  const run = (id, trigger = "manual") => {
    if (stopped) throw new Error("自动化服务已停止")
    const claimed = store.claim(id, trigger)
    return claimed ? launch(claimed) : null
  }
  const tick = async () => {
    if (stopped || ticking) return
    ticking = true
    try {
      const local = await options.getLocalRuntime()
      if (stopped || !local?.baseUrl || !local?.token) return
      if (!recoveryStarted) {
        recoveryStarted = true
        for (const previous of store.unsettled()) {
          const task = store.get(previous.taskId)
          if (task && previous.sessionId && previous.workspaceId) launch({ id: previous.id, task }, previous.sessionId, previous.workspaceId)
          else store.finish(previous.id, "interrupted", "无法找到原来的工作区或会话，请检查后再决定是否重试")
        }
      }
      for (const id of store.due()) {
        try { run(id, "scheduled") } catch (error) { options.log?.(`本地自动化调度失败: ${String(error?.message ?? error)}`) }
      }
    } catch (error) {
      options.log?.(`本地运行时未就绪: ${String(error?.message ?? error)}`)
    } finally { ticking = false }
  }
  return {
    start() { if (!timer && !stopped) { void tick(); timer = setInterval(() => void tick(), 30_000); timer.unref?.() } },
    wake() { void tick() },
    stop() { stopped = true; if (timer) clearInterval(timer); for (const controller of active.values()) controller.abort(); },
    list: store.list,
    save: store.save,
    setEnabled: store.setEnabled,
    history: store.history,
    run,
    cancel(runId) { const controller = active.get(runId); if (!controller) throw new Error("该运行已结束或无法取消"); controller.abort() },
  }
}
