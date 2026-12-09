/** Data hooks for the Security & Exam Integrity screens. Every figure comes from the API; nothing is computed locally. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { get, post, put, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import type {
  AttemptIntegrity, AuditRow, Classification, EvidenceRow, Incident, IncidentDetail, IncidentNote, IntegrityPolicy, Live, Overview, Page, Reports,
  Reviewer,
} from "./types";

type Q = Record<string, string | number>;

export const useOverview = (q: Q) =>
  useQuery({ queryKey: ["security", "overview", q], queryFn: () => get<Overview>(`/security/overview${qs(q)}`), placeholderData: keepPreviousData });

/** Live monitor: every 10 s while the tab is visible; React Query pauses interval refetches in hidden tabs. */
export const useLive = (q: Q) =>
  useQuery({
    queryKey: ["security", "live", q],
    queryFn: () => get<Live>(`/security/live${qs(q)}`),
    refetchInterval: () => (typeof document !== "undefined" && document.hidden ? false : 10_000),
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  });

export const useIncidents = (q: Q) =>
  useQuery({ queryKey: ["security", "incidents", q], queryFn: () => get<Page<Incident>>(`/security/incidents${qs(q)}`), placeholderData: keepPreviousData });

export const useIncident = (id: number | null) =>
  useQuery({ queryKey: ["security", "incident", id], queryFn: () => get<IncidentDetail>(`/security/incidents/${id}`), enabled: !!id });

export const useAttemptIntegrity = (attemptId: number | null | undefined) =>
  useQuery({
    queryKey: ["security", "attempt-integrity", attemptId], enabled: !!attemptId,
    queryFn: () => get<AttemptIntegrity>(`/security/attempts/${attemptId}/integrity`),
  });

export const useReviewCases = (q: Q) =>
  useQuery({ queryKey: ["security", "cases", q], queryFn: () => get<Page<Incident>>(`/security/review/cases${qs(q)}`), placeholderData: keepPreviousData });

export const useReviewers = (enabled: boolean) =>
  useQuery({ queryKey: ["security", "reviewers"], queryFn: () => get<Reviewer[]>("/security/reviewers"), enabled, staleTime: 30_000 });

export const useReports = (q: Q) =>
  useQuery({ queryKey: ["security", "reports", q], queryFn: () => get<Reports>(`/security/reports${qs(q)}`), placeholderData: keepPreviousData });

export const useEvidence = (q: Q) =>
  useQuery({ queryKey: ["security", "evidence", q], queryFn: () => get<Page<EvidenceRow>>(`/security/evidence${qs(q)}`), placeholderData: keepPreviousData });

export const useSecurityAudit = (q: Q) =>
  useQuery({ queryKey: ["security", "audit", q], queryFn: () => get<Page<AuditRow>>(`/security/audit${qs(q)}`), placeholderData: keepPreviousData });

export const usePolicyDefaults = () =>
  useQuery({ queryKey: ["security", "policy-defaults"], queryFn: () => get<IntegrityPolicy>("/security/policy/defaults"), staleTime: 300_000 });

export const useAssessmentPolicy = (assessmentId: number | null) =>
  useQuery({
    queryKey: ["security", "policy", assessmentId], enabled: !!assessmentId,
    queryFn: () => get<IntegrityPolicy>(`/assessments/${assessmentId}/integrity-policy`),
  });

/** Assessment picker options (existing GET /assessments without `page`: up to 500 definitions in scope). */
export function useAssessmentOptions() {
  const { can } = useAuth();
  return useQuery({
    queryKey: ["assessments", "options"],
    enabled: can("assessments.manage", "assessments.results"),
    queryFn: () => get<{ id: number; name: string; mode: string; status: string; department: string | null; is_template: boolean }[]>("/assessments?templates=false"),
    staleTime: 60_000,
  });
}

/** Invalidate everything security-related after a decision (lists, counters, detail, dashboards). */
function useInvalidate() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["security"] });
}

export function useResolveIncident(id: number) {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (body: { status: Classification; note: string }) => post<Incident>(`/security/incidents/${id}/resolve`, body),
    onSuccess: () => { toast.success("Classification saved"); inv(); },
    onError: (e: Error) => toast.error(e.message),
  });
}

/** Close a reviewed case (Reviewed → Resolved). */
export function useCloseIncident(id: number) {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: () => post<Incident>(`/security/incidents/${id}/close`, {}),
    onSuccess: () => { toast.success("Case closed"); inv(); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useAssignIncident(id: number) {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (reviewer_id: number) => post<Incident>(`/security/incidents/${id}/assign`, { reviewer_id }),
    onSuccess: () => { toast.success("Reviewer assigned"); inv(); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useAddNote(id: number) {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (body: string) => post<IncidentNote>(`/security/incidents/${id}/notes`, { body }),
    onSuccess: () => { toast.success("Note added"); inv(); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useForceSubmit() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: ({ attemptId, reason }: { attemptId: number; reason: string }) => post(`/security/attempts/${attemptId}/force-submit`, { reason }),
    onSuccess: () => { toast.success("Attempt submitted"); inv(); },
    onError: (e: Error) => toast.error(e.message),
  });
}

export function useSavePolicy(assessmentId: number | null) {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (p: IntegrityPolicy) => put<IntegrityPolicy>(`/assessments/${assessmentId}/integrity-policy`, p),
    onSuccess: () => { toast.success("Policy saved. It applies to attempts started from now on."); inv(); },
  });
}

/** The only way evidence is opened: a short-lived signed link issued (and audited) by the server. */
export const requestEvidenceLink = (kind: "snapshot" | "recording", id: number) =>
  post<{ url: string; expires_at: string }>(`/security/evidence/${kind}/${id}/link`);
