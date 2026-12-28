/**
 * The menus people see. navigation.tsx says which pages exist and who may open them; this file says where they appear.
 *
 * One sidebar entry = one page, grouped by the job it belongs to. Pages that only make sense beside another one
 * (the organisation chart beside the organisation, invitations beside assessments) are listed in `with` and are shown
 * as tabs on that page instead of taking a line of their own in the menu.
 */
import {
  Activity, Award, BarChart3, Bell, BookOpenCheck, Briefcase, Building2, CalendarDays, ClipboardCheck, ClipboardList, FilePlus2, FileSearch, FileStack, GraduationCap, Home,
  IdCard, KanbanSquare, KeyRound, Layers, LayoutDashboard, ListChecks, Mail, Radio, ScanSearch, ScrollText, Settings, ShieldAlert, ShieldCheck, SlidersHorizontal, Sparkles,
  Target, TrendingUp, User, UserPlus, Users, type LucideIcon,
} from "lucide-react";
import { MANAGE, MY, allowed, type NavEntry } from "./navigation";

type Can = (...p: string[]) => boolean;

export type MenuItem = {
  label: string;
  path: string;
  icon: LucideIcon;
  description: string;
  /** Related pages, shown as tabs on this page. */
  with?: string[];
  /** Name of the page's own tab when it has related pages (default: the label). */
  tab?: string;
  /** Other addresses that belong to this entry (detail pages), as prefixes. */
  owns?: string[];
  action?: { label: string; to: string; perms: string[] };
};
export type Workspace = "internal" | "recruitment";
/** `workspace` is the side of the product a section belongs to; sections without one (administration, own pages) are shared. */
export type MenuGroup = { key: string; label: string; icon: LucideIcon; items: MenuItem[]; workspace?: Workspace };

export const WORKSPACES: Record<Workspace, { label: string; hint: string; icon: LucideIcon; home: string }> = {
  internal: { label: "Internal Employees", hint: "People, skills and examinations", icon: Users, home: "/admin" },
  recruitment: { label: "Recruitment", hint: "Jobs, candidates and hiring", icon: Briefcase, home: "/admin/recruitment/overview" },
};

