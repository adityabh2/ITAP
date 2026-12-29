/** The human side of a candidate's record: a rating per skill, and interviews. Marks are shown beside, never mixed in. */
import { useEffect, useState } from "react";
import { CalendarPlus } from "lucide-react";
import { Badge, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { fmtDateTime, pct } from "@/utils";
import { INTERVIEW_OUTCOME, INTERVIEW_STATUS, RECRUITMENT_KEYS as INV, type ApplicationDetail, type Interview } from "./model";
import { Remarks } from "./Remarks";

type Mine = Record<number, { rating: string; comment: string; evidence: string }>;

export function Scorecard({ d }: { d: ApplicationDetail }) {
  const { me } = useAuth();
  const locked = !d.next_stages.length;
  const start = (): Mine => Object.fromEntries(d.scorecard.map((s) => {
    const r = s.ratings.find((x) => x.reviewer_id === me?.user.id);
    return [s.skill_id, { rating: r ? String(r.rating) : "", comment: r?.comment ?? "", evidence: r?.evidence ?? "" }];
  }));
  const [mine, setMine] = useState<Mine>(start);
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => setMine(start()), [d]);  // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(mine) !== JSON.stringify(start());
  const save = useAction(() => put(`/recruitment/applications/${d.id}/scorecard`, { ratings: Object.entries(mine).map(([id, m]) => ({
    skill_id: Number(id), rating: m.rating ? Number(m.rating) : null, comment: m.comment || null, evidence: m.evidence || null })) }), { success: "Scorecard saved", invalidate: INV });
  if (!d.scorecard.length) return null;
  const set = (id: number, p: Partial<Mine[number]>) => setMine((x) => ({ ...x, [id]: { ...x[id], ...p } }));
  return (
    <div>
      <div className="label">Scorecard</div>
      <p className="mb-2 text-xs text-slate-500">Rate each skill from 1 (weak) to 5 (excellent). Ratings never change the marks.</p>
      <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
        {d.scorecard.map((s) => {
          const m = mine[s.skill_id] ?? { rating: "", comment: "", evidence: "" };
          const others = s.ratings.filter((r) => r.reviewer_id !== me?.user.id);
          return (
            <li key={s.skill_id} className="p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 font-medium text-slate-900">{s.skill}{s.importance === "preferred" && <span className="font-normal text-slate-500"> · preferred</span>}</span>
                <span className="meta-chip">Exam <b>{s.exam_percent == null ? "—" : pct(s.exam_percent)}</b></span>
                <span className="meta-chip">Reviewers <b>{s.average_rating == null ? "—" : `${s.average_rating} / 5`}</b></span>
                <Select className="w-32" value={m.rating} disabled={locked} aria-label={`Your rating of ${s.skill}`} onChange={(e) => { set(s.skill_id, { rating: e.target.value }); setOpen(s.skill_id); }}>
                  <option value="">Not rated</option>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} of 5</option>)}</Select>
              </div>
              {m.rating && open === s.skill_id && !locked && (
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Field label="Comment"><Textarea rows={2} value={m.comment} onChange={(e) => set(s.skill_id, { comment: e.target.value })} /></Field>
                  <Field label="Evidence" hint="What you saw or heard"><Textarea rows={2} value={m.evidence} onChange={(e) => set(s.skill_id, { evidence: e.target.value })} /></Field>
                </div>
              )}
              {m.rating && open !== s.skill_id && (m.comment || m.evidence || !locked) && (
                <p className="mt-1 text-xs text-slate-600">{[m.comment, m.evidence && `Evidence: ${m.evidence}`].filter(Boolean).join(" · ")} {!locked && <button type="button" className="font-medium text-accent-700 hover:underline" onClick={() => setOpen(s.skill_id)}>{m.comment || m.evidence ? "Edit comment" : "Add a comment"}</button>}</p>)}
              {others.map((r, i) => <p key={i} className="mt-1 text-xs text-slate-600"><b className="text-slate-800">{r.reviewer ?? "Reviewer"}</b>: {r.rating} of 5{r.comment ? ` · ${r.comment}` : ""}{r.evidence ? ` · Evidence: ${r.evidence}` : ""}</p>)}
            </li>
          );
        })}
      </ul>
      {!locked && <div className="mt-2 flex justify-end"><Button size="sm" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save scorecard</Button></div>}
      <InlineError error={save.error} />
    </div>
  );
}

const blank = { title: "Interview", scheduled_at: "", location: "", status: "scheduled", outcome: "", notes: "" };

