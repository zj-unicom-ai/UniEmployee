"use client"

import { useState } from "react"
import type { DynamicToolUIPart } from "ai"
import { Braces, Check, Loader2, Lock } from "lucide-react"
import type { ConnectionActionPayload } from "@openwork/types/connection-action-app"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"
import { connectionFromChatToolPart } from "@/components/tools/error-attribution"
import { useChatToolReconnect, type ChatToolReconnectCallbacks } from "@/components/tools/use-chat-tool-reconnect"
import type { ConnectorToolIdentity } from "@/react-app/domains/connections/connector-tool-identity"
import { useOptionalMessageList } from "./message-list-provider"
import { t } from "@/i18n"

type ConnectionActionType = NonNullable<ConnectionActionPayload["action"]>["type"]

function actionVerb(type: NonNullable<ConnectionActionPayload["action"]>["type"]) {
  switch (type) {
    case "connect": return t("connection.action_connect")
    case "reconnect": return t("connection.action_reconnect")
    case "update_credentials": return t("connection.action_update_credentials")
    case "inspect_connection": return t("connection.action_inspect_connection")
    case "fix_provider": return t("connection.action_fix_provider")
    case "fix_network": return t("connection.action_fix_network")
    case "contact_openwork": return t("connection.action_contact_openwork")
  }
}

const ACTION_OWNER: Record<NonNullable<ConnectionActionPayload["actor"]>, string> = {
  member: "connection.owner_you",
  organization_admin: "connection.owner_organization_admin",
  provider_admin: "connection.owner_provider_admin",
  network_admin: "connection.owner_network_admin",
  openwork: "connection.owner_support",
}

const BLOCKED_TITLE: Partial<Record<ConnectionActionType, string>> = {
  update_credentials: "connection.blocked_credentials_title",
  fix_network: "connection.blocked_network_title",
  fix_provider: "connection.blocked_provider_title",
}

function blockedTitle(connection: ConnectionActionPayload): string {
  const owner = connection.actor ? t(ACTION_OWNER[connection.actor]) : t("connection.owner")
  const titleKey = connection.action ? BLOCKED_TITLE[connection.action.type] : undefined
  return t(titleKey ?? "connection.blocked_default_title", { owner, name: connection.connectionName })
}

function ServiceMark({ name, iconUrl }: { name: string; iconUrl: string | null | undefined }) {
  const [failedIcon, setFailedIcon] = useState<string | null>(null)
  const showImage = Boolean(iconUrl) && iconUrl !== failedIcon
  return (
    <span
      aria-hidden="true"
      className={cn("flex size-6 shrink-0 items-center justify-center overflow-hidden rounded-md", !showImage && "bg-muted text-xs font-medium text-foreground")}
    >
      {showImage && iconUrl ? <img src={iconUrl} alt="" className="size-4 object-contain" onError={() => setFailedIcon(iconUrl)} /> : name.charAt(0).toUpperCase()}
    </span>
  )
}

