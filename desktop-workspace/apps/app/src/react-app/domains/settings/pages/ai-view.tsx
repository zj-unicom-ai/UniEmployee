import { CLOUD_FEATURES_ENABLED } from "@/app/lib/runtime-env";
import type { ReactNode } from "react";
import { CLAUDE_AGENT_HOST_PROVIDER_ID, CLAUDE_AGENT_PROVIDER_ID, CLAUDE_CODE_NAME, claudeAgentConnected, claudeAgentProblem, type ClaudeAgentSetupState } from "@/app/lib/claude-agent";
import { Lock, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { DesktopFreePreferences } from "@/app/lib/openwork-server";
import { t } from "@/i18n";
import { gatewayConnectProviderKey, type GatewayConnectProvider, isCloudManagedProviderKey } from "../../connections/provider-auth/cloud-provider-config";
import { isKeylessZenProvider } from "../../connections/provider-auth/provider-policy";
import type { ProviderLoadState } from "../../connections/provider-auth/store";
import { credentialHealthKey, useProviderCredentialHealth, type ProviderCredentialHealth } from "../../connections/provider-auth/credential-health";
import type { LocalProviderEngineState } from "../../connections/provider-auth/local-provider-engine-state";
import { AUTO_PROVIDER_ID, autoProviderSubtitle } from "@/react-app/domains/models/model-catalog";
import { SettingsNotice } from "../settings-section";
import { LayoutStack } from "../settings-layout";
import { SettingsPanel, SettingsPanelDescription, SettingsPanelHeading, SettingsPanelTitle } from "../shell/panel";
import { getSettingsTabLabel } from "../shell/settings-page";
import { OLLAMA_PROVIDER_CONFIG } from "../openai-image-extension";
import { CredentialHealthStatus, LocalProviderStatus, ProviderList, ProviderMeta, ProviderRow, ProviderStatus, ProviderTile } from "./provider-rows";
import type { DeviceProviderShareRow } from "../provider-share/device-provider-share";

export type ConnectedProvider = {
  id: string;
  name: string;
  source?: "env" | "api" | "config" | "custom";
};

export type AiSettingsViewProps = {
  claudeAgent?: ClaudeAgentSetupState;
  onOpenClaudeAgent?: () => void | Promise<void>;
  busy: boolean;
  runtimeWorkspaceId?: string | null;
  onReplaceProviderKey?: (providerId: string) => void | Promise<void>;
  providerAuthBusy: boolean;
  providerStatusLabel: string;
  providerStatusStyle: string;
  providerSummary: string;
  providerLoadState: ProviderLoadState;
  onRetryProviders: () => void | Promise<void>;
  connectedProviders: ConnectedProvider[];
  disconnectingProviderId: string | null;
  providerConnectError: string | null;
  providerDisconnectStatus: string | null;
  providerDisconnectError: string | null;
  onOpenProviderAuth: () => void | Promise<void>;
  onDisconnectProvider: (providerId: string) => void | Promise<void>;
  canDisconnectProvider: (provider: ConnectedProvider) => boolean;
  disabledProviders?: { id: string; name: string }[];
  enablingProviderId?: string | null;
  onEnableProvider?: (providerId: string) => void | Promise<void>;
  autoSwitchedOff?: boolean;
  canAddProviders: boolean;
  signedIn?: boolean;
  organizationName?: string;
  cloudProviderIds?: Set<string>;
  gatewayProviderIds?: ReadonlySet<string>;
  gatewayConnectProviders?: GatewayConnectProvider[];
  connectingGatewayProviderId?: string | null;
  onConnectGatewayProvider?: (provider: GatewayConnectProvider) => void | Promise<void>;
  onCancelGatewayConnect?: () => void;
  showOpenWorkModelsConnect?: boolean;
  showOpenWorkModelsSyncing?: boolean;
  onDismissOpenWorkModels?: () => void | Promise<void>;
  cloudProvidersView?: ReactNode;
  autoPreferences?: DesktopFreePreferences | null;
  autoBusy?: boolean;
  autoError?: string | null;
  onSetAutoEnabled?: (enabled: boolean) => void | Promise<void>;
  showOpenWorkModelsDeviceRow?: boolean;
  organizationProviderIds?: ReadonlySet<string>;
  localProviderStates?: ReadonlyMap<string, LocalProviderEngineState>;
  onOpenDen?: () => void;
  shareRows?: ReadonlyMap<string, DeviceProviderShareRow>;
  onShareProvider?: (provider: { id: string; name: string }) => void;
  onConfigureOllama?: () => void;
};

function deviceSourceLabel(source: ConnectedProvider["source"]) {
  if (source === "api") return t("extensions.add_mcp_api_key_label");
  if (source === "env") return t("settings.local.environment_credential");
  return t("settings.local.configured_on_this_device");
}

export function GatewayConnectRow({ provider, busy, onConnect, onCancel }: {
  provider: GatewayConnectProvider;
  busy: boolean;
  onConnect?: (provider: GatewayConnectProvider) => void | Promise<void>;
  onCancel?: () => void;
}) {
  return (
    <ProviderRow
      scope="organization"
      tile={<ProviderTile providerId={provider.providerId} name={provider.name} />}
      name={provider.name}
      status={<ProviderStatus tone="attention">{t("connect.diagnostics_connection_signin")}</ProviderStatus>}
      meta={<ProviderMeta id={provider.cloudProviderId} parts={[t("settings.local.uniemployee_gateway"), t("settings.local.each_member_signs_in")]} />}
      actions={<>
        <Button disabled={busy || !onConnect} onClick={() => void onConnect?.(provider)}>{busy ? t("settings.local.waiting_for_sign_in") : `Sign in to ${provider.name}`}</Button>
        {busy && onCancel ? <Button variant="ghost" onClick={onCancel}>{t("settings.local.stop_waiting")}</Button> : null}
      </>}
    />
  );
}

export function aiProvidersDescription(input: { signedIn: boolean; organizationName?: string; canShare?: boolean }) {
  if (!CLOUD_FEATURES_ENABLED) return "在本机配置模型服务，密钥保存在此设备上。";
  const base = input.canShare
    ? t("settings.local.models_your_agents_can_use_in_this_workspace_your_keys_stay_on_this_devi")
    : t("settings.local.models_your_agents_can_use_in_this_workspace_keys_you_add_here_stay_on_t");
  return input.signedIn
    ? `${base} Providers from ${input.organizationName || t("settings.local.your_organization")} are included automatically and run through the UniEmployee Gateway.`
    : `${base} Sign in to UniEmployee to also get the providers your organization already pays for.`;
}

export function AiSettingsView(props: AiSettingsViewProps) {
  const healthEntries = useProviderCredentialHealth((state) => state.entries);
  const providerHealth = (providerId: string): ProviderCredentialHealth =>
    (props.runtimeWorkspaceId ? healthEntries[credentialHealthKey(props.runtimeWorkspaceId, providerId)]?.status : undefined) ?? "unverified";
  const ready = props.providerLoadState.status === "ready";
  const loading = props.providerLoadState.status === "loading" || props.providerLoadState.status === "idle";
  const error = props.providerLoadState.error;
  const signedIn = props.signedIn ?? Boolean(props.organizationName);
  const managed = (provider: ConnectedProvider) => provider.id !== AUTO_PROVIDER_ID && (isCloudManagedProviderKey(provider.id) || props.cloudProviderIds?.has(provider.id) || props.gatewayProviderIds?.has(provider.id));
  const local = props.connectedProviders.filter((provider) => provider.id !== CLAUDE_AGENT_PROVIDER_ID && !managed(provider) && provider.id !== AUTO_PROVIDER_ID && !isKeylessZenProvider(provider));
  const organization = props.connectedProviders.filter(managed);
  const disabled = props.onEnableProvider ? props.disabledProviders ?? [] : [];
  const showAuto = CLOUD_FEATURES_ENABLED && props.showOpenWorkModelsDeviceRow !== false && !props.autoSwitchedOff && Boolean(props.autoPreferences || props.connectedProviders.some((provider) => provider.id === AUTO_PROVIDER_ID));
  const autoOff = props.autoPreferences?.enabled === false;
  const autoAvailable = props.autoPreferences?.available ?? ready;
  const locked = !props.canAddProviders;
  const claudeConnected = claudeAgentConnected(props.claudeAgent);
  const claudeProblem = claudeAgentProblem(props.claudeAgent);
  const deviceCount = local.length + Number(showAuto) + Number(claudeConnected);
  const rowsBusy = props.busy || props.providerAuthBusy || props.disconnectingProviderId !== null;
  const organizationLabel = props.organizationName || t("settings.local.your_organization");
  const shareState = (providerId: string) => props.shareRows?.get(providerId)?.state ?? null;
  const isOllama = (providerId: string) => Boolean(props.onConfigureOllama) && providerId.toLowerCase() === OLLAMA_PROVIDER_CONFIG.providerId;
  const configureOllamaButton = <Button variant="ghost" data-testid="configure-provider-ollama" onClick={props.onConfigureOllama}>{t("settings.configure")}</Button>;
  const showOllamaSetupRow = Boolean(props.onConfigureOllama) && ready
    && !local.some((provider) => isOllama(provider.id)) && !disabled.some((provider) => isOllama(provider.id));
  const needsCredentialRecovery = (providerId: string) => providerHealth(providerId) === "rejected"
    && props.localProviderStates?.get(providerId) !== "managed_by_organization"
    && props.localProviderStates?.get(providerId) !== "not_on_engine";

  return <LayoutStack>
    <SettingsPanel>
      <SettingsPanelHeading className="max-w-xl">
        <SettingsPanelTitle>{getSettingsTabLabel("ai")}</SettingsPanelTitle>
        <SettingsPanelDescription>{aiProvidersDescription({ signedIn, organizationName: props.organizationName, canShare: Boolean(props.shareRows?.size) })}</SettingsPanelDescription>
      </SettingsPanelHeading>
      <Button className="shrink-0 self-start" disabled={locked || props.busy || props.providerAuthBusy || (!ready && !props.claudeAgent)} onClick={() => void props.onOpenProviderAuth()}>
        {locked ? <Lock className="size-4" /> : <Plus className="size-4" />}{t("models.connect_provider")}</Button>
    </SettingsPanel>

    {locked ? <p className="-mt-3 text-xs text-muted-foreground">{t("settings.local.provider_connections_are_managed_by_your_organization_administrator")}</p> : null}
    {error ? <SettingsNotice tone="error" className="flex flex-wrap items-center justify-between gap-3"><div role="alert"><p>{props.claudeAgent ? t("settings.local.other_provider_settings_could_not_be_loaded") : error}</p>{props.connectedProviders.length ? <p>{t("settings.providers_not_refreshed")}</p> : null}</div><Button variant="outline" disabled={props.busy || loading} aria-busy={loading} onClick={() => void props.onRetryProviders()}>{t("settings.providers_retry")}</Button></SettingsNotice> : null}

    <section className="flex flex-col gap-3" aria-labelledby="ai-providers-device">
      <div className="space-y-1">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="ai-providers-device" className="text-base font-medium text-dls-text">{t("settings.local.on_this_device")}</h2>
          {ready ? <span className="text-xs text-muted-foreground">{t("settings.local.provider_count", { count: deviceCount })}</span> : null}
        </div>
        <p className="text-sm text-muted-foreground">{signedIn ? props.shareRows?.size ? t("settings.local.signed_in_or_pasted_by_you_a_key_stays_on_this_device_unless_you_share_i") : t("settings.local.signed_in_or_pasted_by_you_keys_never_leave_this_device_and_only_you_can") : t("settings.local.works_without_an_account_keys_you_paste_never_leave_this_device_and_only")}</p>
      </div>

      {loading && !props.connectedProviders.length ? <div role="status" aria-label={t("settings.loading_providers")} className="grid gap-2">{[0, 1].map((key) => <div key={key} className="h-16 animate-pulse rounded-2xl bg-muted" />)}</div> : null}

      {claudeConnected || showAuto || local.length || disabled.length || showOllamaSetupRow ? <ProviderList>
        {claudeConnected ? <ProviderRow
          testId="local-provider-claude-agent"
          scope="device"
          tile={<ProviderTile providerId={CLAUDE_AGENT_HOST_PROVIDER_ID} name={CLAUDE_CODE_NAME} />}
          name={CLAUDE_CODE_NAME}
          status={claudeProblem ? <ProviderStatus tone="attention">{t("connect.diagnostics_connection_signin")}</ProviderStatus>
            : props.claudeAgent?.checking ? <ProviderStatus tone="neutral">{t("settings.local.checking")}</ProviderStatus>
            : props.claudeAgent?.verified ? <ProviderStatus tone="ready">{t("connect.group_ready")}</ProviderStatus>
            : <ProviderStatus tone="neutral">{t("settings.local.not_checked_yet")}</ProviderStatus>}
          meta={<ProviderMeta id={CLAUDE_AGENT_PROVIDER_ID} parts={[claudeProblem ? claudeProblem.message : t("settings.local.claude_code_login")]} />}
          actions={<>
            {claudeProblem ? <Button disabled={rowsBusy || props.claudeAgent?.busy || !props.onOpenClaudeAgent} onClick={() => void props.onOpenClaudeAgent?.()}>{t("settings.local.sign_in_again")}</Button> : null}
            <Button variant="ghost" disabled={rowsBusy || props.claudeAgent?.busy} onClick={() => void Promise.resolve(props.onDisconnectProvider(CLAUDE_AGENT_PROVIDER_ID)).catch(() => undefined)}>{t("settings.disconnect")}</Button>
          </>}
        /> : null}
        {showAuto ? <ProviderRow
          testId="settings-auto-provider"
          scope="device"
          tile={<ProviderTile providerId="openwork" />}
          name={t("settings.local.uniemployee_models")}
          status={autoOff ? <ProviderStatus tone="neutral">{t("settings.local.turned_off")}</ProviderStatus>
            : props.autoError ? <ProviderStatus tone="error">{t("settings.local.could_not_verify")}</ProviderStatus>
            : autoAvailable ? <ProviderStatus tone="ready">{t("connect.group_ready")}</ProviderStatus>
            : <ProviderStatus tone="neutral">{t("connect.diagnostics_evidence_unavailable")}</ProviderStatus>}
          meta={<ProviderMeta id="openwork" parts={[autoProviderSubtitle()]} />}
          actions={props.onSetAutoEnabled ? <Button variant="ghost" disabled={props.autoBusy || (autoOff && !props.autoPreferences?.canEnable)} onClick={() => void props.onSetAutoEnabled?.(autoOff)}>{autoOff ? t("settings.local.turn_on") : t("settings.local.turn_off")}</Button> : null}
        /> : null}
        {local.map((provider) => <ProviderRow
          key={provider.id}
          testId={`local-provider-${provider.id}`}
          scope="device"
          tile={<ProviderTile providerId={provider.id} name={provider.name} />}
          name={provider.name}
          status={<LocalProviderStatus state={props.localProviderStates?.get(provider.id)} organizationName={props.organizationName} credentialHealth={providerHealth(provider.id)} />}
          meta={<ProviderMeta id={provider.id} parts={[deviceSourceLabel(provider.source), shareState(provider.id) === "shared" ? `also available from ${organizationLabel}` : props.organizationProviderIds?.has(provider.id) ? `also available from ${organizationLabel}` : null, needsCredentialRecovery(provider.id) && provider.source === "env" ? t("settings.local.update_the_environment_credential_then_restart_the_workspace") : null]} />}
          actions={needsCredentialRecovery(provider.id) && provider.source === "env"
            ? <span className="text-xs text-muted-foreground" title={t("settings.local.update_the_environment_credential_then_restart_the_workspace")}>{t("settings.local.update_environment")}</span>
            : needsCredentialRecovery(provider.id)
            ? <Button variant="outline" disabled={rowsBusy || !ready || locked || !props.onReplaceProviderKey} onClick={() => void props.onReplaceProviderKey?.(provider.id)}>{t("settings.local.replace_key")}</Button>
            : <>
              {isOllama(provider.id) ? configureOllamaButton : null}
              {CLOUD_FEATURES_ENABLED && shareState(provider.id) === "shareable" && props.onShareProvider ? <Button variant="outline" data-testid={`share-provider-${provider.id}`} aria-label={`Share ${provider.name} with ${organizationLabel}`} title={`Share ${provider.name} with ${organizationLabel}`} disabled={rowsBusy} onClick={() => props.onShareProvider?.({ id: provider.id, name: provider.name })}>{t("extensions.add_plugin_share")}</Button> : null}
              <Button variant="ghost" disabled={rowsBusy || !ready || !props.canDisconnectProvider(provider)} onClick={() => void props.onDisconnectProvider(provider.id)}>{props.disconnectingProviderId === provider.id ? t("settings.disconnecting") : props.canDisconnectProvider(provider) ? t("settings.disconnect") : t("settings.managed_by_env")}</Button>
            </>}
        />)}
        {disabled.map((provider) => <ProviderRow
          key={`disabled:${provider.id}`}
          testId="disabled-provider"
          scope="device"
          tile={<ProviderTile providerId={provider.id} name={provider.name} />}
          name={provider.name}
          status={<ProviderStatus tone="neutral">{t("settings.provider_disabled_badge")}</ProviderStatus>}
          meta={<ProviderMeta id={provider.id} parts={[t("settings.provider_disabled_hint")]} />}
          actions={isOllama(provider.id)
            ? configureOllamaButton
            : <Button variant="ghost" disabled={rowsBusy || (props.enablingProviderId ?? null) !== null} onClick={() => void props.onEnableProvider?.(provider.id)}>{props.enablingProviderId === provider.id ? t("settings.enabling_provider") : t("settings.enable_provider")}</Button>}
        />)}
        {showOllamaSetupRow ? <ProviderRow
          testId="local-provider-ollama-setup"
          scope="device"
          tile={<ProviderTile providerId={OLLAMA_PROVIDER_CONFIG.providerId} name="Ollama" />}
          name="Ollama"
          status={<ProviderStatus tone="neutral">{t("settings.local.not_set_up")}</ProviderStatus>}
          meta={<ProviderMeta id={OLLAMA_PROVIDER_CONFIG.providerId} parts={[t("settings.local.run_models_on_this_device")]} />}
          actions={configureOllamaButton}
        /> : null}
      </ProviderList> : ready ? <p className="text-sm text-muted-foreground">{t("settings.no_providers_connected")}</p> : null}

      {CLOUD_FEATURES_ENABLED && props.autoError ? <SettingsNotice tone="error">{props.autoError}</SettingsNotice> : null}
      {showAuto && props.autoPreferences && !props.autoPreferences.canEnable ? <p className="text-xs text-muted-foreground">{t("settings.local.uniemployee_free_is_unavailable_on_this_device_or_blocked_by_your_organi")}</p> : null}
      {props.providerConnectError ? <SettingsNotice tone="error">{props.providerConnectError}</SettingsNotice> : null}
      {props.providerDisconnectStatus ? <SettingsNotice>{props.providerDisconnectStatus}</SettingsNotice> : null}
      {props.providerDisconnectError ? <SettingsNotice tone="error">{props.providerDisconnectError}</SettingsNotice> : null}
    </section>

    {CLOUD_FEATURES_ENABLED ? props.cloudProvidersView ?? (organization.length || props.gatewayConnectProviders?.length ? <section className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-medium text-dls-text">{t("settings.local.from")}{props.organizationName || t("settings.local.your_organization")}</h2>
        {props.onOpenDen ? <Button variant="ghost" onClick={props.onOpenDen}>{t("extensions.open_in_den")}</Button> : null}
      </div>
      <ProviderList>
        {organization.map((provider) => <ProviderRow key={provider.id} scope="organization" tile={<ProviderTile providerId={provider.id} name={provider.name} />} name={provider.name} status={<CredentialHealthStatus health={providerHealth(provider.id)} />} meta={<ProviderMeta id={provider.id} parts={[t("settings.local.managed_in_den")]} />} actions={providerHealth(provider.id) === "rejected" ? <span className="text-xs text-muted-foreground">{t("settings.local.contact_your_admin")}</span> : null} />)}
        {props.gatewayConnectProviders?.map((provider) => <GatewayConnectRow key={gatewayConnectProviderKey(provider)} provider={provider} busy={props.connectingGatewayProviderId === gatewayConnectProviderKey(provider)} onConnect={props.onConnectGatewayProvider} onCancel={props.onCancelGatewayConnect} />)}
      </ProviderList>
    </section> : null) : null}
  </LayoutStack>;
}
