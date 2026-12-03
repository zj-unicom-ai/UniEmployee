import { useEffect, useRef, useState } from "react";
import { Blocks, CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { formatToolCallDuration } from "@/lib/tool-call-duration";
import { isToolPartInFlight } from "@/lib/tool-activity";
import { useOptionalMessageList } from "./message-list-provider";
import { useCurrentSessionActivityStatus } from "./current-tool-lifecycle-context";
import {
  appCreationProgress,
  appRead,
  isAppGuidePart,
  type AppCreationRun,
} from "@/react-app/domains/apps/app-creation-progress";
import { appBuilderResultFailed } from "@/react-app/domains/apps/built-mcp-app-model";
import { BuiltAppChatPreview } from "@/react-app/domains/apps/built-app-chat-preview";
import { DetailsToggle, TechnicalDetailsPanel } from "./capability-call-line";
import type { DynamicToolUIPart } from "ai";
import { t } from "@/i18n";

export function appBuildProblem(part: DynamicToolUIPart): string | null {
  if (part.state !== "output-error" || !part.errorText.trim()) return null;
  const sentences = part.errorText.replace(/\s+/g, " ").trim().split(/(?<=\.)\s+/);
  const reason = sentences.find((sentence) => !/compilation failed|^error:/i.test(sentence)) ?? sentences[0] ?? "";
  return reason
    .replace(/^Generated MCP Apps cannot /i, "Can’t ")
    .replace(/\.$/, "")
    .slice(0, 120) || null;
}

type StageState = "done" | "active" | "failed" | "pending";
type Stage = { key: string; label: string; state: StageState; notes?: string[] };

function appCreationStages(
  run: AppCreationRun,
  progress: ReturnType<typeof appCreationProgress>,
  editing: boolean,
  fixedProblems: string[],
  latestProblem: string | null,
): Stage[] {
  const discoveries = run.discoveries ?? [];
  const searches = discoveries.filter((part) => /(?:^|_)search_capabilities$/.test(part.toolName));
  const query = Reflect.get(Object(searches.at(-1)?.input), "query");
  const build = progress.build;
  const built = Boolean(progress.app || progress.builtUnrecorded);
  const building = Boolean(build && build.state !== "input-streaming");
  const writing = progress.stage === "writing" || Boolean(build) || (run.script !== undefined && run.script.kind !== "prepare");
  const checking = Boolean(run.preparation) || run.script?.kind === "prepare"
    || (discoveries.length > 0 && !searches.some(isToolPartInFlight));
  const preparationFailed = Boolean(run.preparation && appBuilderResultFailed(run.preparation) && !progress.preparation);
  const current = built ? Infinity : building || progress.failed || progress.unavailable ? 3 : writing ? 2 : checking ? 1 : 0;
  const stateOf = (index: number, failed = false): StageState => index < current
    ? "done"
    : index > current ? "pending" : failed ? "failed" : "active";
  const buildFailed = progress.failed || progress.unavailable;
  const buildStage: Stage = {
    key: "build",
    state: stateOf(3, buildFailed),
    label: buildFailed
      ? progress.unavailable ? t("app.builder_preview_unavailable_after_build") : latestProblem ? t("app.builder_build_failed_with_problem", { problem: latestProblem }) : t("app.builder_build_failed")
      : current > 3 ? t("app.builder_built_verified") : current === 3 ? t("app.builder_building_verifying") : t("app.builder_build_verify"),
    ...(fixedProblems.length > 0 ? { notes: fixedProblems.map((problem) => t("app.builder_fixed_note", { problem })) } : {}),
  };
  const readyStage: Stage = { key: "ready", state: built ? "done" : "pending", label: built ? t("app.builder_ready") : t("app.builder_open_beside_chat") };

  if (editing) {
    const read = discoveries.map(appRead).find(Boolean);
    return [
      { key: "read", state: "done", label: read?.title ? t("app.builder_read_named", { title: read.title }) : t("app.builder_read_app") },
      { key: "write", state: stateOf(2), label: current > 2 ? t("app.builder_wrote_changes") : current === 2 ? t("app.builder_writing_changes") : t("app.builder_write_changes") },
      buildStage,
      readyStage,
    ];
  }
  const count = progress.preparation?.tools.length;
  return [
    {
      key: "find",
      state: stateOf(0),
      label: current > 0
        ? searches.length === 1 && typeof query === "string" && query
          ? t("app.builder_searched_connections_for", { query })
          : searches.length > 1 ? t("app.builder_searched_connections_count", { count: searches.length })
            : discoveries.some(isAppGuidePart) ? t("app.builder_read_guide") : t("app.builder_chose_tools")
        : current === 0 ? t("app.builder_finding_tools") : t("app.builder_find_tools"),
    },
    {
      key: "check",
      state: stateOf(1, preparationFailed),
      label: preparationFailed
        ? t("app.builder_check_tools_failed")
        : current > 1
          ? count === undefined ? t("app.builder_tools_ready") : count === 0 ? t("app.builder_no_tools_needed") : t("app.builder_checked_tools", { count })
          : current === 1 ? t("app.builder_checking_tools") : t("app.builder_check_tools"),
    },
    { key: "write", state: stateOf(2), label: current > 2 ? t("app.builder_wrote_app") : current === 2 ? t("app.builder_writing_app") : t("app.builder_write_app") },
    buildStage,
    readyStage,
  ];
}

function StageMark({ state, running }: { state: StageState; running: boolean }) {
  if (state === "done") {
    return <CircleCheck className="size-4 shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />;
  }
  if (state === "failed") {
    return <CircleX className="size-4 shrink-0 text-destructive" strokeWidth={1.5} aria-hidden="true" />;
  }
  if (state === "active") {
    return <span className="inline-flex size-4 shrink-0 items-center justify-center gap-0.5 rounded-full border border-current text-foreground" aria-hidden="true">
      {[0, 1, 2].map(dot => <span key={dot} className={`size-0.5 rounded-full bg-current ${running ? "ow-app-progress-dot" : ""}`} style={{ animationDelay: `${dot * 160}ms` }} />)}
    </span>;
  }
  return <CircleDashed className="size-4 shrink-0 text-muted-foreground/60" strokeWidth={1.5} aria-hidden="true" />;
}

export function AppBuilderStep({
  run,
  active,
  activity = null,
  startedAt = null,
  completedAt = null,
}: {
  run: AppCreationRun;
  active: boolean;
  startedAt?: number | null;
  completedAt?: number | null;
  activity?: string | null;
}) {
  const context = useOptionalMessageList();
  const sessionActivity = useCurrentSessionActivityStatus();
  const waiting = active && sessionActivity === "waiting";
  const progress = appCreationProgress(
    run,
    active &&
      !context?.syncDegraded &&
      !waiting,
  );
  const parts = [...(run.executions ?? []), ...(run.attempts ?? []), ...(run.discoveries ?? []), ...(run.preparation ? [run.preparation] : []), ...run.builds];
  const starts = parts.flatMap((part) =>
    typeof part.callProviderMetadata?.openwork?.toolStartedAt === "number"
      ? [part.callProviderMetadata.openwork.toolStartedAt]
      : [],
  );
  const ends = parts.flatMap((part) =>
    typeof part.callProviderMetadata?.openwork?.toolCompletedAt === "number"
      ? [part.callProviderMetadata.openwork.toolCompletedAt]
      : [],
  );
  const firstObservedAt = useRef(Date.now());
  const beganAt = run.startedAt ?? (starts.length ? Math.min(...starts) : startedAt ?? firstObservedAt.current);
  const [now, setNow] = useState(Date.now);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const fixedProblems = [...(run.attempts ?? []), ...run.builds.slice(0, -1)].flatMap((part) => {
    const problem = appBuildProblem(part);
    return problem ? [problem] : [];
  });
  const latestProblem = progress.build ? appBuildProblem(progress.build) : null;
  useEffect(() => {
    if (!progress.running) return;
    setNow(Date.now());
    const interval = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(interval);
  }, [progress.running]);
  const terminal = progress.app || progress.builtUnrecorded || progress.failed || progress.unavailable;
  const endedAt = terminal ? (ends.length ? Math.max(...ends) : completedAt) : now;
  const elapsed = endedAt === null ? null : Math.max(0, endedAt - beganAt);
  const editing = Boolean(
    run.intent?.kind === "edit" ||
    run.script?.kind === "update" ||
    (progress.build && /(?:^|_)update_app$/.test(progress.build.toolName)),
  );
  const built = Boolean(progress.app || progress.builtUnrecorded);
  const title = progress.title ? `“${progress.title}”` : "";
  const stateKey = progress.builtUnrecorded
    ? "library"
    : progress.unavailable
      ? "preview_unavailable"
      : !progress.running && !built && !progress.failed && !progress.unavailable
      ? context?.syncDegraded ? "reconnecting" : waiting ? "waiting" : "paused"
      : null;
  const shownElapsed = elapsed !== null && (active || terminal || starts.length > 0) ? formatToolCallDuration(elapsed) : null;

  const stages = built ? [] : appCreationStages(run, progress, editing, fixedProblems, latestProblem);
  const details = detailsOpen ? (
    <div className="mt-2 flex flex-col gap-2">
      {parts.map((part) => (
        <TechnicalDetailsPanel key={part.toolCallId} part={part} />
      ))}
    </div>
  ) : null;

  const artifactSentence = built
    ? editing ? t("app.builder_updated_artifact", { title }) : t("app.builder_created_artifact", { title })
    : progress.title ?? (editing ? t("app.builder_artifact_changes") : t("app.builder_artifact"));
  const currentStage = stages.find((stage) => stage.state === "failed")
    ?? stages.find((stage) => stage.state === "active");
  const failedPart = [progress.build, run.preparation, run.script?.part].find(
    (part) => part && appBuilderResultFailed(part),
  );
  const problem = failedPart ? appBuildProblem(failedPart) : null;
  const stageLabel = currentStage?.key === "write"
    ? editing ? t("app.builder_writing_changes") : t("app.builder_writing_artifact")
    : currentStage?.key === "build" ? t("app.builder_building_artifact")
    : currentStage?.key === "check" ? t("app.builder_checking_connections")
    : t("app.builder_finding_connections");
  const subtitle = progress.failed
    ? t("app.builder_failed_review_details", { problem: problem ?? (failedPart?.state === "output-denied" ? t("app.builder_permission_denied") : editing ? t("app.builder_could_not_update") : t("app.builder_could_not_create")) })
    : progress.unavailable ? t("app.builder_preview_unavailable_review")
    : progress.builtUnrecorded ? t("app.builder_open_library")
    : built ? null
    : stateKey === "reconnecting" ? t("app.builder_reconnecting_resume")
    : stateKey === "waiting" ? t("app.builder_waiting_response_review")
    : stateKey === "paused" ? t("app.builder_paused_send_message")
    : stageLabel;
  return (
    <section
      className="group/step w-full min-w-0"
      data-app-builder-step
      data-artifact-progress
      data-app-creation-stage={progress.stage}
      aria-label={artifactSentence}
    >
      <div className="flex min-h-12 min-w-0 items-center gap-2 text-sm">
        <span className="shrink-0" aria-hidden="true">
          {built ? <Blocks className="size-4 text-muted-foreground" strokeWidth={1.5} />
            : <StageMark state={progress.failed || progress.unavailable ? "failed" : "active"} running={progress.running} />}
        </span>
        <div className="min-w-0 flex-1">
          <div className={`truncate ${built ? "text-muted-foreground" : "text-foreground"}`}>{artifactSentence}</div>
          <div
            className={`h-4 truncate text-xs ${progress.failed || progress.unavailable ? "text-destructive" : "text-muted-foreground"}`}
            data-app-builder-activity
            title={subtitle ?? undefined}
          >
            {subtitle}
          </div>
        </div>
        <span className="flex shrink-0 items-center gap-1">
          {shownElapsed ? <span className="text-xs tabular-nums text-muted-foreground/70" data-app-builder-elapsed>{shownElapsed}</span> : null}
          {progress.app && progress.build ? <BuiltAppChatPreview part={progress.build} compact /> : null}
          <DetailsToggle open={detailsOpen} onToggle={() => setDetailsOpen(!detailsOpen)} label={artifactSentence} alwaysVisible={!progress.running && !built} />
        </span>
      </div>
      {detailsOpen ? (
        <div className="mt-2 min-w-0">
          <ol className="flex flex-col gap-2 text-sm" aria-label={t("app.builder_stages_of", { title: artifactSentence })} data-app-builder-checklist>
            {appCreationStages(run, progress, editing, fixedProblems, latestProblem).map((stage) => (
              <li key={stage.key} className="flex min-w-0 flex-col" data-checklist-state={stage.state}>
                <span className="flex min-w-0 items-center gap-2">
                  <StageMark state={stage.state} running={progress.running} />
                  <span className={stage.state === "failed" ? "text-destructive" : "text-muted-foreground"}>{stage.label}</span>
                </span>
                {stage.notes?.map((note) => <span key={note} className="ml-6 text-muted-foreground">{note}</span>)}
                {stage.state === "active" ? <span className="ml-6 h-4 truncate text-xs text-muted-foreground">{progress.running ? activity : null}</span> : null}
              </li>
            ))}
          </ol>
          {details}
        </div>
      ) : null}
    </section>
  );
}
