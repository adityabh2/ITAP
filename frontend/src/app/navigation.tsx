/**
 * Navigation model. Related screens are grouped into a few hubs; each hub is one sidebar entry
 * whose sections are tabs (/admin/people/employees, /admin/people/departments, …). Old single-page
 * URLs redirect to their hub tab, so existing links keep working.
 */
import {
  Activity, Award, BarChart3, Boxes, Bell, BookOpenCheck, Briefcase, Building2, CalendarDays, ClipboardCheck, ClipboardList, FileSearch,
  GraduationCap, Home, IdCard, Image, KanbanSquare, Layers, LayoutDashboard, LifeBuoy, ListChecks, Mail, Network, Radio, ScrollText, Settings, ShieldAlert, ShieldCheck,
  Shuffle, SlidersHorizontal, Sparkles, Target, TrendingUp, User, Users, type LucideIcon,
} from "lucide-react";
import { lazy, type ComponentType, type LazyExoticComponent } from "react";

const p = (f: () => Promise<{ default: ComponentType<any> }>) => lazy(f);

export const Pages = {
  Overview: p(() => import("@/features/dashboard/AdminDashboard")),
  Organization: p(() => import("@/features/organization/Organization")),
  Setup: p(() => import("@/features/setup/QuickSetup")),
  Structure: p(() => import("@/features/organization/Structure")),
  Departments: p(() => import("@/features/departments/Departments")),
  Designations: p(() => import("@/features/departments/Designations")),
  Employees: p(() => import("@/features/employees/Employees")),
  Skills: p(() => import("@/features/skills/Skills")),
  AuditLogs: p(() => import("@/features/reports/AuditLogs")),
  Email: p(() => import("@/features/notifications/EmailSettings")),
  Settings: p(() => import("@/features/organization/Settings")),
  Questions: p(() => import("@/features/questions/Questions")),
  Assessments: p(() => import("@/features/assessments/Assessments")),
  Calendar: p(() => import("@/features/assessments/Calendar")),
  Allocation: p(() => import("@/features/question-allocation/Allocation")),
  ReviewQueue: p(() => import("@/features/evaluation/ReviewQueue")),
  PerformanceCentre: p(() => import("@/features/performance-centre/PerformanceCentre")),
  Reports: p(() => import("@/features/reports/Reports")),
  Work: p(() => import("@/features/work/Work")),
  Goals: p(() => import("@/features/goals/Goals")),
  Performance: p(() => import("@/features/performance/Performance")),
  Development: p(() => import("@/features/development/Development")),
  MyDashboard: p(() => import("@/features/dashboard/EmployeeDashboard")),
  MyProfile: p(() => import("@/features/employees/MyProfile")),
  Help: p(() => import("@/features/employees/Help")),
  MySkills: p(() => import("@/features/skills/MySkills")),
  MyWork: p(() => import("@/features/work/MyWork")),
  MyGoals: p(() => import("@/features/goals/MyGoals")),
  MyPerformance: p(() => import("@/features/performance/MyPerformance")),
  MyDevelopment: p(() => import("@/features/development/MyDevelopment")),
  MyAssessments: p(() => import("@/features/examinations/MyAssessments")),
  MyResults: p(() => import("@/features/examinations/MyResults")),
  Notifications: p(() => import("@/features/notifications/Notifications")),
  MyModules: p(() => import("@/features/modules/MyModules")),
  ModulesAdmin: p(() => import("@/features/modules/ModulesAdmin")),
  RecruitmentDashboard: p(() => import("@/features/recruitment/RecruitmentDashboard")),
  RecruitmentJobs: p(() => import("@/features/recruitment/Jobs")),
  RecruitmentCandidates: p(() => import("@/features/recruitment/Candidates")),
  RecruitmentExams: p(() => import("@/features/recruitment/Exams")),
  RecruitmentPipeline: p(() => import("@/features/recruitment/Pipeline")),
  RecruitmentInvitations: p(() => import("@/features/recruitment/Invitations")),
  RecruitmentResults: p(() => import("@/features/recruitment/Results")),
  RecruitmentReports: p(() => import("@/features/recruitment/Reports")),
  MyExpertise: p(() => import("@/features/expertise/MyExpertise")),
  AutomationCenter: p(() => import("@/features/automation/AutomationCenter")),
  DepartmentComparison: p(() => import("@/features/departments/DepartmentComparison")),
  ReviewerDashboard: p(() => import("@/features/dashboard/ReviewerDashboard")),
  AiGenerator: p(() => import("@/features/assessments/wizard/AiGenerator")),
  AssessmentStudio: p(() => import("@/features/assessments/wizard/AssessmentStudio")),
  SecurityOverview: p(() => import("@/features/security/SecurityDashboard")),
  SecurityLive: p(() => import("@/features/security/LiveMonitor")),
  SecurityIncidents: p(() => import("@/features/security/Incidents")),
  SecurityReviews: p(() => import("@/features/security/ReviewerDesk")),
  SecurityEvidence: p(() => import("@/features/security/EvidenceViewer")),
  SecurityPolicies: p(() => import("@/features/security/IntegrityPolicyBuilder")),
  SecurityAudit: p(() => import("@/features/security/SecurityAudit")),
  SecurityReports: p(() => import("@/features/security/IntegrityReports")),
};

