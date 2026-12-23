/**
 * Audience: who an examination reaches. The server works it out from the chosen departments, designations, people,
 * "entire organisation" and the leave-out list (each person once, only people who can sit an exam) and returns the
 * breakdown, each person's topics and the profiles that are incomplete.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Badge, Button, ErrorBox, Skeleton } from "@/components/ui";
import { post } from "@/services/api-client";

export type Targets = { department_ids: number[]; designation_ids: number[]; user_ids: number[]; all_employees?: boolean; exclude_user_ids?: number[] };
export type AudiencePreview = {
  total: number; excluded_answer_key_holders: number; departments: number; designations: number; complete: number; topics: string[]; people_truncated: boolean;
  rows: { department: string | null; designation: string | null; candidates: number }[];
  incomplete: { user_id: number; name: string; missing: string[] }[];
  people: { user_id: number; name: string; department: string | null; designation: string | null; topics: string[] }[];
};

export const hasTargets = (t: Targets) => !!t.all_employees || t.department_ids.length + t.designation_ids.length + t.user_ids.length > 0;

/** What the server stores: empty lists and false flags are left out of the leave-out and whole-organisation keys. */
export function cleanTargets(t: Targets): Targets {
  return { department_ids: t.all_employees ? [] : t.department_ids, designation_ids: t.all_employees ? [] : t.designation_ids,
    user_ids: t.all_employees ? [] : t.user_ids, ...(t.all_employees ? { all_employees: true } : {}),
    ...(t.exclude_user_ids?.length ? { exclude_user_ids: t.exclude_user_ids } : {}) };
}

export function useAudiencePreview(t: Targets) {
  const targets = cleanTargets(t);
  return useQuery({
    queryKey: ["audience-preview", targets], enabled: hasTargets(t), placeholderData: keepPreviousData,
    queryFn: () => post<AudiencePreview>("/assessments/audience-preview", { targets }),
  });
}

const MISSING: Record<string, string> = { department: "no department", designation: "no designation", topics: "no topics to be asked about" };

