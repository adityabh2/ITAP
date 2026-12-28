/** One paper for everybody, made of questions written here or picked from the question bank. */
import { useState } from "react";
import { ListChecks, PenLine, X } from "lucide-react";
import { Badge, Button, Checkbox } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { QuestionDialog } from "@/features/questions/QuestionDialog";
import type { Targets } from "./studio/Audience";
import { qtypeLabel, useSeen } from "./studio/api";
import { DiffChip, QuestionPicker, useBankQuestions } from "./studio/QuestionPicker";

export function OwnQuestions({ ids, onChange, audience, repeats, onRepeats }: {
  ids: number[]; onChange: (ids: number[]) => void; audience: Targets; repeats: boolean; onRepeats: (v: boolean) => void;
}) {
  const { can } = useAuth();
  const write = can("questions.manage");
  const [writing, setWriting] = useState(false);
  const [picking, setPicking] = useState(false);
  const known = useBankQuestions(ids);
  const seen = useSeen(ids, audience);
  const again = (seen.data ?? []).filter((x) => x.count).length;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        {write && <Button disabled={ids.length >= 100} onClick={() => setWriting(true)}><PenLine className="h-4 w-4" aria-hidden /> Write a question</Button>}
        <Button variant="secondary" onClick={() => setPicking(true)}><ListChecks className="h-4 w-4" aria-hidden /> Pick from the bank</Button>
        <span className="ml-auto text-sm font-medium tabular-nums text-slate-700">{ids.length} {ids.length === 1 ? "question" : "questions"}</span>
      </div>
      <ol className="mt-3 max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-control border border-slate-200">
        {!ids.length && <li className="px-4 py-8 text-center text-sm text-slate-500">No questions yet. {write ? "Write the first one, or pick some from the bank." : "Pick some from the bank."}</li>}
        {ids.map((id, i) => {
          const q = known.data?.find((x) => x.id === id), n = seen.data?.find((x) => x.question_id === id)?.count;
          return (
            <li key={id} className="flex items-center gap-3 px-3 py-2">
              <span className="w-6 text-right text-xs tabular-nums text-slate-500">{i + 1}</span>
              <span className="min-w-0 flex-1 truncate text-sm text-slate-800" title={q?.title}>{q?.title ?? (known.isLoading ? "Loading…" : `Question #${id}`)}</span>
              {n ? <Badge tone="amber">Seen by {n}</Badge> : null}
              {q && <Badge tone="slate" className="hidden sm:inline-flex">{qtypeLabel(q.qtype)}</Badge>}
              {q && <DiffChip d={q.difficulty} />}
              <button type="button" className="rounded-md p-1 text-slate-500 hover:bg-red-50 hover:text-red-700" aria-label={`Remove ${q?.title ?? `question ${i + 1}`}`} onClick={() => onChange(ids.filter((x) => x !== id))}><X className="h-4 w-4" /></button>
            </li>
          );
        })}
      </ol>
      {again > 0 && <div className="mt-3 rounded-control border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
        <p className="mb-2">{again} {again === 1 ? "question was" : "questions were"} already given to someone who takes this examination.</p>
        <Checkbox label="Give them again" checked={repeats} onChange={onRepeats} /></div>}
      {writing && <QuestionDialog open onOpenChange={(o) => { if (!o) setWriting(false); }} question={null} onSaved={(q) => onChange([...ids, q.id])} />}
      <QuestionPicker open={picking} onClose={() => setPicking(false)} selected={ids} audience={audience} skills={[]} onChange={onChange} />
    </div>
  );
}
