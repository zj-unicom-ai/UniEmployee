"use client"

import { useEffect, useMemo, useRef, useState } from "react"

import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible"
import { useMessageList } from "@/components/chat/message-list-provider"
import { taskChildSessionId, type TaskToolPart } from "@/lib/build-in-tools"
import { isToolPartInFlight } from "@/lib/tool-activity"
import { formatElapsedSeconds, getToolCallStartedAt, trackToolCallDuration } from "@/lib/tool-call-duration"
import { cn } from "@/lib/utils"
import { t } from "@/i18n"
import { useSessionActivityStore } from "@/react-app/domains/session/status/session-activity-store"
import { hasNoNewActivity } from "@/react-app/domains/session/status/session-progress"
import { statusKey } from "@/react-app/domains/session/sync/session-sync"
import { useQueryCacheSelection, useQueryCacheState } from "@/react-app/infra/query-cache-state"
import type { SessionStatus } from "@opencode-ai/sdk/v2/client"

type SubagentRunLineProps = {
  part: TaskToolPart
  className?: string
  parentActive?: boolean
}

export function subagentRunActivity(input: {
  permissionPending: boolean
  questionPending?: boolean
  retrying?: boolean
  resultPending?: boolean
  childFailed?: boolean
  noNewActivity?: boolean
  timingUnknown?: boolean
  syncDegraded?: boolean
  inFlight: boolean
  failed: boolean
}): "waiting-permission" | "waiting-question" | "waiting-result" | "waiting-start" | "retrying" | "no-new-activity" | "reconnecting" | "shimmer" | "failed" | "completed" {
  if (input.permissionPending) return "waiting-permission"
  if (input.questionPending) return "waiting-question"
  if (input.inFlight && input.retrying) return "retrying"
  if (input.inFlight && input.syncDegraded) return "reconnecting"
  if (input.failed || input.childFailed) return "failed"
  if (input.inFlight && input.resultPending) return "waiting-result"
  if (input.inFlight && input.timingUnknown) return "waiting-start"
  if (input.inFlight && input.noNewActivity) return "no-new-activity"
  if (input.inFlight) return "shimmer"
  return "completed"
}

export function agentName(slug: string): string {
  const words = slug.split(/[-_.\s]+/).filter(Boolean)
  if (words.length === 0) return t("session.subagent_agent")
  return words
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
}

export function isStoppedTaskError(errorText: string | undefined): boolean {
  return /abort|interrupt|cancel/i.test(errorText ?? "")
}

export function subagentChildRunning(runActive: boolean | undefined, status: SessionStatus | null | undefined): boolean {
  return runActive === true || status?.type === "busy" || status?.type === "retry"
}

export function useRunningSubagentIds(workspaceId: string, childSessionIds: readonly string[]): string[] {
  const runningByRecord = useSessionActivityStore((state) => {
    const records = state.recordsByWorkspaceId[workspaceId]
    return childSessionIds.filter((id) => records?.[id]?.runActive).join("\n")
  })
  const runningByEngineStatus = useQueryCacheSelection((queryClient) => childSessionIds
    .filter((id) => subagentChildRunning(false, queryClient.getQueryData<SessionStatus>(statusKey(workspaceId, id))))
    .join("\n"), "")
  return useMemo(() => {
    const running = new Set([...runningByRecord.split("\n"), ...runningByEngineStatus.split("\n")])
    return childSessionIds.filter((id) => running.has(id))
  }, [runningByRecord, runningByEngineStatus, childSessionIds])
}

