import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { toast } from "sonner";
import { get } from "@/services/api-client";

export type Option = { id: number; name: string };

/** Reference data used by many forms. Cached for a minute. */
export const useDepartments = (includeInactive = false) =>
  useQuery({ queryKey: ["departments", includeInactive], queryFn: () => get<any[]>(`/departments?include_inactive=${includeInactive}`), staleTime: 60_000 });
export const useDesignations = (departmentId?: number | null) =>
  useQuery({ queryKey: ["designations", departmentId ?? null], queryFn: () => get<any[]>(`/designations${departmentId ? `?department_id=${departmentId}` : ""}`), staleTime: 60_000 });
export const useSkills = () => useQuery({ queryKey: ["skills"], queryFn: () => get<any[]>("/skills"), staleTime: 60_000 });
export const useSkillCategories = () => useQuery({ queryKey: ["skill-categories"], queryFn: () => get<any[]>("/skill-categories"), staleTime: 60_000 });
export const useQuestionCategories = () => useQuery({ queryKey: ["question-categories"], queryFn: () => get<any[]>("/question-categories"), staleTime: 60_000 });
/** Active people within the caller's authorised scope (for assignee / manager / mentor pickers). */
export const useEmployeeOptions = () =>
  useQuery({ queryKey: ["employee-options"], queryFn: () => get<{ id: number; full_name: string; email: string }[]>("/employees/options"), staleTime: 60_000 });
/** People an examination can be given to: active employees whose role does not let them see the answer keys. */
export const useExamCandidates = () =>
  useQuery({ queryKey: ["employee-options", "can-sit"], queryFn: () => get<{ id: number; full_name: string; email: string }[]>("/employees/options?can_sit=true"), staleTime: 60_000 });
export const useProficiencyLevels = () => useQuery({ queryKey: ["proficiency-levels"], queryFn: () => get<any[]>("/proficiency-levels"), staleTime: 300_000 });

/**
 * Mutation with toast feedback and cache invalidation.
 *   const save = useAction((body) => post("/x", body), { success: "Saved", invalidate: [["x"]] });
 *   save.mutate(body)
 */
export function useAction<TVars = any, TRes = any>(
  fn: (vars: TVars) => Promise<TRes>,
  opts: { success?: string | ((r: TRes) => string); invalidate?: QueryKey[]; onSuccess?: (r: TRes) => void } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      if (opts.success) toast.success(typeof opts.success === "function" ? opts.success(r) : opts.success);
      opts.invalidate?.forEach((k) => qc.invalidateQueries({ queryKey: k }));
      opts.onSuccess?.(r);
    },
    onError: (e: Error) => toast.error(e.message),
  });
}
