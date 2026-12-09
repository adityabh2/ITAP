/**
 * Live monitor (GET /security/live): exams open now and every in-progress attempt, refreshed every 10 s while this
 * tab is visible. Force submit is limited to integrity.manage and needs a written reason (audited server-side).
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Pause, Send } from "lucide-react";
import {
  Button, Card, DataPagination, Dialog, EmptyState, ErrorBox, Field, Loading, PageHeader, Select, Table, TBody, Td, Textarea, Th, THead,
} from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments } from "@/hooks/useApi";
import { useListParams } from "@/hooks/useListParams";
import { cn, fmtDateTime, fmtDuration, fmtTime } from "@/utils";
import { useForceSubmit, useLive } from "./api";
import { DeviceChip, IntegrityStatusBadge, RiskBar } from "./components";
import { INTEGRITY_META, INTEGRITY_STATUSES, buildQuery, forceSubmitReasonError, humanize } from "./helpers";
import type { LiveAttempt, LiveExam } from "./types";

function usePageVisible() {
  const [visible, setVisible] = useState(typeof document === "undefined" ? true : !document.hidden);
  useEffect(() => {
    const on = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
  return visible;
}

function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [active]);
  return now;
}

export default function LiveMonitor() {
  const lp = useListParams();
  const { can } = useAuth();
  const depts = useDepartments();
  const visible = usePageVisible();
  const state = { instance_id: lp.get("instance_id"), department_id: lp.get("department_id"), mode: lp.get("mode"), status: lp.get("status") };
  const q = useLive(buildQuery(state, ["instance_id", "department_id", "mode", "status"]));
  const now = useNow(visible);
  const [target, setTarget] = useState<LiveAttempt | null>(null);
  const attempts = q.data?.attempts ?? [];
  // /security/live returns the full in-progress set (no envelope); the table pages it locally.
  const pageRows = useMemo(() => attempts.slice((lp.page - 1) * lp.pageSize, lp.page * lp.pageSize), [attempts, lp.page, lp.pageSize]);
  const elapsed = q.dataUpdatedAt ? now - q.dataUpdatedAt : 0;
  const manage = can("integrity.manage");

  return (
    <div>
      <PageHeader title="Live monitor" description="Exams open now and every attempt in progress. Refreshes every 10 seconds while this tab is visible." />
      <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-slate-500" aria-live="polite">
        {visible ? (
          <span className="inline-flex items-center gap-2 font-medium text-emerald-700">
            <span className="relative flex h-2.5 w-2.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" /><span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500" /></span>
            Live
          </span>
        ) : <span className="inline-flex items-center gap-1.5 font-medium text-slate-500"><Pause className="h-3 w-3" /> Paused while the tab is hidden</span>}
        {q.data && <span>Server time {fmtDateTime(q.data.server_now, { timeStyle: "medium" })}{q.isFetching ? " · refreshing…" : ""}</span>}
      </div>

      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <>
          <ExamCards exams={q.data?.exams ?? []} selected={lp.get("instance_id")} onSelect={(id) => lp.set({ instance_id: id })} />
          <Card>
            <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Exam">
                <Select value={lp.get("instance_id")} onChange={(e) => lp.set({ instance_id: e.target.value })}>
                  <option value="">All open exams</option>
                  {(q.data?.exams ?? []).map((e) => <option key={e.instance_id} value={e.instance_id}>{e.assessment} ({fmtTime(e.opens_at)}–{fmtTime(e.closes_at)})</option>)}
                </Select>
              </Field>
              <Field label="Department">
                <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
                  <option value="">All departments</option>
                  {(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </Select>
              </Field>
              <Field label="Mode">
                <Select value={lp.get("mode")} onChange={(e) => lp.set({ mode: e.target.value })}>
                  <option value="">Any mode</option><option value="proctored">Proctored</option><option value="normal">Normal</option>
                </Select>
              </Field>
              <Field label="Integrity status">
                <Select value={lp.get("status")} onChange={(e) => lp.set({ status: e.target.value })}>
                  <option value="">Any status</option>
                  {INTEGRITY_STATUSES.map((s) => <option key={s} value={s}>{INTEGRITY_META[s].label}</option>)}
                </Select>
              </Field>
            </div>
            {!attempts.length ? (
              <EmptyState title="No attempts in progress" description={Object.values(state).some(Boolean) ? "Nothing matches these filters right now." : "When someone starts an exam it appears here within 10 seconds."} />
            ) : (
              <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")}>
                <Table>
                  <THead>
                    <Th>Employee</Th><Th>Exam</Th><Th>Time left</Th><Th>Devices</Th><Th>Last signal</Th><Th className="text-right">Warnings</Th>
                    <Th>Integrity</Th><Th>Risk</Th>{manage && <Th><span className="sr-only">Actions</span></Th>}
                  </THead>
                  <TBody>
                    {pageRows.map((a) => {
                      const left = a.remaining_ms == null ? null : Math.max(0, a.remaining_ms - elapsed);
                      return (
                        <tr key={a.attempt_id}>
                          <Td><Link to={`/admin/attempts/${a.attempt_id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{a.employee}</Link>
                            <div className="text-[11px] text-slate-500">{a.department ?? "—"}</div></Td>
                          <Td><div className="max-w-[220px] truncate">{a.assessment}</div><div className="text-[11px] text-slate-500">{humanize(a.mode)} · started {fmtTime(a.started_at)}</div></Td>
                          <Td className={cn("figure whitespace-nowrap text-sm", left != null && left < 5 * 60_000 ? "text-amber-700" : "text-slate-700")}>
                            {left == null ? "—" : fmtDuration(left)}</Td>
                          <Td><div className="flex flex-wrap gap-1"><DeviceChip label="Cam" state={a.camera} /><DeviceChip label="Mic" state={a.microphone} /></div></Td>
                          <Td className="text-xs">{a.last_event ? <>{a.last_event}<div className="text-slate-500">{fmtTime(a.last_event_at)}</div></> : <span className="text-slate-400">None</span>}</Td>
                          <Td className={cn("figure text-right font-semibold", a.warnings ? "text-amber-700" : "text-slate-500")}>{a.warnings}</Td>
                          <Td><IntegrityStatusBadge status={a.integrity_status} /></Td>
                          <Td><RiskBar score={a.risk_score} /></Td>
                          {manage && <Td><Button size="sm" variant="secondary" onClick={() => setTarget(a)}><Send className="h-3.5 w-3.5" /> Force submit</Button></Td>}
                        </tr>
                      );
                    })}
                  </TBody>
                </Table>
              </div>
            )}
            <DataPagination {...lp.pager(attempts.length)} noun="attempts in progress" />
          </Card>
        </>
      )}
      {manage && <ForceSubmitDialog attempt={target} onClose={() => setTarget(null)} />}
    </div>
  );
}

function ExamCards({ exams, selected, onSelect }: { exams: LiveExam[]; selected: string; onSelect: (id: number | "") => void }) {
  if (!exams.length) return <Card className="mb-4"><EmptyState title="No exams open right now" description="Exams appear here while their window is open." /></Card>;
  return (
    <div className="stagger mb-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
      {exams.map((e) => {
        const active = selected === String(e.instance_id);
        const done = e.assigned ? Math.round((e.submitted / e.assigned) * 100) : 0;
        return (
          <button key={e.instance_id} type="button" onClick={() => onSelect(active ? "" : e.instance_id)} aria-pressed={active}
            className={cn("card card-hover p-4 text-left transition", active && "ring-2 ring-accent-500")}>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-slate-900">{e.assessment}</div>
                <div className="text-xs text-slate-500">{humanize(e.mode)} · {fmtTime(e.opens_at)}–{fmtTime(e.closes_at)}</div>
              </div>
              {e.attention > 0 && <span className="shrink-0 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-200">{e.attention} need attention</span>}
            </div>
            <dl className="mt-3 grid grid-cols-4 gap-2 text-center">
              {([["Assigned", e.assigned], ["In progress", e.in_progress], ["Submitted", e.submitted], ["Warnings", e.warnings]] as const).map(([l, v]) => (
                <div key={l}><dt className="text-[10.5px] text-slate-500">{l}</dt><dd className={cn("figure text-base font-semibold", l === "Warnings" && v ? "text-amber-700" : "text-slate-900")}>{v}</dd></div>
              ))}
            </dl>
            <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-100" aria-label={`${done}% submitted`}>
              <div className="h-full origin-left animate-grow-x rounded-full bg-indigo-500" style={{ width: `${done}%` }} />
            </div>
          </button>
        );
      })}
    </div>
  );
}

function ForceSubmitDialog({ attempt, onClose }: { attempt: LiveAttempt | null; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const fs = useForceSubmit();
  const err = forceSubmitReasonError(reason);
  const close = () => { setReason(""); setTouched(false); onClose(); };
  return (
    <Dialog open={!!attempt} onOpenChange={(o) => !o && close()} title="Force submit this attempt?"
      description={attempt ? `${attempt.employee} · ${attempt.assessment}` : undefined}
      footer={<>
        <Button variant="secondary" onClick={close}>Cancel</Button>
        <Button variant="danger" loading={fs.isPending} onClick={() => {
          setTouched(true);
          if (err || !attempt) return;
          fs.mutate({ attemptId: attempt.attempt_id, reason: reason.trim() }, { onSuccess: close });
        }}>Submit attempt now</Button>
      </>}>
      <p className="mb-3 text-sm text-slate-600">
        The attempt is submitted immediately with the answers saved so far and marked as submitted by an administrator. This cannot be undone, and the
        action and your reason are recorded in the audit log.
      </p>
      <Field label="Reason (required)" error={touched && err ? err : undefined} hint="5–500 characters. Shown to reviewers.">
        <Textarea value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Candidate reported a medical emergency" />
      </Field>
    </Dialog>
  );
}
