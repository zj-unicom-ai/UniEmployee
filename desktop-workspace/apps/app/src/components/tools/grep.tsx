"use client"

import { Tool } from "@/components/ui/tool"
import type { GrepToolPart } from "@/lib/build-in-tools"
import { parseFilename, toolDisplayTitle, truncateText } from "@/components/tools/path"
import { t } from "@/i18n"

interface GrepToolProps {
  part: GrepToolPart
}

function getGrepToolTitle(part: GrepToolPart): string | null {
  const pattern = part.input?.pattern?.trim() ?? ""

  if (part.state === "output-error") {
    return pattern
      ? t("text_activity.search_attempted_for", { query: truncateText(pattern, 44) })
      : t("text_activity.search_attempted")
  }

  if (part.state !== "output-available") {
    return null
  }

  return pattern ? t("text_activity.searched_for", { query: truncateText(pattern, 44) }) : t("text_activity.searched_code")
}

function getGrepToolDetail(part: GrepToolPart): string | undefined {
  const root = part.input?.path?.trim()
  if (!root) {
    return undefined
  }

  return t("text_activity.in_path", { path: parseFilename(root) })
}

export function GrepTool({ part }: GrepToolProps) {
  return (
    <Tool
      toolPart={part}
      title={toolDisplayTitle(getGrepToolTitle(part), getGrepToolDetail(part))}
    />
  )
}