export function useSubagentRunState(part: TaskToolPart, parentActive: boolean, workspaceId: string, syncDegraded: boolean) {
  const childSessionId = taskChildSessionId(part)
  const child = useSessionActivityStore((state) => (
    childSessionId
      ? state.recordsByWorkspaceId[workspaceId]?.[childSessionId]
      : undefined
  ))
  const childStatus = useQueryCacheState<SessionStatus | null>(
    childSessionId ? statusKey(workspaceId, childSessionId) : null, null,
  )
  const permissionPending = (child?.waitingPermissionIds.length ?? 0) > 0
  const questionPending = (child?.waitingQuestionIds.length ?? 0) > 0
  const childRunning = subagentChildRunning(child?.runActive, childStatus)
  const inFlight = isToolPartInFlight(part) || childRunning
  const isFailed = part.state === "output-error"
  const startedAt = childRunning && child && child.runStartedAt > 0 ? child.runStartedAt : getToolCallStartedAt(part)
  const lastProgressAt = child?.lastProgressAt || startedAt || 0
  const noNewActivity = hasNoNewActivity({
    active: inFlight, lastProgressAt, now: Date.now(),
  })
  const activity = subagentRunActivity({
    permissionPending, questionPending, retrying: childStatus?.type === "retry" || child?.retrying, noNewActivity,
    timingUnknown: startedAt === null,
    syncDegraded, inFlight, failed: isFailed,
    childFailed: child?.errorActive,
    resultPending: !childRunning && (Boolean(child && !child.runActive && child.runStatusAt > 0) || !parentActive),
  })
  const errorText = part.state === "output-error" ? part.errorText : undefined
  return {
    childSessionId, child, childRunning, inFlight, isFailed, permissionPending, questionPending,
    startedAt, activity, stoppedByError: isFailed && isStoppedTaskError(errorText),
  }
}

export function useElapsedSeconds(active: boolean, startedAt: number | null, syncDegraded: boolean, key?: string): number {
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  useEffect(() => {
    if (!active || startedAt === null || syncDegraded) return
    const update = () => {
      setElapsedSeconds(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)))
    }
    update()
    const interval = window.setInterval(update, 1000)
    return () => window.clearInterval(interval)
  }, [active, startedAt, key, syncDegraded])
  return elapsedSeconds
}

