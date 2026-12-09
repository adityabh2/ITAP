/**
 * Organisation structure (intended path /admin/people/structure): a simple read-only tree
 * Organisation -> Department -> Designations -> employee count, expandable to names. An administrator with
 * departments.manage can pick each department's head and manager from a small select. Data: GET
 * /organization/structure (already limited to the caller's scope) and GET /designations.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2, ChevronDown, ChevronRight, SearchX } from "lucide-react";
import { Card, CardHeader, EmptyState, ErrorBox, Input, Loading, PageHeader, Select } from "@/components/ui";
import { get, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useEmployeeOptions } from "@/hooks/useApi";
import { ORG_KEYS } from "@/features/setup/api";
import { buildDeptTree, designationGroups, flattenTree } from "@/features/setup/model";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { cn } from "@/utils";

type Member = { id: number; full_name: string; email: string; status: string; designation_id: number | null; designation: string | null; manager_id: number | null };
type Dept = { id: number; name: string; code: string | null; is_active: boolean; parent_id: number | null; head: { id: number; full_name: string } | null;
  manager: { id: number; full_name: string } | null; members: Member[] };
export type StructureData = { organization: { id: number; name: string } | null; scope: string; departments: Dept[]; unassigned: Member[]; total_people: number };

export default function Structure() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["org-structure"], queryFn: () => get<StructureData>("/organization/structure") });
  const desigs = useQuery({ queryKey: ["designations", "structure"], queryFn: () => get<{ id: number; name: string; department_ids: number[] }[]>("/designations") });
  const people = useEmployeeOptions();
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const manage = can("departments.manage");
  const lead = useAction(({ id, body }: { id: number; body: any }) => put(`/departments/${id}/leadership`, body), { success: "Saved", invalidate: ORG_KEYS });
  const t = term.trim().toLowerCase();
  const depts = useMemo(() => flattenTree(buildDeptTree((q.data?.departments ?? []).filter((d) => d.is_active))), [q.data]);
  const shown = t ? depts.filter((d) => d.name.toLowerCase().includes(t) || d.members.some((m) => m.full_name.toLowerCase().includes(t))) : depts;
  const toggle = (k: string) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const isOpen = (k: string) => !!t || open.has(k);
  const Chevron = ({ k }: { k: string }) => (isOpen(k) ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />);
  const peopleOpts = people.data ?? [];

  return (
    <div>
      <PageHeader title="Organisation structure" description="Departments, their designations and who holds them." />
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <Card>
          <CardHeader title={<span className="inline-flex items-center gap-2"><Building2 className="h-4 w-4 text-slate-400" aria-hidden />{q.data!.organization?.name ?? "Organisation"}</span>}
            description={q.data!.scope === "team" ? "Only your departments are shown." : `${depts.length} departments · ${q.data!.total_people} people`}
            actions={<Input className="w-56" value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Find a department or person" aria-label="Find a department or person" />} />
          {!shown.length ? (
            <EmptyState icon={t ? <SearchX /> : <Building2 />} title={t ? "Nothing matches" : "No departments yet"} description={t ? "Try another name." : "Add departments on the Quick setup page."} />
          ) : (
            <ul className="divide-y divide-slate-100">
              {shown.map((d) => {
                const groups = designationGroups(d.members, (desigs.data ?? []).filter((x) => x.department_ids.includes(d.id)));
                const k = `d${d.id}`;
                return (
                  <li key={d.id} className="py-1 transition-colors hover:bg-slate-50/50" style={{ paddingLeft: `${d.depth * 1.25}rem` }}>
                    <div className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                      <button type="button" className="inline-flex items-center gap-2 rounded-md font-semibold text-slate-900 transition-colors hover:text-accent-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500" aria-expanded={isOpen(k)} onClick={() => toggle(k)}>
                        <Chevron k={k} />
                        <span aria-hidden className="grid h-7 w-7 place-items-center rounded-lg bg-accent-50 text-accent-700"><Building2 className="h-3.5 w-3.5" /></span>
                        {d.name}
                      </button>
                      <span className="figure rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">{d.members.length} {d.members.length === 1 ? "person" : "people"}</span>
                      <span className="ml-auto flex flex-wrap items-center gap-2 text-xs">
                        {manage ? (
                          <>
                            <Select className="h-control-sm w-48 py-0 text-xs" aria-label={`Head of ${d.name}`} value={d.head?.id ?? ""}
                              onChange={(e) => lead.mutate({ id: d.id, body: { head_user_id: e.target.value ? Number(e.target.value) : null } })}>
                              <option value="">Head: none</option>
                              {d.head && !peopleOpts.some((p) => p.id === d.head!.id) && <option value={d.head.id}>Head: {d.head.full_name}</option>}
                              {peopleOpts.map((p) => <option key={p.id} value={p.id}>Head: {p.full_name}</option>)}
                            </Select>
                            <Select className="h-control-sm w-48 py-0 text-xs" aria-label={`Manager of ${d.name}`} value={d.manager?.id ?? ""}
                              onChange={(e) => lead.mutate({ id: d.id, body: { manager_user_id: e.target.value ? Number(e.target.value) : null } })}>
                              <option value="">Manager: none</option>
                              {d.manager && !peopleOpts.some((p) => p.id === d.manager!.id) && <option value={d.manager.id}>Manager: {d.manager.full_name}</option>}
                              {peopleOpts.map((p) => <option key={p.id} value={p.id}>Manager: {p.full_name}</option>)}
                            </Select>
                          </>
                        ) : (
                          <span className="text-slate-600">Head: {d.head?.full_name ?? "—"} · Manager: {d.manager?.full_name ?? "—"}</span>
                        )}
                      </span>
                    </div>
                    {isOpen(k) && (
                      groups.length ? (
                        <ul className="pb-1 pl-9">
                          {groups.map((g) => {
                            const gk = `${k}-${g.key}`;
                            return (
                              <li key={g.key}>
                                <button type="button" disabled={!g.people.length} aria-expanded={isOpen(gk)} onClick={() => toggle(gk)}
                                  className="inline-flex items-center gap-1.5 py-1 text-sm text-slate-700 disabled:cursor-default">
                                  {g.people.length ? <Chevron k={gk} /> : <span className="w-4" />}{g.name}
                                  <span className="rounded-full bg-slate-100 px-1.5 text-[11px] tabular-nums text-slate-600">{g.people.length}</span>
                                </button>
                                {isOpen(gk) && g.people.length > 0 && (
                                  <ul className="space-y-1 pb-1.5 pl-7 text-sm text-slate-600">
                                    {g.people.map((m) => (
                                      <li key={m.id} className={cn("flex items-center gap-2", t && m.full_name.toLowerCase().includes(t) && "font-medium text-slate-900")}>
                                        <PersonAvatar name={m.full_name} seed={m.id} size="sm" className="h-6 w-6 text-[10px]" />
                                        {m.full_name}{m.status !== "active" ? ` (${m.status.replace(/_/g, " ")})` : ""}
                                      </li>
                                    ))}
                                  </ul>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      ) : <p className="pb-2 pl-12 text-xs text-slate-500">No designations or people yet.</p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {q.data!.unassigned.length > 0 && !t && (
            <p className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">{q.data!.unassigned.length} people have no department yet.</p>
          )}
        </Card>
      )}
    </div>
  );
}
