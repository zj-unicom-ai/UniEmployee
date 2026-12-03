export type PlatformUser = {
  id: string;
  username: string;
  role: string;
  tenant_id: string;
};

export type Employee = {
  employee_id: string;
  name: string;
  role?: string | null;
  effective?: {
    skills?: string[];
    tools?: string[];
    kbs?: string[];
    sops?: string[];
    connectors?: string[];
  };
};

export type EmployeeAssistantContext = {
  employee_id: string;
  name: string;
  role: string;
  persona: string;
  skills: Array<{
    id: string;
    name: string;
    title: string;
    description: string;
    content: string;
  }>;
};

export type UniEmployeeContextValue = {
  user: PlatformUser | null;
  employees: Employee[];
  employeeBySession: Record<string, string>;
  getEmployeeIdForSession: (sessionId: string) => string | null;
  setEmployeeForSession: (sessionId: string, employeeId: string | null) => void;
  refreshEmployees: () => Promise<void>;
  getEmployeeAssistantContext: (employeeId: string) => Promise<EmployeeAssistantContext>;
  signIn: () => void;
  signOut: () => Promise<void>;
};
