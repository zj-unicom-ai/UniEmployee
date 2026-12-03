import { useEffect, useMemo, useState, type ReactNode } from "react"
import type { ComputerCrewMember } from "@openwork/types/desktop-ipc"
import { ComputerCrew } from "./computer-crew"
import type { DynamicToolUIPart } from "ai"
import { ChevronRight, CodeXml, ExternalLink, FileText, FolderOpen, Monitor, MoreHorizontal, Paperclip, Pause, PictureInPicture2, Play } from "lucide-react"

import { desktopBridge } from "@/app/lib/desktop"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Image } from "@/components/ui/image"
import { toast } from "@/components/ui/sonner"
import { isToolPartInFlight } from "@/lib/tool-activity"
import { formatToolCallDuration } from "@/lib/tool-call-duration"
import { cn, formatFileSize } from "@/lib/utils"
import { computerHandedBackFiles, type ComputerActionMark, type ComputerFolderFile, type ComputerSessionHistory as History } from "@/lib/computer-session-history"
import { encodeComposerMentionValue } from "@/react-app/domains/session/surface/composer/mention-encoding"
import { getComposerDraft, getComposerMentions, useComposerStateStore } from "@/react-app/domains/session/surface/composer-state-store"
import { t } from "@/i18n"

export type SavedFileActions = {
  open: (path: string) => void
  reveal: (path: string) => void
  attach: (path: string) => void
  list?: () => Promise<ComputerFolderFile[]>
}

export function attachFileToComposer(sessionId: string, path: string) {
  const state = useComposerStateStore.getState()
  const draft = getComposerDraft(state, sessionId)
  const mentions = getComposerMentions(state, sessionId)
  const token = `@${encodeComposerMentionValue(path)}`
  if (mentions[path] !== "file" || !draft.includes(token)) {
    state.setDraft(sessionId, `${draft}${draft && !/\s$/.test(draft) ? " " : ""}${token} `)
    state.setMentions(sessionId, { ...mentions, [path]: "file" })
  }
  useComposerStateStore.setState({ pendingFocusSessionId: sessionId })
}

export function desktopSavedFileActions(sessionId: string): SavedFileActions {
  const show = (path: string, reveal: boolean) => void desktopBridge.computerOpenSavedFile({ sessionId, path, ...(reveal ? { reveal } : {}) }).then(result => {
    if (!result.ok) toast.error(result.error || t("computer.open_file_failed"))
    else if (result.action === "unavailable") toast.error(t("computer.file_no_longer_available"))
    else if (result.action === "revealed" && !reveal) toast.info(t("computer.file_shown_in_finder"))
  }, () => toast.error(t("computer.file_unreachable")))
  return { open: path => show(path, false), reveal: path => show(path, true), attach: path => attachFileToComposer(sessionId, path),
    list: () => desktopBridge.computerChatFiles({ sessionId }).then(result => result.files) }
}

const FILES_SHOWN = 2

const SPEEDS = [1, 2, 4, 0.5] as const