export type HubTab = {
  key: string;
  label: string;
  icon: LucideIcon;
  perms?: string[];
  page: LazyExoticComponent<ComponentType<any>>;
  /** Old URL that should land on this tab. */
  legacy?: string;
  keywords?: string;
};

export type NavEntry = {
  to: string;
  label: string;
  icon: LucideIcon;
  description: string;
  perms?: string[];
  /** Single page (no tabs). */
  page?: LazyExoticComponent<ComponentType<any>>;
  tabs?: HubTab[];
  end?: boolean;
  keywords?: string;
  /** Primary action shown in the hub header (e.g. "New assessment"). */
  action?: { label: string; to: string; perms: string[] };
  /** Hidden from the admin sidebar (still routable; shown in the reviewer layout). */
  reviewerOnly?: boolean;
  /** Routable and searchable, but not shown in the sidebar. */
  hidden?: boolean;
  /** Shown in the secondary group at the bottom of the sidebar, in both workspaces. */
  secondary?: boolean;
  /** Its tabs are the sidebar of their own workspace, so the page shows no tab strip. */
  workspace?: "recruitment";
};

export const MANAGE: NavEntry[] = [
  {
    to: "/admin", label: "Dashboard", icon: LayoutDashboard, end: true, perms: ["reports.view", "employees.view"], page: Pages.Overview,
    description: "What needs attention, upcoming exams and how the organisation is doing.", keywords: "overview dashboard kpi",
  },
  {
    to: "/admin/reviewer", label: "Review desk", icon: FileSearch, reviewerOnly: true, perms: ["exams.review", "questions.manage", "performance.review", "performance.approve", "development.manage"],
    page: Pages.ReviewerDashboard, description: "Everything waiting for your review or approval.", keywords: "reviewer dashboard approvals disputes incidents",
  },
  {
    to: "/admin/people", label: "Employees", icon: Users, description: "Add, invite and manage employees and the organisation.",
    tabs: [
      { key: "setup", label: "Quick setup", icon: ListChecks, perms: ["org.manage", "settings.manage"], page: Pages.Setup, legacy: "/admin/setup", keywords: "wizard onboarding getting started setup" },
      { key: "employees", label: "Employees", icon: Users, perms: ["employees.view", "employees.manage"], page: Pages.Employees, legacy: "/admin/employees", keywords: "staff invite import add employee" },
      { key: "structure", label: "Structure", icon: Network, perms: ["employees.view"], page: Pages.Structure, keywords: "org chart hierarchy" },
      { key: "organization", label: "Organization", icon: Building2, perms: ["org.manage", "settings.manage"], page: Pages.Organization, legacy: "/admin/organization", keywords: "company timezone" },
    ],
  },
  {
    to: "/admin/departments", label: "Departments", icon: Layers, perms: ["departments.manage", "employees.view"], page: Pages.Departments,
    description: "Create and manage departments, their people, required skills and performance.", keywords: "departments teams head required skills",
  },
  {
    to: "/admin/designations", label: "Designations", icon: IdCard, perms: ["designations.manage"], page: Pages.Designations,
    description: "Job titles inside each department and the skills they add.", keywords: "roles titles designations",
  },
  {
    to: "/admin/learning", label: "Skills & Modules", icon: Target, description: "The skill catalogue, and the learning modules that teach the skills. Employees can propose their own; administrators approve and assign.",
    keywords: "modules materials topics learning assign",
    tabs: [
      { key: "skills", label: "Skills", icon: Target, perms: ["skills.manage", "skills.rate"], page: Pages.Skills, legacy: "/admin/growth/skills", keywords: "competencies levels skill matrix" },
      { key: "modules", label: "Modules", icon: Boxes, perms: ["modules.manage", "questions.manage"], page: Pages.ModulesAdmin, legacy: "/admin/growth/modules", keywords: "materials topics fortnightly exam 15th 30th" },
    ],
  },
  {
    to: "/admin/exams", label: "Internal Exams", icon: ClipboardList, description: "Create, schedule and follow examinations.",
    keywords: "exams examinations assessments schedule publish",
    action: { label: "Create exam", to: "/admin/assess/create", perms: ["assessments.manage"] },
    tabs: [
      { key: "assessments", label: "Examinations", icon: ClipboardList, perms: ["assessments.manage", "assessments.results+employees.view"], page: Pages.Assessments, legacy: "/admin/assessments", keywords: "assessment exam studio templates create schedule hybrid builder" },
      { key: "calendar", label: "Calendar", icon: CalendarDays, perms: ["assessments.manage"], page: Pages.Calendar, legacy: "/admin/calendar", keywords: "schedule publish" },
      { key: "allocation", label: "Question papers", icon: Shuffle, perms: ["assessments.manage"], page: Pages.Allocation, keywords: "unique papers zero overlap" },
    ],
  },
  {
    to: "/admin/bank", label: "Question Bank", icon: BookOpenCheck, description: "Questions for examinations: review, approve, import and check for duplicates.",
    keywords: "questions bank approve import duplicates",
    tabs: [
      { key: "questions", label: "Questions", icon: BookOpenCheck, perms: ["questions.manage"], page: Pages.Questions, legacy: "/admin/questions", keywords: "question bank import duplicates quality" },
      { key: "generator", label: "AI generator", icon: Sparkles, perms: ["questions.manage", "modules.manage"], page: Pages.AiGenerator, keywords: "ai generate questions drafts" },
    ],
  },
  {
    to: "/admin/results", label: "Results & Performance", icon: Award, description: "Examination results, performance and reviews.",
    keywords: "results performance reports marks percentage",
    tabs: [
      { key: "employees", label: "Employees", icon: Users, perms: ["reports.view", "assessments.results"], page: Pages.PerformanceCentre, keywords: "performance centre weekly monthly matrix history scores every employee" },
      { key: "review", label: "Results", icon: FileSearch, perms: ["exams.review"], page: Pages.ReviewQueue, keywords: "results review queue evaluation" },
      { key: "monthly", label: "Monthly performance", icon: TrendingUp, perms: ["performance.review", "performance.approve", "performance.cycles"], page: Pages.Performance, keywords: "monthly review rating cycle" },
      { key: "department-intelligence", label: "Departments", icon: Layers, perms: ["reports.view"], page: Pages.DepartmentComparison, keywords: "compare departments performance skills" },
      { key: "development", label: "Development", icon: GraduationCap, perms: ["development.manage"], page: Pages.Development, legacy: "/admin/development", keywords: "training plans" },
      { key: "goals", label: "Goals", icon: Target, perms: ["goals.manage"], page: Pages.Goals, legacy: "/admin/goals", keywords: "targets okr" },
      { key: "work", label: "Work", icon: Briefcase, perms: ["work.manage", "work.verify"], page: Pages.Work, legacy: "/admin/work", keywords: "tasks verified" },
    ],
  },
  {
    to: "/admin/security", label: "Proctoring", icon: ShieldCheck,
    description: "Exam integrity: live monitoring, incidents, reviews, evidence and integrity policies.",
    keywords: "security integrity proctoring cheating monitoring",
    tabs: [
      { key: "overview", label: "Overview", icon: LayoutDashboard, perms: ["integrity.view"], page: Pages.SecurityOverview, keywords: "exam monitoring proctoring integrity dashboard" },
      { key: "live", label: "Live", icon: Radio, perms: ["integrity.view"], page: Pages.SecurityLive, keywords: "live monitor in progress force submit camera microphone" },
      { key: "incidents", label: "Incidents", icon: ShieldAlert, perms: ["integrity.view"], page: Pages.SecurityIncidents, keywords: "proctoring incidents flags tab switch phone voice" },
      { key: "reviews", label: "Reviews", icon: ClipboardCheck, perms: ["exams.review", "integrity.manage"], page: Pages.SecurityReviews, keywords: "review desk cases classify false positive" },
      { key: "evidence", label: "Evidence", icon: Image, perms: ["evidence.view"], page: Pages.SecurityEvidence, keywords: "evidence snapshots recordings retention" },
      { key: "policies", label: "Policies", icon: SlidersHorizontal, perms: ["assessments.manage", "integrity.manage"], page: Pages.SecurityPolicies, keywords: "integrity policy thresholds grace auto submit" },
      { key: "audit", label: "Audit", icon: ScrollText, perms: ["audit.view"], page: Pages.SecurityAudit, keywords: "security audit trail evidence access" },
      { key: "reports", label: "Reports", icon: BarChart3, perms: ["integrity.view"], page: Pages.SecurityReports, keywords: "integrity reports departments employees" },
    ],
  },
  {
    to: "/admin/recruitment", label: "Recruitment", icon: Briefcase, workspace: "recruitment", description: "Job openings, external candidates and the hiring pipeline.",
    keywords: "recruitment hiring jobs vacancies candidates applicants pipeline shortlist interview",
    tabs: [
      { key: "overview", label: "Dashboard", icon: LayoutDashboard, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentDashboard, keywords: "recruitment dashboard pipeline" },
      { key: "jobs", label: "Jobs", icon: Briefcase, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentJobs, keywords: "vacancy job opening required skills" },
      { key: "candidates", label: "Candidates", icon: Users, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentCandidates, keywords: "applicants candidates shortlist reject interview hire" },
      { key: "exams", label: "Assessments", icon: ClipboardList, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentExams, keywords: "recruitment assessment invitations credentials" },
      { key: "invitations", label: "Invitations", icon: Mail, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentInvitations, keywords: "e-mail sign-in details credentials resend remind failed" },
      { key: "results", label: "Results", icon: Award, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentResults, keywords: "scores compare candidates ratings" },
      { key: "pipeline", label: "Pipeline", icon: KanbanSquare, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentPipeline, keywords: "board stages kanban" },
      { key: "reports", label: "Reports", icon: BarChart3, perms: ["recruitment.manage", "recruitment.review"], page: Pages.RecruitmentReports, keywords: "hiring report export csv" },
    ],
  },
  {
    to: "/admin/reports", label: "Reports", icon: BarChart3, perms: ["reports.view"], page: Pages.Reports,
    description: "Figures across skills, examinations and performance, with exports.", keywords: "export csv excel pdf analytics reports",
  },
  {
    to: "/admin/notifications", label: "Notifications", icon: Bell, secondary: true, description: "Your notifications, and how e-mail notifications are delivered.",
    keywords: "notifications alerts email delivery smtp templates",
    tabs: [
      { key: "inbox", label: "My notifications", icon: Bell, page: Pages.Notifications, keywords: "alerts inbox" },
      { key: "email", label: "E-mail delivery", icon: Mail, perms: ["email.manage"], page: Pages.Email, keywords: "smtp templates notifications queue" },
    ],
  },
  {
    to: "/admin/system", label: "Settings", icon: Settings, secondary: true, description: "Roles, weights, background jobs and the audit trail.",
    tabs: [
      { key: "settings", label: "General", icon: Settings, perms: ["settings.manage", "roles.manage", "performance.cycles"], page: Pages.Settings, legacy: "/admin/settings", keywords: "roles permissions weights" },
      { key: "automation", label: "Automation", icon: Activity, perms: ["settings.manage", "email.manage", "audit.view"], page: Pages.AutomationCenter, legacy: "/admin/automation", keywords: "jobs worker retry schedule" },
      { key: "audit", label: "Audit log", icon: ScrollText, perms: ["audit.view"], page: Pages.AuditLogs, keywords: "history" },
    ],
  },
];

