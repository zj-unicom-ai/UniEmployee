/** @jsxImportSource react */
import { useCallback, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useWindowEvent } from "@/react-app/hooks/use-window-event";

// UniStudio 本地内容创作工作台：地址、握手超时与启动命令。
export const UNISTUDIO_ORIGIN = (import.meta.env.VITE_UNISTUDIO_ORIGIN || "http://127.0.0.1:8610").replace(/\/+$/, "");
const READY_TIMEOUT_MS = 5000;
const UNISTUDIO_START_COMMAND = String(
  import.meta.env.VITE_UNISTUDIO_START_COMMAND ?? "cd /Users/wrg/Important/UniStudio && python3 web/serve.py",
);
// 启动命令含本机目录，只在开发版或显式配置时展示，避免正式版暴露个人路径。
const SHOW_START_COMMAND = Boolean(import.meta.env.DEV || import.meta.env.VITE_UNISTUDIO_START_COMMAND);

type WorkbenchStatus = "checking" | "connected" | "offline";

export interface WorkbenchPageProps {
  /** UniStudio 模板卡点击「制作同款」时触发（templateId 已校验 origin）。 */
  onMakeSame?: (templateId: string, templateName: string) => void;
  /** 返回工作台主页。 */
  onBack?: () => void;
}

const STATUS_LABELS: Record<WorkbenchStatus, string> = {
  checking: "连接中…",
  connected: "已连接 UniStudio",
  offline: "未连接 UniStudio",
};

const STATUS_DOT_CLASSES: Record<WorkbenchStatus, string> = {
  checking: "bg-amber-500",
  connected: "bg-emerald-500",
  offline: "bg-red-500",
};

/**
 * 工作台页面（阶段一：内嵌 UniStudio + 连接状态）。
 * 握手协议：宿主在 iframe onLoad 后发 uniemployee:ping（targetOrigin 锁定 UniStudio），
 * UniStudio 回 unistudio:ready（origin 校验后置为已连接）；5 秒未收到则显示启动指引。
 */
export function WorkbenchPage({ onMakeSame, onBack }: WorkbenchPageProps = {}) {
  const [status, setStatus] = useState<WorkbenchStatus>("checking");
  const [frameKey, setFrameKey] = useState(0);
  const frameRef = useRef<HTMLIFrameElement | null>(null);
  const readyTimer = useRef<number | null>(null);
  const onMakeSameRef = useRef(onMakeSame);
  onMakeSameRef.current = onMakeSame;

  const ping = useCallback(() => {
    try {
      frameRef.current?.contentWindow?.postMessage({ type: "uniemployee:ping" }, UNISTUDIO_ORIGIN);
    } catch {
      // iframe 尚未就绪时忽略
    }
  }, []);

  const onMessage = useCallback((event: Event) => {
    if (!(event instanceof MessageEvent)) return;
    if (event.origin !== UNISTUDIO_ORIGIN || event.source !== frameRef.current?.contentWindow) return;
    if (event.data?.type === "unistudio:ready") {
      if (readyTimer.current !== null) window.clearTimeout(readyTimer.current);
      readyTimer.current = null;
      setStatus("connected");
    }
    if (event.data?.type === "unistudio:make-same" && typeof event.data.templateId === "string" && /^[a-zA-Z0-9_-]+$/.test(event.data.templateId)) {
      onMakeSameRef.current?.(event.data.templateId, typeof event.data.templateName === "string" ? event.data.templateName : "");
    }
  }, []);
  useWindowEvent("message", onMessage);

  const handleFrameLoad = useCallback(() => {
    setStatus("checking");
    if (readyTimer.current !== null) window.clearTimeout(readyTimer.current);
    ping();
    readyTimer.current = window.setTimeout(() => {
      setStatus((current) => (current === "connected" ? current : "offline"));
    }, READY_TIMEOUT_MS);
  }, [ping]);

  const refresh = useCallback(() => {
    if (readyTimer.current !== null) window.clearTimeout(readyTimer.current);
    readyTimer.current = null;
    setStatus("checking");
    setFrameKey((key) => key + 1);
  }, []);

  const openInBrowser = useCallback(() => {
    window.open(UNISTUDIO_ORIGIN, "_blank", "noopener,noreferrer");
  }, []);

  return (
    <div className="flex h-full min-h-0 flex-col" data-workbench-page>
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-3">
        <div className="min-w-0">
          <h1 className="truncate text-base font-semibold">视频创作</h1>
          <p className="mt-0.5 truncate text-xs text-muted-foreground">
            基于本机 UniStudio 内容创作工作台，可浏览视频模板与任务看板。
          </p>
        </div>
        <div
          className="flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs text-muted-foreground"
          data-workbench-status={status}
          role="status"
        >
          <span className={`size-2 shrink-0 rounded-full ${STATUS_DOT_CLASSES[status]}`} aria-hidden />
          {STATUS_LABELS[status]}
        </div>
        <div className="ml-auto flex shrink-0 gap-2">
          {onBack ? (
            <Button variant="outline" size="sm" onClick={onBack} aria-label="返回工作台">
              返回工作台
            </Button>
          ) : null}
          <Button variant="outline" size="sm" onClick={refresh} aria-label="刷新 UniStudio 页面">
            刷新
          </Button>
          <Button variant="outline" size="sm" onClick={openInBrowser}>
            在浏览器打开
          </Button>
        </div>
      </div>
      <div className="relative min-h-0 flex-1">
        <iframe
          ref={frameRef}
          key={frameKey}
          src={UNISTUDIO_ORIGIN}
          title="UniStudio 内容创作工作台"
          className="h-full w-full border-0 bg-background"
          onLoad={handleFrameLoad}
        />
        {status === "offline" ? (
          <div className="absolute inset-0 flex items-center justify-center bg-background p-6">
            <div className="w-full max-w-md space-y-4 rounded-xl border bg-card p-6 text-center">
              <h2 className="text-lg font-semibold">未连接 UniStudio</h2>
              <p className="text-sm text-muted-foreground">
                未能确认本地服务的连接状态。请检查 UniStudio 是否运行并支持连接握手，然后重试。
                {SHOW_START_COMMAND ? "开发环境可在终端启动：" : ""}
              </p>
              {SHOW_START_COMMAND ? (
                <code className="block select-text overflow-x-auto rounded-lg border bg-muted px-3 py-2.5 text-left font-mono text-xs">
                  {UNISTUDIO_START_COMMAND}
                </code>
              ) : null}
              <p className="text-xs text-muted-foreground">
                启动后点击“重试连接”。服务运行在 {UNISTUDIO_ORIGIN}。
              </p>
              <div className="flex justify-center gap-2 pt-1">
                <Button size="sm" onClick={refresh}>
                  重试连接
                </Button>
                <Button size="sm" variant="outline" onClick={openInBrowser}>
                  在浏览器打开
                </Button>
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