export function SubagentRunLine({ part, className, parentActive = true }: SubagentRunLineProps) {
  const [open, setOpen] = useState(false)
  const { onOpenSubagentSession, onStopSubagentSession, composerSubagentToolCallIds, syncDegraded, workspaceId } = useMessageList()
  const [stopping, setStopping] = useState(false)
  const [stopError, setStopError] = useState<string | null>(null)
  const stoppedByPerson = useRef(false)
  const {
    childSessionId, child, childRunning, inFlight, isFailed, permissionPending, questionPending,
    startedAt, activity, stoppedByError,
  } = useSubagentRunState(part, parentActive, workspaceId, syncDegraded)
  const duration = trackToolCallDuration(part)
  const elapsedSeconds = useElapsedSeconds(inFlight, startedAt, syncDegraded, part.toolCallId)
  const title = part.input?.description?.trim().slice(0, 160) || t("session.subagent_task")
  const stopped = stoppedByPerson.current || stoppedByError
  const agent = agentName(part.input?.subagent_type ?? "")
  const status = stopping ? t("session.subagent_stopping") : stopError ? t("session.subagent_stop_failed") : stopped && !childRunning ? t("session.subagent_stopped") : permissionPending
    ? t("session.subagent_permission_needed")
    : questionPending ? t("session.subagent_question_pending")
    : activity === "retrying" ? t("session.subagent_retrying")
    : activity === "failed" ? (stopped ? t("session.subagent_stopped") : t("session.subagent_reported_error"))
    : activity === "waiting-result" ? t("session.subagent_waiting_result")
    : activity === "waiting-start" ? t("session.subagent_waiting_update")
    : activity === "no-new-activity" ? t("session.subagent_waiting_updates")
    : inFlight
    ? syncDegraded
      ? t("session.subagent_reconnecting")
      : t("session.subagent_working_for", { duration: formatElapsedSeconds(elapsedSeconds) })
    : isFailed
      ? t("session.subagent_task_failed")
      : t("session.subagent_completed")

  const lines = (
    <>
      <span className="flex min-w-0 items-center gap-2">
        <span className={cn("min-w-0 truncate", activity === "shimmer" && "ow-text-shimmer")}>
          {title}
          <span className="text-muted-foreground/70"> · {t("session.subagent_agent_suffix", { agent })}</span>
        </span>
      </span>
      <span role={stopError ? "alert" : undefined} className={cn("min-w-0 truncate text-xs", permissionPending ? "font-medium text-amber-11" : "text-muted-foreground/70")}>
        {status}
        {!inFlight && !isFailed && duration ? ` · ${duration}` : ""}
      </span>
      {inFlight && child?.latestActivity ? (
        <span className="text-xs text-muted-foreground/70">{t("session.subagent_last_activity", { activity: child.latestActivity })}{child.lastProgressAt > 0 ? ` · ${t("session.subagent_ago", { duration: formatElapsedSeconds(Math.max(0, Math.floor((Date.now() - child.lastProgressAt) / 1000))) })}` : ""}</span>
      ) : null}
    </>
  )

  if (childSessionId && onOpenSubagentSession) {
    return (
      <div
        data-subagent-run={part.toolCallId}
        data-subagent-session-id={childSessionId}
        data-subagent-activity={activity}
        data-subagent-permission={permissionPending ? "pending" : undefined}
        className={cn("flex min-w-0 max-w-full items-start gap-2", className)}
      >
        <button
          type="button"
          className="group flex min-w-0 max-w-full cursor-pointer flex-col gap-0.5 text-start text-sm text-muted-foreground transition-colors hover:text-foreground"
          aria-label={t("session.subagent_open_chat", { title })}
          onClick={() => onOpenSubagentSession(childSessionId)}
        >
          {lines}
        </button>
        {childRunning && onStopSubagentSession && !composerSubagentToolCallIds.has(part.toolCallId) ? (
          <button
            type="button"
            data-subagent-stop=""
            disabled={stopping}
            aria-label={stopping ? t("session.subagent_stopping_named", { title }) : t("session.subagent_stop_named", { title })}
            className="mt-0.5 shrink-0 cursor-pointer rounded-md px-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:cursor-default disabled:opacity-50"
            onClick={() => {
              setStopError(null)
              setStopping(true)
              void Promise.resolve().then(() => onStopSubagentSession(childSessionId)).then(() => { stoppedByPerson.current = true }, error => {
                setStopError(error instanceof Error ? error.message : t("session.subagent_stop_failed"))
              }).finally(() => setStopping(false))
            }}
          >
            {t("text_activity.stop")}
          </button>
        ) : null}
      </div>
    )
  }

  return (
    <Collapsible
      data-subagent-run={part.toolCallId}
      data-subagent-activity={activity}
      data-subagent-permission={permissionPending ? "pending" : undefined}
      open={open}
      onOpenChange={setOpen}
      className={cn("min-w-0 max-w-full", className)}
    >
      <CollapsibleTrigger
        className="group flex min-w-0 max-w-full cursor-pointer flex-col gap-0.5 text-start text-sm text-muted-foreground transition-colors hover:text-foreground"
        aria-label={open ? t("session.subagent_hide_details", { title }) : t("session.subagent_show_details", { title })}
      >
        {lines}
      </CollapsibleTrigger>
      <CollapsibleContent className="h-(--collapsible-panel-height) overflow-hidden transition-[height] duration-150 ease-out data-starting-style:h-0 data-ending-style:h-0 [&[hidden]:not([hidden='until-found'])]:hidden">
        <div className="mt-2 flex flex-col gap-2 rounded-lg bg-muted p-2 text-xs">
          <span>{childSessionId ? t("session.subagent_chat_unavailable") : t("session.subagent_chat_not_ready")}</span>
          <span>{part.state === "output-available" ? t("session.subagent_output_received") : isFailed ? t("session.subagent_reported_error") : t("session.subagent_waiting_output")}</span>
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}
