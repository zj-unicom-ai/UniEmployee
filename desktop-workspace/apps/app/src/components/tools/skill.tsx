"use client"

import { Tool } from "@/components/ui/tool"
import { skillDisplayName, type SkillToolPart } from "@/lib/build-in-tools"
import { t } from "@/i18n"

interface SkillToolProps {
  part: SkillToolPart
}

function getSkillToolTitle(part: SkillToolPart): string | null {
  const name = skillDisplayName(part.input)

  if (part.state === "output-error") {
    return name ? t("text_activity.skill_use_failed", { name }) : t("text_activity.skill_use_failed_generic")
  }

  if (part.state !== "output-available") {
    return null
  }

  return name ? t("text_activity.using_skill", { name }) : t("text_activity.using_skill_generic")
}

export function SkillTool({ part }: SkillToolProps) {
  return <Tool toolPart={part} title={getSkillToolTitle(part) ?? undefined} />
}