export function AudienceBreakdown({ q, personal, onExclude, unticked = [], onInclude }: {
  q: ReturnType<typeof useAudiencePreview>; personal: boolean; onExclude: (...userIds: number[]) => void;
  /** People who match the choice but were unticked, so they will not get the examination. */
  unticked?: { id: number; name: string }[]; onInclude?: (userId: number) => void;
}) {
  if (q.isLoading) return <Skeleton className="h-32" />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  if (!p) return null;
  const blocking = personal ? p.incomplete.filter((x) => x.missing.includes("topics")) : [];
  return (
    <div className="space-y-3 animate-fade-in">
      <div className="flex flex-wrap gap-1.5">
        <span className="meta-chip"><b>{p.total}</b> {p.total === 1 ? "person" : "people"}, each once</span>
        <span className="meta-chip"><b>{p.departments}</b> {p.departments === 1 ? "department" : "departments"}</span>
        <span className="meta-chip"><b>{p.designations}</b> {p.designations === 1 ? "designation" : "designations"}</span>
        <span className="meta-chip"><b>{p.complete}</b> complete {p.complete === 1 ? "profile" : "profiles"}</span>
        {p.incomplete.length > 0 && <span className="meta-chip"><b>{p.incomplete.length}</b> incomplete</span>}
      </div>
      {p.rows.length > 0 && (
        <div className="overflow-hidden rounded-xl border border-slate-200">
          <table className="w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs text-slate-500"><th className="px-3 py-2 font-medium">Department</th><th className="px-3 py-2 font-medium">Designation</th><th className="px-3 py-2 text-right font-medium">Candidates</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {p.rows.map((r, i) => (
                <tr key={i}><td className="px-3 py-1.5 text-slate-800">{r.department ?? <span className="text-slate-400">Not set</span>}</td>
                  <td className="px-3 py-1.5 text-slate-600">{r.designation ?? <span className="text-amber-700">Not set</span>}</td>
                  <td className="figure px-3 py-1.5 text-right text-slate-900">{r.candidates}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(p.people.length > 0 || unticked.length > 0) && (
        <div>
          <div className="mb-1 flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Who sits this examination — untick anyone who should not</span>
            <span>{p.total} selected{unticked.length ? ` · ${unticked.length} not selected` : ""}</span>
          </div>
          <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
            {p.people.map((x) => (
              <li key={x.user_id}>
                <label className="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-slate-50">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked onChange={() => onExclude(x.user_id)} aria-label={`${x.name} sits this examination`} />
                  <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium text-slate-800">{x.name}</span>
                    <span className="block truncate text-xs text-slate-500">{[x.designation, x.department].filter(Boolean).join(" · ") || "No department or designation"}{x.topics.length ? ` · ${x.topics.join(", ")}` : ""}</span></span>
                </label>
              </li>
            ))}
            {unticked.map((x) => (
              <li key={`out-${x.id}`}>
                <label className="flex cursor-pointer items-center gap-3 bg-slate-50/60 px-3 py-2 hover:bg-slate-50">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={false} onChange={() => onInclude?.(x.id)} aria-label={`${x.name} does not sit this examination`} />
                  <span className="min-w-0 flex-1 truncate text-sm text-slate-500">{x.name} <span className="text-xs">— not selected</span></span>
                </label>
              </li>
            ))}
          </ul>
          {p.people_truncated && <p className="mt-1 text-xs text-slate-500">Only the first 500 people are listed; everyone counted above still gets the examination.</p>}
        </div>
      )}
      {p.topics.length > 0 && (
        <div>
          <div className="mb-1 text-xs font-medium text-slate-500">Topics these people can be asked about</div>
          <div className="flex flex-wrap gap-1.5">{p.topics.map((t) => <Badge key={t} tone="slate">{t}</Badge>)}</div>
        </div>
      )}
      {p.incomplete.length > 0 ? (
        <div className={`rounded-xl border p-3 ${blocking.length ? "border-amber-200 bg-amber-50/60" : "border-slate-200 bg-slate-50/60"}`}>
          <div className="flex items-center gap-2 text-sm font-medium text-slate-900"><AlertTriangle className="h-4 w-4 text-amber-600" />
            {p.incomplete.length} incomplete {p.incomplete.length === 1 ? "profile" : "profiles"}</div>
          <p className="mt-0.5 text-xs text-slate-600">{personal
            ? "Personal papers need topics for each person. Complete the profile (designation or My Expertise), or untick the person."
            : "These people still get the examination; their profile is missing details."}</p>
          {blocking.length > 1 && <Button size="sm" variant="secondary" className="mt-2" onClick={() => onExclude(...blocking.map((x) => x.user_id))}>Untick all {blocking.length} without topics</Button>}
          <ul className="mt-2 divide-y divide-slate-200/70">
            {p.incomplete.slice(0, 30).map((x) => (
              <li key={x.user_id} className="flex items-center gap-2 py-1.5 text-sm">
                <span className="min-w-0 flex-1 truncate"><span className="font-medium text-slate-800">{x.name}</span>
                  <span className="text-slate-500"> — {x.missing.map((m) => MISSING[m] ?? m).join(", ")}</span></span>
                <Button size="sm" variant="ghost" onClick={() => onExclude(x.user_id)}>Untick</Button>
              </li>
            ))}
          </ul>
          {p.incomplete.length > 30 && <p className="mt-1 text-xs text-slate-500">and {p.incomplete.length - 30} more</p>}
        </div>
      ) : p.total > 0 && (
        <p className="flex items-center gap-1.5 text-xs text-emerald-700"><CheckCircle2 className="h-3.5 w-3.5" /> Every profile has a department, a designation and topics.</p>
      )}
    </div>
  );
}
