import { Fragment, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ScrollText, SearchX } from "lucide-react";
import { Button, Card, DataPagination, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { cn, fmtDateTime, localInputToIso } from "@/utils";
import { JsonBlock } from "@/components/shared/organization";

const FILTER_KEYS = ["q", "action", "entity_type", "actor_id", "start", "end"];
const DEFAULT_SORT = "-at";

/** "employee.password_reset" -> "Employee · Password reset" (display only; the code stays visible and filterable). */
const actionLabel = (code: string) => String(code ?? "").split(".").map((p) => {
  const t = p.replace(/_/g, " ").trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
}).join(" · ");
/** Colour by verb so additions, changes and removals stand apart at a glance. */
function actionHue(code: string) {
  const c = String(code ?? "").toLowerCase();
  if (/(delete|remove|deactivat|revoke|reject|fail|cancel|block)/.test(c)) return "bg-red-500";
  if (/(create|add|approve|activat|publish|verif|restore|import)/.test(c)) return "bg-emerald-500";
  if (/(update|edit|change|rename|reset|adjust|move|assign)/.test(c)) return "bg-sky-500";
  if (/(login|logout|sign)/.test(c)) return "bg-violet-500";
  return "bg-slate-400";
}

/** End of the chosen day in the org time zone (inclusive). */
function endOfDay(d: string) {
  return new Date(new Date(localInputToIso(`${d}T23:59`)).getTime() + 59_999).toISOString();
}

export default function AuditLogs() {
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const [action, setAction] = useSearchParam(lp, "action");
  const [entity, setEntity] = useSearchParam(lp, "entity_type");
  const [expanded, setExpanded] = useState<Set<number>>(new Set());

  const start = lp.get("start");
  const end = lp.get("end");
  const params = {
    q: lp.get("q"), action: lp.get("action"), entity_type: lp.get("entity_type"), actor_id: lp.get("actor_id"),
    start: start ? localInputToIso(`${start}T00:00`) : "",
    end: end ? endOfDay(end) : "",
    sort: lp.get("sort"), page: lp.page, page_size: lp.pageSize,
  };
  const q = useQuery({
    queryKey: ["audit-logs", params],
    queryFn: () => get<Page<any>>(`/audit-logs${qs(params)}`),
    placeholderData: keepPreviousData,
  });
  const toggle = (id: number) => setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const filtered = hasFilters(lp, FILTER_KEYS);
  const clear = () => { setTerm(""); setAction(""); setEntity(""); clearFilters(lp, FILTER_KEYS); };

  return (
    <div>
      <PageHeader title="Audit log" description="Append-only record of administrative and evaluative actions. Entries cannot be edited or removed." />
      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-6">
          <Field label="Search" className="lg:col-span-2"><Input type="search" placeholder="Actor, action or entity" value={term} onChange={(e) => setTerm(e.target.value)} /></Field>
          <Field label="Action starts with"><Input placeholder="e.g. employee." value={action} onChange={(e) => setAction(e.target.value)} /></Field>
          <Field label="Entity type"><Input placeholder="e.g. user" value={entity} onChange={(e) => setEntity(e.target.value)} /></Field>
          <Field label="From"><Input type="date" value={start} max={end || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
          <Field label="To"><Input type="date" value={end} min={start || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
        </div>
        {filtered && (
          <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-2 text-xs text-slate-500">
            <span>{lp.get("actor_id") ? `Filtered to actor #${lp.get("actor_id")}` : ""}</span>
            <Button size="sm" variant="ghost" onClick={clear}>Clear filters</Button>
          </div>
        )}
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items?.length ? (
          filtered ? (
            <EmptyState icon={<SearchX />} title="No results match these filters" action={<Button variant="secondary" size="sm" onClick={clear}>Clear filters</Button>} />
          ) : (
            <EmptyState icon={<ScrollText />} title="No audit entries yet" />
          )
        ) : (
          <div className={cn(q.isPlaceholderData && "opacity-60")}>
            <Table>
              <THead>
                <Th className="w-8" />
                <SortTh lp={lp} k="at" defaultSort={DEFAULT_SORT} defaultDesc>Time</SortTh>
                <SortTh lp={lp} k="actor" defaultSort={DEFAULT_SORT}>Actor</SortTh>
                <SortTh lp={lp} k="action" defaultSort={DEFAULT_SORT}>Action</SortTh>
                <SortTh lp={lp} k="entity" defaultSort={DEFAULT_SORT}>Entity</SortTh>
                <Th>IP</Th>
              </THead>
              <TBody>
                {q.data.items.map((a: any) => {
                  const open = expanded.has(a.id);
                  const hasValues = a.old_values != null || a.new_values != null;
                  return (
                    <Fragment key={a.id}>
                      <tr className={hasValues ? "cursor-pointer" : ""} onClick={() => hasValues && toggle(a.id)}>
                        <Td className="pr-0">
                          {hasValues && (
                            <button type="button" aria-expanded={open} aria-label={open ? "Hide changes" : "Show changes"}
                              onClick={(e) => { e.stopPropagation(); toggle(a.id); }} className="rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
                              {open ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
                            </button>
                          )}
                        </Td>
                        <Td className="figure whitespace-nowrap text-xs text-slate-600">{fmtDateTime(a.at, { timeStyle: "medium" })}</Td>
                        <Td className="font-medium text-slate-900">{a.actor}</Td>
                        <Td>
                          <div className="flex items-start gap-2">
                            <span aria-hidden className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", actionHue(a.action))} />
                            <div className="min-w-0">
                              <div className="text-sm text-slate-800">{actionLabel(a.action)}</div>
                              <code className="font-mono text-[11px] text-slate-500">{a.action}</code>
                            </div>
                          </div>
                        </Td>
                        <Td className="text-xs">
                          <span className="rounded-md bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">{a.entity_type}</span>
                          {a.entity_id != null && <span className="figure ml-1 text-slate-500">#{a.entity_id}</span>}
                        </Td>
                        <Td className="font-mono text-xs text-slate-500">{a.ip_address ?? "—"}</Td>
                      </tr>
                      {open && (
                        <tr className="bg-slate-50/40">
                          <td colSpan={6} className="px-4 py-3">
                            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                              <div><div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Old values</div><JsonBlock value={a.old_values} /></div>
                              <div><div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">New values</div><JsonBlock value={a.new_values} /></div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </TBody>
            </Table>
          </div>
        )}
        {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="entries" />}
      </Card>
    </div>
  );
}
