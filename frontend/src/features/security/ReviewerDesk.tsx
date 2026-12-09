/**
 * Reviewer desk (GET /security/review/cases): the caller's cases on the left, the selected case (timeline, evidence,
 * notes, classification) on the right. The selected case and status filter live in the URL.
 */
import { ClipboardCheck, Inbox } from "lucide-react";
import { Card, DataPagination, EmptyState, Field, PageHeader, Select } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useListParams } from "@/hooks/useListParams";
import { cn, fmtDateTime } from "@/utils";
import { useReviewCases } from "./api";
import { IncidentStatusBadge, QueryState, SeverityBadge } from "./components";
import { INCIDENT_STATUSES, INCIDENT_STATUS_LABEL, buildQuery, humanize } from "./helpers";
import { IncidentCase } from "./IncidentCase";

export default function ReviewerDesk() {
  const lp = useListParams();
  const { can } = useAuth();
  // Default to open work; "all" shows every status.
  const status = lp.get("status", "pending");
  const q = useReviewCases(buildQuery({ ...lp.query, status: status === "all" ? "" : status }, ["status"], { paged: true }));
  const selected = Number(lp.get("case")) || null;
  const items = q.data?.items ?? [];

  return (
    <div>
      <PageHeader title="Review desk"
        description={can("integrity.manage")
          ? "Cases assigned to you and every unassigned case. Classify each one after checking the timeline and evidence."
          : "Cases assigned to you. Classify each one after checking the timeline and evidence."} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[380px_1fr]">
        <Card className="self-start overflow-hidden">
          <div className="border-b border-slate-100 px-4 py-3">
            <Field label="Show">
              <Select value={status} onChange={(e) => lp.set({ status: e.target.value === "pending" ? "" : e.target.value, case: "" })}>
                {INCIDENT_STATUSES.map((s) => <option key={s} value={s}>{s === "pending" ? "Open cases" : INCIDENT_STATUS_LABEL[s]}</option>)}
                <option value="all">All cases</option>
              </Select>
            </Field>
          </div>
          <QueryState q={q} isEmpty={!items.length}
            empty={<EmptyState icon={<Inbox />} title={status === "pending" ? "No open cases" : "No cases"}
              description={status === "pending" ? "New cases appear here when they are assigned to you." : "Nothing matches this filter."} />}>
            <ul className={cn("stagger divide-y divide-slate-100 transition-opacity", q.isPlaceholderData && "opacity-60")} aria-label="Cases">
              {items.map((i) => {
                const active = selected === i.id;
                return (
                  <li key={i.id}>
                    <button type="button" onClick={() => lp.set({ case: i.id, page: lp.page > 1 ? lp.page : "" })} aria-current={active || undefined}
                      className={cn("block w-full px-4 py-3 text-left transition-colors duration-fast",
                        active ? "bg-accent-50/70 ring-1 ring-inset ring-accent-200" : "hover:bg-slate-50")}>
                      <div className="flex items-start justify-between gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">{i.label || humanize(i.event_type)}</span>
                        <SeverityBadge severity={i.severity} />
                      </div>
                      <div className="mt-0.5 truncate text-xs text-slate-500">{i.employee ?? "—"}{i.assessment ? ` · ${i.assessment}` : ""}</div>
                      <div className="mt-1.5 flex items-center justify-between gap-2">
                        <IncidentStatusBadge status={i.status} />
                        <span className="figure text-[11px] text-slate-400">{fmtDateTime(i.at)}</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          </QueryState>
          {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="cases" />}
        </Card>
        <div className="min-w-0">
          {selected ? <IncidentCase key={selected} id={selected} compact /> : (
            <Card><EmptyState icon={<ClipboardCheck />} title="Select a case" description="Pick a case on the left to see its timeline, evidence and notes." /></Card>
          )}
        </div>
      </div>
    </div>
  );
}
