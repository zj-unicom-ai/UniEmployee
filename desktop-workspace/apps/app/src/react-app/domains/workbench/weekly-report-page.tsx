import { useCallback, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useWindowEvent } from "@/react-app/hooks/use-window-event";

const REPORT_PLATFORM = (import.meta.env.VITE_WEEKLY_REPORT_ORIGIN || "http://127.0.0.1:8766").replace(/\/+$/, "");

export function WeeklyReportPage({ onBack, onWrite }: { onBack: () => void; onWrite: () => boolean }) {
  const frameRef = useRef<HTMLIFrameElement | null>(null);
  const onWriteRef = useRef(onWrite);
  onWriteRef.current = onWrite;
  const [notice, setNotice] = useState<string | null>(null);

  const onMessage = useCallback((event: Event) => {
    if (!(event instanceof MessageEvent)) return;
    if (event.origin !== REPORT_PLATFORM) return;
    if (event.source !== frameRef.current?.contentWindow) return;
    if (event.data?.type !== "weekly-report:start") return;
    // 工作区未就绪时不开始写作，用页内提示替代阻塞式弹窗。
    if (onWriteRef.current()) setNotice(null);
    else setNotice("请先在侧边栏选择一个工作区，再开始写周报。");
  }, []);
  useWindowEvent("message", onMessage);

  return (
    <div className="flex h-full min-h-0 flex-col" data-weekly-report-page>
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-base font-semibold">周报管理</h1>
          <p className="mt-0.5 text-xs text-muted-foreground">查看历史周报、下载 Word，或开始写周报。</p>
        </div>
        <Button variant="outline" size="sm" onClick={onBack}>返回工作台</Button>
        <Button variant="outline" size="sm" onClick={() => window.open(REPORT_PLATFORM, "_blank", "noopener,noreferrer")}>在浏览器打开</Button>
      </div>
      <div className="border-b px-4 py-2 text-xs text-muted-foreground">
        需要本机周报平台运行在 {REPORT_PLATFORM}。如页面无法打开，请运行独立周报服务的 start.sh。
      </div>
      {notice ? (
        <div className="flex flex-wrap items-center gap-3 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2 text-xs text-amber-900 dark:text-amber-200" role="alert">
          <span className="min-w-0 flex-1">{notice}</span>
          <Button variant="ghost" size="xs" onClick={() => setNotice(null)}>知道了</Button>
        </div>
      ) : null}
      <iframe ref={frameRef} src={REPORT_PLATFORM} title="周报管理平台" className="min-h-0 w-full flex-1 border-0 bg-background" />
    </div>
  );
}
