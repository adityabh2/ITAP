/**
 * One incident as a reviewer sees it: what happened, the attempt timeline, evidence (opened through signed links),
 * notes, history, and the decision controls (classify, assign, note). Used by the incident page and the reviewer desk.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, MessageSquarePlus, UserPlus } from "lucide-react";
import { Badge, Button, ConfirmButton, EmptyState, ErrorBox, Field, KeyValue, Loading, Select, Tabs, TabsContent, TabsList, TabsTrigger, Textarea } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { cn, fmtDateTime } from "@/utils";
import { useAddNote, useAssignIncident, useAttemptIntegrity, useCloseIncident, useIncident, useResolveIncident, useReviewers } from "./api";
import {
  EvidenceKindIcon, EvidenceViewerDialog, IncidentStatusBadge, IntegrityStatusBadge, Panel, RiskBar, SeverityBadge, SignalsNote, Timeline,
} from "./components";
import { CLASSIFICATIONS, humanize, noteRequired, resolveError, stageLabel, stageTone } from "./helpers";
import type { Classification, EvidenceRef, Incident } from "./types";

export function IncidentCase({ id, compact }: { id: number; compact?: boolean }) {
  const q = useIncident(id);
  const integrity = useAttemptIntegrity(q.data?.incident.attempt_id);
  const { can, me } = useAuth();
  const [open, setOpen] = useState<(EvidenceRef & { title: string }) | null>(null);
  if (q.isLoading) return <Loading label="Loading incident…" />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return null;
  const { incident: inc, timeline, notes, history } = q.data;
  const manage = can("integrity.manage");
  const assignedToMe = !!me && inc.assigned_to === me.user.id;
  const mayDecide = manage || (can("exams.review") && assignedToMe);
  const mayViewEvidence = can("evidence.view");

  return (
    <div className="space-y-4">
      <Panel i={0}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-slate-900">{inc.label || humanize(inc.event_type)}</h2>
              <SeverityBadge severity={inc.severity} />
              <IncidentStatusBadge status={inc.status} />
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {inc.employee ?? "Unknown employee"}{inc.department ? ` · ${inc.department}` : ""}{inc.assessment ? ` · ${inc.assessment}` : ""}
            </p>
          </div>
          <Button asChild size="sm" variant="secondary">
            <Link to={`/admin/attempts/${inc.attempt_id}`}><ExternalLink className="h-3.5 w-3.5" /> Open attempt</Link>
          </Button>
        </div>
        <div className="mt-4">
          <KeyValue items={[
            ["Recorded", <span className="figure">{fmtDateTime(inc.at, { timeStyle: "medium" })}</span>],
            ["Source", humanize(inc.source)],
            ["Action taken", humanize(inc.action_taken)],
            ["Occurrence", inc.occurrence != null ? `#${inc.occurrence}` : "—"],
            ["Assigned to", inc.assigned_to_name ?? "Unassigned"],
            ["Decision", inc.resolved_at ? `${inc.resolved_by_name ?? "Reviewer"}, ${fmtDateTime(inc.resolved_at)}` : "Not decided yet"],
          ]} />
        </div>
        {integrity.data && (
          <div className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-[auto_1fr] sm:items-center">
            <div className="flex items-center gap-2 text-xs text-slate-500">Attempt integrity <IntegrityStatusBadge status={integrity.data.status} /></div>
            <div className="flex items-center gap-3 text-xs text-slate-500">Risk score <div className="max-w-xs flex-1"><RiskBar score={integrity.data.risk_score} threshold={integrity.data.policy?.risk_review_threshold} /></div></div>
            {!!integrity.data.signals?.length && (
              <ul className="flex flex-wrap gap-1.5 sm:col-span-2">
                {integrity.data.signals.map((s) => (
                  <li key={s.key} className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600" title={typeof s.detail === "string" ? s.detail : undefined}>
                    {s.label} <span className="figure font-semibold text-slate-800">+{s.weight}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Panel>

      {mayDecide ? <Decision inc={inc} manage={manage} /> : (
        <SignalsNote>You can read this case but not decide it. Cases are decided by administrators or the reviewer they are assigned to.</SignalsNote>
      )}

      <Panel i={2} flush>
        <Tabs defaultValue="timeline">
          <div className="px-5 pt-4"><TabsList>
            <TabsTrigger value="timeline">Timeline</TabsTrigger>
            <TabsTrigger value="evidence">Evidence ({inc.evidence?.length ?? 0})</TabsTrigger>
            <TabsTrigger value="notes">Notes ({notes.length})</TabsTrigger>
            <TabsTrigger value="history">History</TabsTrigger>
          </TabsList></div>
          <TabsContent value="timeline" className={cn("px-5 pb-5", compact && "max-h-[460px] overflow-y-auto")}><Timeline items={timeline} /></TabsContent>
          <TabsContent value="evidence" className="px-5 pb-5">
            {!inc.evidence?.length ? <EmptyState title="No evidence stored" description="Snapshots are captured only for the events configured in the policy." /> : (
              <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {inc.evidence.map((e) => (
                  <li key={`${e.kind}-${e.id}`} className="flex items-center justify-between gap-2 rounded-control border border-slate-200 px-3 py-2 text-sm">
                    <span className="flex items-center gap-2 text-slate-700"><EvidenceKindIcon kind={e.kind} />{humanize(e.kind)} <span className="figure text-xs text-slate-500">{fmtDateTime(e.captured_at, { timeStyle: "medium" })}</span></span>
                    {e.deleted ? <span className="text-xs text-slate-500">Deleted (retention)</span> : mayViewEvidence ? (
                      <Button size="sm" variant="secondary" onClick={() => setOpen({ ...e, title: `${humanize(e.kind)} · ${inc.employee ?? ""}` })}>View</Button>
                    ) : <span className="text-xs text-slate-500">No access</span>}
                  </li>
                ))}
              </ul>
            )}
          </TabsContent>
          <TabsContent value="notes" className="px-5 pb-5">
            {mayDecide && <AddNote id={inc.id} />}
            {!notes.length ? <EmptyState title="No notes yet" /> : (
              <ul className="mt-3 space-y-3">
                {notes.map((n) => (
                  <li key={n.id} className="rounded-control border border-slate-200 bg-slate-50/60 px-3 py-2">
                    <div className="text-xs text-slate-500"><span className="font-medium text-slate-700">{n.author}</span> · {fmtDateTime(n.at)}</div>
                    <p className="mt-1 whitespace-pre-wrap text-sm text-slate-800">{n.body}</p>
                  </li>
                ))}
              </ul>
            )}
          </TabsContent>
          <TabsContent value="history" className="px-5 pb-5">
            {!history.length ? <EmptyState title="No changes yet" /> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {history.map((h, i) => (
                  <li key={i} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                    <span><span className="font-medium text-slate-800">{h.actor ?? "System"}</span> <span className="text-slate-600">{humanize(h.action)}</span>
                      {h.detail != null && <span className="text-slate-500"> · {typeof h.detail === "string" ? h.detail : JSON.stringify(h.detail)}</span>}</span>
                    <span className="figure text-xs text-slate-500">{fmtDateTime(h.at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </TabsContent>
        </Tabs>
      </Panel>
      <EvidenceViewerDialog item={open} onClose={() => setOpen(null)} />
    </div>
  );
}

function Decision({ inc, manage }: { inc: Incident; manage: boolean }) {
  const [status, setStatus] = useState<Classification | "">(inc.status !== "pending" ? inc.status : "");
  const [note, setNote] = useState("");
  const [touched, setTouched] = useState(false);
  const resolve = useResolveIncident(inc.id);
  const close = useCloseIncident(inc.id);
  const err = touched ? resolveError(status, note) : null;
  const submit = () => {
    setTouched(true);
    if (resolveError(status, note)) return;
    resolve.mutate({ status: status as Classification, note: note.trim() }, { onSuccess: () => { setNote(""); setTouched(false); } });
  };
  return (
    <Panel i={1} title="Decision" subtitle="Classify after reviewing the timeline and evidence. A flag on its own is not proof of misconduct."
      actions={manage ? <Assign inc={inc} /> : undefined}>
      <div role="radiogroup" aria-label="Classification" className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        {CLASSIFICATIONS.map((c) => (
          <button key={c.value} type="button" role="radio" aria-checked={status === c.value} onClick={() => setStatus(c.value)}
            className={cn("rounded-control border p-3 text-left transition-colors duration-fast",
              status === c.value ? "border-accent-600 bg-accent-50/60 ring-1 ring-accent-600" : "border-slate-200 bg-white hover:border-slate-300")}>
            <span className="block text-sm font-semibold text-slate-900">{c.label}</span>
            <span className="mt-0.5 block text-xs text-slate-500">{c.help}</span>
          </button>
        ))}
      </div>
      <Field className="mt-3" label={noteRequired(status) ? "Note (required)" : "Note (optional)"} error={err ?? undefined}>
        <Textarea value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="What you checked and why you decided this" />
      </Field>
      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        <span className="mr-auto inline-flex items-center gap-2 text-xs text-slate-500">
          Stage <Badge tone={stageTone(inc.stage)}>{stageLabel(inc.stage)}</Badge>
          {inc.closed_at && <span>closed {fmtDateTime(inc.closed_at)}</span>}
        </span>
        {inc.stage === "reviewed" && (
          <ConfirmButton title="Close this case?" confirmLabel="Close case" size="md"
            message="The decision is kept and the case moves to Resolved. It can no longer be reclassified from the queue."
            onConfirm={() => close.mutateAsync()}>Close case</ConfirmButton>
        )}
        {inc.stage !== "resolved" && <Button onClick={submit} loading={resolve.isPending} disabled={!status}>Save decision</Button>}
      </div>
    </Panel>
  );
}

function Assign({ inc }: { inc: Incident }) {
  const reviewers = useReviewers(true);
  const assign = useAssignIncident(inc.id);
  return (
    <label className="flex items-center gap-2 text-xs text-slate-500">
      <UserPlus className="h-3.5 w-3.5" aria-hidden /><span className="sr-only">Assign reviewer</span>
      <Select aria-label="Assign reviewer" className="h-control-sm w-auto py-0 text-xs" value={inc.assigned_to ?? ""} disabled={reviewers.isLoading || assign.isPending}
        onChange={(e) => e.target.value && assign.mutate(Number(e.target.value))}>
        <option value="">{reviewers.isLoading ? "Loading reviewers…" : reviewers.error ? "Reviewers unavailable" : "Assign a reviewer"}</option>
        {(reviewers.data ?? []).map((r) => <option key={r.id} value={r.id}>{r.name} ({r.open_cases} open)</option>)}
      </Select>
    </label>
  );
}

function AddNote({ id }: { id: number }) {
  const [body, setBody] = useState("");
  const add = useAddNote(id);
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
      <Field label="Add a note" className="flex-1">
        <Textarea value={body} maxLength={2000} onChange={(e) => setBody(e.target.value)} className="min-h-[60px]" />
      </Field>
      <Button variant="secondary" disabled={!body.trim()} loading={add.isPending}
        onClick={() => add.mutate(body.trim(), { onSuccess: () => setBody("") })}><MessageSquarePlus className="h-4 w-4" /> Add note</Button>
    </div>
  );
}
