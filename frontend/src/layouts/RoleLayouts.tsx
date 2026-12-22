/**
 * Role layouts. All three share AppShell; they differ in which navigation groups they show.
 *  - Admin: organisation management plus the personal workspace.
 *  - Reviewer: only the review screens (evaluation, security / integrity, performance) plus the workspace.
 *  - Employee: the personal workspace only.
 * The backend still checks every permission; this only shapes the navigation.
 */
import type { ReactNode } from "react";
import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { MANAGE, MY, REVIEW_PATHS, layoutKindFor, workspaceAt, workspaceHome, workspaceNav, workspacesFor, type LayoutKind, type Workspace } from "@/app/navigation";
import { useAuth } from "@/contexts/AuthContext";
import AppShell, { type NavGroup } from "./AppShell";

const workspace = MY;
const LAST = "itap.workspace";
const lastWorkspace = (): Workspace | null => { try { const v = sessionStorage.getItem(LAST); return v === "recruitment" || v === "employees" ? v : null; } catch { return null; } };

export function AdminLayout({ children }: { children?: ReactNode }) {
  // Two workspaces over the same application: Employees and Recruitment. The address decides which one is shown;
  // pages that belong to both keep the one last used. People with only one of them see no switcher.
  const { can } = useAuth();
  const { pathname } = useLocation();
  const available = workspacesFor(can);
  const ws = workspaceAt(pathname, available, lastWorkspace());
  useEffect(() => { try { sessionStorage.setItem(LAST, ws); } catch { /* storage unavailable: starts at Employees */ } }, [ws]);
  const { main, secondary } = workspaceNav(ws);
  const groups: NavGroup[] = [{ items: main }, { title: "More", items: secondary }];
  const switcher = available.length > 1 ? { current: ws, options: available.map((id) => ({ id, to: workspaceHome(id, can) })) } : undefined;
  return <AppShell groups={groups} switcher={switcher} mySpace>{children}</AppShell>;
}

export function ReviewerLayout({ children }: { children?: ReactNode }) {
  const groups: NavGroup[] = [
    { items: MANAGE.filter((e) => REVIEW_PATHS.includes(e.to)) },
  ];
  return <AppShell groups={groups} mySpace>{children}</AppShell>;
}

export function EmployeeLayout({ children }: { children?: ReactNode }) {
  return <AppShell groups={[{ items: workspace }]}>{children}</AppShell>;
}

export type { LayoutKind };

/** Which layout fits the signed-in user. */
export function useLayoutKind(): LayoutKind {
  const { can } = useAuth();
  return layoutKindFor(can);
}

export function RoleLayout({ children }: { children?: ReactNode }) {
  const kind = useLayoutKind();
  if (kind === "admin") return <AdminLayout>{children}</AdminLayout>;
  if (kind === "reviewer") return <ReviewerLayout>{children}</ReviewerLayout>;
  return <EmployeeLayout>{children}</EmployeeLayout>;
}