export const ADMIN_MENU: MenuGroup[] = [
  // ---- Internal Employees
  {
    key: "overview", workspace: "internal", label: "Overview", icon: LayoutDashboard, items: [
      { label: "Dashboard", path: "/admin", icon: LayoutDashboard, description: "How your people and examinations are doing." },
      { label: "Review Desk", path: "/admin/reviewer", icon: FileSearch, description: "Everything waiting for your review or approval." },
    ],
  },
  {
    key: "people", workspace: "internal", label: "People", icon: Users, items: [
      { label: "People & Onboarding", path: "/admin/onboarding", icon: UserPlus, description: "Add employees, answer access requests, and see who has signed in." },
      { label: "Employees", path: "/admin/people/employees", icon: Users, with: ["/admin/people/structure"], owns: ["/admin/employees"], description: "Everyone in your organisation, and who they report to." },
      { label: "Departments", path: "/admin/departments", icon: Layers, description: "The teams in your organisation and who leads them." },
      { label: "Designations", path: "/admin/designations", icon: IdCard, description: "Job titles, and the departments that use them." },
    ],
  },
  {
    key: "skills", workspace: "internal", label: "Skills & Learning", icon: Target, items: [
      {
        label: "Skills & Modules", path: "/admin/learning/skills", tab: "Skill catalogue", icon: Target, with: ["/admin/learning/department-skills", "/admin/learning/designation-skills", "/admin/learning/modules"],
        owns: ["/admin/assess/modules"], description: "The skills your organisation uses, who needs them, and the modules that teach them.",
      },
    ],
  },
  {
    key: "assessments", workspace: "internal", label: "Examinations", icon: ClipboardList, items: [
      { label: "Examination Creation", path: "/admin/exams/create", icon: FilePlus2, owns: ["/admin/assess"], description: "Choose who the examination is for. TALVO fills in the rest and you review it before it goes out." },
      {
        label: "Examination Campaigns", path: "/admin/exams/assessments", tab: "Examinations", icon: ClipboardList, with: ["/admin/exams/automation", "/admin/exams/allocation"], owns: ["/admin/assessments", "/admin/instances"],
        description: "Every examination for employees: drafts, scheduled, running and finished.", action: { label: "Create Examination", to: "/admin/exams/create", perms: ["assessments.manage"] },
      },
      { label: "Examination Calendar", path: "/admin/exams/calendar", icon: CalendarDays, description: "Every scheduled examination, by month or as a list." },
      { label: "Question Bank", path: "/admin/bank/questions", tab: "Questions", icon: BookOpenCheck, with: ["/admin/bank/generator"], description: "Write, import, review and approve questions." },
    ],
  },
  {
    key: "performance", workspace: "internal", label: "Performance", icon: TrendingUp, items: [
      {
        label: "Results & Performance", path: "/admin/results/employees", tab: "Employees", icon: TrendingUp, with: ["/admin/results/review", "/admin/results/monthly", "/admin/results/department-intelligence"],
        owns: ["/admin/attempts", "/admin/performance"], description: "Scores and trends for every employee. Only evaluated examinations count towards an average.",
      },
      { label: "Employee Development", path: "/admin/results/development", tab: "Development plans", icon: GraduationCap, with: ["/admin/results/goals", "/admin/results/work"], owns: ["/admin/work"], description: "Plans, goals and verified work that help people close skill gaps." },
      { label: "Reports", path: "/admin/results/reports", icon: BarChart3, description: "Employee and examination figures, ready to export." },
    ],
  },
  {
    key: "integrity", workspace: "internal", label: "Integrity", icon: ShieldCheck, items: [
      { label: "Proctoring", path: "/admin/security/overview", tab: "Overview", icon: Radio, with: ["/admin/security/live", "/admin/security/reports"], description: "Examinations being taken now, and what happened during the finished ones." },
      { label: "Incidents", path: "/admin/security/incidents", icon: ShieldAlert, with: ["/admin/security/evidence"], description: "Everything flagged during examinations. A flag is not proof of misconduct." },
      { label: "Reviews", path: "/admin/security/reviews", icon: ClipboardCheck, description: "Cases waiting for a reviewer's decision." },
    ],
  },
  // ---- Recruitment
  {
    key: "r-overview", workspace: "recruitment", label: "Overview", icon: LayoutDashboard, items: [
      { label: "Recruitment Dashboard", path: "/admin/recruitment/overview", icon: LayoutDashboard, description: "Open jobs, candidates and what needs you now." },
    ],
  },
  {
    key: "r-hiring", workspace: "recruitment", label: "Hiring", icon: Briefcase, items: [
      { label: "Jobs", path: "/admin/recruitment/jobs", icon: Briefcase, description: "Start here: create a job, add resumes or candidates, then assess them." },
      { label: "Candidates", path: "/admin/recruitment/candidates", icon: Users, description: "Everyone who applied. Candidates are never counted as employees." },
      { label: "Resume Management", path: "/admin/recruitment/resumes", icon: FileStack, description: "Every uploaded resume: what was read from it, what still needs a person, and the job it is for." },
      { label: "Resume Analysis", path: "/admin/recruitment/resume-analysis", icon: ScanSearch, description: "What the resumes say together: skills, fit and gaps. Figures help you decide; they never decide." },
      { label: "Candidate Skills", path: "/admin/recruitment/skills", icon: Target, description: "Each skill a job asks for, by candidate: what the resume says, what the examination shows and how people rated it." },
    ],
  },
  {
    key: "r-assess", workspace: "recruitment", label: "Assessments", icon: ClipboardList, items: [
      { label: "Assessment Creation", path: "/admin/recruitment/create", icon: FilePlus2, description: "Pick a job and its candidates. Everybody gets the same test with their own questions." },
      { label: "Examination Results", path: "/admin/recruitment/results", tab: "Results", icon: Award, with: ["/admin/recruitment/exams", "/admin/recruitment/invitations"], description: "Candidates' results, the assessments behind them, and their invitations." },
    ],
  },
  {
    key: "r-evaluate", workspace: "recruitment", label: "Evaluation", icon: ListChecks, items: [
      { label: "Candidate Evaluation", path: "/admin/recruitment/evaluation", icon: ListChecks, description: "Evaluated candidates side by side. You decide who goes on." },
      { label: "Recruitment Pipeline", path: "/admin/recruitment/pipeline", icon: KanbanSquare, description: "Every application by stage." },
      { label: "Reports", path: "/admin/recruitment/reports", icon: BarChart3, description: "Hiring figures by job, ready to export." },
    ],
  },
  // ---- shared
  {
    key: "settings", label: "Administration", icon: Settings, items: [
      { label: "Users & Permissions", path: "/admin/system/settings", icon: KeyRound, description: "What each role may see and do." },
      { label: "Automation Settings", path: "/admin/system/automation", tab: "Control centre", icon: Activity, with: ["/admin/system/defaults"], description: "What TALVO does by itself, whether it worked, and what new examinations start with." },
      { label: "AI Settings", path: "/admin/system/ai", icon: Sparkles, description: "The Gemini key TALVO uses to read resumes and draft questions." },
      { label: "Notification Settings", path: "/admin/notifications/email", icon: Mail, description: "The mail server, message templates and delivery." },
      { label: "Proctoring Policies", path: "/admin/security/policies", icon: SlidersHorizontal, description: "What is monitored, and what happens when a rule is broken." },
      { label: "Audit Logs", path: "/admin/system/audit", tab: "All activity", icon: ScrollText, with: ["/admin/security/audit"], description: "Who did what, and when." },
      { label: "Organisation Settings", path: "/admin/people/organization", tab: "Organisation", icon: Building2, with: ["/admin/people/setup"], description: "Name, time zone and who may ask for access." },
    ],
  },
];

