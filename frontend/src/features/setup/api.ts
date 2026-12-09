/** Queries shared by the quick setup page, the people page, the structure view and the dashboard checklist. */
import { useQuery } from "@tanstack/react-query";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import type { SetupStatus } from "./model";

export const SETUP_PERMS = ["org.manage", "settings.manage", "departments.manage", "designations.manage", "employees.manage", "roles.manage"];

/** GET /organization/setup-status (derived from data; refreshed after every save via the "setup-status" key). */
export function useSetupStatus(enabled = true) {
  const { can } = useAuth();
  return useQuery({
    queryKey: ["setup-status"], enabled: enabled && can(...SETUP_PERMS),
    queryFn: () => get<SetupStatus>("/organization/setup-status"),
  });
}

/** Minimal role picker (id, code, name) for people who create employees. */
export function useRoleOptions(enabled = true) {
  return useQuery({ queryKey: ["role-options"], enabled, queryFn: () => get<{ id: number; code: string; name: string }[]>("/roles/options"), staleTime: 60_000 });
}

/** Keys to invalidate after anything that changes the organisation's structure. */
export const ORG_KEYS = [["setup-status"], ["departments"], ["department"], ["designations"], ["employees"], ["employee-options"], ["org-structure"], ["dashboard-overview"]];