export const MY: NavEntry[] = [
  { to: "/my", label: "Dashboard", icon: Home, end: true, page: Pages.MyDashboard, description: "What to do now and how you are doing.", keywords: "dashboard overview home" },
  { to: "/my/expertise", label: "My Expertise", icon: Sparkles, page: Pages.MyExpertise, description: "The tools and topics you work with.", keywords: "expertise topics technologies skills" },
  { to: "/my/learning", label: "Modules", icon: Boxes, page: Pages.MyModules, description: "Modules assigned to you and your progress.", keywords: "modules topics materials learning" },
  { to: "/my/exams", label: "Exams", icon: ClipboardCheck, page: Pages.MyAssessments, description: "Upcoming and open examinations.", keywords: "exam start upcoming assessments" },
  {
    to: "/my/progress", label: "Results", icon: Award, description: "Your published examination results.",
    tabs: [
      { key: "results", label: "Exam results", icon: Award, page: Pages.MyResults, keywords: "score" },
    ],
  },
  {
    to: "/my/insights", label: "Performance", icon: TrendingUp, description: "Your performance over time, skills and development.",
    keywords: "performance trend monthly skills",
    tabs: [
      { key: "performance", label: "Performance", icon: TrendingUp, page: Pages.MyPerformance, keywords: "rating review" },
      { key: "skills", label: "Skills", icon: Sparkles, page: Pages.MySkills, legacy: "/my/skills", keywords: "proficiency gaps" },
      { key: "development", label: "Development", icon: GraduationCap, page: Pages.MyDevelopment, legacy: "/my/development", keywords: "training plan" },
      { key: "goals", label: "Goals", icon: Target, page: Pages.MyGoals, legacy: "/my/goals" },
      { key: "work", label: "Work", icon: Briefcase, page: Pages.MyWork, keywords: "tasks" },
    ],
  },
  { to: "/notifications", label: "Notifications", icon: Bell, page: Pages.Notifications, description: "Everything TALVO has told you.", keywords: "alerts inbox" },
  { to: "/my/profile", label: "Profile", icon: User, page: Pages.MyProfile, description: "Your details and password.", keywords: "account password profile" },
  { to: "/my/help", label: "Help & Support", icon: LifeBuoy, page: Pages.Help, description: "How examinations work and who to contact.", keywords: "help support faq contact rules" },
];