export const EMPLOYEE_MENU: MenuItem[] = [
  { label: "My Home", path: "/my", icon: Home, description: "What to do now and how you are doing." },
  { label: "My Skills", path: "/my/insights/skills", tab: "Skill levels", icon: Sparkles, with: ["/my/expertise", "/my/learning"], description: "What your role needs, what you know, and what to learn next." },
  { label: "My Examinations", path: "/my/exams", tab: "Examinations", icon: ClipboardCheck, with: ["/my/progress/results"], owns: ["/my/results"], description: "Your open, upcoming and finished examinations." },
  { label: "My Performance", path: "/my/insights/performance", tab: "Monthly reviews", icon: TrendingUp, with: ["/my/insights/goals", "/my/insights/development", "/my/insights/work"], owns: ["/my/performance", "/my/work"], description: "Your reviews, goals and development." },
  { label: "Notifications", path: "/notifications", icon: Bell, description: "Messages about your examinations and learning." },
  { label: "My Profile", path: "/my/profile", tab: "Profile", icon: User, with: ["/my/help"], description: "Your details, password and help." },
];

// ---------------------------------------------------------------- page register

type PageInfo = { label: string; icon: LucideIcon; perms?: string[]; keywords?: string };

/** Every page by address, from the route table. */
export const PAGE_INFO: Record<string, PageInfo> = Object.fromEntries([...MANAGE, ...MY].flatMap((e: NavEntry): [string, PageInfo][] => e.tabs
  ? e.tabs.map((t) => [`${e.to}/${t.key}`, { label: t.label, icon: t.icon, perms: t.perms, keywords: t.keywords }])
  : [[e.to, { label: e.label, icon: e.icon, perms: e.perms, keywords: e.keywords }]]));

export const canOpen = (path: string, can: Can) => allowed(PAGE_INFO[path]?.perms, can);

/** The pages of an entry the person may open, main page first. */
export const pagesOf = (item: MenuItem, can: Can) => [item.path, ...(item.with ?? [])].filter((p) => canOpen(p, can));

/** An entry as this person sees it: when they may open only a related page, the entry leads there. */
function forPerson(items: MenuItem[], can: Can): MenuItem[] {
  return items.filter((i) => pagesOf(i, can).length > 0);
}

export function adminMenu(can: Can): MenuGroup[] {
  const dashboard = canOpen("/admin", can);
  return ADMIN_MENU.map((g) => ({ ...g, items: forPerson(g.items, can).filter((i) => i.path !== "/admin/reviewer" || !dashboard) })).filter((g) => g.items.length > 0);
}

export const itemHref = (item: MenuItem, can: Can) => pagesOf(item, can)[0] ?? item.path;

export type Place = { group?: MenuGroup; item: MenuItem; page?: string };

const under = (path: string, prefix: string) => path === prefix || path.startsWith(`${prefix}/`);

/** Which entry an address belongs to: the exact page first, then the longest prefix (detail pages). */
export function locate(path: string, groups: MenuGroup[]): Place | null {
  let best: (Place & { n: number }) | null = null;
  for (const group of groups) {
    for (const item of group.items) {
      const pages = [item.path, ...(item.with ?? [])];
      if (pages.includes(path)) return { group, item, page: path };
      for (const prefix of [...pages, ...(item.owns ?? [])]) {
        if (prefix === "/admin" || prefix === "/my") continue;  // the start pages own only themselves
        if (under(path, prefix) && prefix.length > (best?.n ?? 0)) best = { group, item, n: prefix.length };
      }
    }
  }
  return best && { group: best.group, item: best.item };
}

export const MY_GROUP: MenuGroup = { key: "me", label: "My own pages", icon: User, items: EMPLOYEE_MENU };

/** What is left for somebody who runs TALVO and takes no examinations. */
const ACCOUNT_GROUP: MenuGroup = { key: "me", label: "My account", icon: User, items: EMPLOYEE_MENU.filter((i) => ["/notifications", "/my/profile"].includes(i.path)) };

/** Every section the person may use, in both workspaces, in the order shown. Employees have no headings. */
export function menuFor(can: Can, manages: boolean, participates = true): MenuGroup[] {
  return manages ? [...adminMenu(can), participates ? MY_GROUP : ACCOUNT_GROUP] : [{ ...MY_GROUP, label: "" }];
}

// ---------------------------------------------------------------- the two workspaces

/** The workspaces a person has at least one page in. With fewer than two there is nothing to switch. */
export const workspacesOf = (groups: MenuGroup[]) => (["internal", "recruitment"] as const).filter((w) => groups.some((g) => g.workspace === w));

/** The sections shown in one workspace: its own, then the shared ones. */
export const inWorkspace = (groups: MenuGroup[], w: Workspace | null) => groups.filter((g) => !g.workspace || g.workspace === w);

/** Where switching leads: the workspace's dashboard, or its first page this person may open. */
export function workspaceHome(groups: MenuGroup[], w: Workspace, can: Can): string {
  const items = groups.filter((g) => g.workspace === w).flatMap((g) => g.items);
  return itemHref(items.find((i) => i.path === WORKSPACES[w].home) ?? items[0], can);
}
