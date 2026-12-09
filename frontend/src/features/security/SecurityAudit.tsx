/**
 * Security audit (GET /security/audit): the audit trail narrowed to security-relevant categories (sign-ins, exams,
 * proctoring, policies, reviews, evidence access, roles, results). The full log stays under Reports › Audit log.
 */
import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight, ScrollText, Search } from "lucide-react";
import { Card, DataPagination, EmptyState, Field, Input, PageHeader, Select, Table, TBody, Td, Th, THead } from "@/components/ui";
import { JsonBlock } from "@/components/shared/organization";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { cn, fmtDateTime } from "@/utils";
import { useSecurityAudit } from "./api";
import { FilterBar, QueryState } from "./components";
import { buildQuery } from "./helpers";

export const AUDIT_CATEGORIES: [string, string][] = [
  ["auth", "Sign-in and sessions"], ["exam", "Exams"], ["proctoring", "Proctoring"], ["question", "Questions"], ["policy", "Integrity policies"],
  ["review", "Reviews"], ["evidence", "Evidence access"], ["role", "Roles and permissions"], ["result", "Results"], ["security", "Security events"],
];
const KEYS = ["category", "action", "actor_id", "entity_type", "start", "end", "q"] as const;

export default function SecurityAudit() {
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const [action, setAction] = useSearchParam(lp, "action");
  const q = useSecurityAudit(buildQuery(lp.query, KEYS, { paged: true }));
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const toggle = (id: number) => setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const filtered = KEYS.some((k) => lp.get(k));

  return (
    <div>
      <PageHeader title="Security audit" description="Append-only record of security-relevant actions: who did what, when and from where. Entries cannot be edited." />
      <Card>
        <FilterBar lp={lp} show={["dates"]} onClear={() => { setTerm(""); setAction(""); lp.set({ category: "", action: "", actor_id: "", q: "" }); }}
          extra={<>
            <Field label="Category">
              <Select value={lp.get("category")} onChange={(e) => lp.set({ category: e.target.value })}>
                <option value="">All categories</option>
                {AUDIT_CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </Select>
            </Field>
            <Field label="Action starts with"><Input placeholder="e.g. exam.force_submit" value={action} onChange={(e) => setAction(e.target.value)} /></Field>
            <Field label="Search"><Input type="search" placeholder="Actor, action or entity" value={term} onChange={(e) => setTerm(e.target.value)} /></Field>
          </>} />
        <QueryState q={q} isEmpty={!q.data?.items.length}
          empty={filtered ? <EmptyState icon={<Search />} title="No entries match these filters" /> : <EmptyState icon={<ScrollText />} title="No audit entries yet" />}>
          <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")}>
            <Table>
              <THead><Th className="w-8" /><Th>Time</Th><Th>Actor</Th><Th>Action</Th><Th>Entity</Th><Th>IP address</Th></THead>
              <TBody>
                {q.data?.items.map((a) => {
                  const open = expanded.has(a.id);
                  const hasValues = a.old_values != null || a.new_values != null;
                  return (
                    <Fragment key={a.id}>
                      <tr className={hasValues ? "cursor-pointer hover:bg-slate-50/60" : ""} onClick={() => hasValues && toggle(a.id)}>
                        <Td className="pr-0">
                          {hasValues && (
                            <button type="button" aria-expanded={open} aria-label={open ? "Hide changes" : "Show changes"} onClick={(e) => { e.stopPropagation(); toggle(a.id); }}>
                              {open ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
                            </button>
                          )}
                        </Td>
                        <Td className="figure whitespace-nowrap text-xs">{fmtDateTime(a.at, { timeStyle: "medium" })}</Td>
                        <Td>{a.actor ?? <span className="text-slate-400">System</span>}</Td>
                        <Td><code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">{a.action}</code></Td>
                        <Td className="text-xs">{a.entity_type ?? "—"}{a.entity_id != null && <span className="text-slate-500"> #{a.entity_id}</span>}</Td>
                        <Td className="text-xs text-slate-500" title={a.user_agent ?? undefined}>{a.ip_address ?? "—"}</Td>
                      </tr>
                      {open && (
                        <tr className="bg-slate-50/40">
                          <td colSpan={6} className="px-4 py-3">
                            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                              <div><div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Before</div><JsonBlock value={a.old_values} /></div>
                              <div><div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">After</div><JsonBlock value={a.new_values} /></div>
                            </div>
                            {a.user_agent && <p className="mt-2 truncate text-[11px] text-slate-500">Browser: {a.user_agent}</p>}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </TBody>
            </Table>
          </div>
        </QueryState>
        {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="entries" />}
      </Card>
    </div>
  );
}