/** Old URLs from earlier layouts → where that screen lives now. */
export const REDIRECTS: Record<string, string> = {
  "/admin/people/departments": "/admin/departments",
  "/my/growth": "/my/learning", "/my/growth/skills": "/my/insights/skills", "/my/growth/modules": "/my/learning",
  "/my/growth/goals": "/my/insights/goals", "/my/growth/performance": "/my/insights/performance",
  "/my/growth/development": "/my/insights/development", "/my/work": "/my/insights/work", "/my/exams/results": "/my/progress/results",
  "/my/exams/upcoming": "/my/exams", "/my/assessments": "/my/exams", "/my/results": "/my/progress/results",
  "/my/performance": "/my/insights/performance",
  "/admin/growth": "/admin/learning/modules", "/admin/growth/work": "/admin/results/work",
  "/admin/growth/goals": "/admin/results/goals", "/admin/growth/development": "/admin/results/development",
  "/admin/assess/review": "/admin/results/review", "/admin/assess/proctoring": "/admin/security/overview",
  "/admin/results/proctoring": "/admin/security/overview", "/admin/proctoring": "/admin/security/overview",
  "/admin/review": "/admin/results/review",
  "/admin/performance": "/admin/results/monthly", "/admin/performance/monthly": "/admin/results/monthly",
  "/admin/performance/development": "/admin/results/development", "/admin/performance/goals": "/admin/results/goals",
  "/admin/performance/work": "/admin/results/work",
  "/admin/people/department-intelligence": "/admin/results/department-intelligence",
  // TALVO navigation (Dec 2026): Modules & Exams split into Modules, Question Bank and Examinations; Reports have their
  // own entry; e-mail under Notifications; the audit log under Settings.
  "/admin/assess": "/admin/exams", "/admin/assess/modules": "/admin/learning/modules", "/admin/assess/skills": "/admin/learning/skills",
  "/admin/assess/questions": "/admin/bank/questions", "/admin/assess/generator": "/admin/bank/generator",
  "/admin/assess/assessments": "/admin/exams/assessments", "/admin/assess/calendar": "/admin/exams/calendar",
  "/admin/assess/allocation": "/admin/exams/allocation", "/admin/growth/modules": "/admin/learning/modules",
  "/admin/growth/skills": "/admin/learning/skills", "/admin/questions": "/admin/bank/questions",
  "/admin/assessments": "/admin/exams/assessments", "/admin/calendar": "/admin/exams/calendar",
  "/admin/insights": "/admin/reports", "/admin/insights/reports": "/admin/reports", "/admin/results/reports": "/admin/reports",
  "/admin/people/designations": "/admin/designations",
  "/admin/insights/department-intelligence": "/admin/results/department-intelligence", "/admin/insights/audit": "/admin/system/audit",
  "/admin/audit": "/admin/system/audit",
  "/admin/system/email": "/admin/notifications/email", "/admin/email": "/admin/notifications/email",
  "/my/progress/skills": "/my/insights/skills", "/my/progress/performance": "/my/insights/performance",
  "/my/progress/development": "/my/insights/development", "/my/progress/goals": "/my/insights/goals",
  "/my/progress/work": "/my/insights/work", "/my/skills": "/my/insights/skills", "/my/development": "/my/insights/development",
  "/my/goals": "/my/insights/goals",
};