export function Interviews({ d }: { d: ApplicationDetail }) {
  const locked = !d.next_stages.length;
  const [edit, setEdit] = useState<Interview | "new" | null>(null);
  const [f, setF] = useState({ ...blank });
  const start = (i: Interview | "new") => { setEdit(i); save.reset(); setF(i === "new" ? { ...blank } : { title: i.title, scheduled_at: "", location: i.location ?? "", status: i.status, outcome: i.outcome ?? "", notes: i.notes ?? "" }); };
  const save = useAction(() => {
    const body = { title: f.title.trim() || null, location: f.location || null, status: f.status, outcome: f.status === "completed" ? f.outcome || null : null, notes: f.notes || null,
      ...(f.scheduled_at ? { scheduled_at: f.scheduled_at } : {}) };  // empty = the time already set stays
    return edit === "new" ? post(`/recruitment/applications/${d.id}/interviews`, body) : put(`/recruitment/interviews/${(edit as Interview).id}`, body);
  }, { success: "Interview saved", invalidate: INV, onSuccess: () => setEdit(null) });
  const set = (k: keyof typeof blank) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <div>
      <div className="mb-1 flex items-center justify-between"><div className="label mb-0">Interviews</div>
        {!locked && !edit && <Button size="sm" variant="secondary" onClick={() => start("new")}><CalendarPlus className="h-3.5 w-3.5" /> Add an interview</Button>}</div>
      {!d.interviews.length && !edit && <p className="text-sm text-slate-500">None planned.</p>}
      <ul className="space-y-2">{d.interviews.map((i) => (
        <li key={i.id} className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 p-3 text-sm">
          <span className="min-w-0 flex-1"><b className="text-slate-900">{i.title}</b>{i.scheduled_at && <span className="text-slate-600"> · {fmtDateTime(i.scheduled_at)}</span>}{i.location && <span className="text-slate-600"> · {i.location}</span>}
            {i.notes && <span className="mt-0.5 block whitespace-pre-line text-xs text-slate-600">{i.notes}</span>}</span>
          <Badge tone={i.status === "completed" ? "blue" : i.status === "scheduled" ? "amber" : "slate"}>{INTERVIEW_STATUS[i.status] ?? i.status}</Badge>
          {i.outcome && <Badge tone={i.outcome === "passed" ? "green" : i.outcome === "failed" ? "red" : "amber"}>{INTERVIEW_OUTCOME[i.outcome] ?? i.outcome}</Badge>}
          {!locked && <Button size="sm" variant="ghost" onClick={() => start(i)} aria-label={`Update ${i.title}`}>Update</Button>}
          {(i.status === "completed" || d.reviews.some((r) => r.interview_id === i.id)) && <div className="w-full border-t border-slate-100 pt-2"><Remarks d={d} about="interview" interviewId={i.id} name={`Remarks after ${i.title}`} /></div>}
        </li>))}</ul>
      {edit && (
        <div className="mt-2 grid grid-cols-1 gap-2 rounded-xl border border-slate-200 bg-slate-50/60 p-3 sm:grid-cols-2">
          <Field label="Title"><Input value={f.title} onChange={set("title")} /></Field>
          <Field label="When" hint={edit !== "new" && edit.scheduled_at ? `Now ${fmtDateTime(edit.scheduled_at)}. Leave empty to keep it.` : undefined}><Input type="datetime-local" value={f.scheduled_at} onChange={set("scheduled_at")} /></Field>
          <Field label="Place or link"><Input value={f.location} onChange={set("location")} /></Field>
          <Field label="Status"><Select value={f.status} onChange={set("status")}>{Object.entries(INTERVIEW_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          {f.status === "completed" && <Field label="Outcome"><Select value={f.outcome} onChange={set("outcome")}><option value="">Not decided</option>{Object.entries(INTERVIEW_OUTCOME).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>}
          <Field label="Notes" className="sm:col-span-2"><Textarea rows={2} value={f.notes} onChange={set("notes")} /></Field>
          <p className="text-xs text-slate-500 sm:col-span-2">The candidate is not told automatically, and the outcome does not move them in the pipeline.</p>
          <div className="flex justify-end gap-2 sm:col-span-2"><Button size="sm" variant="secondary" onClick={() => setEdit(null)}>Cancel</Button>
            <Button size="sm" loading={save.isPending} onClick={() => save.mutate(undefined)}>Save interview</Button></div>
          <div className="sm:col-span-2"><InlineError error={save.error} /></div>
        </div>
      )}
    </div>
  );
}
