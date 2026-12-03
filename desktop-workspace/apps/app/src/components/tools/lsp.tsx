"use client"

import { Tool } from "@/components/ui/tool"
import type { LspInput, LspToolPart } from "@/lib/build-in-tools"
import { parseFilename, toolDisplayTitle } from "@/components/tools/path"
import { t } from "@/i18n"

interface LspToolProps {
  part: LspToolPart
}

const LSP_OPERATION_KEYS: Record<LspInput["operation"], string> = {
  goToDefinition: "text_activity.lsp_go_to_definition",
  findReferences: "text_activity.lsp_find_references",
  hover: "text_activity.lsp_hover",
  documentSymbol: "text_activity.lsp_document_symbols",
  workspaceSymbol: "text_activity.lsp_workspace_symbols",
  goToImplementation: "text_activity.lsp_go_to_implementation",
  prepareCallHierarchy: "text_activity.lsp_prepare_call_hierarchy",
  incomingCalls: "text_activity.lsp_incoming_calls",
  outgoingCalls: "text_activity.lsp_outgoing_calls",
}

function getLspToolTitle(part: LspToolPart): string | null {
  const filename = parseFilename(part.input.filePath)
  const operation = t(LSP_OPERATION_KEYS[part.input.operation])

  if (part.state === "output-error") {
    return t("text_activity.lsp_attempted_in_file", { operation, filename })
  }

  if (part.state !== "output-available") {
    return null
  }

  return t("text_activity.lsp_operation_in_file", { operation, filename })
}

function getLspToolDetail(part: LspToolPart): string | undefined {
  const line = part.input.line
  const character = part.input.character
  const query = part.input.query?.trim()

  const location = `L${line}:${character}`
  if (query) {
    return `${location} · ${query}`
  }

  return location
}

export function LspTool({ part }: LspToolProps) {
  return (
    <Tool
      toolPart={part}
      title={toolDisplayTitle(getLspToolTitle(part), getLspToolDetail(part))}
    />
  )
}
