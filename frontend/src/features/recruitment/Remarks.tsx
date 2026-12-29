/** Remarks on one thing: the examination, one interview, or the application as a whole. Written by people; they move nobody. */
import { useRef, useState } from "react";
import { MessageSquarePlus, Pause, ThumbsDown, ThumbsUp } from "lucide-react";
import { Badge, Button, Field, Textarea } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { fmtDateTime } from "@/utils";
import { RECOMMENDATION, RECRUITMENT_KEYS as INV, type ApplicationDetail } from "./model";

const VERDICTS = { hire: ThumbsUp, hold: Pause, reject: ThumbsDown };
const initials = (n: string | null) => (n ?? "?").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

export function Remarks({ d, about = null, interviewId = null, name }: { d: ApplicationDetail; about?: "exam" | "interview" | null; interviewId?: number | null; name: string }) {
  const [writing, setWriting] = useState(false);
  const [comment, setComment] = useState("");
  const [rec, setRec] = useState("");
  const known = useRef(new Set(d.reviews.map((r) => r.id)));  // what was there when the window opened: only a newer one is announced
  const locked = !d.next_stages.length;
  const mine = d.reviews.filter((r) => (r.about ?? null) === about && (about !== "interview" || r.interview_id === interviewId));
  const close = () => { setWriting(false); setComment(""); setRec(""); };
  const save = useAction(() => post(`/recruitment/applications/${d.id}/reviews`, { comment: comment.trim() || null, recommendation: rec || null, about, interview_id: interviewId }), {
    success: "Remark saved", invalidate: INV, onSuccess: close });
  return (
    <div>
      {mine.length > 0 && (
        <ul className="mb-3 space-y-3" aria-label={name}>
          {mine.map((r) => (
            <li key={r.id} className="remark text-sm" data-new={!known.current.has(r.id) || undefined}>
              <span aria-hidden className="remark-face">{initials(r.reviewer)}</span>
              <div className="remark-text">
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><b className="text-slate-800">{r.reviewer ?? "Reviewer"}</b>
                {r.recommendation && <Badge tone={r.recommendation === "hire" ? "green" : r.recommendation === "reject" ? "red" : "amber"}>{RECOMMENDATION[r.recommendation] ?? r.recommendation}</Badge>}
                <span>{fmtDateTime(r.at)}</span></div>
              {r.comment && <p className="mt-1 whitespace-pre-line text-slate-700">{r.comment}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {locked ? !mine.length && <p className="text-xs text-slate-500">No remark was written.</p> : !writing ? (
        <div className="flex flex-wrap items-center gap-2">
          {!mine.length && about && <Badge tone="amber">Remark missing</Badge>}
          <Button size="sm" variant="secondary" aria-label={name} onClick={() => setWriting(true)}><MessageSquarePlus className="h-3.5 w-3.5" /> Add a remark</Button>
        </div>
      ) : (
        <div className="remark-form"><div className="space-y-3 p-1">
          <Field label="Your remark"><Textarea rows={3} maxLength={4000} autoFocus value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Recommendation" className="flex flex-wrap gap-2">
              {(Object.keys(VERDICTS) as (keyof typeof VERDICTS)[]).map((k) => { const Icon = VERDICTS[k]; return (
                <button key={k} type="button" className="verdict" data-v={k} aria-pressed={rec === k} onClick={() => setRec(rec === k ? "" : k)}><Icon aria-hidden /> {RECOMMENDATION[k]}</button>); })}
            </div>
            <div className="ml-auto flex gap-2"><Button size="sm" variant="secondary" onClick={close}>Cancel</Button>
            <Button size="sm" disabled={!comment.trim() && !rec} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save remark</Button></div>
          </div>
          <InlineError error={save.error} />
        </div></div>
      )}
    </div>
  );
}
