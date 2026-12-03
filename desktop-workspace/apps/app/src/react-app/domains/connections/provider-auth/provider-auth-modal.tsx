import { CLOUD_FEATURES_ENABLED } from "@/app/lib/runtime-env";
import { t } from "@/i18n";
/** @jsxImportSource react */
import {
  CLAUDE_AGENT_HOST_PROVIDER_ID,
  CLAUDE_AGENT_PROVIDER_ID,
  CLAUDE_CODE_INSTALL_POLL_MS,
  CLAUDE_CODE_NAME,
  CLAUDE_CODE_SETUP_URL,
  CLAUDE_CODE_SIGN_IN_COMMAND,
  claudeAgentConnected,
  claudeAgentProblem,
  claudeCodeMissing,
  type ClaudeAgentSetupState,
} from "@/app/lib/claude-agent";
import {
  ArrowUpRight,
  Check,
  ChevronLeft,
  Loader2,
  Search,
} from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";

import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "@/components/ui/sonner";
import { useIsMobile } from "@/hooks/use-mobile";
import { openDesktopUrl } from "@/app/lib/desktop";
import { isDesktopRuntime } from "@/app/utils";
import { compareProviders } from "@/app/utils/providers";
import { Button } from "@/components/ui/button";
import { ProviderIcon } from "../../../design-system/provider-icon";
import { OrganizationMark, ProviderSectionLabel, ProviderStatus, ProviderTile } from "../../settings/pages/provider-rows";
import { autoProviderSubtitle } from "../../models/model-catalog";
import { showsRetiredOpencodeZen } from "@/app/cloud/desktop-app-restrictions";
import type { SecretFieldHandle } from "@/components/secret-field";
import { SecretTextInput } from "../../../design-system/secret-text-input";
import { reportActivationEvent } from "../../cloud/activation/use-activation";
import { TextInput } from "../../../design-system/text-input";
import type {
  ProviderAuthMethod,
  ProviderAuthProvider,
  ProviderOAuthStartResult,
} from "./store";

type ProviderAuthEntry = {
  id: string;
  name: string;
  methods: ProviderAuthMethod[];
  connected: boolean;
  env: string[];
};

type ProviderOAuthSession = ProviderOAuthStartResult & {
  providerId: string;
  methodLabel: string;
};

export const PROVIDER_LABELS: Record<string, string> = {
  openwork: "UniEmployee",
  opencode: "OpenCode Zen",
  openai: "OpenAI",
  anthropic: "Anthropic",
  google: "Google",
  openrouter: "OpenRouter",
};

const OPENWORK_MODELS_PROVIDER_ID = "openwork";

export type ProviderAuthModalProps = {
  claudeAgent?: ClaudeAgentSetupState;
  onConnectClaudeAgent?: () => Promise<unknown>;
  onSignInClaudeAgent?: () => Promise<unknown>;
  onCancelClaudeAgentSignIn?: () => unknown;
  onCheckClaudeAgentInstalled?: () => unknown;
  open: boolean;
  loading: boolean;
  submitting: boolean;
  error: string | null;
  preferredProviderId?: string | null;
  providers: ProviderAuthProvider[];
  connectedProviderIds: string[];
  keylessProviderIds?: ReadonlySet<string>;
  gatewayProviderIds?: ReadonlySet<string>;
  authMethods: Record<string, ProviderAuthMethod[]>;
  onSelect: (providerId: string, methodIndex?: number) => Promise<ProviderOAuthStartResult>;
  onSubmitApiKey: (providerId: string, apiKey: string) => Promise<string | void>;
  onSubmitOAuth: (
    providerId: string,
    methodIndex: number,
    code?: string,
  ) => Promise<{ connected: boolean; pending?: boolean; message?: string }>;
  onRefreshProviders?: () => Promise<unknown>;
  openWorkModelsState?: "included" | "off" | "unavailable";
  hideOpenWorkModelsDeviceRow?: boolean;
  organizationName?: string;
  organizationProviderIds?: ReadonlySet<string>;
  organizationProviderCount?: number;
  onOpenDen?: () => void;
  onClose: () => void;
};

