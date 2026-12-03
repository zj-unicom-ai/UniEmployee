import { isJsonSecret, isPlainSecret } from "@openwork/ui/secret-input"
import type { CredentialPromptTarget } from "@openwork/types/den/credential-prompt"
import { t } from "@/i18n"

export type PromptField = {
  id: string
  label: string
  kind: "identifier" | "secret" | "json"
  optional?: boolean
}

export function promptFields(target: CredentialPromptTarget): PromptField[] {
  if (target.type !== "gateway_provider_credential") return [{ id: "apiKey", label: t("common.api_key"), kind: "secret" }]
  if (target.credentialKind === "aws_keys") {
    return [
      { id: "accessKeyId", label: t("credential.field_access_key_id"), kind: "identifier" },
      { id: "secretAccessKey", label: t("credential.field_secret_access_key"), kind: "secret" },
      { id: "sessionToken", label: t("credential.field_session_token_optional"), kind: "secret", optional: true },
    ]
  }
  if (target.credentialKind === "gcp_service_account") return [{ id: "serviceAccount", label: t("credential.field_service_account_json"), kind: "json" }]
  return (target.envNames ?? []).map((name) => ({ id: name, label: name, kind: "secret", optional: true }))
}

export function promptFieldsProblem(target: CredentialPromptTarget, values: Record<string, string>): string | null {
  const fields = promptFields(target)
  if (target.type === "gateway_provider_credential" && target.credentialKind === "api_key_map") {
    const entered = fields.filter((field) => values[field.id])
    if (!entered.length) return t("credential.error_enter_one_key")
    return entered.every((field) => isPlainSecret(values[field.id] ?? "")) ? null : t("credential.error_plain_keys")
  }
  for (const field of fields) {
    const value = values[field.id] ?? ""
    if (!value) {
      if (field.optional) continue
      return t("credential.error_enter_field", { field: field.label })
    }
    if (field.kind === "json" && !isJsonSecret(value)) return t("credential.error_json_key")
    if (field.kind !== "json" && !isPlainSecret(value)) return field.kind === "identifier" ? t("credential.error_check_field", { field: field.label }) : t("credential.error_plain_key")
  }
  return null
}

export type GatewayCredentialBody =
  | { credential: { kind: "aws_keys" | "gcp_service_account"; secret: string } }
  | { apiKeys: Record<string, string> }

export function gatewayCredentialBody(target: Extract<CredentialPromptTarget, { type: "gateway_provider_credential" }>, values: Record<string, string>): GatewayCredentialBody {
  if (target.credentialKind === "aws_keys") {
    return { credential: { kind: "aws_keys", secret: JSON.stringify({
      accessKeyId: values.accessKeyId ?? "",
      secretAccessKey: values.secretAccessKey ?? "",
      ...(values.sessionToken ? { sessionToken: values.sessionToken } : {}),
    }) } }
  }
  if (target.credentialKind === "gcp_service_account") return { credential: { kind: "gcp_service_account", secret: values.serviceAccount ?? "" } }
  return { apiKeys: Object.fromEntries((target.envNames ?? []).flatMap((name) => values[name] ? [[name, values[name]]] : [])) }
}