export function ComputerSessionHistory({ history, active, renderAction, live, fileActions, turnEndedAt = null, turnStartedAt = null, crew }: {
  history: History
  active: boolean
  renderAction: (part: DynamicToolUIPart) => ReactNode
  live?: { watching: boolean; onWatch: (watching: boolean) => void }
  fileActions?: SavedFileActions
  turnEndedAt?: number | null
  turnStartedAt?: number | null
  crew?: { members: readonly ComputerCrewMember[]; onOpen: (member: ComputerCrewMember) => void }
}) {
  const [folder, setFolder] = useState<ComputerFolderFile[]>([])
  const list = fileActions?.list
  const steps = history.parts.length
  useEffect(() => {
    let current = true
    void list?.().then(files => { if (current) setFolder(files) }, () => {})
    return () => { current = false }
  }, [list, steps, active, turnEndedAt])
  const handedBack = useMemo(() => computerHandedBackFiles(history, folder, turnEndedAt, turnStartedAt), [history, folder, turnEndedAt, turnStartedAt])
  const [allFiles, setAllFiles] = useState(false)
  const shownFiles = allFiles ? handedBack : handedBack.slice(0, FILES_SHOWN)
  const [open, setOpen] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [unavailable, setUnavailable] = useState<string | null>(null)
  const [size, setSize] = useState<{ url: string; width: number; height: number } | null>(null)
  const { frames, parts } = history
  const selectedIndex = selectedId === null ? frames.length - 1 : frames.findIndex(frame => frame.id === selectedId)
  const index = selectedIndex < 0 ? frames.length - 1 : selectedIndex
  const frame = frames[index]
  const latest = frames.at(-1)
  const currentFrameId = frame?.id
  const nextFrameId = frames[index + 1]?.id
  const unfinished = parts.some(isToolPartInFlight)
  const title = unfinished ? active ? t("computer.using_computer") : t("computer.status_unavailable") : t("computer.used_computer")
  const several = history.apps.length > 1

  useEffect(() => {
    if (!open || !playing) return
    const timer = setTimeout(() => {
      if (nextFrameId) setSelectedId(nextFrameId)
      else setPlaying(false)
    }, 1500 / speed)
    return () => clearTimeout(timer)
  }, [currentFrameId, nextFrameId, open, playing, speed])

  useEffect(() => {
    const pause = () => { if (document.hidden) setPlaying(false) }
    document.addEventListener("visibilitychange", pause)
    return () => document.removeEventListener("visibilitychange", pause)
  }, [])

  const select = (next: number) => {
    const target = frames[next]
    if (!target) return
    setPlaying(false)
    setSelectedId(next === frames.length - 1 ? null : target.id)
  }

  return (
    <Collapsible
      data-computer-session-history=""
      role="group"
      aria-label={t("computer.session_history")}
      className="w-full min-w-0 overflow-hidden rounded-xl border border-border bg-background"
      open={open}
      onOpenChange={value => {
        setOpen(value)
        if (!value) setPlaying(false)
      }}
    >
      <div className="flex min-w-0 items-center">
        <CollapsibleTrigger render={<Button variant="ghost" className="h-auto min-w-0 flex-1 justify-start gap-3 rounded-none p-3 text-left" />} aria-label={t("computer.view_session_history")}>
          <Monitor aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1">
            <span className={cn("block text-sm font-medium", unfinished && active && "animate-text-shimmer motion-reduce:animate-none")}>{title}</span>
            {(unfinished && active ? history.latest : history.purpose ?? history.latest)
              ? <span data-computer-session-description="" className="mt-0.5 block truncate text-xs font-normal text-muted-foreground">{unfinished && active ? history.latest : history.purpose ?? history.latest}</span> : null}
            <span className="mt-0.5 flex flex-wrap gap-x-3 text-xs font-normal text-muted-foreground">
              <span>{t("computer.action_count", { count: parts.length })}</span>
              {several ? <span data-computer-session-apps="">{history.apps.join(", ")}</span> : null}
              {history.durationMs !== null ? <span>{formatToolCallDuration(history.durationMs)}</span> : null}
            </span>
          </span>
          {latest ? <img src={latest.file.url} alt="" className="h-10 w-16 shrink-0 rounded object-contain" loading="lazy" decoding="async" /> : null}
          <ChevronRight aria-hidden="true" className={cn("size-4 shrink-0 text-muted-foreground transition-transform duration-150 ease-out motion-reduce:transition-none", open && "rotate-90")} />
        </CollapsibleTrigger>
        {live ? <Button variant="ghost" size="sm" className="mr-2 shrink-0" aria-pressed={live.watching} onClick={() => live.onWatch(!live.watching)}>
          <PictureInPicture2 aria-hidden="true" />{live.watching ? t("computer.hide_live_view") : t("computer.watch_live")}
        </Button> : null}
      </div>
      {crew ? <ComputerCrew members={crew.members} onOpen={crew.onOpen} /> : null}
      {handedBack.length > 0 ? <div data-computer-saved-files="" className="border-t border-border px-3 py-2">
        <ul aria-label={t("computer.saved_files")} className="space-y-1">
          {shownFiles.map(file => <li key={file.path} data-computer-saved-file="" className="flex min-w-0 items-center gap-2">
            <FileText aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate text-sm" title={file.path}>{file.name}</span>
            <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{formatFileSize(file.bytes)}</span>
            {fileActions ? <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="ghost" size="icon-xs" className="shrink-0 text-muted-foreground" aria-label={t("computer.actions_for_file", { name: file.name })} />}>
                <MoreHorizontal aria-hidden="true" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="min-w-40">
                <DropdownMenuItem onClick={() => fileActions.open(file.path)}><ExternalLink aria-hidden="true" />{t("common.open_file")}</DropdownMenuItem>
                <DropdownMenuItem onClick={() => fileActions.reveal(file.path)}><FolderOpen aria-hidden="true" />{t("workspace_list.reveal_finder")}</DropdownMenuItem>
                <DropdownMenuItem onClick={() => fileActions.attach(file.path)}><Paperclip aria-hidden="true" />{t("computer.attach_to_chat")}</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu> : null}
          </li>)}
        </ul>
        {handedBack.length > FILES_SHOWN ? <Button data-computer-saved-files-toggle="" variant="ghost" size="xs" className="mt-1 text-muted-foreground" aria-expanded={allFiles} onClick={() => setAllFiles(value => !value)}>
          <ChevronRight aria-hidden="true" className={cn("transition-transform duration-150 ease-out motion-reduce:transition-none", allFiles && "rotate-90")} />
          {allFiles ? t("computer.show_fewer") : t("computer.show_more", { count: handedBack.length - FILES_SHOWN })}
        </Button> : null}
      </div> : null}
      <CollapsibleContent>
        <div className="space-y-3 border-t border-border p-3">
          <Collapsible>
            {frame ? <>
              {unavailable === frame.file.url ? <p className="py-6 text-sm text-muted-foreground" role="status">{t("computer.view_unavailable")}</p> : <div className="relative mx-auto w-fit max-w-full">
                <Image
                  key={frame.id}
                  src={frame.file.url}
                  alt={t("computer.captured_view_alt", { index: index + 1, app: several && frame.app ? `${frame.app}，` : "", label: frame.label })}
                  previewMaxHeight={0}
                  previewMaxWidth={0}
                  className="block h-auto max-h-80 w-auto max-w-full rounded-md bg-muted/30"
                  onLoad={event => setSize({ url: frame.file.url, width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}
                  onError={() => { setUnavailable(frame.file.url); setPlaying(false) }}
                />
                {size?.url === frame.file.url && size.width > 0 && size.height > 0 && frame.marks.length > 0
                  ? <ActionMarks marks={frame.marks} width={size.width} height={size.height} /> : null}
              </div>}
              <div data-computer-view-step="" className="pt-2 text-xs">
                <p className="font-medium text-foreground">{several && frame.app ? <span data-computer-view-app="" className="text-muted-foreground">{frame.app} · </span> : null}{frame.label}</p>
                {frame.thinking ? <p className="mt-0.5 line-clamp-3 whitespace-pre-line text-muted-foreground">{frame.thinking}</p> : null}
              </div>
              <div className="group flex min-w-0 items-center gap-3 pt-2">
                <Button variant="ghost" size="icon-sm" aria-label={playing ? t("computer.pause_captured_views") : t("computer.play_captured_views")} disabled={frames.length < 2} onClick={() => {
                  if (playing) setPlaying(false)
                  else { if (index === frames.length - 1) setSelectedId(frames[0]!.id); setPlaying(true) }
                }}>{playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}</Button>
                <input type="range" min={0} max={frames.length - 1} step={1} value={index} disabled={frames.length < 2} aria-label={t("computer.browse_captured_views")} aria-valuetext={t("computer.captured_view_position", { index: index + 1, count: frames.length, label: frame.label })} className="min-w-0 flex-1 accent-foreground" onInput={event => select(Number(event.currentTarget.value))} />
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground" data-computer-view-count="">{index + 1} / {frames.length}</span>
                <Button variant="ghost" size="xs" className="shrink-0 tabular-nums text-muted-foreground" aria-label={t("computer.playback_speed", { speed })} disabled={frames.length < 2}
                  onClick={() => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]!)}>{speed}×</Button>
                <CollapsibleTrigger render={<Button variant="ghost" size="icon-xs" className="text-muted-foreground opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 pointer-coarse:opacity-100" />} aria-label={t("computer.view_actions")}><CodeXml aria-hidden="true" /></CollapsibleTrigger>
              </div>
            </> : <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">{t("computer.no_captured_views")}</p>
              <CollapsibleTrigger render={<Button variant="ghost" size="sm" />} aria-label={t("computer.view_actions")}>{t("computer.view_actions")}</CollapsibleTrigger>
            </div>}
            <CollapsibleContent><div className="space-y-2 pt-3">{parts.map(part => <div key={part.toolCallId}>{renderAction(part)}</div>)}</div></CollapsibleContent>
          </Collapsible>
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}

function ActionMarks({ marks, width, height }: { marks: ComputerActionMark[]; width: number; height: number }) {
  const radius = Math.max(width, height) * 0.012
  return (
    <svg data-computer-action-marks="" aria-hidden="true" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="pointer-events-none absolute inset-0 size-full text-primary">
      {marks.map((mark, index) => mark.kind === "point"
        ? <g key={index}>
          <circle cx={mark.x} cy={mark.y} r={radius * 1.8} className="fill-current opacity-20" />
          <circle cx={mark.x} cy={mark.y} r={radius * 0.6} className="fill-current" />
        </g>
        : <g key={index}>
          <polyline points={mark.points.map(point => `${point.x},${point.y}`).join(" ")} className="fill-none stroke-current" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          <circle cx={mark.points[0]!.x} cy={mark.points[0]!.y} r={radius * 0.6} className="fill-current" />
        </g>)}
    </svg>
  )
}
