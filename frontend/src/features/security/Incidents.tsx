/** Flagged-activity centre (design 2026-12-07): every recorded exam event in scope, by review stage
 *  (New → Under review → Reviewed → Resolved), with stage counts, KPIs, filters incl. event type, URL-backed paging,
 *  and an Activity view of the organisation feed. A recorded event is never called cheating; rows open the case. */
import { Link, useNavigate } from "react-router-dom";
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, CheckCircle2, Eye, Inbox, Search, ShieldAlert, ShieldCheck, Siren } from "lucide-react";
import { Badge, Card, Checkbox, DataPagination, EmptyState, ErrorBox, Field, Input, PageHeader, Select, SkeletonText, Table, TBody, Td, Th, THead } from "@/components/ui";
import { KpiTile } from "@/components/dashboard";
import { useAuth } from "@/contexts/AuthContext";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { get } from "@/services/api-client";
import { cn, fmtDateTime } from "@/utils";
import type { ActivityPage } from "@/features/dashboard/personal";
import { useIncidents, useOverview } from "./api";
import { FilterBar, QueryState, SeverityBadge } from "./components";
import { INCIDENT_STATUSES, INCIDENT_STATUS_LABEL, STAGES, buildQuery, defaultRange, humanize, stageLabel, stageTone } from "./helpers";

export const INCIDENT_FILTER_KEYS = ["severity", "status", "event_type", "department_id", "assessment_id", "user_id", "assigned_to", "start", "end", "q", "stage"] as const;
const OVERVIEW_KEYS = ["severity", "event_type", "department_id", "assessment_id", "user_id", "start", "end"] as const;

export default function Incidents() {
  const lp = useListParams();
  const nav = useNavigate();
  const { me } = useAuth();
  const [term, setTerm] = useSearchParam(lp);
  const view = lp.get("view") === "activity" ? "activity" : "events";
  const stage = lp.get("stage");
  // The list and the stage counts always cover the same dates (last 30 days unless chosen).
  const def = useMemo(() => defaultRange(30), []);
  const dated = { ...lp.query, start: lp.get("start", def.start), end: lp.get("end", def.end) };
  const q = useIncidents(buildQuery(dated, INCIDENT_FILTER_KEYS, { paged: true }));
  const ov = useOverview(buildQuery(dated, OVERVIEW_KEYS));
  const st = ov.data?.kpis.stages;
  const filtered = INCIDENT_FILTER_KEYS.some((k) => k !== "stage" && lp.get(k));
  const myId = me?.user.id;
  const types = ov.data?.by_type ?? [];

  const tabs: { key: string; label: string; count?: number }[] = [
    { key: "", label: "All", count: ov.data?.kpis.total },
    ...STAGES.map((s) => ({ key: s, label: stageLabel(s), count: st?.[s] })),
  ];

  return (
    <div className="space-y-5">
      <PageHeader title="Flagged activity" description="Events recorded by exam monitoring, and where their review stands. Each event is for human review; on its own it is not a finding." />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        <KpiTile loading={ov.isLoading} tone="indigo" icon={<ShieldAlert />} label="Total events" value={ov.data?.kpis.total ?? 0} />
        <KpiTile loading={ov.isLoading} tone="red" icon={<Inbox />} label="New" value={st?.new ?? 0} hint="Not picked up yet" />
        <KpiTile loading={ov.isLoading} tone="amber" icon={<Eye />} label="Under review" value={st?.under_review ?? 0} />
        <KpiTile loading={ov.isLoading} tone="teal" icon={<CheckCircle2 />} label="Resolved" value={st?.resolved ?? 0} hint={st ? `${st.reviewed} reviewed, not closed` : undefined} />
        <KpiTile loading={ov.isLoading} tone="violet" icon={<Siren />} label="High severity" value={ov.data?.kpis.high ?? 0} />
      </div>

      <div role="tablist" aria-label="Review stage" className="flex flex-wrap items-center gap-1.5">
        {tabs.map((t) => {
          const on = view === "events" && (stage ?? "") === t.key;
          return (
            <button key={t.key || "all"} role="tab" aria-selected={on} onClick={() => lp.set({ stage: t.key, view: "" })}
              className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors",
                on ? "border-accent-600 bg-accent-600 text-white" : "border-slate-200 bg-white text-slate-600 hover:border-slate-300")}>
              {t.label}
              {t.count != null && <span className={cn("rounded-full px-1.5 tabular-nums", on ? "bg-white/20" : "bg-slate-100")}>{t.count}</span>}
            </button>
          );
        })}
        <button role="tab" aria-selected={view === "activity"} onClick={() => lp.set({ view: "activity", stage: "" })}
          className={cn("ml-auto inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors",
            view === "activity" ? "border-accent-600 bg-accent-600 text-white" : "border-slate-200 bg-white text-slate-600 hover:border-slate-300")}>
          <Activity className="h-3.5 w-3.5" /> Activity
        </button>
      </div>

      {view === "activity" ? <ActivityView lp={lp} /> : (
        <Card>
          <FilterBar lp={lp} defaults={def} show={["dates", "department", "employee", "assessment", "severity", "status"]} onClear={() => setTerm("")}
            status={{ label: "Decision", options: [["", "Any decision"], ...INCIDENT_STATUSES.map((s) => [s, INCIDENT_STATUS_LABEL[s]] as [string, string])] }}
            extra={<>
              <Field label="Event type">
                <Select value={lp.get("event_type")} onChange={(e) => lp.set({ event_type: e.target.value })}>
                  <option value="">Any event</option>
                  {types.map((t) => <option key={t.event_type} value={t.event_type}>{t.label} ({t.count})</option>)}
                  {lp.get("event_type") && !types.some((t) => t.event_type === lp.get("event_type")) && <option value={lp.get("event_type")}>{humanize(lp.get("event_type"))}</option>}
                </Select>
              </Field>
              <Field label="Search"><Input type="search" placeholder="Employee, exam or event" value={term} onChange={(e) => setTerm(e.target.value)} /></Field>
              {myId != null && (
                <div className="flex items-end pb-2">
                  <Checkbox label="Assigned to me" checked={lp.get("assigned_to") === String(myId)} onChange={(v) => lp.set({ assigned_to: v ? myId : "" })} />
                </div>
              )}
            </>} />
          <QueryState q={q} isEmpty={!q.data?.items.length}
            empty={filtered
              ? <EmptyState icon={<Search />} title="No events match these filters" />
              : <EmptyState icon={<ShieldCheck />} title="No flagged activity" description="Events recorded during exams appear here for review." />}>
            <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")}>
              <Table>
                <THead><Th>Event</Th><Th>Employee</Th><Th>Assessment</Th><Th>When</Th><Th>Severity</Th><Th>Stage</Th><Th>Outcome</Th><Th>Assigned</Th></THead>
                <TBody>
                  {q.data?.items.map((i) => (
                    <tr key={i.id} className="cursor-pointer" onClick={() => nav(`/admin/security/incidents/${i.id}`)}>
                      <Td>
                        <a href={`/admin/security/incidents/${i.id}`} onClick={(e) => { e.preventDefault(); nav(`/admin/security/incidents/${i.id}`); }}
                          className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{i.label || humanize(i.event_type)}</a>
                        <div className="text-[11px] text-slate-500">{humanize(i.source)}{i.occurrence ? ` · occurrence ${i.occurrence}` : ""}{i.evidence?.length ? ` · ${i.evidence.length} evidence` : ""}</div>
                      </Td>
                      <Td>{i.employee ?? "—"}<div className="text-[11px] text-slate-500">{i.department ?? ""}</div></Td>
                      <Td><div className="max-w-[200px] truncate">{i.assessment ?? "—"}</div></Td>
                      <Td className="figure whitespace-nowrap text-xs">{fmtDateTime(i.at)}</Td>
                      <Td><SeverityBadge severity={i.severity} /></Td>
                      <Td><Badge tone={stageTone(i.stage)}>{stageLabel(i.stage)}</Badge></Td>
                      <Td className="text-xs">{i.outcome ?? <span className="text-slate-400">—</span>}</Td>
                      <Td className="text-xs">{i.assigned_to_name ?? <span className="text-slate-400">Unassigned</span>}</Td>
                    </tr>
                  ))}
                </TBody>
              </Table>
            </div>
          </QueryState>
          {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="events" />}
        </Card>
      )}
    </div>
  );
}

