import { useQueries, useQuery } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { useState } from "react";
import { Card, CardHeader, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatCard } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments } from "@/hooks/useApi";
import { localInputToIso } from "@/utils";
import { ReviewItemsTable } from "@/features/evaluation/ReviewTable";
import { SimpleBars } from "@/components/charts/SimpleBars";
import { todayIso } from "@/components/shared/assessment";

const TYPES = ["proctoring_flag", "auto_termination", "ai_flag"];

export default function Proctoring() {
  const { can } = useAuth();
  const canReview = can("exams.review");
  const depts = useDepartments();
  const [start, setStart] = useState(todayIso(-30));
  const [end, setEnd] = useState(todayIso());
  const [dept, setDept] = useState("");
  const [status, setStatus] = useState("open");
  const params = { start: start ? localInputToIso(`${start}T00:00`) : "", end: end ? localInputToIso(`${end}T23:59`) : "", department_id: dept };
  const dash = useQuery({ queryKey: ["dashboard-assessments", params], queryFn: () => get<any>(`/dashboard/assessments${qs(params)}`) });
  const queues = useQueries({
    queries: TYPES.map((t) => ({ queryKey: ["review-queue", status, t], queryFn: () => get<any[]>(`/review-queue${qs({ status, item_type: t })}`), enabled: canReview })),
  });
  const items = queues.flatMap((q) => q.data ?? []).sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  const qErr = queues.find((q) => q.error)?.error;
  // Event codes ("tab_hidden") read as words ("Tab hidden") in the chart.
  const flags: any[] = (dash.data?.proctoring_flags ?? []).map((f: any) => ({
    ...f, event: String(f.event).replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()),
  }));
  const totalFlags = flags.reduce((s, f) => s + f.count, 0);

  return (
    <div>
      <PageHeader title="Proctoring & Evidence" description="Proctoring events across proctored assessments, and items awaiting human review." />

      <div className="mb-4 flex items-start gap-2 rounded-md border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
        <span>Privacy: snapshots and recordings are encrypted at rest, viewable only by authorised reviewers, and every access is recorded in the audit log.
          Evidence is deleted automatically when its retention period ends. Normal-mode assessments never use the camera or microphone.</span>
      </div>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="From"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Department">
          <Select value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">All departments</option>
            {(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
      </div>

      {dash.isLoading ? <Loading /> : dash.error ? <ErrorBox error={dash.error} /> : (
        <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="grid grid-cols-2 gap-3 lg:col-span-1 lg:grid-cols-1">
            <StatCard label="Proctoring events" value={totalFlags} hint="In the selected period" />
            <StatCard label="Violation submissions" value={dash.data.violation_submissions} tone={dash.data.violation_submissions ? "bad" : "default"} hint="Auto-submitted by the violation policy" />
            <StatCard label="Active attempts now" value={dash.data.active_attempts} />
          </div>
          <Card className="lg:col-span-2">
            <CardHeader title="Events by type" description="Counts of recorded events (browser, device and AI sources)." />
            {!flags.length ? <EmptyState title="No proctoring events" description="No events were recorded in this period." /> : (
              <div className="p-4"><SimpleBars data={flags} x="event" y="count" label="Events" horizontal height={Math.max(160, flags.length * 30)} /></div>
            )}
          </Card>
        </div>
      )}

      {canReview && (
        <Card>
          <CardHeader title="Flags awaiting review" description="Proctoring flags, automatic terminations and AI flags. AI flags require human review and are not proof of misconduct."
            actions={<Select className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="open">Open</option><option value="escalated">Escalated</option><option value="resolved">Resolved</option><option value="all">All</option>
            </Select>} />
          {queues.some((q) => q.isLoading) ? <Loading /> : qErr ? <div className="p-4"><ErrorBox error={qErr} /></div> : !items.length ? (
            <EmptyState title="No flagged attempts" description="Nothing in this status." />
          ) : <ReviewItemsTable items={items} />}
        </Card>
      )}
    </div>
  );
}