/** Tabs the current user may open, for an entry. */
/** A permission list is "any of"; an item written "a+b" needs both a and b. */
export function allowed(perms: string[] | undefined, can: (...p: string[]) => boolean) {
  return !perms || perms.some((p) => p.split("+").every((one) => can(one)));
}

export function visibleTabs(entry: NavEntry, can: (...p: string[]) => boolean) {
  return (entry.tabs ?? []).filter((t) => allowed(t.perms, can));
}

export function entryVisible(entry: NavEntry, can: (...p: string[]) => boolean) {
  if (entry.tabs) return visibleTabs(entry, can).length > 0;
  return allowed(entry.perms, can);
}

// ---------------------------------------------------------------- which layout and start page a person gets

export const ADMIN_PERMS = ["employees.manage", "employees.view", "org.manage", "settings.manage", "assessments.manage", "questions.manage", "reports.view",
  "recruitment.manage", "recruitment.review"];
export const REVIEW_PATHS = ["/admin/reviewer", "/admin/results", "/admin/security"];
export type LayoutKind = "admin" | "reviewer" | "employee";
type Can = (...p: string[]) => boolean;

/** The person holds a permission this entry asks for. An entry (or tab) open to everyone, such as "My notifications",
 * does not count: it must never turn an employee into a reviewer. */