function ActivityView({ lp }: { lp: ReturnType<typeof useListParams> }) {
  const page = Math.max(1, Number(lp.get("page") || 1));
  // Plain YYYY-MM-DD dates: the feed reads whole days in the organisation's time zone.
  const params = new URLSearchParams();
  const def = useMemo(() => defaultRange(30), []);
  for (const k of ["department_id", "user_id", "assessment_id"]) if (lp.get(k)) params.set(k, lp.get(k));
  params.set("start", lp.get("start", def.start).slice(0, 10));
  params.set("end", lp.get("end", def.end).slice(0, 10));
  params.set("page", String(page));
  params.set("page_size", "25");
  const q = useQuery({ queryKey: ["dashboard-activity", "centre", params.toString()], queryFn: () => get<ActivityPage>(`/dashboard/activity?${params}`) });
  return (
    <Card>
      {q.isLoading ? <div className="p-5"><SkeletonText lines={8} /></div> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items.length ? (
        <EmptyState icon={<Activity />} title="No activity" description="Nothing happened in scope for this period." />
      ) : (
        <ol className="divide-y divide-slate-100">
          {q.data.items.map((a) => (
            <li key={a.id}>
              <Link to={a.link ?? "#"} className="flex items-start gap-3 px-5 py-3 hover:bg-slate-50">
                <span aria-hidden className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: a.kind === "incident_note" ? "var(--accent-red)" : "var(--accent-indigo)" }} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-slate-800">{a.title}</span>
                  <span className="block text-xs text-slate-500">{humanize(a.kind)} · {fmtDateTime(a.at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
      {q.data && (page > 1 || q.data.has_more) && (
        <div className="flex justify-between border-t border-slate-100 px-5 py-2 text-xs">
          <button disabled={page <= 1} onClick={() => lp.set({ page: page - 1 })} className="font-semibold text-accent-700 disabled:text-slate-300">Newer</button>
          <button disabled={!q.data.has_more} onClick={() => lp.set({ page: page + 1 })} className="font-semibold text-accent-700 disabled:text-slate-300">Older</button>
        </div>
      )}
    </Card>
  );
}