export default function ProviderAuthModal(props: ProviderAuthModalProps) {
  const [view, setView] = useState<
    "list" | "method" | "api" | "oauth-code" | "oauth-auto" | "external"
  >("list");
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const apiKeyField = useRef<SecretFieldHandle>(null);
  const [hasApiKey, setHasApiKey] = useState(false);
  const [oauthCodeInput, setOauthCodeInput] = useState("");
  const [oauthSession, setOauthSession] = useState<ProviderOAuthSession | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [activeEntryIndex, setActiveEntryIndex] = useState(0);
  const [localError, setLocalError] = useState<string | null>(null);
  const [pollingBusy, setPollingBusy] = useState(false);
  const [oauthAutoBusy, setOauthAutoBusy] = useState(false);
  const [oauthCodeCopied, setOauthCodeCopied] = useState(false);
  const [oauthBrowserOpened, setOauthBrowserOpened] = useState(false);
  const [claudeCommandCopied, setClaudeCommandCopied] = useState(false);
  const [claudeFound, setClaudeFound] = useState(false);
  const claudeWasMissing = useRef(false);
  const checkClaudeInstalled = useRef(props.onCheckClaudeAgentInstalled);
  checkClaudeInstalled.current = props.onCheckClaudeAgentInstalled;

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const isMobile = useIsMobile();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const providerButtonsRef = useRef(new Map<string, HTMLButtonElement>());
  const returnProviderIdRef = useRef<string | null>(null);
  const previousViewRef = useRef(view);
  const providerPollRef = useRef<number | null>(null);
  const oauthAutoPollRef = useRef<number | null>(null);
  const oauthCodeCopiedResetRef = useRef<number | null>(null);
  const autoOpenedPreferredProviderIdRef = useRef<string | null>(null);

  const formatProviderName = (id: string, fallback?: string) => {
    const named = fallback?.trim();
    if (named) return named;

    const normalized = id.trim();
    const mapped = PROVIDER_LABELS[normalized.toLowerCase()];
    if (mapped) return mapped;

    const cleaned = normalized.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
    if (!cleaned) return id;

    return cleaned
      .split(" ")
      .flatMap((word) => {
        if (!word) return [];
        if (/\d/.test(word) || word.length <= 3) {
          return [word.toUpperCase()];
        }
        const lower = word.toLowerCase();
        return [lower.charAt(0).toUpperCase() + lower.slice(1)];
      })
      .join(" ");
  };

  const isOpenAiHeadlessMethod = (method: ProviderAuthMethod) => {
    const label = method.label.toLowerCase();
    return method.type === "oauth" && (label.includes("headless") || label.includes("device"));
  };

  const isOpenAiProvider = (id: string, fallbackName?: string) => {
    const normalizedId = id.trim().toLowerCase();
    const normalizedName = fallbackName?.trim().toLowerCase() ?? "";
    return normalizedId === "openai" || normalizedName === "openai";
  };

  const isAnthropicProvider = (id: string, fallbackName?: string) => {
    const normalizedId = id.trim().toLowerCase();
    const normalizedName = fallbackName?.trim().toLowerCase() ?? "";
    return normalizedId === "anthropic" || normalizedName === "anthropic";
  };

  const isOpencodeZenProvider = (id: string) => id.trim().toLowerCase() === "opencode";

  const OPENCODE_ZEN_KEY_URL = "https://opencode.ai/auth";

  const openExternalUrl = async (url: string) => {
    if (!url) return;
    if (isDesktopRuntime()) {
      await openDesktopUrl(url);
      return;
    }
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const isClaudeProMaxMethod = (method: ProviderAuthMethod) => {
    const label = method.label.toLowerCase();
    return method.type === "oauth" && (label.includes("pro/max") || label.includes("create an api key"));
  };

  const entries = useMemo<ProviderAuthEntry[]>(() => {
    const methods = props.authMethods ?? {};
    const connected = new Set(props.connectedProviderIds ?? []);
    const providers = props.providers ?? [];

    const providersById = new Map(providers.map((provider) => [provider.id, provider]));
    const nextEntries = Object.keys(methods)
      .filter((id) => !props.gatewayProviderIds?.has(id))
      .flatMap((id) => {
        const provider = providersById.get(id);
        const entryMethods = (methods[id] ?? []).filter((method) => {
          if (isAnthropicProvider(id, provider?.name) && isClaudeProMaxMethod(method)) {
            return false;
          }
          if (!isOpenAiProvider(id, provider?.name)) return true;
          if (method.type !== "oauth") return true;
          return !isOpenAiHeadlessMethod(method);
        });
        if (entryMethods.length === 0) return [];
        return [{
          id,
          name: formatProviderName(id, provider?.name),
          methods: entryMethods,
          connected: connected.has(id) && !props.keylessProviderIds?.has(id),
          env: Array.isArray(provider?.env) ? provider.env : [],
        } satisfies ProviderAuthEntry];
      })
      .sort(compareProviders);

    return nextEntries.filter((entry) => entry.id !== OPENWORK_MODELS_PROVIDER_ID && entry.id !== "openwork-free");
  }, [props.authMethods, props.connectedProviderIds, props.gatewayProviderIds, props.keylessProviderIds, props.providers]);

  const selectedEntry = useMemo(
    () => entries.find((entry) => entry.id === selectedProviderId) ?? null,
    [entries, selectedProviderId],
  );

  const resolvedView = selectedEntry ? view : "list";
  const claudeChecking = Boolean(props.claudeAgent?.checking);
  const claudeBusy = Boolean(props.claudeAgent?.busy);
  const claudeSigningIn = Boolean(props.claudeAgent?.signingIn);
  const claudeCanSignIn = Boolean(props.claudeAgent?.canSignIn && props.onSignInClaudeAgent);
  const claudeReason = claudeChecking || claudeSigningIn ? null : props.claudeAgent?.error ?? claudeAgentProblem(props.claudeAgent)?.message ?? null;
  const claudeInstalled = props.claudeAgent?.installed;
  const claudeMissing = claudeCanSignIn && !claudeChecking && !claudeSigningIn
    && (claudeInstalled === false || (claudeInstalled === undefined && claudeCodeMissing(claudeReason)));
  const claudeError = claudeCanSignIn && claudeCodeMissing(claudeReason) ? null : claudeReason;
  const errorMessage = localError ?? (resolvedView === "external" ? claudeError : props.error);

  const filteredEntries = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    const matched = query
      ? entries.filter((entry) => {
          const methodText = entry.methods.map((method) => method.label || (method.type === "oauth" ? "OAuth" : t("extensions.add_mcp_api_key_label"))).join(" ");
          return `${entry.name} ${entry.id} ${methodText}`.toLowerCase().includes(query);
        })
      : entries;
    return [
      ...matched.filter((entry) => entry.connected),
      ...matched.filter((entry) => !entry.connected),
    ];
  }, [entries, searchQuery]);

  const connectedCount = useMemo(
    () => filteredEntries.filter((entry) => entry.connected).length,
    [filteredEntries],
  );

  const oauthInstructions = oauthSession?.authorization.instructions?.trim() ?? "";
  const isOpenAiHeadlessSession = Boolean(
    oauthSession && oauthSession.providerId === "openai" && oauthSession.methodLabel.toLowerCase().includes("headless"),
  );
  const shouldStartOauthAutoPolling =
    props.open &&
    resolvedView === "oauth-auto" &&
    oauthSession &&
    (!isOpenAiHeadlessSession || oauthBrowserOpened);

  const oauthDisplayCode = useMemo(() => {
    if (!oauthInstructions) return "";
    const matched = oauthInstructions.match(/[A-Z0-9]{4}-[A-Z0-9]{4,5}/)?.[0];
    if (matched) return matched;
    if (oauthInstructions.includes(":")) {
      return oauthInstructions.split(":").slice(1).join(":").trim();
    }
    return oauthInstructions;
  }, [oauthInstructions]);

  const methodLabel = (method: ProviderAuthMethod) =>
    method.label || (method.type === "oauth" ? "OAuth" : t("extensions.add_mcp_api_key_label"));

  const actionDisabled = props.loading || props.submitting;

  const resetState = () => {
    if (oauthCodeCopiedResetRef.current !== null && typeof window !== "undefined") {
      window.clearTimeout(oauthCodeCopiedResetRef.current);
      oauthCodeCopiedResetRef.current = null;
    }
    setView("list");
    setSelectedProviderId(null);
    apiKeyField.current?.clear();
    setHasApiKey(false);
    setOauthCodeInput("");
    setOauthSession(null);
    setSearchQuery("");
    setActiveEntryIndex(0);
    setLocalError(null);
    setOauthCodeCopied(false);
    setOauthBrowserOpened(false);
    setClaudeCommandCopied(false);
    setClaudeFound(false);
    claudeWasMissing.current = false;
  };

  const stopProviderPolling = () => {
    if (providerPollRef.current !== null) {
      window.clearInterval(providerPollRef.current);
      providerPollRef.current = null;
    }
  };

  const stopOauthAutoPolling = () => {
    if (oauthAutoPollRef.current !== null) {
      window.clearInterval(oauthAutoPollRef.current);
      oauthAutoPollRef.current = null;
    }
  };

  const handleClose = () => {
    if (props.claudeAgent?.busy && claudeCanSignIn) void props.onCancelClaudeAgentSignIn?.();
    void props.onRefreshProviders?.();
    stopOauthAutoPolling();
    stopProviderPolling();
    resetState();
    props.onClose();
  };

  useEffect(() => {
    if (!props.open) {
      autoOpenedPreferredProviderIdRef.current = null;
      resetState();
    }
  }, [props.open]);

  useEffect(() => {
    if (!props.open || resolvedView !== "list") return;
    const total = filteredEntries.length;
    if (total <= 0) {
      setActiveEntryIndex(0);
      return;
    }
    setActiveEntryIndex((current) => Math.max(0, Math.min(current, total - 1)));
  }, [filteredEntries.length, props.open, resolvedView]);

  useLayoutEffect(() => {
    const previous = previousViewRef.current;
    previousViewRef.current = resolvedView;
    if (!props.open || previous === resolvedView) return;
    const providerButton = returnProviderIdRef.current
      ? providerButtonsRef.current.get(returnProviderIdRef.current) : null;
    const target = resolvedView === "list" ? providerButton ?? titleRef.current : titleRef.current;
    target?.focus({ preventScroll: true });
  }, [props.open, resolvedView]);

  useEffect(() => {
    if (!props.open || props.loading || resolvedView !== "list") return;

    const preferredId = props.preferredProviderId?.trim().toLowerCase() ?? "";
    if (!preferredId || autoOpenedPreferredProviderIdRef.current === preferredId) return;

    const claudeCode = preferredId === CLAUDE_AGENT_PROVIDER_ID;
    const entry = entries.find((item) => item.id.trim().toLowerCase() === (claudeCode ? CLAUDE_AGENT_HOST_PROVIDER_ID : preferredId));
    const externalMethod = claudeCode ? entry?.methods.find((method) => method.type === "external") : undefined;
    if (!entry || (claudeCode && !externalMethod)) return;

    autoOpenedPreferredProviderIdRef.current = preferredId;
    queueMicrotask(() => {
      if (!externalMethod) { handleEntrySelect(entry); return; }
      setSelectedProviderId(entry.id);
      returnProviderIdRef.current = entry.id;
      void handleMethodSelect(externalMethod, entry);
    });
  }, [
    entries,
    props.loading,
    props.open,
    props.preferredProviderId,
    resolvedView,
  ]);

  const claudeStepOpen = props.open && resolvedView === "external" && claudeCanSignIn;
  useEffect(() => {
    if (!claudeStepOpen) return;
    const check = () => {
      if (document.visibilityState === "visible") void checkClaudeInstalled.current?.();
    };
    check();
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    const timer = claudeMissing ? window.setInterval(check, CLAUDE_CODE_INSTALL_POLL_MS) : null;
    return () => {
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
      if (timer !== null) window.clearInterval(timer);
    };
  }, [claudeMissing, claudeStepOpen]);

  useEffect(() => {
    if (claudeMissing) { claudeWasMissing.current = true; setClaudeFound(false); return; }
    if (!claudeWasMissing.current || claudeInstalled !== true) return;
    claudeWasMissing.current = false;
    setClaudeFound(true);
  }, [claudeInstalled, claudeMissing]);

  useEffect(() => {
    return () => {
      stopOauthAutoPolling();
      stopProviderPolling();
      if (oauthCodeCopiedResetRef.current !== null) {
        window.clearTimeout(oauthCodeCopiedResetRef.current);
        oauthCodeCopiedResetRef.current = null;
      }
    };
  }, []);

  const isOauthView = resolvedView === "oauth-code" || resolvedView === "oauth-auto";
  const activeProviderId = oauthSession?.providerId ?? selectedProviderId;
  const isActiveProviderConnected =
    !!activeProviderId && (props.connectedProviderIds ?? []).includes(activeProviderId);

  const pollProviders = async () => {
    const id = activeProviderId;
    if (!id || pollingBusy) return;
    setPollingBusy(true);
    try {
      await props.onRefreshProviders?.();
    } finally {
      setPollingBusy(false);
    }
    if ((props.connectedProviderIds ?? []).includes(id)) {
      handleClose();
    }
  };

  const startProviderPolling = () => {
    if (typeof window === "undefined") return;
    if (providerPollRef.current !== null) return;
    void pollProviders();
    providerPollRef.current = window.setInterval(() => {
      void pollProviders();
    }, 2000);
  };

  useEffect(() => {
    if (!props.open || !isOauthView) {
      stopProviderPolling();
      return;
    }
    if (isActiveProviderConnected) {
      handleClose();
      return;
    }
    startProviderPolling();
  }, [isActiveProviderConnected, isOauthView, props.open]);

  const openOauthUrl = async (url: string) => {
    if (!url) return;
    if (isDesktopRuntime()) {
      await openDesktopUrl(url);
      setOauthBrowserOpened(true);
      return;
    }
    window.open(url, "_blank", "noopener,noreferrer");
    setOauthBrowserOpened(true);
  };

  const copyOauthDisplayCode = async () => {
    const code = oauthDisplayCode.trim();
    if (!code) return;
    if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
      setLocalError(t("settings.local.clipboard_is_unavailable_in_this_environment"));
      return;
    }
    await navigator.clipboard.writeText(code);
    setOauthCodeCopied(true);
    if (typeof window === "undefined") return;
    if (oauthCodeCopiedResetRef.current !== null) {
      window.clearTimeout(oauthCodeCopiedResetRef.current);
    }
    oauthCodeCopiedResetRef.current = window.setTimeout(() => {
      setOauthCodeCopied(false);
      oauthCodeCopiedResetRef.current = null;
    }, 2000);
  };

  const submitOauth = async (providerId: string, methodIndex: number, code?: string) => {
    const trimmedCode = code?.trim();
    setLocalError(null);
    try {
      return await props.onSubmitOAuth(providerId, methodIndex, trimmedCode || undefined);
    } catch (error) {
      const message = error instanceof Error ? error.message : t("providers.oauth_failed");
      setLocalError(message);
      throw error instanceof Error ? error : new Error(message);
    }
  };

  const attemptOauthAutoCompletion = async () => {
    const session = oauthSession;
    if (!session || oauthAutoBusy) return;
    setOauthAutoBusy(true);
    try {
      const result = await submitOauth(session.providerId, session.methodIndex);
      if (result?.connected) {
        stopOauthAutoPolling();
      }
    } finally {
      setOauthAutoBusy(false);
    }
  };

  const startOauthAutoPolling = () => {
    if (typeof window === "undefined") return;
    if (oauthAutoPollRef.current !== null) return;
    void attemptOauthAutoCompletion();
    oauthAutoPollRef.current = window.setInterval(() => {
      void attemptOauthAutoCompletion();
    }, 2000);
  };

  useEffect(() => {
    if (!shouldStartOauthAutoPolling) {
      stopOauthAutoPolling();
      return;
    }
    startOauthAutoPolling();
  }, [shouldStartOauthAutoPolling]);

  const startOauth = async (entry: ProviderAuthEntry, methodIndex?: number) => {
    if (actionDisabled) return;
    if (!Number.isInteger(methodIndex) || methodIndex === undefined) {
      setLocalError(`No OAuth flow available for ${entry.name}.`);
      return;
    }
    setLocalError(null);
    setOauthCodeInput("");
    setOauthSession(null);
    setOauthCodeCopied(false);
    setOauthBrowserOpened(false);
    try {
      const started = await props.onSelect(entry.id, methodIndex);
      const selectedMethod = entry.methods.find((method) => method.methodIndex === methodIndex);
      if (!selectedMethod) {
        throw new Error(`Selected auth method is unavailable for ${entry.name}.`);
      }
      const nextSession: ProviderOAuthSession = {
        providerId: entry.id,
        methodIndex: started.methodIndex,
        methodLabel: selectedMethod.label,
        authorization: started.authorization,
      };
      setOauthSession(nextSession);

      if (started.authorization.method === "code") {
        await openOauthUrl(started.authorization.url);
        setView("oauth-code");
        return;
      }

      if (!isOpenAiHeadlessMethod(selectedMethod)) {
        await openOauthUrl(started.authorization.url);
      }

      setView("oauth-auto");
    } catch (error) {
      const message = error instanceof Error ? error.message : t("settings.local.failed_to_start_oauth");
      setLocalError(message);
    }
  };

  const handleMethodSelect = async (method: ProviderAuthMethod, entry = selectedEntry) => {
    if (!entry || actionDisabled) return;
    setLocalError(null);

    if (method.type === "oauth") {
      await startOauth(entry, method.methodIndex);
      return;
    }

    if (method.type === "cloud") return;
    if (method.type === "external") { setView("external"); return; }

    setView("api");
  };

  const handleEntrySelect = (entry: ProviderAuthEntry) => {
    if (actionDisabled) return;
    setLocalError(null);
    setSelectedProviderId(entry.id);
    returnProviderIdRef.current = entry.id;

    if (entry.methods.length === 1) {
      void handleMethodSelect(entry.methods[0], entry);
      return;
    }

    if (entry.methods.length > 1) {
      setView("method");
      return;
    }

    setLocalError(`No authentication methods available for ${entry.name}.`);
  };

  const handleApiSubmit = async () => {
    if (!selectedEntry || actionDisabled) return;

    const trimmed = (apiKeyField.current?.take() ?? "").trim();
    if (!trimmed) {
      setLocalError(t("settings.local.api_key_is_required"));
      return;
    }

    setLocalError(null);
    try {
      await props.onSubmitApiKey(selectedEntry.id, trimmed);
      void reportActivationEvent("own_provider");
      toast.success(`${selectedEntry.name} connected`, {
        description: t("settings.local.api_key_saved_locally_by_opencode"),
      });
      props.onClose();
    } catch (error) {
      const message = error instanceof Error ? error.message : t("providers.save_api_key_failed");
      setLocalError(message);
    }
  };

  const copyClaudeCommand = async () => {
    if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
      setLocalError(`Clipboard is unavailable. Run ${CLAUDE_CODE_SIGN_IN_COMMAND} in your terminal.`);
      return;
    }
    try {
      await navigator.clipboard.writeText(CLAUDE_CODE_SIGN_IN_COMMAND);
      setClaudeCommandCopied(true);
    } catch {
      setLocalError(`Could not copy the command. Run ${CLAUDE_CODE_SIGN_IN_COMMAND} in your terminal.`);
    }
  };

  const openClaudeInstall = () => openExternalUrl(claudeAgentProblem(props.claudeAgent)?.url ?? CLAUDE_CODE_SETUP_URL);

  const handleClaudeConnect = async () => {
    const connect = claudeCanSignIn ? props.onSignInClaudeAgent : props.onConnectClaudeAgent;
    if (!connect || claudeBusy || actionDisabled) return;
    setLocalError(null);
    try {
      const result = await connect();
      if (typeof result !== "string") return;
      void reportActivationEvent("own_provider");
      toast.success(result);
      props.onClose();
    } catch {
    }
  };

  const handleOauthCodeSubmit = async () => {
    if (!selectedEntry || !oauthSession || actionDisabled) return;

    const trimmed = oauthCodeInput.trim();
    if (!trimmed) {
      setLocalError(t("settings.local.authorization_code_is_required"));
      return;
    }

    await submitOauth(selectedEntry.id, oauthSession.methodIndex, trimmed);
  };

  const handleBack = () => {
    if (resolvedView === "oauth-code" || resolvedView === "oauth-auto") {
      if ((selectedEntry?.methods.length ?? 0) > 1) {
        setView("method");
      } else {
        resetState();
      }
      setOauthSession(null);
      setOauthCodeInput("");
      setOauthCodeCopied(false);
      setOauthBrowserOpened(false);
      setLocalError(null);
      return;
    }

    if (resolvedView === "external" && (selectedEntry?.methods.length ?? 0) > 1) {
      setView("method");
      setLocalError(null);
      return;
    }

    if (resolvedView === "api" && (selectedEntry?.methods.length ?? 0) > 1) {
      setView("method");
      apiKeyField.current?.clear();
    setHasApiKey(false);
      setLocalError(null);
      return;
    }
    resetState();
  };

  const submittingLabel = () => {
    if (!props.submitting) return null;
    if (resolvedView === "api") return t("settings.local.saving_api_key");
    if (resolvedView === "oauth-code") return t("settings.local.verifying_authorization_code");
    if (resolvedView === "oauth-auto") return t("settings.local.waiting_for_oauth_confirmation");
    return t("settings.local.opening_authentication");
  };

  const stepEntryIndex = (delta: number) => {
    const total = filteredEntries.length;
    if (total <= 0) {
      setActiveEntryIndex(0);
      return;
    }
    setActiveEntryIndex((current) => {
      const normalized = ((current % total) + total) % total;
      return (normalized + delta + total) % total;
    });
  };

  const handleListKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (resolvedView !== "list") return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      stepEntryIndex(1);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      stepEntryIndex(-1);
      return;
    }
    if (event.key === "Enter") {
      const nativeEvent = event.nativeEvent as globalThis.KeyboardEvent & { keyCode?: number };
      if (nativeEvent.isComposing || nativeEvent.keyCode === 229) {
        return;
      }
      const entry = filteredEntries[activeEntryIndex];
      if (!entry) return;
      event.preventDefault();
      handleEntrySelect(entry);
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      handleClose();
    }
  };

  const methodDescription = (entry: ProviderAuthEntry, method: ProviderAuthMethod) => {
    const label = methodLabel(method).toLowerCase();
    if (isOpenAiProvider(entry.id, entry.name) && (label.includes("headless") || label.includes("device"))) {
      return t("settings.local.use_openai_s_device_flow_when_the_local_browser_callback_is_unreliable");
    }
    if (method.type === "oauth") {
      return t("settings.local.continue_in_the_browser_and_let_uniemployee_finish_the_connection_automa");
    }
    if (method.type === "cloud") return t("settings.local.managed_by_your_organization");
    if (method.type === "external") return t("settings.local.use_your_claude_plan_through_claude_code_on_this_computer");
    if (isOpencodeZenProvider(entry.id)) {
      return t("settings.local.sign_in_to_opencode_zen_with_an_api_key_to_unlock_paid_models_alongside_");
    }
    return t("settings.local.paste_a_secret_key_that_uniemployee_stores_locally_on_this_device");
  };

  const searchText = searchQuery.trim().toLowerCase();
  const showIncludedAuto = CLOUD_FEATURES_ENABLED && !props.hideOpenWorkModelsDeviceRow && Boolean(props.openWorkModelsState || props.connectedProviderIds.includes("openwork-free"))
    && (!searchText || "openwork models auto free".includes(searchText));
  const showRetiredZen = CLOUD_FEATURES_ENABLED && showsRetiredOpencodeZen({ providerIds: entries.map((entry) => entry.id), query: searchText });

  const entrySubtitle = (entry: ProviderAuthEntry) => {
    if (entry.connected) return entry.methods.some((method) => method.type === "oauth") ? t("settings.local.signed_in_on_this_device") : t("settings.local.api_key_on_this_device");
    const oauth = entry.methods.some((method) => method.type === "oauth");
    const apiKey = entry.methods.some((method) => method.type === "api");
    const external = entry.methods.some((method) => method.type === "external");
    const signIn = external ? t("settings.local.sign_in_with", { provider: CLAUDE_CODE_NAME }) : isOpenAiProvider(entry.id, entry.name) ? t("settings.local.sign_in_with_chatgpt") : isAnthropicProvider(entry.id, entry.name) ? t("settings.local.sign_in_with_claude") : t("den.signin_button");
    const how = (oauth || external) && apiKey ? t("settings.local.sign_in_or_key", { signIn }) : external ? signIn : oauth ? t("settings.local.sign_in_browser", { signIn }) : t("settings.local.paste_an_api_key");
    return props.organizationProviderIds?.has(entry.id) ? t("settings.local.provider_also_available", { how, organization: props.organizationName || t("settings.local.your_organization") }) : how;
  };

  const renderEntry = (entry: ProviderAuthEntry, index: number) => {
    const active = index === activeEntryIndex;
    return (
      <button
        key={entry.id}
        type="button"
        data-provider-id={entry.id}
        ref={(element) => {
          if (element) providerButtonsRef.current.set(entry.id, element);
          else providerButtonsRef.current.delete(entry.id);
        }}
        className={`group flex w-full items-center gap-3 rounded-xl px-2 py-2 text-left transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60 ${active ? "bg-dls-hover" : "hover:bg-dls-hover/60"}`}
        disabled={actionDisabled}
        aria-current={active ? "true" : undefined}
        onMouseEnter={() => setActiveEntryIndex(index)}
        onFocus={() => setActiveEntryIndex(index)}
        onClick={() => handleEntrySelect(entry)}
      >
        <ProviderTile providerId={entry.id} name={entry.name} size="sm" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium text-dls-text">{entry.name}</div>
          <div className="line-clamp-2 text-xs text-muted-foreground">{entrySubtitle(entry)}</div>
        </div>
        {entry.connected ? null : (
          <span className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${active ? "bg-dls-text text-dls-surface" : "text-muted-foreground"}`}>
            {t("composer.plus_connect")}</span>
        )}
      </button>
    );
  };

  return (
    <Dialog
      open={props.open}
      onOpenChange={(open) => {
        if (!open) handleClose();
      }}
    >
      <DialogContent
        initialFocus={() => isMobile ? titleRef.current : searchInputRef.current ?? titleRef.current}
        className="flex max-h-[min(680px,calc(100dvh-2rem))] min-h-0 w-[calc(100vw-2rem)] max-w-[34rem] flex-col overflow-hidden sm:max-w-[34rem]">
        <DialogHeader className="pr-8">
          <DialogTitle ref={titleRef} tabIndex={-1}>{t("models.connect_provider")}</DialogTitle>
          <DialogDescription className="text-pretty">
            {t("settings.local.connects_a_provider_on_this_device_only")}{props.organizationName ? ` Providers from ${props.organizationName} are already included and managed in Den.` : ""}
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-h-0 flex-1 flex-col gap-4">
          {errorMessage ? (
            <div className="rounded-xl border border-red-7/30 bg-red-1/40 px-3 py-2 text-xs text-red-11">
              {errorMessage}
            </div>
          ) : props.loading ? (
            <div className="rounded-xl border border-gray-6 bg-gray-1/60 px-4 py-3 text-sm text-gray-10 animate-pulse">
              {t("settings.local.loading_providers")}</div>
          ) : null}

          {!props.loading ? (
            <div className="-mr-1 min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
              {resolvedView === "list" ? (
                <div className="space-y-4" role="presentation" onKeyDown={handleListKeyDown}>
                  <div className="sticky top-0 z-10 bg-background pb-1">
                    <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" aria-hidden />
                    <input
                      ref={searchInputRef}
                      type="search"
                      aria-label={t("settings.local.search_providers")}
                      placeholder={t("settings.local.filter_providers_by_name_or_id")}
                      value={searchQuery}
                      onChange={(event) => {
                        setSearchQuery(event.currentTarget.value);
                        setActiveEntryIndex(0);
                      }}
                      autoComplete="off"
                      autoCapitalize="off"
                      spellCheck={false}
                      disabled={actionDisabled}
                      className="h-10 w-full rounded-xl border border-dls-border bg-dls-surface pl-9 pr-3 text-base text-dls-text placeholder:text-muted-foreground transition-colors focus:border-gray-8 focus:outline-none lg:text-[13px]"
                    />
                  </div>

                  {showIncludedAuto || connectedCount ? (
                    <div role="group" aria-labelledby="connect-provider-device">
                      <ProviderSectionLabel id="connect-provider-device" count={connectedCount + Number(showIncludedAuto)}>{t("settings.local.on_this_device")}</ProviderSectionLabel>
                      {showIncludedAuto ? (
                        <div className="flex items-center gap-3 rounded-xl px-2 py-2" data-testid="included-openwork-provider">
                          <ProviderTile providerId="openwork" size="sm" />
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-sm font-medium text-dls-text">{t("settings.local.uniemployee_models")}</div>
                            <div className="line-clamp-2 text-xs text-muted-foreground">{autoProviderSubtitle()}</div>
                          </div>
                          {props.openWorkModelsState === "off" || props.openWorkModelsState === "unavailable" ? (
                            <ProviderStatus tone="neutral">{props.openWorkModelsState === "off" ? t("settings.local.turned_off") : t("connect.diagnostics_evidence_unavailable")}</ProviderStatus>
                          ) : null}
                        </div>
                      ) : null}
                      {filteredEntries.slice(0, connectedCount).map((entry, index) => renderEntry(entry, index))}
                    </div>
                  ) : null}

                  {filteredEntries.length > connectedCount ? (
                    <div role="group" aria-labelledby="connect-provider-available">
                      <ProviderSectionLabel id="connect-provider-available" count={filteredEntries.length - connectedCount}>{t("settings.local.available_to_add")}</ProviderSectionLabel>
                      {filteredEntries.slice(connectedCount).map((entry, offset) => renderEntry(entry, connectedCount + offset))}
                    </div>
                  ) : null}

                  {showRetiredZen ? (
                    <div className="flex items-center gap-3 rounded-xl px-2 py-2" data-testid="retired-opencode-zen">
                      <ProviderTile providerId="opencode" name="OpenCode Zen" size="sm" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-medium text-dls-text">OpenCode Zen</div>
                        <div className="line-clamp-2 text-xs text-muted-foreground">{t("settings.local.use_opencode_go_with_your_opencode_key")}</div>
                      </div>
                      <ProviderStatus tone="locked">{t("settings.local.no_longer_offered")}</ProviderStatus>
                    </div>
                  ) : null}

                  {!filteredEntries.length && !showIncludedAuto && !showRetiredZen ? (
                    <div className="px-2 py-6 text-center text-sm text-muted-foreground">
                      {entries.length ? t("settings.local.no_providers_match_your_search") : t("settings.local.no_providers_available")}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {resolvedView === "method" && selectedEntry ? (
                <div className="rounded-xl border border-gray-6/40 bg-gray-2/50 shadow-sm p-5 space-y-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium text-gray-12">{selectedEntry.name}</div>
                      <div className="text-xs text-gray-10 mt-1">{t("settings.local.choose_how_you_d_like_to_connect")}</div>
                    </div>
                    <Button variant="outline" onClick={handleBack} disabled={actionDisabled}>
                      {t("common.back")}</Button>
                  </div>
                  <div className="grid gap-2">
                    {selectedEntry.methods.map((method) => (
                      <button
                        key={`${selectedEntry.id}-${method.type}-${method.methodIndex ?? method.label}`}
                        type="button"
                        className={`w-full rounded-xl border px-4 py-3.5 text-left transition-all duration-200 disabled:opacity-60 disabled:cursor-not-allowed ${
                          method.type === "oauth"
                            ? "border-indigo-5/40 bg-indigo-3/20 hover:bg-indigo-4/30 shadow-sm"
                            : "border-gray-5/50 bg-gray-2 hover:bg-gray-3/50 shadow-sm"
                        }`}
                        onClick={() => void handleMethodSelect(method)}
                        disabled={actionDisabled}
                      >
                        <div className="text-sm font-medium text-gray-12">{methodLabel(method)}</div>
                        <div className="mt-1 text-xs text-gray-10">{methodDescription(selectedEntry, method)}</div>
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}

              {resolvedView === "external" && selectedEntry && props.claudeAgent ? (
                <div className="space-y-4" data-testid="claude-code-setup">
                  <div className="flex items-center gap-3">
                    <div className="flex size-9 shrink-0 items-center justify-center rounded-[11px] border border-gray-5/60 bg-gray-1 shadow-sm overflow-hidden">
                      <ProviderIcon providerId={selectedEntry.id} size={20} className="text-gray-12" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-gray-12 truncate">{CLAUDE_CODE_NAME}</div>
                      <div className="text-xs text-gray-10">{claudeCanSignIn ? t("settings.local.uses_your_claude_plan_through_claude_code_on_this_computer") : t("settings.local.uses_your_claude_plan_sign_in_to_claude_code_first_then_connect")}</div>
                    </div>
                  </div>
                  {claudeSigningIn ? (
                    <div className="rounded-xl border border-gray-6/70 bg-gray-2/40 p-3 flex items-center gap-3" role="status" data-testid="claude-code-waiting">
                      <Loader2 className="size-4 shrink-0 animate-spin text-gray-10" aria-hidden />
                      <div className="flex-1 min-w-0">
                        <div className="text-sm text-gray-12">{t("settings.local.continue_in_your_browser")}</div>
                        <div className="text-xs text-gray-10 text-pretty">{t("settings.local.sign_in_to_claude_there_uniemployee_connects_by_itself_when_you_re_done")}</div>
                      </div>
                      <Button variant="outline" size="sm" className="shrink-0" onClick={() => void props.onCancelClaudeAgentSignIn?.()}>
                        {t("settings.nuke_cancel")}</Button>
                    </div>
                  ) : claudeMissing ? (
                    <div className="rounded-xl border border-gray-6/70 bg-gray-2/40 p-3" role="status" data-testid="claude-code-missing">
                      <div className="text-sm text-gray-12">{t("settings.local.claude_code_is_not_on_this_computer_yet")}</div>
                      <div className="text-xs text-gray-10 text-pretty">{t("settings.local.install_it_from_anthropic_uniemployee_finds_it_by_itself_once_it_s_insta")}</div>
                    </div>
                  ) : claudeCanSignIn ? (claudeFound && !claudeChecking ? (
                    <div className="flex items-center gap-2 text-xs text-gray-10" role="status" data-testid="claude-code-found">
                      <Check className="size-3.5 text-green-11" aria-hidden />
                      {t("settings.local.claude_code_is_installed")}</div>
                  ) : null) : (
                    <div className="rounded-xl border border-gray-6/70 bg-gray-2/40 p-3 flex items-center gap-3">
                      <div className="flex-1 min-w-0">
                        <div className="text-xs text-gray-9">{t("settings.local.sign_in_command")}</div>
                        <div className="text-sm text-gray-12 font-mono break-all">{CLAUDE_CODE_SIGN_IN_COMMAND}</div>
                      </div>
                      <Button variant="outline" size="sm" className="shrink-0" onClick={() => void copyClaudeCommand()}>
                        {claudeCommandCopied ? t("connect.diagnostics_copied") : t("config.copy")}
                      </Button>
                    </div>
                  )}
                  {claudeMissing || (claudeCanSignIn && claudeInstalled === true) ? null : (
                    <Button variant="link" className="h-auto gap-1 p-0 text-xs" onClick={() => void openClaudeInstall()}>
                      {t("settings.local.install_claude_code")}<ArrowUpRight className="size-3.5" aria-hidden />
                    </Button>
                  )}
                </div>
              ) : null}

              {resolvedView === "api" && selectedEntry ? (
                <div className="space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="flex size-9 shrink-0 items-center justify-center rounded-[11px] border border-gray-5/60 bg-gray-1 shadow-sm overflow-hidden">
                      <ProviderIcon providerId={selectedEntry.id} size={20} className="text-gray-12" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-gray-12 truncate">{selectedEntry.name}</div>
                      <div className="text-[11px] text-gray-9 font-mono truncate">{selectedEntry.id}</div>
                    </div>
                  </div>
                  <div className="text-xs text-gray-10">
                    {isOpencodeZenProvider(selectedEntry.id)
                      ? t("settings.local.sign_in_to_opencode_zen_with_an_api_key_from_opencode_ai_auth")
                      : t("settings.local.paste_your_api_key_to_connect")}
                  </div>
                  {isOpencodeZenProvider(selectedEntry.id) ? (
                    <div className="rounded-lg border border-indigo-5/30 bg-indigo-3/15 px-3 py-2.5 text-xs text-indigo-12 space-y-1.5">
                      <div>
                        {t("settings.local.opencode_zen_gives_you_access_to_the_best_coding_models_free_models_keep")}</div>
                      <button
                        type="button"
                        className="text-indigo-11 hover:text-indigo-12 underline underline-offset-2 font-medium"
                        onClick={() => void openExternalUrl(OPENCODE_ZEN_KEY_URL)}
                      >
                        {t("settings.local.get_an_api_key")}</button>
                    </div>
                  ) : null}
                  <SecretTextInput
                    id="provider-auth-api-key"
                    label={t("extensions.add_mcp_api_key_label")}
                    placeholder={isOpencodeZenProvider(selectedEntry.id) ? "ock_..." : "sk-..."}
                    handleRef={apiKeyField}
                    onValueChange={(next) => {
                      setHasApiKey(next);
                      if (next && localError) setLocalError(null);
                    }}
                    onSubmit={() => void handleApiSubmit()}
                    disabled={actionDisabled}
                  />
                  {selectedEntry.env.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-gray-9">
                      {t("settings.local.env_vars")}{selectedEntry.env.map((envVar) => (
                        <span
                          key={envVar}
                          className="rounded-md bg-gray-3/40 px-1.5 py-0.5 font-mono text-[10px] text-gray-11"
                        >
                          {envVar}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}


              {resolvedView === "oauth-code" && selectedEntry && oauthSession ? (
                <div className="rounded-xl border border-gray-6/40 bg-gray-2/50 shadow-sm p-5 space-y-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium text-gray-12">{selectedEntry.name}</div>
                      <div className="text-xs text-gray-10 mt-1">{t("settings.local.finish_oauth_by_pasting_the_authorization_code")}</div>
                    </div>
                    <Button variant="outline" onClick={handleBack} disabled={actionDisabled}>
                      {t("common.back")}</Button>
                  </div>
                  <div className="text-xs text-gray-9">
                    {t("settings.local.complete_sign_in_in_your_browser_then_paste_the_code_here")}</div>
                  {oauthInstructions ? (
                    <div className="rounded-lg border border-gray-6/60 bg-gray-1/60 px-3 py-2 text-[11px] text-gray-9 font-mono break-all">
                      {oauthInstructions}
                    </div>
                  ) : null}
                  <TextInput
                    className="text-base lg:text-sm"
                    label={t("settings.local.authorization_code")}
                    type="text"
                    placeholder={t("settings.local.paste_code")}
                    value={oauthCodeInput}
                    onChange={(event) => {
                      setOauthCodeInput(event.currentTarget.value);
                      if (localError) setLocalError(null);
                    }}
                    onKeyDown={(event) => {
                      if (event.key !== "Enter") return;
                      event.preventDefault();
                      void handleOauthCodeSubmit();
                    }}
                    autoComplete="off"
                    autoCapitalize="off"
                    spellCheck={false}
                    disabled={actionDisabled}
                  />
                  <div className="flex items-center justify-between gap-3">
                    <Button
                      variant="outline"
                      onClick={() => {
                        void openOauthUrl(oauthSession.authorization.url ?? "");
                      }}
                    >
                      {t("settings.local.open_browser_again")}</Button>
                    <Button
                      onClick={() => void handleOauthCodeSubmit()}
                      disabled={actionDisabled || !oauthCodeInput.trim()}
                    >
                      {props.submitting ? t("settings.local.verifying") : t("settings.local.complete_connection")}
                    </Button>
                  </div>
                </div>
              ) : null}

              {resolvedView === "oauth-auto" && selectedEntry && oauthSession ? (
                <div className="rounded-xl border border-gray-6/40 bg-gray-2/50 shadow-sm p-5 space-y-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium text-gray-12">{selectedEntry.name}</div>
                      <div className="text-xs text-gray-10 mt-1">{t("settings.local.waiting_for_browser_confirmation")}</div>
                    </div>
                    <Button variant="outline" onClick={handleBack} disabled={actionDisabled}>
                      {t("common.back")}</Button>
                  </div>
                  {isOpenAiHeadlessSession ? (
                    <div className="space-y-2 text-xs text-gray-9">
                      <div>{t("settings.local.you_ll_need_to_sign_in_to_your_openai_account_and_provide_the_code_below")}</div>
                      <div>{t("settings.local.the_first_time_you_do_this_you_ll_need_to_enable_device_auth_in_your_acc")}</div>
                      <div>{t("settings.local.chatgpt_gt_account_settings_gt_security_gt_enable_device_code_authorizat")}</div>
                      <div>{t("settings.local.when_you_re_ready_copy_the_code_below_and_click_quot_open_browser_quot")}</div>
                    </div>
                  ) : (
                    <div className="text-xs text-gray-9">
                      {t("settings.local.sign_in_in_the_browser_tab_we_just_opened_we_will_complete_the_connectio")}</div>
                  )}
                  {oauthDisplayCode ? (
                    <div className="rounded-xl border border-gray-6/70 bg-gray-2/40 p-3 flex items-center gap-3">
                      <div className="flex-1 min-w-0">
                        <div className="text-[10px] uppercase tracking-wide text-gray-8">{t("settings.local.confirmation_code")}</div>
                        <div className="text-sm text-gray-12 font-mono break-all">{oauthDisplayCode}</div>
                      </div>
                      <Button variant="outline" size="sm" className="shrink-0" onClick={() => void copyOauthDisplayCode()}>
                        {oauthCodeCopied ? t("connect.diagnostics_copied") : t("config.copy")}
                      </Button>
                    </div>
                  ) : null}
                  {isOpenAiHeadlessSession && !oauthBrowserOpened ? (
                    <div className="flex items-center gap-2 text-xs text-gray-9">
                      <span>{t("settings.local.authorization_checks_will_start_after_you_click_open_browser")}</span>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2 text-xs text-gray-9">
                      <Loader2 size={14} className={props.submitting || pollingBusy || oauthAutoBusy ? "animate-spin" : ""} />
                      <span>{t("settings.local.checking_connection_status_automatically")}</span>
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-3">
                    <Button
                      variant="outline"
                      onClick={() => {
                        void openOauthUrl(oauthSession.authorization.url ?? "");
                      }}
                    >
                      {isOpenAiHeadlessSession
                        ? oauthBrowserOpened
                          ? t("settings.local.reopen_browser")
                          : t("settings.local.open_browser")
                        : t("settings.local.open_browser_again")}
                    </Button>
                    <div className="text-[11px] text-gray-9 text-right">
                      {t("settings.local.this_window_will_close_once_the_provider_is_connected")}</div>
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>

        {resolvedView === "list" ? (
          <DialogFooter className="shrink-0 flex-row items-center justify-between gap-3 sm:flex-row sm:justify-between">
            {props.organizationProviderCount !== undefined ? (
              <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                {props.organizationName ? <OrganizationMark name={props.organizationName} size="sm" /> : null}
                <span className="truncate" title={`${props.organizationProviderCount === 1 ? "1 provider" : `${props.organizationProviderCount} providers`} already included by ${props.organizationName || t("settings.local.your_organization")}`}>{props.organizationProviderCount} {t("settings.local.included_by")}{props.organizationName || t("settings.local.your_organization")}</span>
                {CLOUD_FEATURES_ENABLED && props.onOpenDen ? <><span aria-hidden>·</span><button type="button" className="shrink-0 font-medium text-dls-text underline-offset-2 hover:underline" onClick={props.onOpenDen}>{t("settings.local.manage_in_den")}</button></> : null}
              </div>
            ) : <span className="text-xs text-muted-foreground">{props.submitting ? submittingLabel() : t("settings.local.keys_stay_on_this_device")}</span>}
            <div className="hidden shrink-0 items-center gap-1 sm:flex" aria-hidden>
              {["↑↓", "↵", "esc"].map((key) => <kbd key={key} className="rounded-md border border-dls-border bg-dls-surface px-1.5 py-0.5 font-sans text-[11px] text-muted-foreground">{key}</kbd>)}
            </div>
          </DialogFooter>
        ) : (
        <DialogFooter className="shrink-0 flex-col gap-3 sm:flex-col sm:justify-start">
          <div className="min-h-[16px] text-xs text-gray-10">
            {props.submitting ? submittingLabel() : null}
          </div>
          <div className="flex w-full items-center gap-2">
            {(resolvedView === "api" || resolvedView === "external") && selectedEntry ? (
              <Button variant="outline" onClick={handleBack} disabled={actionDisabled || (resolvedView === "external" && (claudeChecking || claudeSigningIn))}>
                <ChevronLeft className="size-4" />
                {t("common.back")}</Button>
            ) : null}
            <div className="flex-1" />
            <DialogClose
              disabled={actionDisabled}
              render={<Button variant="outline" disabled={actionDisabled} />}
            >
              {t("common.close")}</DialogClose>
            {resolvedView === "api" && selectedEntry ? (
              <Button onClick={handleApiSubmit} disabled={actionDisabled || !hasApiKey}>
                {props.submitting ? (
                  <>
                    <Loader2 className="size-4 animate-spin" />
                    {t("settings.environment.saving")}</>
                ) : (
                  t("settings.local.save_key")
                )}
              </Button>
            ) : null}
            {resolvedView === "external" && selectedEntry && props.claudeAgent && claudeMissing ? (
              <Button data-testid="claude-code-install" onClick={() => void openClaudeInstall()}>
                {t("settings.local.get_claude_code")}<ArrowUpRight className="size-4" aria-hidden />
              </Button>
            ) : resolvedView === "external" && selectedEntry && props.claudeAgent ? (
              <Button data-testid="claude-code-connect" onClick={() => void handleClaudeConnect()} disabled={actionDisabled || claudeBusy || !(claudeCanSignIn || props.onConnectClaudeAgent)} aria-busy={claudeChecking || claudeSigningIn}>
                {claudeSigningIn ? t("settings.local.waiting_for_sign_in") : claudeChecking ? (
                  <>
                    <Loader2 className="size-4 animate-spin" />
                    {t("settings.local.checking_claude_code")}</>
                ) : claudeCanSignIn && claudeError ? t("settings.local.sign_in_again") : claudeAgentConnected(props.claudeAgent) ? t("settings.local.check_again") : t("composer.plus_connect")}
              </Button>
            ) : null}
          </div>
        </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
}
