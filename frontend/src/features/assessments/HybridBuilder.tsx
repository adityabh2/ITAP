/**
 * Hybrid question builder (spec §7): bank questions, questions written inline and AI-generated drafts from a module
 * all feed the same assessment. Fixed-question assessments receive the question ids; blueprint assessments draw from
 * the active pool by skill / category / difficulty, so approved questions that match a rule feed it automatically.
 * Uses existing endpoints only: GET /questions, POST /questions, GET /modules, POST /modules/{id}/generate,
 * GET /modules/{id}/questions, POST /modules/{id}/questions/approve, POST /questions/{id}/archive.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Card, CardHeader, Checkbox, ErrorBox, Field, Input, Loading, Select, Textarea } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useSkills } from "@/hooks/useApi";
import { DIFFICULTIES, DIFF_TONE, qtypeLabel } from "@/components/shared/assessment";

type Opt = { text: string; is_correct: boolean };
const EMPTY = { qtype: "single", title: "", scenario: "", difficulty: "medium", marks: "1", skill_id: "", options: [
  { text: "", is_correct: true }, { text: "", is_correct: false }, { text: "", is_correct: false }, { text: "", is_correct: false },
] as Opt[] };

function Origin({ label }: { label: string }) {
  return <Badge tone="slate">{label}</Badge>;
}

export function HybridBuilder({ settings, source, locked, onAdd }: {
  settings: Record<string, any>; source: "fixed" | "blueprint"; locked: boolean; onAdd: (ids: number[]) => void;
}) {
  const { can } = useAuth();
  const canWrite = can("questions.manage");
  const ids: number[] = settings.question_ids ?? [];
  const fixed = source === "fixed";
  return (
    <div className="space-y-4">
      <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
        {fixed
          ? <>Questions you add here go into this assessment’s fixed list ({ids.length} so far). Save the assessment to keep the list.</>
          : <>This assessment uses a blueprint: approved questions whose skill, category and difficulty match a rule join the pool it draws from (including unique-paper allocation). Use “Validate” afterwards to check capacity.</>}
      </div>
      <BankPicker ids={ids} fixed={fixed} locked={locked} onAdd={onAdd} />
      {canWrite && <InlineQuestion fixed={fixed} locked={locked} onAdd={onAdd} />}
      <ModuleGenerator fixed={fixed} locked={locked} onAdd={onAdd} canApprove={canWrite} />
    </div>
  );
}

function BankPicker({ ids, fixed, locked, onAdd }: { ids: number[]; fixed: boolean; locked: boolean; onAdd: (ids: number[]) => void }) {
  const [q, setQ] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const search = useQuery({
    queryKey: ["questions", "hybrid", q, difficulty],
    queryFn: () => get<{ items: any[]; total: number }>(`/questions${qs({ q, difficulty, status: "active", page_size: 10 })}`),
  });
  return (
    <Card>
      <CardHeader title="1. Existing bank questions" description="Active, approved questions from the question bank." />
      <div className="space-y-2 p-5">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <Input className="pl-8" aria-label="Search the question bank" placeholder="Search the bank…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select className="w-32" value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
            <option value="">Any</option>{DIFFICULTIES.map((d) => <option key={d} value={d}>{d}</option>)}
          </Select>
        </div>
        {search.isLoading ? <Loading /> : search.error ? <ErrorBox error={search.error} /> : (
          <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
            {(search.data?.items ?? []).map((x) => (
              <li key={x.id} className="flex items-start justify-between gap-2 px-3 py-2">
                <div className="min-w-0">
                  <div className="line-clamp-2 text-sm text-slate-800">{x.title}</div>
                  <div className="mt-0.5 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
                    <span>#{x.id}</span><span>{qtypeLabel(x.qtype)}</span><Badge tone={DIFF_TONE[x.difficulty]}>{x.difficulty}</Badge>
                    <span>{x.marks} mk</span><Origin label={x.source === "ai" ? "AI" : x.source === "template" ? "Template" : x.source === "import" ? "Imported" : "Manual"} />
                    {x.source_ref?.material && <span title={x.source_ref.excerpt ?? undefined}>Source: {x.source_ref.material}</span>}
                  </div>
                </div>
                {fixed && <Button size="sm" variant="secondary" disabled={locked || ids.includes(x.id)} onClick={() => onAdd([x.id])}>{ids.includes(x.id) ? "Added" : "Add"}</Button>}
              </li>
            ))}
            {!search.data?.items.length && <li className="p-4 text-center text-xs text-slate-500">No active questions match.</li>}
          </ul>
        )}
      </div>
    </Card>
  );
}

function InlineQuestion({ fixed, locked, onAdd }: { fixed: boolean; locked: boolean; onAdd: (ids: number[]) => void }) {
  const skills = useSkills();
  const qc = useQueryClient();
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const setOpt = (i: number, patch: Partial<Opt>) => setF((p) => ({
    ...p, options: p.options.map((o, j) => (j === i ? { ...o, ...patch } : (patch.is_correct && p.qtype !== "multiple" ? { ...o, is_correct: false } : o))),
  }));
  const setType = (qtype: string) => setF((p) => ({
    ...p, qtype, options: qtype === "true_false" ? [{ text: "True", is_correct: true }, { text: "False", is_correct: false }] : p.qtype === "true_false" ? EMPTY.options : p.options,
  }));

  async function create() {
    const options = f.options.filter((o) => o.text.trim());
    if (!f.title.trim()) return setErr("Write the question");
    if (options.length < 2) return setErr("Give at least two options");
    const correct = options.filter((o) => o.is_correct).length;
    if (f.qtype === "multiple" ? correct < 1 : correct !== 1) return setErr(f.qtype === "multiple" ? "Mark at least one correct option" : "Mark exactly one correct option");
    if (["scenario", "situation"].includes(f.qtype) && !f.scenario.trim()) return setErr("Scenario questions need scenario text");
    setErr(null);
    setBusy(true);
    try {
      const q = await post<any>("/questions", {
        qtype: f.qtype, title: f.title.trim(), scenario: f.scenario.trim() || null, difficulty: f.difficulty, marks: Number(f.marks) || 1,
        skill_id: f.skill_id ? Number(f.skill_id) : null, options: options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct })),
      });
      toast.success(`Question #${q.id} added to the bank${fixed ? " and this assessment" : ""}`);
      if (fixed) onAdd([q.id]);
      qc.invalidateQueries({ queryKey: ["questions"] });
      setF(EMPTY);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="2. Write a question" description="Created as an active bank question (versioned and audited like any other)." />
      <fieldset disabled={locked} className="space-y-3 p-5">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label="Type">
            <Select value={f.qtype} onChange={(e) => setType(e.target.value)}>
              {["single", "multiple", "true_false", "scenario", "situation"].map((t) => <option key={t} value={t}>{qtypeLabel(t)}</option>)}
            </Select>
          </Field>
          <Field label="Difficulty">
            <Select value={f.difficulty} onChange={(e) => setF({ ...f, difficulty: e.target.value })}>{DIFFICULTIES.map((d) => <option key={d} value={d}>{d}</option>)}</Select>
          </Field>
          <Field label="Marks"><Input type="number" min={0.25} step={0.25} value={f.marks} onChange={(e) => setF({ ...f, marks: e.target.value })} /></Field>
          <Field label="Skill">
            <Select value={f.skill_id} onChange={(e) => setF({ ...f, skill_id: e.target.value })}>
              <option value="">None</option>{(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
        </div>
        {["scenario", "situation"].includes(f.qtype) && <Field label="Scenario"><Textarea value={f.scenario} onChange={(e) => setF({ ...f, scenario: e.target.value })} /></Field>}
        <Field label="Question"><Textarea value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <div className="space-y-2">
          <div className="label">Options (tick the correct {f.qtype === "multiple" ? "ones" : "one"})</div>
          {f.options.map((o, i) => (
            <div key={i} className="flex items-center gap-2">
              <Checkbox label={<span className="sr-only">Correct option {i + 1}</span>} checked={o.is_correct} onChange={(v) => setOpt(i, { is_correct: v })} />
              <Input aria-label={`Option ${i + 1} text`} value={o.text} disabled={f.qtype === "true_false"} placeholder={`Option ${i + 1}`} onChange={(e) => setOpt(i, { text: e.target.value })} />
              {f.qtype !== "true_false" && f.options.length > 2 && (
                <Button size="icon" variant="ghost" aria-label="Remove option" onClick={() => setF({ ...f, options: f.options.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" /></Button>
              )}
            </div>
          ))}
          {f.qtype !== "true_false" && f.options.length < 10 && (
            <Button size="sm" variant="secondary" onClick={() => setF({ ...f, options: [...f.options, { text: "", is_correct: false }] })}><Plus className="h-3.5 w-3.5" /> Option</Button>
          )}
        </div>
        {err && <p className="text-sm text-red-600">{err}</p>}
        <div className="flex justify-end"><Button loading={busy} onClick={create}>{fixed ? "Create and add" : "Create question"}</Button></div>
      </fieldset>
    </Card>
  );
}

function ModuleGenerator({ fixed, locked, onAdd, canApprove }: { fixed: boolean; locked: boolean; onAdd: (ids: number[]) => void; canApprove: boolean }) {
  const qc = useQueryClient();
  const modules = useQuery({
    queryKey: ["modules", "active-for-builder"],
    queryFn: async () => { const r = await get<any>("/modules?status=active"); return (Array.isArray(r) ? r : r.items ?? []) as any[]; },
  });
  const [mid, setMid] = useState("");
  const [count, setCount] = useState("5");
  const [busy, setBusy] = useState<string | null>(null);
  const drafts = useQuery({
    queryKey: ["modules", mid, "drafts"], enabled: !!mid,
    queryFn: () => get<any[]>(`/modules/${mid}/questions?status=draft`),
  });

  async function generate() {
    const n = Number(count);
    if (!(Number.isInteger(n) && n >= 1 && n <= 50)) return toast.error("Generate 1 to 50 questions");
    setBusy("gen");
    try {
      const r = await post<any>(`/modules/${mid}/generate`, { count: n, publish: false });
      toast.success(`${r.created ?? 0} draft question(s) generated${r.skipped_duplicates ? `, ${r.skipped_duplicates} duplicate(s) skipped` : ""}`);
      qc.invalidateQueries({ queryKey: ["modules", mid, "drafts"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  }

  async function approve(qids: number[], add: boolean) {
    setBusy(`a${qids.join(",")}`);
    try {
      await post(`/modules/${mid}/questions/approve`, { question_ids: qids });
      if (add && fixed) onAdd(qids);
      toast.success(`${qids.length} question(s) approved${add && fixed ? " and added" : ""}`);
      qc.invalidateQueries({ queryKey: ["modules", mid, "drafts"] });
      qc.invalidateQueries({ queryKey: ["questions"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  }

  async function discard(qid: number) {
    setBusy(`d${qid}`);
    try {
      await post(`/questions/${qid}/archive`);
      toast.success("Draft discarded");
      qc.invalidateQueries({ queryKey: ["modules", mid, "drafts"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  }

  const list = drafts.data ?? [];
  return (
    <Card>
      <CardHeader title="3. Generate from a module" description="AI (or template) drafts from an approved learning/work module. Drafts are never used until approved." />
      <fieldset disabled={locked} className="space-y-3 p-5">
        {modules.isLoading ? <Loading /> : modules.error ? <ErrorBox error={modules.error} /> : !modules.data?.length ? (
          <p className="text-sm text-slate-500">No active modules yet.</p>
        ) : (
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Module">
              <Select className="w-72" value={mid} onChange={(e) => setMid(e.target.value)}>
                <option value="">Choose…</option>
                {modules.data.map((m) => <option key={m.id} value={m.id}>{m.name}{m.owner ? ` · ${m.owner}` : ""}</option>)}
              </Select>
            </Field>
            <Field label="Questions"><Input className="w-24" type="number" min={1} max={50} value={count} onChange={(e) => setCount(e.target.value)} /></Field>
            <Button variant="secondary" disabled={!mid} loading={busy === "gen"} onClick={generate}><Sparkles className="h-4 w-4" /> Generate drafts</Button>
          </div>
        )}
        {mid && (drafts.isLoading ? <Loading /> : drafts.error ? <ErrorBox error={drafts.error} /> : !list.length ? (
          <p className="text-xs text-slate-500">No drafts waiting for this module.</p>
        ) : (
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm text-slate-700">{list.length} draft(s) to review</span>
              {canApprove && <Button size="sm" variant="secondary" loading={busy === `a${list.map((d) => d.id).join(",")}`} onClick={() => approve(list.map((d) => d.id), true)}>Approve all{fixed ? " and add" : ""}</Button>}
            </div>
            <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
              {list.map((d) => (
                <li key={d.id} className="px-3 py-2">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-sm text-slate-800">{d.title}</div>
                      <ul className="mt-1 space-y-0.5 text-xs text-slate-600">
                        {(d.options ?? []).map((o: any) => <li key={o.id} className={o.is_correct ? "font-semibold text-emerald-700" : ""}>{o.is_correct ? "✓ " : "· "}{o.text}</li>)}
                      </ul>
                      <div className="mt-1 flex gap-1.5 text-[11px] text-slate-500"><span>#{d.id}</span><Badge tone={DIFF_TONE[d.difficulty]}>{d.difficulty}</Badge><Origin label="AI draft" /></div>
                    </div>
                    <div className="flex shrink-0 gap-1">
                      {canApprove && <Button size="sm" variant="secondary" loading={busy === `a${d.id}`} onClick={() => approve([d.id], true)}>Approve{fixed ? " and add" : ""}</Button>}
                      {canApprove && <Button size="sm" variant="ghost" loading={busy === `d${d.id}`} onClick={() => discard(d.id)}>Discard</Button>}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <p className="mt-1 text-xs text-slate-500">To change a draft’s wording or answers, edit it in the question bank before approving.</p>
          </div>
        ))}
      </fieldset>
    </Card>
  );
}
