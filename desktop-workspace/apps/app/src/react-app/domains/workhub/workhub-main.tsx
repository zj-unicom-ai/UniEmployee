import { useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Bot,
  Clapperboard,
  Code2,
  FileText,
  FolderOpen,
  LogIn,
  MessageSquare,
  PenLine,
  Play,
  Plus,
  Presentation,
  ScanSearch,
  Search,
  type LucideIcon,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { WorkHubApp, WorkHubAppIcon, WorkHubEmployee, WorkHubMainProps, WorkHubRecentTask, WorkHubRun, WorkHubRunStatus } from "./workhub-types";

const appIcons: Record<WorkHubAppIcon, LucideIcon> = {
  video: Clapperboard,
  report: FileText,
  research: ScanSearch,
  writing: PenLine,
  presentation: Presentation,
  development: Code2,
};

// 应用图标的色彩主题：每个应用一个专属主色，提升辨识度。
const appIconClasses: Record<WorkHubAppIcon, string> = {
  video: "bg-violet-500/12 text-violet-600 dark:text-violet-400 ring-1 ring-violet-500/20",
  report: "bg-rose-500/12 text-rose-600 dark:text-rose-400 ring-1 ring-rose-500/20",
  research: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 ring-1 ring-emerald-500/20",
  writing: "bg-sky-500/12 text-sky-600 dark:text-sky-400 ring-1 ring-sky-500/20",
  presentation: "bg-amber-500/12 text-amber-600 dark:text-amber-400 ring-1 ring-amber-500/20",
  development: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-400 ring-1 ring-indigo-500/20",
};

const statusText: Record<WorkHubRunStatus, string> = {
  queued: "排队中",
  running: "执行中",
  needs_review: "待审核",
  completed: "已完成",
  failed: "执行失败",
  cancelled: "已取消",
};

const statusDotClasses: Record<WorkHubRunStatus, string> = {
  queued: "bg-amber-500",
  running: "bg-emerald-500 animate-pulse",
  needs_review: "bg-amber-500",
  completed: "bg-emerald-600",
  failed: "bg-red-500",
  cancelled: "bg-muted-foreground",
};

function RunRow({
  run,
  app,
  onOpen,
}: {
  run: WorkHubRun;
  app: WorkHubApp | undefined;
  onOpen: (run: WorkHubRun) => void;
}) {
  const Icon = app ? appIcons[app.icon] : FileText;
  const progress = run.progressPercent;
  const timestamp = new Date(run.updatedAt);
  const updated = Number.isNaN(timestamp.valueOf())
    ? "时间未知"
    : new Intl.DateTimeFormat("zh-CN", {
        month: "numeric",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      }).format(timestamp);

  return (
    <div className="group/run grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 border-b border-border py-3 transition-colors last:border-b-0 hover:bg-muted/40 sm:grid-cols-[minmax(0,1fr)_100px_140px_auto]">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted">
          <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-foreground">{run.title}</p>
          <p className="truncate text-xs text-muted-foreground">{app?.name ?? "未知应用"} · {updated}</p>
        </div>
      </div>
      <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <span className={`size-1.5 shrink-0 rounded-full ${statusDotClasses[run.status]}`} aria-hidden="true" />
        {statusText[run.status]}
      </span>
      <div className="col-span-2 h-1.5 overflow-hidden rounded-full bg-muted sm:col-span-1" aria-label={progress === null ? "未提供进度" : `任务进度 ${progress}%`}>
        {progress !== null ? (
          <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${Math.max(0, Math.min(progress, 100))}%` }} />
        ) : null}
      </div>
      <Button size="xs" variant="ghost" className="col-span-2 justify-self-end sm:col-span-1" onClick={() => onOpen(run)}>
        查看 <ArrowRight className="size-3" />
      </Button>
    </div>
  );
}

function formatUpdated(updatedAt: string) {
  const timestamp = new Date(updatedAt);
  if (Number.isNaN(timestamp.valueOf())) return "时间未知";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(timestamp);
}

function TaskRow({
  task,
  onOpen,
}: {
  task: WorkHubRecentTask;
  onOpen: (task: WorkHubRecentTask) => void;
}) {
  const updated = formatUpdated(task.updatedAt);
  return (
    <div className="group/task flex items-center gap-3 border-b border-border py-3 transition-colors last:border-b-0 hover:bg-muted/40">
      <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted">
        <MessageSquare className="size-4 text-muted-foreground" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-foreground">{task.title}</p>
        <p className="truncate text-xs text-muted-foreground">
          {task.active ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="size-1.5 shrink-0 animate-pulse rounded-full bg-emerald-500" aria-hidden="true" />
              进行中
            </span>
          ) : "最近更新"} · {updated}
        </p>
      </div>
      <Button size="xs" variant="ghost" onClick={() => onOpen(task)}>
        打开 <ArrowRight className="size-3" />
      </Button>
    </div>
  );
}

function AppCard({ app, onOpen }: { app: WorkHubApp; onOpen: (app: WorkHubApp) => void }) {
  const Icon = appIcons[app.icon];
  const disabled = !app.enabled || app.available === false;
  return (
    <article className="flex items-start gap-3 border-b border-border py-4 last:border-b-0">
      <div className={`flex size-10 shrink-0 items-center justify-center rounded-lg ${appIconClasses[app.icon]}`}>
        <Icon className="size-5" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold text-foreground">{app.name}</h3>
        <p className="mt-1 text-sm leading-5 text-muted-foreground">{app.description}</p>
        <p className="mt-2 text-xs text-muted-foreground">{app.launchMode === "embedded" ? "打开工作空间" : "在新对话中开始"}</p>
      </div>
      <Button variant="outline" size="sm" disabled={disabled} onClick={() => onOpen(app)}>
        {disabled ? "暂不可用" : "打开"}
      </Button>
    </article>
  );
}

function EmployeeCard({ employee, onSelect }: { employee: WorkHubEmployee; onSelect: (employeeId: string) => void }) {
  return (
    <article className="flex items-start gap-3 border-b border-border py-4 last:border-b-0">
      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-primary/20">
        <Bot className="size-5" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold text-foreground">{employee.name || employee.employeeId}</h3>
        <p className="mt-1 truncate text-sm leading-5 text-muted-foreground">{employee.role || "企业数字员工"}</p>
        <p className="mt-2 text-xs text-muted-foreground">{employee.skillCount} 项技能 · 以该员工身份开始新任务</p>
      </div>
      <Button variant="outline" size="sm" onClick={() => onSelect(employee.employeeId)}>
        开始任务
      </Button>
    </article>
  );
}

function EnterpriseEmployeesSection({
  employees,
  signedIn = false,
  onSignIn,
  onSelectEmployee,
}: {
  employees: readonly WorkHubEmployee[];
  signedIn: boolean;
  onSignIn?: () => void;
  onSelectEmployee?: (employeeId: string) => void;
}) {
  return (
    <section aria-labelledby="workhub-employees-title" className="space-y-4">
      <div>
        <h2 id="workhub-employees-title" className="text-base font-semibold tracking-tight text-foreground">企业数字员工</h2>
        <p className="mt-1 text-sm text-muted-foreground">来自 UniEmployee 企业平台，登录后解锁分配给你的数字员工与技能。</p>
      </div>
      {!signedIn ? (
        <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-10 text-center">
          <div className="flex size-10 items-center justify-center rounded-lg bg-muted">
            <LogIn className="size-5 text-muted-foreground" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-medium text-foreground">登录解锁企业数字员工</p>
            <p className="mt-1 text-sm text-muted-foreground">连接 UniEmployee 平台后，可在这里看到分配给你的数字员工。不登录也可使用本地工作区。</p>
          </div>
          {onSignIn ? <Button size="sm" onClick={onSignIn}><LogIn className="size-3.5" /> 登录 UniEmployee</Button> : null}
        </div>
      ) : employees.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-10 text-center">
          <Bot className="size-6 text-muted-foreground" aria-hidden="true" />
          <p className="text-sm text-muted-foreground">暂无已分配的数字员工，请联系管理员在平台分配。</p>
        </div>
      ) : (
        <div className="border-t border-border">
          {employees.map((employee) => (
            <EmployeeCard key={employee.employeeId} employee={employee} onSelect={(id) => onSelectEmployee?.(id)} />
          ))}
        </div>
      )}
    </section>
  );
}

export function WorkHubMain({
  apps,
  runs,
  recentTasks,
  employees,
  signedIn = false,
  loading = false,
  error = null,
  onOpenApp,
  onManageApps,
  onOpenRun,
  onOpenTask,
  onCreateTask,
  onViewAllRuns,
  onRetry,
  onSignIn,
  onSelectEmployee,
}: WorkHubMainProps) {
  const [category, setCategory] = useState("全部");
  const [keyword, setKeyword] = useState("");
  const categories = useMemo(() => ["全部", ...new Set(apps.map((app) => app.category))], [apps]);
  const filtered = useMemo(() => {
    const search = keyword.trim().toLocaleLowerCase();
    return apps.filter((app) =>
      (category === "全部" || app.category === category) &&
      (!search || `${app.name} ${app.description}`.toLocaleLowerCase().includes(search)),
    );
  }, [apps, category, keyword]);
  const recentRuns = [...runs].sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt)).slice(0, 5);
  const recentTaskRows = [...(recentTasks ?? [])]
    .sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt))
    .slice(0, 5);
  const appById = useMemo(() => new Map(apps.map((app) => [app.id, app])), [apps]);

  if (loading) {
    return (
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-5 p-6" aria-label="工作台加载中">
        <Skeleton className="h-36 w-full rounded-2xl" />
        <Skeleton className="h-9 w-full rounded-lg" />
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          <Skeleton className="h-48 rounded-2xl" />
          <Skeleton className="h-48 rounded-2xl" />
          <Skeleton className="h-48 rounded-2xl" />
        </div>
      </main>
    );
  }

  if (error) {
    return (
      <main className="flex h-full flex-col items-center justify-center gap-3 px-6" role="alert">
        <div className="flex size-12 items-center justify-center rounded-2xl bg-muted">
          <Activity className="size-6 text-muted-foreground" aria-hidden="true" />
        </div>
        <h1 className="text-base font-semibold">工作台加载失败</h1>
        <p className="max-w-lg text-center text-sm text-muted-foreground">{error}</p>
        {onRetry ? <Button variant="outline" onClick={onRetry}>重新加载</Button> : null}
      </main>
    );
  }

  return (
    <main className="h-full min-h-0 overflow-y-auto bg-background" data-workhub-main>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-5 py-6 lg:px-8">
        <section className="border-b border-border pb-6" aria-labelledby="workhub-title">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 id="workhub-title" className="text-xl font-semibold tracking-tight text-foreground">我的 AI 工作台</h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">从这里开始创作、研究和日常工作。选择一个场景，或在侧边栏新建任务，直接告诉 AI 你想做什么。</p>
            </div>
            {onManageApps ? <Button variant="outline" size="sm" onClick={onManageApps}><Plus className="size-4" /> 管理应用</Button> : null}
          </div>
        </section>
        <section aria-labelledby="workhub-apps-title" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><h2 id="workhub-apps-title" className="text-base font-semibold tracking-tight text-foreground">选择工作场景</h2><p className="mt-1 text-sm text-muted-foreground">从常用场景开始，也可以在对话中自由提出需求。</p></div>
            <div className="relative w-full sm:w-64">
              <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted-foreground" aria-hidden="true" />
              <Input value={keyword} onChange={(event) => setKeyword(event.target.value)} placeholder="搜索应用" aria-label="搜索工作应用" className="pl-9" />
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="应用分类">
            {categories.map((item) => (
              <Button
                key={item}
                size="sm"
                variant={category === item ? "secondary" : "ghost"}
                aria-pressed={category === item}
                onClick={() => setCategory(item)}
              >
                {item}
              </Button>
            ))}
          </div>
          {filtered.length > 0 ? (
            <div className="border-t border-border">
              {filtered.map((app) => <AppCard key={app.id} app={app} onOpen={onOpenApp} />)}
            </div>
          ) : (
            <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-12 text-center">
              <FolderOpen className="size-6 text-muted-foreground" aria-hidden="true" />
              <p className="text-sm text-muted-foreground">{apps.length ? "没有找到符合条件的场景，请尝试其他关键词或分类" : "还没有配置工作应用"}</p>
              {!apps.length && onManageApps ? <Button variant="outline" onClick={onManageApps}>添加工作应用</Button> : null}
            </div>
          )}
        </section>
        {employees !== undefined ? (
          <EnterpriseEmployeesSection
            employees={employees}
            signedIn={signedIn}
            onSignIn={onSignIn}
            onSelectEmployee={onSelectEmployee}
          />
        ) : null}
        {onOpenRun || onOpenTask ? <section aria-labelledby="workhub-runs-title" className="rounded-2xl border border-border bg-card p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Play className="size-4 text-muted-foreground" aria-hidden="true" />
              <h2 id="workhub-runs-title" className="text-base font-semibold tracking-tight text-foreground">最近任务</h2>
            </div>
            {onViewAllRuns ? (
              <Button variant="ghost" size="sm" onClick={onViewAllRuns}>查看全部 <ArrowRight className="size-3.5" /></Button>
            ) : null}
          </div>
          <div className="mt-3">
            {recentTaskRows.length && onOpenTask
              ? recentTaskRows.map((task) => <TaskRow key={task.id} task={task} onOpen={onOpenTask} />)
              : recentRuns.length && onOpenRun
                ? recentRuns.map((run) => <RunRow key={run.id} run={run} app={appById.get(run.appId)} onOpen={onOpenRun} />)
                : (
                  <div className="flex flex-col items-center gap-3 py-8 text-center">
                    <p className="text-sm text-muted-foreground">还没有任务记录。从上面选一个场景，或直接开始新任务。</p>
                    {onCreateTask ? (
                      <Button variant="outline" size="sm" onClick={onCreateTask}>
                        <Plus className="size-3.5" /> 新建任务
                      </Button>
                    ) : null}
                  </div>
                )}
          </div>
        </section> : null}
      </div>
    </main>
  );
}