export function managedVisible(entry: NavEntry, can: Can) {
  if (entry.tabs) return entry.tabs.some((t) => !!t.perms?.length && allowed(t.perms, can));
  return !!entry.perms?.length && allowed(entry.perms, can);
}

export function layoutKindFor(can: Can): LayoutKind {
  if (can(...ADMIN_PERMS)) return "admin";
  if (MANAGE.some((e) => REVIEW_PATHS.includes(e.to) && managedVisible(e, can))) return "reviewer";
  return "employee";
}

/** Where a person starts, and where they are sent from a page they may not open: always a page they can use. */
export function homePathFor(can: Can): string {
  const kind = layoutKindFor(can);
  if (kind === "employee") return "/my";
  if (kind === "admin") {  // the admin dashboard when they may open it, otherwise the first admin page they may
    const page = MANAGE.find((e) => !e.reviewerOnly && managedVisible(e, can));
    return page?.to ?? "/my";
  }
  const first = MANAGE.find((e) => REVIEW_PATHS.includes(e.to) && managedVisible(e, can));
  return first?.to ?? "/my";
}

// ---------------------------------------------------------------- the two workspaces

export type Workspace = "employees" | "recruitment";
export const WORKSPACE_LABELS: Record<Workspace, string> = { employees: "Employees", recruitment: "Recruitment" };
export const RECRUITMENT = MANAGE.find((e) => e.workspace === "recruitment")!;
/** The recruitment sidebar: one entry per tab of the recruitment hub, at the same addresses as before. */
const RECRUITMENT_ITEMS: NavEntry[] = RECRUITMENT.tabs!.map((t) => ({
  to: `${RECRUITMENT.to}/${t.key}`, label: t.label, icon: t.icon, perms: t.perms, page: t.page, description: "" }));

