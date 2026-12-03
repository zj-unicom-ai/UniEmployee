import type { DynamicToolUIPart, ToolUIPart } from "ai"
import {
  isApplyPatchToolPart,
  isBashToolPart,
  isEditToolPart,
  isGlobToolPart,
  isGrepToolPart,
  isLspToolPart,
  isQuestionToolPart,
  isReadToolPart,
  isSkillToolPart,
  skillDisplayName,
  isTaskToolPart,
  isTodoWriteToolPart,
  isWebFetchToolPart,
  isWebSearchToolPart,
  isWriteToolPart,
} from "./build-in-tools"
import { parseFilename, truncateText } from "../components/tools/path"
import { t } from "@/i18n"

type AnyToolPart = ToolUIPart | DynamicToolUIPart

export function isToolPartInFlight(part: AnyToolPart): boolean {
  return part.state === "input-streaming" || part.state === "input-available"
}

export function sandboxRunningToolStep(part: AnyToolPart | undefined, running: boolean, step: string | null) {
  if (!running || !step || !part || !isToolPartInFlight(part)) return null;
  const name = part.type === "dynamic-tool" ? part.toolName : part.type.slice("tool-".length);
  const metadata = part.callProviderMetadata?.openwork;
  return name.startsWith("sandbox_") || metadata?.sandbox === true || metadata?.sandboxTool === true ? step : null;
}

function hostnameOf(url: string | undefined): string | undefined {
  if (!url) {
    return undefined
  }
  try {
    return new URL(url).hostname
  } catch {
    return undefined
  }
}

export function getToolActivityLabel(part: AnyToolPart): string {
  if (isBashToolPart(part)) {
    const description = part.input?.description?.trim()
    return description ? truncateText(description, 64) : t("text_activity.running_command")
  }
  if (isReadToolPart(part)) {
    return t("text_activity.reading_file", { filename: parseFilename(part.input?.filePath) })
  }
  if (isEditToolPart(part)) {
    return t("text_activity.editing_file", { filename: parseFilename(part.input?.filePath) })
  }
  if (isWriteToolPart(part)) {
    return t("text_activity.writing_file", { filename: parseFilename(part.input?.filePath) })
  }
  if (isApplyPatchToolPart(part)) {
    return t("text_activity.applying_changes")
  }
  if (isGrepToolPart(part) || isGlobToolPart(part)) {
    const pattern = part.input?.pattern?.trim()
    return pattern
      ? t("text_activity.searching_for", { query: truncateText(pattern, 44) })
      : t("text_activity.searching_files")
  }
  if (isLspToolPart(part)) {
    return t("text_activity.inspecting_file", { filename: parseFilename(part.input?.filePath) })
  }
  if (isSkillToolPart(part)) {
    const name = skillDisplayName(part.input)
    return name ? t("text_activity.loading_skill", { name }) : t("text_activity.loading_skill_generic")
  }
  if (isTodoWriteToolPart(part)) {
    return t("text_activity.updating_plan")
  }
  if (isWebFetchToolPart(part)) {
    const host = hostnameOf(part.input?.url)
    return host ? t("text_activity.reading_site", { site: host }) : t("text_activity.fetching_page")
  }
  if (isWebSearchToolPart(part)) {
    const query = part.input?.query?.trim()
    return query
      ? t("text_activity.searching_web_for", { query: truncateText(query, 44) })
      : t("text_activity.searching_web")
  }
  if (isQuestionToolPart(part)) {
    return t("text_activity.asking_question")
  }
  if (isTaskToolPart(part)) {
    const description = part.input?.description?.trim()
    return description
      ? t("text_activity.running_agent_for", { description: truncateText(description, 56) })
      : t("text_activity.running_agent")
  }
  if (part.type === "dynamic-tool") {
    return t("text_activity.running_tool", { name: part.toolName.replace(/[_-]+/g, " ") })
  }
  return t("text_activity.working")
}

export function sandboxGroupTag(ranInSandbox: readonly boolean[]): { kind: "all" } | { kind: "some"; count: number } | null {
  const count = ranInSandbox.filter(Boolean).length;
  if (count === 0) return null;
  return count === ranInSandbox.length ? { kind: "all" } : { kind: "some", count };
}
