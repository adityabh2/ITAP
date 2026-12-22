/** One assessment for every applicant of the job who has none yet. The job's required skills define the paper. */
import { useEffect, useState } from "react";
import { Badge, Button, Dialog, Field, Input, Select } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { newRequestKey } from "@/utils";
import { CredentialList } from "./Credentials";
import { RECRUITMENT_KEYS as INV, type CreatedAssessment, type Job } from "./model";

export function AssessmentDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const required = job?.skills.filter((s) => s.importance === "required") ?? [];
  const [f, setF] = useState({ name: "", question_count: "20", duration_minutes: "30", window_hours: "48", mode: "proctored", unique: false });
  const [done, setDone] = useState<CreatedAssessment | null>(null);
  const [key, setKey] = useState(newRequestKey);
  useEffect(() => {
    setKey(newRequestKey());
    setDone(null);
    setF({ name: job ? `${job.title} assessment` : "", question_count: String(Math.max(20, required.length)), duration_minutes: "30", window_hours: "48", mode: "proctored", unique: false });
  }, [job]);  // eslint-disable-line react-hooks/exhaustive-deps
  const save = useAction((body: Record<string, unknown>) => post<CreatedAssessment>(`/recruitment/jobs/${job?.id}/assessment`, body), {
    success: (r) => `Assessment created for ${r.candidates} ${r.candidates === 1 ? "candidate" : "candidates"}`,
    invalidate: [...INV, ["assessments"], ["instances"]], onSuccess: (r) => setDone(r) });
  const submit = () => save.mutate({ name: f.name.trim(), question_count: Number(f.question_count), duration_minutes: Number(f.duration_minutes),
    window_hours: Number(f.window_hours), mode: f.mode, unique_papers: f.unique, request_key: key });
  const set = (k: "name" | "question_count" | "duration_minutes" | "window_hours" | "mode") => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Recruitment assessment · ${job?.title ?? ""}`} wide
      description="One assessment for every applicant of this job who does not have one yet. Everyone is assessed on the same required skills, with the same number of questions, marks and time."
      footer={done ? <Button onClick={onClose}>Done</Button> : <><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={submit} loading={save.isPending} disabled={!f.name.trim() || !required.length}>Create and invite</Button></>}>
      {done ? (
        <div className="space-y-3 text-sm">
          <p className="font-medium text-slate-900">{done.candidates} {done.candidates === 1 ? "candidate is" : "candidates are"} invited to one assessment of {done.questions} questions.</p>
          <div className="flex flex-wrap gap-1.5">{done.blueprint.map((b) => <Badge key={b.skill} tone="blue">{b.skill}: {b.count}</Badge>)}</div>
          {done.skipped.length > 0 && <p className="text-amber-700">Left out: {done.skipped.map((x) => `${x.candidate} (${x.reason})`).join(", ")}.</p>}
          {done.credentials?.length ? (
            <>
              <p className="rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900">E-mail delivery is not set up, so nothing was sent. Pass these sign-in details on yourself now: the passwords cannot be shown again. If one is lost, give that candidate new details from Candidates.</p>
              <CredentialList items={done.credentials} />
            </>
          ) : <p className="text-slate-600">Each candidate is being e-mailed their own username and password. Follow the delivery under Exams or Candidates.</p>}
        </div>
      ) : (
        <>
          <div className="mb-3">
            <div className="label">Assessed on (the job's required skills)</div>
            <div className="flex flex-wrap gap-1.5">
              {required.length ? required.map((s) => <Badge key={s.skill_id} tone="blue">{s.skill}</Badge>)
                : <span className="text-sm text-amber-700">This job has no required skills. Edit the job opening first.</span>}
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Assessment name" className="sm:col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
            <Field label="Questions per candidate"><Input type="number" min={Math.max(1, required.length)} max={100} value={f.question_count} onChange={set("question_count")} /></Field>
            <Field label="Time allowed (minutes)"><Input type="number" min={1} value={f.duration_minutes} onChange={set("duration_minutes")} /></Field>
            <Field label="Stays open for (hours)" hint="Opens now. Candidates can start any time while it is open."><Input type="number" min={1} value={f.window_hours} onChange={set("window_hours")} /></Field>
            <Field label="Mode"><Select value={f.mode} onChange={set("mode")}><option value="proctored">Proctored (camera and microphone)</option><option value="normal">Normal (no camera)</option></Select></Field>
          </div>
          <label className="mt-3 flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={f.unique} onChange={(e) => setF((x) => ({ ...x, unique: e.target.checked }))} />
            Strict: never give the same question to two candidates (needs a larger question bank)
          </label>
          <InlineError error={save.error} />
        </>
      )}
    </Dialog>
  );
}