export function ConnectionCard({ part, callbacks, reconnectCallbacks, reconnectScope, connectorIdentities, allowDiscovery = false, subject }: {
  callbacks?: ChatToolReconnectCallbacks
  part: DynamicToolUIPart
  reconnectCallbacks?: ChatToolReconnectCallbacks
  reconnectScope?: string
  connectorIdentities?: ConnectorToolIdentity[]
  allowDiscovery?: boolean
  subject?: string
}) {
  const messageList = useOptionalMessageList()
  const found = connectionFromChatToolPart(part, { allowDiscovery })
  const connection = found?.connection ?? null
  const action = connection && connection.actor === "member" && (connection.action?.type === "connect" || connection.action?.type === "reconnect" || connection.action?.type === "update_credentials")
    ? found?.action ?? null
    : null
  const {
    reconnectState, reconnectError, reconnectBlocked, decisionAvailable,
    responseSubmitted, handleReconnect, handleSkip, handleContinue, handleDismiss,
  } = useChatToolReconnect(part, reconnectCallbacks ?? {
    ...callbacks,
    onReconnect: callbacks?.onReconnect ?? messageList?.onMcpReconnect,
    onReopenAuthorization: callbacks?.onReopenAuthorization ?? messageList?.onMcpReopenAuthorization,
  }, action, reconnectScope, connection?.connectionId)
  const [detailsOpen, setDetailsOpen] = useState(false)
  if (!connection) return null

  const name = connection.connectionName
  const identity = (connectorIdentities ?? messageList?.connectorIdentities ?? []).find(entry => entry.connectionId === connection.connectionId)
  const iconUrl = identity?.iconUrl
  const readOnly = messageList?.readOnly ?? false
  const skipped = reconnectState === "skipped"
  const connected = connection.state === "connected" || reconnectState === "connected" || identity?.connectedForMe === true
  const settled = connected || skipped
  const opening = !settled && reconnectState === "opening"
  const waiting = !settled && reconnectState === "authorization_opened"
  const failed = !settled && reconnectState === "failed"
  const blocked = !settled && !action
  const verb = action ? actionVerb(action.type) : t("connection.action_connect")
  const again = connection.state === "reauth_required"
  const idleTitle = subject && action ? again ? t("connection.sign_in_again_to_use", { name, subject }) : t("connection.sign_in_to_use", { name, subject })
    : decisionAvailable ? t("connection.action_to_continue", { action: verb, name }) : t("connection.action_for_name", { action: verb, name })
  const title = skipped ? t("connection.skipped", { name })
    : connected ? action?.credentialKind === "personal_key" ? t("connection.key_saved", { name }) : t("connection.connected", { name })
    : blocked ? blockedTitle(connection)
    : opening ? action?.credentialKind === "personal_key" ? action.type === "update_credentials" ? t("connection.replacing_key", { name }) : t("connection.adding_key", { name }) : t("connection.signing_in", { name })
    : waiting ? t("connection.finish_sign_in_in_browser", { name })
    : failed ? t("connection.sign_in_failed", { name })
    : action?.credentialKind === "personal_key" ? decisionAvailable ? t("connection.action_to_continue", { action: verb, name }) : t("connection.action_for_name", { action: verb, name })
    : idleTitle
  const signIn = subject && action?.credentialKind !== "personal_key"
  const primaryLabel = waiting ? t("connection.open_sign_in_again") : failed ? t("common.retry") : decisionAvailable ? t("connection.authenticate")
    : signIn ? again ? t("connection.sign_in_again") : t("connection.sign_in") : verb
  const actionable = !readOnly && (!settled || decisionAvailable)
  const showDetails = actionable && Boolean(reconnectError)

  return (
    <section data-testid="desktop-connection-card" aria-label={t("connection.card_label", { name })} aria-live="polite" className="w-full max-w-full self-start text-sm text-foreground">
      <div className="flex min-h-10 min-w-0 flex-wrap items-center gap-3 px-3 py-1">
        <ServiceMark name={name} iconUrl={iconUrl} />
        <p role={failed ? "alert" : "status"} className="flex min-w-0 flex-1 items-center gap-2 font-medium">
          {connected ? <Check aria-hidden="true" className="size-4 shrink-0 text-foreground" strokeWidth={1.5} /> : null}
          {blocked ? <Lock aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" strokeWidth={1.5} /> : null}
          <span className="min-w-0">{title}</span>
          {waiting ? <Loader2 aria-hidden="true" className="size-4 shrink-0 animate-spin text-muted-foreground" strokeWidth={1.5} /> : null}
        </p>
        {actionable ? (
          <div className="flex shrink-0 items-center gap-1">
            {showDetails ? (
              <Tooltip>
                <TooltipTrigger render={(
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    className="text-muted-foreground"
                    aria-label={t("connection.technical_details_for", { name })}
                    aria-expanded={detailsOpen}
                    onClick={() => setDetailsOpen(open => !open)}
                  >
                    <Braces aria-hidden="true" className="size-4" strokeWidth={1.5} />
                  </Button>
                )} />
                <TooltipContent>{t("text_activity.technical_details")}</TooltipContent>
              </Tooltip>
            ) : null}
            {settled ? (
              <Button size="sm" disabled={responseSubmitted} onClick={() => void handleContinue()}>{t("connection.continue")}</Button>
            ) : action ? (
              <>
                {decisionAvailable ? <Button variant="ghost" size="sm" disabled={responseSubmitted} onClick={() => void handleSkip()}>{t("connection.skip")}</Button> : null}
                <Button variant={waiting ? "ghost" : "default"} size="sm" disabled={reconnectBlocked || opening} onClick={() => void handleReconnect()}>
                  {opening ? <Loader2 data-icon="inline-start" aria-hidden="true" className="animate-spin" strokeWidth={1.5} /> : null}
                  {primaryLabel}
                </Button>
              </>
            ) : (
              <Button variant="ghost" size="sm" disabled={reconnectBlocked} onClick={() => decisionAvailable ? void handleSkip() : handleDismiss()}>{t("common.dismiss")}</Button>
            )}
          </div>
        ) : null}
      </div>
      {showDetails ? (
        <Collapsible open={detailsOpen} onOpenChange={setDetailsOpen}>
          <CollapsibleContent className="px-3 pb-2">
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap wrap-break-word font-mono text-xs text-muted-foreground">{reconnectError}</pre>
          </CollapsibleContent>
        </Collapsible>
      ) : null}
    </section>
  )
}
