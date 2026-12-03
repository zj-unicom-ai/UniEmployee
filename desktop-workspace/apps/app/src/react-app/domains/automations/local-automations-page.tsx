/** @jsxImportSource react */
import { useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router"
import type { LocalAutomation, LocalAutomationInput, LocalAutomationRun, LocalSchedule } from "@openwork/types/desktop-ipc"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { toast } from "@/components/ui/sonner"
import { workspaceSessionRoute } from "@/react-app/shell/workspace-routes"
import type { AutomationProviderCatalog } from "./automation-model-options"

const labels: Record<LocalAutomationRun["status"], string> = { running: "运行中", waiting: "等待处理", succeeded: "已完成", failed: "失败", cancelled: "已取消", interrupted: "状态待确认" }
const weekdays = ["日", "一", "二", "三", "四", "五", "六"]
const timeText = (time: number | null) => time === null ? "无" : new Date(time).toLocaleString()
const localInput = (time: number) => {
  const date = new Date(time)
  const pad = (part: number) => String(part).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
const initialSchedule = (): LocalSchedule => ({ kind: "daily", timezone: zone(), hour: 9, minute: 0 })
const scheduleText = (schedule: LocalSchedule) => {
  if (schedule.kind === "once") return `单次 · ${timeText(schedule.at)}`
  const time = `${String(schedule.hour).padStart(2, "0")}:${String(schedule.minute).padStart(2, "0")}`
  return schedule.kind === "daily" ? `每天 ${time} · ${schedule.timezone}` : `每周${schedule.daysOfWeek.map(day => weekdays[day]).join("、")} ${time} · ${schedule.timezone}`
}

export function LocalAutomationsPage(props: { workspaceId: string; providerCatalog?: AutomationProviderCatalog; defaultModel?: { providerID: string; modelID: string } | null }) {
  const bridge = window.__OPENWORK_ELECTRON__?.localAutomations
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editing, setEditing] = useState<LocalAutomationInput | null>(null)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const list = useQuery({ queryKey: ["local-automations"], queryFn: () => bridge!.list(), enabled: Boolean(bridge), refetchInterval: 5000 })
  const history = useQuery({ queryKey: ["local-automation-runs", selectedId], queryFn: () => bridge!.history(selectedId!), enabled: Boolean(bridge && selectedId), refetchInterval: 3000 })
  const refresh = async () => { await queryClient.invalidateQueries({ queryKey: ["local-automations"] }); await queryClient.invalidateQueries({ queryKey: ["local-automation-runs"] }) }
  const act = async (action: () => Promise<unknown>) => {
    setBusy(true)
    try { await action(); await refresh() } catch (error) { toast.error(error instanceof Error ? error.message : "操作失败") } finally { setBusy(false) }
  }
  const selected = list.data?.find(task => task.id === selectedId)
  const models = Object.entries(props.providerCatalog ?? {}).flatMap(([providerId, entries]) => Object.entries(entries).map(([modelId, model]) => ({ providerId, modelId, label: `${model.providerName || providerId} · ${model.name || modelId}` })))
  const begin = (task?: LocalAutomation) => {
    const model = props.defaultModel ? { providerId: props.defaultModel.providerID, modelId: props.defaultModel.modelID, variant: null } : models[0] ? { providerId: models[0].providerId, modelId: models[0].modelId, variant: null } : { providerId: "", modelId: "", variant: null }
    setEditingId(task?.id ?? null)
    setEditing(task ? { name: task.name, instructions: task.instructions, workspaceId: task.workspaceId, model: task.model, schedule: task.schedule } : { name: "", instructions: "", workspaceId: props.workspaceId, model, schedule: initialSchedule() })
  }
  const save = () => editing && act(async () => { const task = await bridge!.save(editing, editingId); setSelectedId(task.id); setEditing(null) })
  const schedule = editing?.schedule
  const updateSchedule = (next: LocalSchedule) => setEditing(current => current && { ...current, schedule: next })
  return <div className="mx-auto w-full max-w-5xl space-y-6 p-6">
    <div className="flex flex-wrap items-start justify-between gap-4"><div><h1 className="text-2xl font-semibold">本地自动化任务</h1><p className="mt-1 text-sm text-muted-foreground">在此电脑上按计划运行。应用关闭或电脑休眠时不会执行；重新启动或唤醒后，错过的计划最多补跑一次。</p></div><Button onClick={() => begin()} disabled={!props.workspaceId || busy}>新建任务</Button></div>
    {list.isError && <p role="alert" className="text-sm text-destructive">无法读取本地任务：{String(list.error)}</p>}
    {editing && schedule ? <div className="space-y-4 rounded-xl border bg-card p-5">
      <h2 className="text-lg font-semibold">{editingId ? "编辑任务" : "新建任务"}</h2>
      <div className="space-y-2"><Label htmlFor="local-auto-name">名称</Label><Input id="local-auto-name" value={editing.name} onChange={event => setEditing({ ...editing, name: event.target.value })} /></div>
      <div className="space-y-2"><Label htmlFor="local-auto-prompt">任务内容</Label><textarea id="local-auto-prompt" className="min-h-28 w-full rounded-md border bg-background p-3 text-sm" value={editing.instructions} onChange={event => setEditing({ ...editing, instructions: event.target.value })} /></div>
      <p className="text-sm text-muted-foreground">工作区：{editing.workspaceId || "请先选择工作区"}</p>
      <div className="space-y-2"><Label htmlFor="local-auto-model">模型</Label><select id="local-auto-model" className="h-10 w-full rounded-md border bg-background px-3 text-sm" value={JSON.stringify([editing.model.providerId, editing.model.modelId])} onChange={event => { const found = models.find(model => JSON.stringify([model.providerId, model.modelId]) === event.target.value); if (found) setEditing({ ...editing, model: { providerId: found.providerId, modelId: found.modelId, variant: null } }) }}>
        {!models.some(model => model.providerId === editing.model.providerId && model.modelId === editing.model.modelId) && <option value={JSON.stringify([editing.model.providerId, editing.model.modelId])}>{editing.model.providerId ? `${editing.model.providerId} / ${editing.model.modelId}` : "没有可用模型"}</option>}
        {models.map(model => <option key={JSON.stringify([model.providerId, model.modelId])} value={JSON.stringify([model.providerId, model.modelId])}>{model.label}</option>)}
      </select></div>
      <div className="grid gap-4 sm:grid-cols-2"><div className="space-y-2"><Label htmlFor="local-auto-frequency">运行频率</Label><select id="local-auto-frequency" className="h-10 w-full rounded-md border bg-background px-3 text-sm" value={schedule.kind} onChange={event => { const timezone = schedule.timezone; if (event.target.value === "once") updateSchedule({ kind: "once", timezone: zone(), at: Date.now() + 86400000 }); else if (event.target.value === "weekly") updateSchedule({ kind: "weekly", timezone, hour: 9, minute: 0, daysOfWeek: [1] }); else updateSchedule({ kind: "daily", timezone, hour: 9, minute: 0 }) }}><option value="once">单次</option><option value="daily">每天</option><option value="weekly">每周</option></select></div>
        <div className="space-y-2"><Label htmlFor="local-auto-time">运行时间</Label>{schedule.kind === "once" ? <Input id="local-auto-time" type="datetime-local" value={localInput(schedule.at)} onChange={event => { const at = new Date(event.target.value).getTime(); if (Number.isFinite(at)) updateSchedule({ ...schedule, at, timezone: zone() }) }} /> : <Input id="local-auto-time" type="time" value={`${String(schedule.hour).padStart(2, "0")}:${String(schedule.minute).padStart(2, "0")}`} onChange={event => { const [hour, minute] = event.target.value.split(":").map(Number); if (Number.isInteger(hour) && Number.isInteger(minute)) updateSchedule({ ...schedule, hour, minute }) }} />}</div></div>
      {schedule.kind === "weekly" && <div className="flex flex-wrap gap-3">{weekdays.map((day, index) => <label key={day} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={schedule.daysOfWeek.includes(index)} onChange={event => updateSchedule({ ...schedule, daysOfWeek: event.target.checked ? [...schedule.daysOfWeek, index] : schedule.daysOfWeek.filter(value => value !== index) })} />周{day}</label>)}</div>}
      <p className="text-sm text-muted-foreground">计划时区：{schedule.timezone}。模型和工具可能需要网络连接与已配置的凭据。</p>
      <div className="flex gap-2"><Button onClick={save} disabled={busy}>保存</Button><Button variant="outline" onClick={() => setEditing(null)}>取消</Button></div>
    </div> : null}
    <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"><section className="space-y-3"><h2 className="font-semibold">任务</h2>{!list.isLoading && !list.data?.length && <p className="text-sm text-muted-foreground">还没有任务。</p>}{list.data?.map(task => <button key={task.id} type="button" onClick={() => setSelectedId(task.id)} className={`w-full rounded-xl border p-4 text-left ${selectedId === task.id ? "border-primary" : ""}`}><span className="font-medium">{task.name}</span><span className="ml-2 text-xs text-muted-foreground">{task.enabled ? "已启用" : "已暂停"}</span><p className="mt-1 text-sm text-muted-foreground">下次运行：{timeText(task.nextAt)}</p></button>)}</section>
      <section className="space-y-3"><h2 className="font-semibold">{selected ? selected.name : "运行记录"}</h2>{selected && <><p className="whitespace-pre-wrap text-sm">{selected.instructions}</p><p className="text-sm text-muted-foreground">{scheduleText(selected.schedule)}<br />模型：{selected.model.providerId} / {selected.model.modelId}</p><div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => act(() => bridge!.run(selected.id))} disabled={busy}>立即运行</Button><Button size="sm" variant="outline" onClick={() => begin(selected)} disabled={busy}>编辑</Button><Button size="sm" variant="outline" onClick={() => act(() => bridge!.setEnabled(selected.id, !selected.enabled))} disabled={busy}>{selected.enabled ? "暂停" : "启用"}</Button></div>
        {history.isError && <p role="alert" className="text-sm text-destructive">无法读取运行记录：{String(history.error)}</p>}{history.data?.length === 0 && <p className="text-sm text-muted-foreground">暂无运行记录。</p>}{history.data?.map(run => <div key={run.id} className="space-y-2 rounded-xl border p-3 text-sm"><div className="flex justify-between gap-2"><span>{labels[run.status]}</span><span className="text-muted-foreground">{timeText(run.startedAt)}</span></div>{run.error && <p className="text-destructive">{run.error}</p>}{run.result && <p className="line-clamp-3 whitespace-pre-wrap">{run.result}</p>}<div className="flex gap-2">{run.sessionId && run.workspaceId && <Button size="sm" variant="outline" onClick={() => navigate(workspaceSessionRoute(run.workspaceId!, run.sessionId!))}>查看会话</Button>}{(run.status === "running" || run.status === "waiting") && <Button size="sm" variant="outline" disabled={busy} onClick={() => act(() => bridge!.cancel(run.id))}>停止</Button>}</div></div>)}</>}
      </section></div>
  </div>
}
