export type WorkHubAppIcon =
  | "video"
  | "report"
  | "research"
  | "writing"
  | "presentation"
  | "development";

export type WorkHubLaunchMode = "embedded" | "native" | "external";

export type WorkHubApp = {
  id: string;
  name: string;
  description: string;
  category: string;
  icon: WorkHubAppIcon;
  launchMode: WorkHubLaunchMode;
  serviceId?: string;
  templateId?: string;
  enabled: boolean;
  available?: boolean;
};

export type WorkHubRunStatus =
  | "queued"
  | "running"
  | "needs_review"
  | "completed"
  | "failed"
  | "cancelled";

export type WorkHubRun = {
  id: string;
  appId: string;
  title: string;
  status: WorkHubRunStatus;
  progressPercent: number | null;
  updatedAt: string;
};

/** 最近任务：来自当前工作区的真实会话，打开后回到该会话。 */
export type WorkHubRecentTask = {
  id: string;
  title: string;
  updatedAt: string;
  active: boolean;
};

/** 企业数字员工：登录 UniEmployee 平台后解锁，点击以该员工身份开始新任务。 */
export type WorkHubEmployee = {
  employeeId: string;
  name: string;
  role?: string | null;
  skillCount: number;
};

export type WorkHubMainProps = {
  apps: readonly WorkHubApp[];
  runs: readonly WorkHubRun[];
  recentTasks?: readonly WorkHubRecentTask[];
  /** 传入 undefined（非桌面端）隐藏企业数字员工区。 */
  employees?: readonly WorkHubEmployee[];
  signedIn?: boolean;
  artifactsCount?: number;
  loading?: boolean;
  error?: string | null;
  onOpenApp: (app: WorkHubApp) => void;
  onManageApps?: () => void;
  onOpenRun?: (run: WorkHubRun) => void;
  onOpenTask?: (task: WorkHubRecentTask) => void;
  onCreateTask?: () => void;
  onViewAllRuns?: () => void;
  onRetry?: () => void;
  onSignIn?: () => void;
  onSelectEmployee?: (employeeId: string) => void;
};
