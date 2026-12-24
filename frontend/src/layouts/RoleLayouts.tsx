/**
 * The signed-in application. Everyone gets the same frame; the menu follows their permissions (see app/menu.ts):
 * people who manage get the sections of the workspace they are in (Internal Employees or Recruitment), employees six entries.
 * The backend still checks every permission; this only shapes the navigation.
 */
import { useMemo, type ReactNode } from "react";
import { menuFor } from "@/app/menu";
import { layoutKindFor, type LayoutKind } from "@/app/navigation";
import { useAuth } from "@/contexts/AuthContext";
import AppShell from "./AppShell";

export type { LayoutKind };

export function RoleLayout({ children }: { children?: ReactNode }) {
  const { can, participates } = useAuth();
  const groups = useMemo(() => menuFor(can, layoutKindFor(can) !== "employee", participates), [can, participates]);
  return <AppShell groups={groups}>{children}</AppShell>;
}
