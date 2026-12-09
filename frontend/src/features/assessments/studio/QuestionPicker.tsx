/** "Choose questions": approved questions from the bank (GET /questions), filtered by skill, difficulty, type and
 * text, with a badge on questions someone in the audience has already seen. Everyone then gets the same paper. */
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { CheckSquare, Eye, Search, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Dialog, Input, Select, Skeleton } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { cn } from "@/utils";
import { QTYPES, qtypeLabel, useSeen, type Audience } from "./api";

export type BankQuestion = { id: number; title: string; qtype: string; difficulty: string; marks: number; skill_id: number | null; scenario?: string | null; description?: string | null };
type Page = { items: BankQuestion[]; total: number; page: number; total_pages: number };

const DIFF_TONE: Record<string, string> = { easy: "bg-teal-50 text-teal-700", medium: "bg-indigo-50 text-indigo-700", hard: "bg-violet-50 text-violet-700" };
export const DiffChip = ({ d }: { d: string }) => <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", DIFF_TONE[d] ?? "bg-slate-100 text-slate-600")}>{d}</span>;

/** Questions the builder already knows (so the step-2 list can show titles without refetching). */
export function useBankQuestions(ids: number[]) {
  return useQuery({
    queryKey: ["bank-questions", ids.join(",")], enabled: ids.length > 0, staleTime: 60_000,
    queryFn: async () => (await Promise.all(ids.map((id) => get<BankQuestion>(`/questions/${id}`).catch(() => null)))).filter(Boolean) as BankQuestion[],
  });
}

export function QuestionPicker({ open, onClose, skills, selected, onChange, audience }: {
  open: boolean; onClose: () => void; skills: { id: number; name: string }[]; selected: number[];
  onChange: (ids: number[]) => void; audience: Audience;
}) {
  const [skill, setSkill] = useState<string>(skills[0] ? String(skills[0].id) : "");
  const [difficulty, setDifficulty] = useState("");
  const [qtype, setQtype] = useState("");
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [pick, setPick] = useState<number[]>(selected);
  const [preview, setPreview] = useState<BankQuestion | null>(null);
  const [known, setKnown] = useState<Record<number, BankQuestion>>({});
  useEffect(() => { if (open) { setPick(selected); setSkill(skills[0] ? String(skills[0].id) : ""); setPage(1); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const id = setTimeout(() => { setQ(text); setPage(1); }, 300); return () => clearTimeout(id); }, [text]);

  const list = useQuery({
    queryKey: ["question-picker", skill, difficulty, qtype, q, page], enabled: open, placeholderData: keepPreviousData,
    queryFn: () => get<Page>(`/questions${qs({ status: "active", skill_id: skill || undefined, difficulty: difficulty || undefined,
      qtype: qtype || undefined, q: q.trim() || undefined, page, page_size: 20 })}`),
  });
  useEffect(() => {
    if (list.data) setKnown((k) => ({ ...k, ...Object.fromEntries(list.data.items.map((x) => [x.id, x])) }));
  }, [list.data]);
  const ids = list.data?.items.map((x) => x.id) ?? [];
  const seen = useSeen(ids, audience);
  const seenBy = Object.fromEntries((seen.data ?? []).map((s) => [s.question_id, s]));
  const toggle = (id: number) => setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length >= 100 ? p : [...p, id]));
  const byDiff = pick.reduce((a, id) => { const d = known[id]?.difficulty; if (d) a[d] = (a[d] ?? 0) + 1; return a; }, {} as Record<string, number>);

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }} wide title="Choose questions"
      description="Only approved questions are listed. Everyone sitting the exam gets these same questions."
      footer={<>
        <span className="mr-auto text-sm text-slate-600"><b className="text-slate-900">{pick.length} selected</b>
          {pick.length > 0 && <span className="text-slate-500"> ({["easy", "medium", "hard"].filter((d) => byDiff[d]).map((d) => `${byDiff[d]} ${d}`).join(" · ")})</span>}</span>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={() => { onChange(pick); onClose(); }} disabled={!pick.length}>Use {pick.length || ""} question{pick.length === 1 ? "" : "s"}</Button>
      </>}>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <div className="relative col-span-2 md:col-span-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <Input className="pl-8" value={text} onChange={(e) => setText(e.target.value)} placeholder="Search questions" aria-label="Search questions" />
        </div>
        <Select value={skill} onChange={(e) => { setSkill(e.target.value); setPage(1); }} aria-label="Skill">
          {skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          <option value="">All skills</option>
        </Select>
        <Select value={difficulty} onChange={(e) => { setDifficulty(e.target.value); setPage(1); }} aria-label="Difficulty">
          <option value="">Any difficulty</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
        </Select>
        <Select value={qtype} onChange={(e) => { setQtype(e.target.value); setPage(1); }} aria-label="Question type">
          <option value="">Any type</option>{QTYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
        </Select>
      </div>
      <div className="mt-3 max-h-[50vh] overflow-y-auto rounded-xl border border-slate-200">
        {list.isLoading ? <Skeleton className="m-3 h-40" /> : !list.data?.items.length ? (
          <p className="px-3 py-10 text-center text-sm text-slate-400">No approved questions match these filters.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {list.data.items.map((x) => {
              const on = pick.includes(x.id);
              const s = seenBy[x.id];
              return (
                <li key={x.id} className={cn("flex items-center gap-3 px-3 py-2 transition-colors", on ? "bg-accent-50/60" : "hover:bg-slate-50")}>
                  <button type="button" onClick={() => toggle(x.id)} className="flex min-w-0 flex-1 items-center gap-3 text-left" aria-pressed={on}>
                    {on ? <CheckSquare className="h-4 w-4 shrink-0 text-accent-600" /> : <Square className="h-4 w-4 shrink-0 text-slate-300" />}
                    <span className="min-w-0 flex-1 truncate text-sm text-slate-800" title={x.title}>{x.title}</span>
                  </button>
                  {s?.count ? <span title={s.seen_by.join(", ")}><Badge tone="amber">Seen by {s.count}</Badge></span> : null}
                  <Badge tone="slate" className="hidden sm:inline-flex">{qtypeLabel(x.qtype)}</Badge>
                  <DiffChip d={x.difficulty} />
                  <button type="button" onClick={() => setPreview(x)} className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label={`Preview ${x.title}`}><Eye className="h-4 w-4" /></button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {(list.data?.total_pages ?? 1) > 1 && (
        <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
          <span>{list.data?.total} questions</span>
          <span className="flex items-center gap-2">
            <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
            Page {page} of {list.data?.total_pages}
            <Button size="sm" variant="ghost" disabled={page >= (list.data?.total_pages ?? 1)} onClick={() => setPage((p) => p + 1)}>Next</Button>
          </span>
        </div>
      )}
      {Object.values(seenBy).some((s) => s.count) && (
        <p className="mt-2 text-xs text-amber-800">Questions marked “Seen by” were already given to someone in this exam's audience. The exam can only be created with them if you allow repeats.</p>
      )}
      {preview && (
        <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm animate-fade-in">
          <div className="flex items-start gap-2"><b className="flex-1 text-slate-900">{preview.title}</b>
            <button type="button" className="text-xs text-slate-500 hover:text-slate-800" onClick={() => setPreview(null)}>Close preview</button></div>
          {(preview.scenario || preview.description) && <p className="mt-1 text-slate-600">{preview.scenario || preview.description}</p>}
          <p className="mt-1 text-xs text-slate-500">{qtypeLabel(preview.qtype)} · {preview.difficulty} · {preview.marks} mark{preview.marks === 1 ? "" : "s"}</p>
        </div>
      )}
    </Dialog>
  );
}