/** Workspaces the person may use. Secondary pages alone (their own notifications) do not make one. */
export function workspacesFor(can: Can): Workspace[] {
  const out: Workspace[] = [];
  if (MANAGE.some((e) => !e.workspace && !e.secondary && !e.reviewerOnly && managedVisible(e, can))) out.push("employees");
  if (managedVisible(RECRUITMENT, can)) out.push("recruitment");
  return out;
}

/** The workspace a page belongs to. Pages of both (own pages, notifications, settings) keep the one last used. */
export function workspaceAt(path: string, available: Workspace[], last: Workspace | null): Workspace {
  const only = (w: Workspace) => (available.includes(w) ? w : available[0] ?? "employees");
  if (path === RECRUITMENT.to || path.startsWith(`${RECRUITMENT.to}/`)) return only("recruitment");
  const shared = !path.startsWith("/admin") || MANAGE.some((e) => e.secondary && (path === e.to || path.startsWith(`${e.to}/`)));
  return only(shared && last ? last : "employees");
}

export function workspaceNav(ws: Workspace): { main: NavEntry[]; secondary: NavEntry[] } {
  const list = MANAGE.filter((e) => !e.reviewerOnly && !e.workspace);
  const all = MANAGE.filter((e) => !e.reviewerOnly);
  return { main: ws === "recruitment" ? RECRUITMENT_ITEMS : all.filter((e) => !e.secondary), secondary: list.filter((e) => e.secondary) };
}

export const workspaceHome = (ws: Workspace, can: Can) =>
  ws === "recruitment" ? RECRUITMENT.to : MANAGE.find((e) => !e.workspace && !e.secondary && !e.reviewerOnly && managedVisible(e, can))?.to ?? "/admin";
