/** Development activity pieces shared by the manager and employee development pages. */
import { useState } from "react";
import type { QueryKey } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { Badge, Button, Checkbox, Dialog, Field, ProgressBar, Select, StatusBadge, Textarea } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { fmtDate, PROFICIENCY, titleCase } from "@/utils";

export function TrainingNote() {
  return (
    <div className="mb-4 flex gap-2 rounded-md border border-sky-200 bg-sky-50 px-3 py-2.5 text-sm text-sky-900">
      <Info className="mt-0.5 h-4 w-4 shrink-0" />
      <div>
        <span className="font-medium">Completing training does not raise proficiency.</span> Development activities are recorded as evidence only.
        An official skill level changes only through assessed results or verified work, confirmed by an authorised rater.
      </div>
    </div>
  );
}

/** One development activity with milestones and a progress-update dialog. `manage` allows cancelling. */
export function ActivityRow({ a, manage, invalidate }: { a: any; manage?: boolean; invalidate: QueryKey[] }) {
  const [open, setOpen] = useState(false);
  const closed = ["completed", "cancelled"].includes(a.status);
  const update = useAction((b: any) => post(`/development/activities/${a.id}/progress`, b), { invalidate });
  return (
    <div className="px-5 py-3.5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-slate-900">{a.title}</span>
            <Badge tone="teal">{titleCase(a.activity_type)}</Badge>
            <StatusBadge status={a.status} />
            {a.overdue && <Badge tone="red">Overdue</Badge>}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            {[
              a.skill && `${a.skill}${a.current_level || a.target_level ? ` (${a.current_level ? PROFICIENCY[a.current_level] : "?"} → ${a.target_level ? PROFICIENCY[a.target_level] : "?"})` : ""}`,
              a.module && `Module: ${a.module}`,
              a.mentor && `Mentor: ${a.mentor}`,
              a.due_date && `Due ${fmtDate(a.due_date)}`,
              a.reassessment_date && `Reassess ${fmtDate(a.reassessment_date)}`,
            ].filter(Boolean).join(" · ") || "—"}
          </div>
          {a.description && <p className="mt-1 whitespace-pre-wrap text-sm text-slate-600">{a.description}</p>}
        </div>
        <div className="flex w-48 items-center gap-2">
          <ProgressBar value={a.progress} /><span className="text-xs tabular-nums text-slate-500">{a.progress}%</span>
          {!closed && <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>Update</Button>}
        </div>
      </div>
      {a.milestones?.length > 0 && (
        <div className="mt-2 space-y-1 pl-1">
          {a.milestones.map((m: any) => (
            <div key={m.id}>
              <Checkbox label={<span className={m.done ? "text-slate-400 line-through" : ""}>{m.title}</span>} checked={m.done}
                disabled={closed || update.isPending}
                onChange={(v) => update.mutate({ milestone_id: m.id, milestone_done: v })} />
            </div>
          ))}
        </div>
      )}
      {a.outcome_note && <p className="mt-2 rounded bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"><span className="font-medium">Outcome: </span>{a.outcome_note}</p>}
      {open && <ProgressDialog a={a} manage={manage} invalidate={invalidate} onClose={() => setOpen(false)} />}
    </div>
  );
}

function ProgressDialog({ a, manage, invalidate, onClose }: { a: any; manage?: boolean; invalidate: QueryKey[]; onClose: () => void }) {
  const [progress, setProgress] = useState<number>(a.progress ?? 0);
  const [status, setStatus] = useState<string>(a.status);
  const [note, setNote] = useState<string>(a.outcome_note ?? "");
  const save = useAction((b: any) => post(`/development/activities/${a.id}/progress`, b), { success: "Activity updated", invalidate, onSuccess: onClose });
  const statuses = ["planned", "in_progress", "completed", ...(manage ? ["cancelled"] : [])];
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Update: ${a.title}`}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={save.isPending} onClick={() => save.mutate({ progress, status: status !== a.status ? status : undefined, outcome_note: note })}>Save</Button></>}>
      <div className="space-y-4">
        <Field label="Status">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            {statuses.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Field>
        {status !== "completed" && (
          <Field label={`Progress: ${progress}%`}>
            <input type="range" min={0} max={100} step={5} value={progress} onChange={(e) => setProgress(Number(e.target.value))} className="w-full accent-accent-500" aria-label="Progress percent" />
          </Field>
        )}
        <Field label="Outcome note" hint="What was learned or produced"><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        {status === "completed" && a.status !== "completed" && (
          <p className="rounded-md bg-sky-50 px-3 py-2 text-xs text-sky-900">Completion is recorded as development evidence for the skill. It does not change the official proficiency level.</p>
        )}
        {status === "cancelled" && <p className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">Cancelling removes this activity from the learning component of performance.</p>}
      </div>
    </Dialog>
  );
}
