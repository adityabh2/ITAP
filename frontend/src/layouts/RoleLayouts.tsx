/**
 * Role layouts. All three share AppShell; they differ in which navigation groups they show.
 *  - Admin: organisation management plus the personal workspace.
 *  - Reviewer: only the review screens (evaluation, security / integrity, performance) plus the workspace.
 *  - Employee: the personal workspace only.
 * The backend still checks every permission; this only shapes the navigation.
 */
import type { ReactNode } from "react";
import { MANAGE, MY, REVIEW_PATHS, layoutKindFor, type LayoutKind } from "@/app/navigation";
import { useAuth } from "@/contexts/AuthContext";
import AppShell, { type NavGroup } from "./AppShell";

const workspace = MY;

export function AdminLayout({ children }: { children?: ReactNode }) {
  // The review desk is the reviewers' home; admins and managers get the same queues on their dashboard.
  // One list; an administrator's own exams and results fold into the "Me" group at the bottom.
  const groups: NavGroup[] = [{ items: MANAGE.filter((e) => !e.reviewerOnly) }];
  return <AppShell groups={groups} mySpace>{children}</AppShell>;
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
