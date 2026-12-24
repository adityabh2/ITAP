/**
 * The menus people see. navigation.tsx says which pages exist and who may open them; this file says where they appear.
 *
 * One sidebar entry = one page, grouped by the job it belongs to. Pages that only make sense beside another one
 * (the organisation chart beside the organisation, invitations beside assessments) are listed in `with` and are shown
 * as tabs on that page instead of taking a line of their own in the menu.
 */
import {
  Activity, Award, BarChart3, BookOpenCheck, Boxes, Briefcase, Building2, CalendarDays, ClipboardCheck, ClipboardList, FileSearch, GraduationCap, Home, IdCard,
  Image, KanbanSquare, KeyRound, Layers, LayoutDashboard, Mail, Bell, Radio, Settings, ShieldAlert, ShieldCheck, Shuffle, SlidersHorizontal, Sparkles,
  Target, TrendingUp, Repeat, User, UserPlus, Users, type LucideIcon,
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
export type MenuGroup = { key: string; label: string; icon: LucideIcon; items: MenuItem[] };

export const ADMIN_MENU: MenuGroup[] = [
  {
    key: "overview", label: "Overview", icon: LayoutDashboard, items: [
      { label: "Dashboard", path: "/admin", icon: LayoutDashboard, description: "How your people and examinations are doing." },
      { label: "Review Desk", path: "/admin/reviewer", icon: FileSearch, description: "Everything waiting for your review or approval." },
    ],
  },
  {
    key: "people", label: "People", icon: Users, items: [
      { label: "People & Onboarding", path: "/admin/onboarding", icon: UserPlus, description: "Upload resumes, review, approve; TALVO creates the account and sends the sign-in details." },
      { label: "Employees", path: "/admin/people/employees", icon: Users, owns: ["/admin/employees"], description: "Add, import and manage the people in your organisation." },
      { label: "Departments", path: "/admin/departments", icon: Layers, description: "The teams in your organisation and who leads them." },
      { label: "Designations", path: "/admin/designations", icon: IdCard, description: "Job titles, and the departments that use them." },
      { label: "Organisation", path: "/admin/people/structure", tab: "Organisation chart", icon: Building2, with: ["/admin/people/setup"], description: "Departments, designations and the people in them." },
    ],
  },
  {
    key: "skills", label: "Skills & Learning", icon: Target, items: [
      { label: "Skill Catalogue", path: "/admin/learning/skills", icon: Target, description: "Every skill used in your organisation, in one list." },
      { label: "Department Skills", path: "/admin/learning/department-skills", icon: Layers, description: "The skills everyone in a department needs." },
      { label: "Designation Skills", path: "/admin/learning/designation-skills", icon: IdCard, description: "The skills a job title needs, on top of the department's." },
      { label: "Learning Modules", path: "/admin/learning/modules", icon: Boxes, owns: ["/admin/assess/modules"], description: "Learning material, who studies it, and its questions." },
    ],
  },
  {
    key: "assessments", label: "Assessments", icon: ClipboardList, items: [
      {
        label: "Internal Campaigns", path: "/admin/exams/assessments", icon: ClipboardList, owns: ["/admin/assessments", "/admin/instances", "/admin/assess"],
        description: "Create, schedule and follow examinations for employees.", action: { label: "Create Assessment", to: "/admin/assess/create", perms: ["assessments.manage"] },
      },
      { label: "Examination Calendar", path: "/admin/exams/calendar", icon: CalendarDays, description: "Every scheduled examination, by month or as a list." },
      { label: "Assessment Automation", path: "/admin/exams/automation", icon: Repeat, description: "Weekly, monthly and joining examinations, prepared by rules and published as you decide." },
      { label: "Question Bank", path: "/admin/bank/questions", tab: "Questions", icon: BookOpenCheck, with: ["/admin/bank/generator"], description: "Write, import, review and approve questions." },
      { label: "Question Papers", path: "/admin/exams/allocation", icon: Shuffle, description: "Check that there are enough questions, and see who gets which paper." },
    ],
  },
  {
    key: "performance", label: "Performance", icon: TrendingUp, items: [
      {
        label: "Employee Performance", path: "/admin/results/employees", tab: "Employees", icon: TrendingUp, with: ["/admin/results/department-intelligence", "/admin/results/reports"],
        description: "Scores and trends for every employee. Only evaluated examinations count towards an average.",
      },
      { label: "Results", path: "/admin/results/review", icon: Award, owns: ["/admin/attempts"], description: "Results that need a person to check or decide." },
      { label: "Monthly Reviews", path: "/admin/results/monthly", icon: ClipboardCheck, owns: ["/admin/performance"], description: "Monthly performance reviews: calculated figures, confirmed by a reviewer." },
      { label: "Development Progress", path: "/admin/results/development", tab: "Development plans", icon: GraduationCap, with: ["/admin/results/work"], owns: ["/admin/work"], description: "Plans that help people close skill gaps." },
      { label: "Goals", path: "/admin/results/goals", icon: Target, description: "Goals for people and departments, and how far they are." },
    ],
  },
  {
    key: "recruitment", label: "Recruitment", icon: Briefcase, items: [
      { label: "Recruitment Dashboard", path: "/admin/recruitment/overview", icon: LayoutDashboard, description: "Open jobs, candidates and what needs you now." },
      { label: "Jobs", path: "/admin/recruitment/jobs", icon: Briefcase, description: "Start here: create a job, add candidates, then assess them." },
      { label: "Candidates", path: "/admin/recruitment/candidates", icon: Users, description: "Everyone who applied. Candidates are never counted as employees." },
      { label: "Assessments", path: "/admin/recruitment/exams", icon: ClipboardList, with: ["/admin/recruitment/invitations"], description: "Assessments sent to candidates, and their invitations." },
      { label: "Results", path: "/admin/recruitment/results", icon: Award, description: "Compare the candidates of a job." },
      { label: "Pipeline", path: "/admin/recruitment/pipeline", icon: KanbanSquare, description: "Every application by stage." },
      { label: "Reports", path: "/admin/recruitment/reports", icon: BarChart3, description: "Hiring figures by job, ready to export." },
    ],
  },
  {
    key: "integrity", label: "Integrity & Proctoring", icon: ShieldCheck, items: [
      { label: "Overview", path: "/admin/security/overview", icon: LayoutDashboard, description: "Flags raised during examinations and what still needs a review." },
      { label: "Live Sessions", path: "/admin/security/live", icon: Radio, description: "Examinations being taken right now." },
      { label: "Incidents", path: "/admin/security/incidents", icon: ShieldAlert, description: "Everything flagged during examinations. A flag is not proof of misconduct." },
      { label: "Reviews", path: "/admin/security/reviews", icon: ClipboardCheck, description: "Cases waiting for a reviewer's decision." },
      { label: "Evidence", path: "/admin/security/evidence", icon: Image, description: "Stored evidence, who may see it and when it is deleted." },
      { label: "Policies", path: "/admin/security/policies", icon: SlidersHorizontal, description: "What is monitored, and what happens when a rule is broken." },
      { label: "Audit Reports", path: "/admin/security/reports", tab: "Reports", icon: BarChart3, with: ["/admin/security/audit"], description: "Integrity figures and the record of who did what." },
    ],
  },
  {
    key: "settings", label: "Settings", icon: Settings, items: [
      { label: "Organisation Settings", path: "/admin/people/organization", tab: "Organisation", icon: Building2, with: ["/admin/system/audit"], description: "Name, time zone and registration." },
      { label: "Automation Control Centre", path: "/admin/system/automation", icon: Activity, description: "What TALVO does by itself, whether it worked, and what to retry." },
      { label: "Notifications", path: "/admin/notifications/email", icon: Mail, description: "The mail server, message templates and delivery." },
      { label: "Assessment Defaults", path: "/admin/system/defaults", icon: SlidersHorizontal, description: "What new examinations and monthly reviews start with." },
      { label: "Access and Permissions", path: "/admin/system/settings", icon: KeyRound, description: "What each role may see and do." },
    ],
  },
];

/** Someone who only recruits gets one short menu; everything else is one click away from these pages. */
export const RECRUITER_MENU: MenuItem[] = [
  { label: "Overview", path: "/admin/recruitment/overview", icon: LayoutDashboard, description: "Open jobs, candidates and what needs you now." },
  { label: "Jobs", path: "/admin/recruitment/jobs", icon: Briefcase, description: "Start here: create a job, add candidates, then assess them." },
  { label: "Candidates", path: "/admin/recruitment/candidates", icon: Users, with: ["/admin/recruitment/pipeline"], description: "Everyone who applied, as a list or by stage." },
  { label: "Assessments", path: "/admin/recruitment/exams", icon: ClipboardList, with: ["/admin/recruitment/invitations", "/admin/recruitment/results"], description: "Assessments sent to candidates, their invitations and results." },
  { label: "Reports", path: "/admin/recruitment/reports", icon: BarChart3, description: "Hiring figures by job, ready to export." },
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

/** True for someone whose only area is recruitment. */
export const recruiterOnly = (groups: MenuGroup[]) => groups.length === 1 && groups[0].key === "recruitment";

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

export const MY_GROUP: MenuGroup = { key: "me", label: "My workspace", icon: User, items: EMPLOYEE_MENU };

/** Everything the person's menus contain, in the order shown. Employees have no headings. */
export function menuFor(can: Can, manages: boolean): MenuGroup[] {
  if (!manages) return [{ ...MY_GROUP, label: "" }];
  const groups = adminMenu(can);
  if (recruiterOnly(groups)) return [{ ...groups[0], label: "", items: forPerson(RECRUITER_MENU, can) }, MY_GROUP];
  return [...groups, MY_GROUP];
}
