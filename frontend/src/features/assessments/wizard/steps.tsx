/** The nine Assessment Studio steps. Each edits the draft; the page saves it (POST/PUT /assessments). */
import { ExamTopics } from "@/features/expertise/Expertise";
import { useQueries, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Lock, Plus, Search, Trash2 } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";
import {
  Badge, Button, Card, CardHeader, Checkbox, ChoiceCard, ChoiceGroup, ConfirmButton, EmptyState, ErrorBox, Field, Input, Loading, MoreOptions, SearchField, Select, StatusBadge, TBody, Td,
  Textarea, Th, THead, Table,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useDesignations, useEmployeeOptions, useQuestionCategories, useSkills } from "@/hooks/useApi";
import { cn, getOrgTimezone, titleCase } from "@/utils";
import { Chips, DIFFICULTIES, DIFF_TONE, KINDS, MultiPicker, PROCTOR_EVENTS, QTYPES, TabSwitchRuleField, qtypeLabel, toggle } from "@/components/shared/assessment";
import { HybridBuilder } from "@/features/assessments/HybridBuilder";
import { ScheduleDialog, describePublication, describeSchedule, fmtWindow, timezones } from "@/features/assessments/ScheduleEditor";
import { AiGeneratePanel, DraftReview } from "./AiGenerator";
import { blueprintTotal, difficultyMix, type Draft, type QuestionSource, type Settings, type Targets } from "./model";

export type StepProps = {
  d: Draft;
  set: (patch: Partial<Draft>) => void;
  setS: (patch: Settings) => void;
};

const KIND_HELP: Record<string, string> = {
  daily: "Short recurring check, usually every working day.", weekly: "Recurring weekly assessment.", monthly: "Recurring monthly assessment.",
  technical: "Technical knowledge test.", onboarding: "For new joiners.", skill: "Measures one or more skills.", training: "Checks a training outcome.",
  one_time: "A single session.", custom: "Any other purpose.", department: "For a whole department.", individual: "For named individuals.",
};

export function Section({ title, description, children, actions }: { title: string; description?: ReactNode; children: ReactNode; actions?: ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} description={description} actions={actions} />
      <div className="space-y-4 p-5">{children}</div>
    </Card>
  );
}

// ======================================================================== 1. basics

export function BasicsStep({ d, set }: StepProps) {
  const depts = useDepartments();
  const [nameErr, setNameErr] = useState<string>();
  return (
    <Section title="Basic details" description="Name the assessment and choose what kind it is. You can change these until you publish.">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Field label="Name" className="md:col-span-2" error={nameErr}><Input id="studio-name" value={d.name} maxLength={200} placeholder="e.g. Linux fundamentals – weekly check"
          onChange={(e) => { set({ name: e.target.value }); if (nameErr && e.target.value.trim()) setNameErr(undefined); }}
          onBlur={() => setNameErr(d.name.trim() ? undefined : "Give the assessment a name")} /></Field>
        <SearchField label="Owning department" hint="For organisation only; who takes it is chosen in the next step."
          options={(depts.data ?? []).map((x) => ({ value: x.id, label: x.name }))} value={d.department_id ?? null} onChange={(v) => set({ department_id: v })} />
      </div>
      <div>
        <div className="label" id="studio-kind-label">Assessment type</div>
        <ChoiceGroup labelledBy="studio-kind-label" className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {KINDS.map((k) => (
            <ChoiceCard key={k} selected={d.kind === k} onClick={() => set({ kind: k })} title={k === "one_time" ? "One-time" : titleCase(k)}>{KIND_HELP[k]}</ChoiceCard>
          ))}
        </ChoiceGroup>
      </div>
      <MoreOptions label="Description" open={!!d.description || undefined}>
        <Field label="Description" hint="Shown to employees before they start."><Textarea value={d.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      </MoreOptions>
    </Section>
  );
}

// ======================================================================== 2. audience

export function AudienceStep({ d, set }: StepProps) {
  const depts = useDepartments();
  const desigs = useDesignations();
  const emps = useEmployeeOptions();
  const setT = (patch: Partial<Targets>) => set({ targets: { ...d.targets, ...patch } });
  return (
    <Section title="Who takes this assessment"
      description="Everyone matching a department, a designation, or listed individually is assigned to each new session. When both departments and designations are chosen, the designation must be within those departments.">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Field label="Departments">
          <MultiPicker loading={depts.isLoading} error={depts.error} items={depts.data} value={d.targets.department_ids} onChange={(v) => setT({ department_ids: v })} getLabel={(x: any) => x.name} placeholder="Search departments…" />
        </Field>
        <Field label="Designations">
          <MultiPicker loading={desigs.isLoading} error={desigs.error} items={desigs.data} value={d.targets.designation_ids} onChange={(v) => setT({ designation_ids: v })} getLabel={(x: any) => x.name} placeholder="Search designations…" />
        </Field>
        <Field label="Individual employees">
          <MultiPicker loading={emps.isLoading} error={emps.error} items={emps.data} value={d.targets.user_ids} onChange={(v) => setT({ user_ids: v })} getLabel={(u) => u.full_name} getSub={(u) => u.email} placeholder="Search employees…" />
        </Field>
      </div>
      <ExamTopics topics={d.topics ?? []} onTopics={(topics) => set({ topics })} userIds={d.targets.user_ids} onUserIds={(user_ids) => setT({ user_ids })} />
      <p className="text-xs text-slate-500">The exact number of eligible employees is shown when you validate (step 5).</p>
    </Section>
  );
}

// ======================================================================== 3. skills & modules

function SkillPoolCount({ skillId }: { skillId: number }) {
  const q = useQuery({ queryKey: ["questions", "count", "skill", skillId], queryFn: () => get<{ total: number }>(`/questions${qs({ skill_id: skillId, status: "active", page_size: 1 })}`) });
  return <span className="text-xs text-slate-500">{q.data ? `${q.data.total} active question(s)` : "…"}</span>;
}

function ModuleQuestions({ moduleId, onUse }: { moduleId: number; onUse: (ids: number[]) => void }) {
  const q = useQuery({ queryKey: ["questions", "module", moduleId], queryFn: () => get<{ items: any[]; total: number }>(`/questions${qs({ module_id: moduleId, status: "active", page_size: 200 })}`) });
  if (!q.data) return <span className="text-xs text-slate-500">…</span>;
  return (
    <span className="flex items-center gap-2">
      <span className="text-xs text-slate-500">{q.data.total} active question(s)</span>
      {q.data.items.length > 0 && <Button size="sm" variant="secondary" onClick={() => onUse(q.data!.items.map((x) => x.id))}>Use as fixed questions</Button>}
    </span>
  );
}

export function SkillsStep({ d, set, setS }: StepProps) {
  const skills = useSkills();
  const modules = useQuery({ queryKey: ["modules", "active-options"], queryFn: () => get<any[]>(`/modules${qs({ status: "active" })}`) });
  const skillName = (id: number) => skills.data?.find((s) => s.id === id)?.name ?? `Skill #${id}`;
  const modName = (id: number) => modules.data?.find((m) => m.id === id)?.name ?? `Module #${id}`;
  const seedRules = () => {
    const existing = new Set((d.settings.blueprint ?? []).map((r: any) => r.skill_id));
    const add = d.focus_skill_ids.filter((id) => !existing.has(id)).map((id) => ({ category_id: null, skill_id: id, difficulty: null, count: 5 }));
    setS({ blueprint: [...(d.settings.blueprint ?? []), ...add] });
    set({ question_mode: "blueprint" });
    toast.success(add.length ? `${add.length} blueprint rule(s) added; adjust counts in the Questions step` : "Every focus skill already has a rule");
  };
  const useModule = (ids: number[]) => {
    setS({ question_ids: [...new Set([...(d.settings.question_ids ?? []), ...ids])] });
    set({ question_mode: "fixed" });
    toast.success(`${ids.length} question(s) added to the fixed list`);
  };
  return (
    <div className="space-y-4">
      <Section title="Skills to assess" description="The skills this assessment measures. Use them to build blueprint rules that draw random questions per skill.">
        <MultiPicker loading={skills.isLoading} error={skills.error} items={skills.data} value={d.focus_skill_ids} onChange={(v) => set({ focus_skill_ids: v })} getLabel={(s: any) => s.name} placeholder="Search skills…" emptyText="No skills defined yet" />
        {d.focus_skill_ids.length > 0 && (
          <>
            <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
              {d.focus_skill_ids.map((id) => (
                <li key={id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm"><span>{skillName(id)}</span><SkillPoolCount skillId={id} /></li>
              ))}
            </ul>
            <Button size="sm" variant="secondary" onClick={seedRules}><Plus className="h-3.5 w-3.5" /> Create a blueprint rule per skill</Button>
          </>
        )}
      </Section>
      <Section title="Learning modules" description="Modules whose approved questions this assessment should use. You can add them as a fixed list, or use own-module papers (step 5) so each person is asked about their own modules.">
        {modules.error ? <ErrorBox error={modules.error} /> : (
          <MultiPicker loading={modules.isLoading} error={modules.error} items={modules.data} value={d.module_ids} onChange={(v) => set({ module_ids: v })} getLabel={(m: any) => m.name} placeholder="Search learning modules…" emptyText="No active learning modules" />
        )}
        {d.module_ids.length > 0 && (
          <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
            {d.module_ids.map((id) => (
              <li key={id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"><span>{modName(id)}</span><ModuleQuestions moduleId={id} onUse={useModule} /></li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}

// ======================================================================== 4. questions

function useQuestionDetails(ids: number[]) {
  return useQueries({ queries: ids.map((id) => ({ queryKey: ["questions", "one", id], queryFn: () => get<any>(`/questions/${id}`), staleTime: 60_000 })) });
}

function SelectedQuestions({ ids, onChange }: { ids: number[]; onChange: (ids: number[]) => void }) {
  const rows = useQuestionDetails(ids);
  const marks = rows.reduce((s, r) => s + (r.data?.marks ?? 0), 0);
  return (
    <div>
      <div className="label">Selected ({ids.length} question{ids.length === 1 ? "" : "s"} · {marks} marks)</div>
      {!ids.length ? (
        <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">No questions yet. Add them from the sources below.</div>
      ) : (
        <ol className="max-h-80 overflow-y-auto rounded-md border border-slate-200">
          {ids.map((id, i) => {
            const q = rows[i]?.data;
            const inactive = q && q.status !== "active";
            return (
              <li key={id} className={cn("flex items-start justify-between gap-2 border-b border-slate-100 px-3 py-2 last:border-0", inactive && "bg-red-50/60")}>
                <div className="min-w-0 text-sm">
                  <span className="mr-1 text-xs text-slate-400">{i + 1}.</span>
                  {q ? q.title : rows[i]?.isError ? <span className="text-red-600">Question #{id} not found</span> : <span className="text-slate-400">Loading #{id}…</span>}
                  {q && <span className="ml-2 inline-flex gap-1 align-middle"><Badge tone={DIFF_TONE[q.difficulty]}>{q.difficulty}</Badge><span className="text-[11px] text-slate-500">{q.marks} mk</span></span>}
                  {inactive && <div className="text-xs text-red-700">This question is {q.status}; remove it or validation will fail.</div>}
                </div>
                <Button size="icon" variant="ghost" aria-label={`Remove question ${id}`} onClick={() => onChange(ids.filter((x) => x !== id))}><Trash2 className="h-4 w-4" /></Button>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function BankSearch({ ids, onAdd, skillIds }: { ids: number[]; onAdd: (ids: number[]) => void; skillIds: number[] }) {
  const [q, setQ] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [skill, setSkill] = useState(skillIds.length === 1 ? String(skillIds[0]) : "");
  const skills = useSkills();
  const search = useQuery({
    queryKey: ["questions", "studio", q, difficulty, skill],
    queryFn: () => get<{ items: any[]; total: number }>(`/questions${qs({ q, difficulty, skill_id: skill, status: "active", page_size: 20 })}`),
  });
  const items = search.data?.items ?? [];
  const addable = items.filter((x) => !ids.includes(x.id)).map((x) => x.id);
  return (
    <Card>
      <CardHeader title="Question bank" description="Active, approved questions." actions={addable.length > 1 && <Button size="sm" variant="secondary" onClick={() => onAdd(addable)}>Add all {addable.length} shown</Button>} />
      <div className="space-y-2 p-5">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_10rem_8rem]">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <Input className="pl-8" placeholder="Search the bank…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search questions" />
          </div>
          <Select value={skill} onChange={(e) => setSkill(e.target.value)} aria-label="Skill">
            <option value="">Any skill</option>{(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
            <option value="">Any difficulty</option>{DIFFICULTIES.map((x) => <option key={x} value={x}>{x}</option>)}
          </Select>
        </div>
        {search.isLoading ? <Loading /> : search.error ? <ErrorBox error={search.error} /> : !items.length ? (
          <p className="py-4 text-center text-xs text-slate-500">No active questions match.</p>
        ) : (
          <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200">
            {items.map((x) => {
              const added = ids.includes(x.id);
              return (
                <li key={x.id} className="flex items-start justify-between gap-2 px-3 py-2">
                  <div className="min-w-0">
                    <div className="line-clamp-2 text-sm text-slate-800">{x.title}</div>
                    <div className="mt-0.5 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
                      <span>#{x.id}</span><span>{qtypeLabel(x.qtype)}</span><Badge tone={DIFF_TONE[x.difficulty]}>{x.difficulty}</Badge><span>{x.marks} mk</span>
                    </div>
                  </div>
                  <Button size="sm" variant={added ? "ghost" : "secondary"} disabled={added} onClick={() => onAdd([x.id])}>{added ? "Added" : "Add"}</Button>
                </li>
              );
            })}
          </ul>
        )}
        {search.data && search.data.total > 20 && <p className="text-xs text-slate-500">Showing 20 of {search.data.total}. Refine the search to find more.</p>}
      </div>
    </Card>
  );
}

type Opt = { text: string; is_correct: boolean };
function ManualQuestion({ onAdd, skillIds }: { onAdd: (ids: number[]) => void; skillIds: number[] }) {
  const skills = useSkills();
  const blank = () => ({ qtype: "single", title: "", scenario: "", difficulty: "medium", marks: "1", negative: "0", skill_id: skillIds[0] ? String(skillIds[0]) : "", explanation: "",
    options: [{ text: "", is_correct: true }, { text: "", is_correct: false }, { text: "", is_correct: false }, { text: "", is_correct: false }] as Opt[] });
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tf = f.qtype === "true_false";
  const opts = tf ? [{ text: "True", is_correct: f.options[0]?.is_correct ?? true }, { text: "False", is_correct: !(f.options[0]?.is_correct ?? true) }] : f.options;
  const setOpt = (i: number, patch: Partial<Opt>) => setF((p) => ({
    ...p, options: p.options.map((o, j) => (j === i ? { ...o, ...patch } : p.qtype === "multiple" || patch.is_correct === undefined ? o : { ...o, is_correct: false })),
  }));
  function check(): string | null {
    if (!f.title.trim()) return "Write the question";
    const filled = opts.filter((o) => o.text.trim());
    if (filled.length < 2) return "Give at least two options";
    if (!filled.some((o) => o.is_correct)) return "Mark the correct option";
    if (!(Number(f.marks) > 0)) return "Marks must be more than 0";
    if ((f.qtype === "scenario" || f.qtype === "situation") && !f.scenario.trim()) return "Scenario questions need the scenario text";
    return null;
  }
  async function create() {
    const e = check();
    setError(e);
    if (e) return;
    setBusy(true);
    try {
      const q = await post<any>("/questions", {
        qtype: f.qtype, title: f.title.trim(), scenario: f.scenario.trim() || null, difficulty: f.difficulty, marks: Number(f.marks),
        negative_marks: Number(f.negative || 0), skill_id: f.skill_id ? Number(f.skill_id) : null, explanation: f.explanation.trim() || null,
        options: opts.filter((o) => o.text.trim()).map((o) => ({ text: o.text.trim(), is_correct: o.is_correct })),
      });
      onAdd([q.id]);
      toast.success(`Question #${q.id} created`);
      setF(blank());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <CardHeader title="Write a question" description="Saved to the question bank and added to this assessment." />
      <div className="space-y-3 p-5">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Field label="Type">
            <Select value={f.qtype} onChange={(e) => setF((p) => ({ ...p, qtype: e.target.value }))}>{QTYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
          </Field>
          <Field label="Difficulty">
            <Select value={f.difficulty} onChange={(e) => setF((p) => ({ ...p, difficulty: e.target.value }))}>{DIFFICULTIES.map((x) => <option key={x} value={x}>{x}</option>)}</Select>
          </Field>
          <Field label="Marks"><Input type="number" min={0.25} step={0.25} value={f.marks} onChange={(e) => setF((p) => ({ ...p, marks: e.target.value }))} /></Field>
          <Field label="Negative marks"><Input type="number" min={0} step={0.25} value={f.negative} onChange={(e) => setF((p) => ({ ...p, negative: e.target.value }))} /></Field>
          <Field label="Skill">
            <Select value={f.skill_id} onChange={(e) => setF((p) => ({ ...p, skill_id: e.target.value }))}>
              <option value="">None</option>{(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
        </div>
        {(f.qtype === "scenario" || f.qtype === "situation") && (
          <Field label="Scenario"><Textarea value={f.scenario} onChange={(e) => setF((p) => ({ ...p, scenario: e.target.value }))} /></Field>
        )}
        <Field label="Question"><Textarea value={f.title} onChange={(e) => setF((p) => ({ ...p, title: e.target.value }))} /></Field>
        <fieldset className="space-y-2">
          <legend className="label">Options ({f.qtype === "multiple" ? "tick every correct option" : "choose the correct option"})</legend>
          {opts.map((o, i) => (
            <div key={i} className="flex items-center gap-2">
              <input type={f.qtype === "multiple" ? "checkbox" : "radio"} name="studio-correct" className="h-4 w-4 accent-accent-500" checked={o.is_correct}
                aria-label={`Option ${i + 1} is correct`}
                onChange={(e) => tf ? setF((p) => ({ ...p, options: [{ ...p.options[0], is_correct: i === 0 }, ...p.options.slice(1)] })) : setOpt(i, { is_correct: e.target.checked })} />
              {tf ? <span className="text-sm">{o.text}</span>
                : <Input value={o.text} onChange={(e) => setOpt(i, { text: e.target.value })} placeholder={`Option ${String.fromCharCode(65 + i)}`} aria-label={`Option ${i + 1} text`} />}
            </div>
          ))}
        </fieldset>
        <Field label="Explanation (optional, shown with results)"><Input value={f.explanation} onChange={(e) => setF((p) => ({ ...p, explanation: e.target.value }))} /></Field>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <Button onClick={create} loading={busy}><Plus className="h-4 w-4" /> Create and add</Button>
      </div>
    </Card>
  );
}

function BlueprintRules({ rules, onChange }: { rules: any[]; onChange: (r: any[]) => void }) {
  const cats = useQuestionCategories();
  const skills = useSkills();
  const upd = (i: number, patch: any) => onChange(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div>
      {!rules.length ? (
        <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">No rules yet. Add one, or create them from the skills chosen in step 3.</div>
      ) : (
        <Table className="rounded-md border border-slate-200">
          <THead><Th>Source</Th><Th>Category</Th><Th>Skill</Th><Th>Difficulty</Th><Th>Count</Th><Th><span className="sr-only">Remove</span></Th></THead>
          <TBody>
            {rules.map((r, i) => {
              const own = r.scope === "own_modules";
              return (
                <tr key={i}>
                  <Td className="min-w-[9rem]">
                    <Select value={own ? "own_modules" : "bank"} aria-label={`Rule ${i + 1} source`}
                      onChange={(e) => upd(i, e.target.value === "own_modules" ? { scope: "own_modules", category_id: null, skill_id: null } : { scope: undefined })}>
                      <option value="bank">Question bank</option><option value="own_modules">Own modules</option>
                    </Select>
                  </Td>
                  <Td className="min-w-[9rem]">
                    <Select value={r.category_id ?? ""} disabled={own} aria-label={`Rule ${i + 1} category`} onChange={(e) => upd(i, { category_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">Any category</option>
                      {(cats.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.parent_id ? `— ${c.name}` : c.name}</option>)}
                    </Select>
                  </Td>
                  <Td className="min-w-[9rem]">
                    <Select value={r.skill_id ?? ""} disabled={own} aria-label={`Rule ${i + 1} skill`} onChange={(e) => upd(i, { skill_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">Any skill</option>
                      {(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </Select>
                  </Td>
                  <Td className="min-w-[7rem]">
                    <Select value={r.difficulty ?? ""} aria-label={`Rule ${i + 1} difficulty`} onChange={(e) => upd(i, { difficulty: e.target.value || null })}>
                      <option value="">Any</option>{DIFFICULTIES.map((x) => <option key={x} value={x}>{x}</option>)}
                    </Select>
                  </Td>
                  <Td className="w-24"><Input type="number" min={1} value={r.count ?? ""} aria-label={`Rule ${i + 1} count`} onChange={(e) => upd(i, { count: e.target.value === "" ? "" : Number(e.target.value) })} /></Td>
                  <Td className="w-12"><Button size="icon" variant="ghost" aria-label={`Remove rule ${i + 1}`} onClick={() => onChange(rules.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button></Td>
                </tr>
              );
            })}
          </TBody>
        </Table>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <Button size="sm" variant="secondary" onClick={() => onChange([...rules, { category_id: null, skill_id: null, difficulty: null, count: 5 }])}><Plus className="h-3.5 w-3.5" /> Add rule</Button>
        <span className="text-sm text-slate-600">{blueprintTotal(rules)} question(s) per attempt</span>
      </div>
      <p className="mt-2 text-xs text-slate-500">Each attempt draws random active questions per rule, without repeats across rules. “Own modules” rules draw from each person’s own learning modules and need unique papers.</p>
    </div>
  );
}

const SOURCES: { key: QuestionSource; title: string; text: string }[] = [
  { key: "bank", title: "Question bank", text: "Pick approved questions from the bank." },
  { key: "manual", title: "Write manually", text: "Write new questions; they are saved to the bank." },
  { key: "ai", title: "AI generated", text: "Generate questions for a skill or module and review them." },
  { key: "hybrid", title: "Hybrid", text: "Bank, manual and module-generated questions together." },
];

export function QuestionsStep({ d, set, setS }: StepProps) {
  const { can } = useAuth();
  const fixed = d.question_mode === "fixed";
  const ids: number[] = d.settings.question_ids ?? [];
  const add = (more: number[]) => {
    if (fixed) setS({ question_ids: [...new Set([...ids, ...more])] });
    else toast.success("Saved to the bank: active questions matching a rule join this assessment’s pool");
  };
  return (
    <div className="space-y-4">
      <Section title="How questions are chosen">
        <ChoiceGroup label="How questions are chosen" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <ChoiceCard selected={fixed} onClick={() => set({ question_mode: "fixed" })} title="Fixed list">Everyone answers the same questions (the order can still be shuffled).</ChoiceCard>
          <ChoiceCard selected={!fixed} onClick={() => set({ question_mode: "blueprint" })} title="Blueprint (random per attempt)">Rules by skill, category and difficulty; needed for unique papers.</ChoiceCard>
        </ChoiceGroup>
        {fixed && (d.settings.blueprint?.length ?? 0) > 0 && <p className="text-xs text-amber-700">Saving with a fixed list clears the blueprint rules.</p>}
        {!fixed && ids.length > 0 && <p className="text-xs text-amber-700">Saving with a blueprint clears the fixed list ({ids.length} question(s)).</p>}
        {fixed ? <SelectedQuestions ids={ids} onChange={(v) => setS({ question_ids: v })} />
          : <BlueprintRules rules={d.settings.blueprint ?? []} onChange={(r) => setS({ blueprint: r })} />}
      </Section>
      <Section title={fixed ? "Add questions from" : "Grow the question pool from"}>
        <ChoiceGroup label="Question source" className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          {SOURCES.map((s) => (
            <ChoiceCard key={s.key} selected={d.question_source === s.key} onClick={() => set({ question_source: s.key })} title={s.title}>{s.text}</ChoiceCard>
          ))}
        </ChoiceGroup>
      </Section>
      {d.question_source === "bank" && <BankSearch ids={ids} onAdd={add} skillIds={d.focus_skill_ids} />}
      {d.question_source === "manual" && (can("questions.manage")
        ? <ManualQuestion onAdd={add} skillIds={d.focus_skill_ids} />
        : <Card><EmptyState icon={<Lock />} title="Writing questions needs question-bank permission" description="Choose questions from the bank or ask a question-bank manager." /></Card>)}
      {d.question_source === "ai" && (
        <div className="space-y-4">
          <AiGeneratePanel defaultSkillIds={d.focus_skill_ids} onAdd={fixed ? add : undefined} />
          {can("questions.manage") && <DraftReview onAdd={fixed ? add : undefined} />}
        </div>
      )}
      {d.question_source === "hybrid" && <HybridBuilder settings={d.settings} source={d.question_mode} locked={false} onAdd={add} />}
    </div>
  );
}

// ======================================================================== 5. allocation & validation

export type ValidationResult = {
  ok: boolean; message?: string | null; question_count?: number; eligible_employees?: number;
  capacity?: { ok: boolean; employees: number; per_paper: number; required: number; eligible: number; attempts_reserved: number;
    rows: { label: string; need: number; have: number }[]; suggestions: string[]; max_employees?: number };
  error?: string;
};

export function AllocationStep({ d, set, setS, validation, validating, onValidate, stale }: StepProps & {
  validation: ValidationResult | null; validating: boolean; onValidate: () => void; stale: boolean;
}) {
  const s = d.settings;
  const unique = s.paper_mode === "unique";
  const cap = validation?.capacity;
  return (
    <div className="space-y-4">
      <Section title="Paper mode">
        <ChoiceGroup label="Paper mode" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <ChoiceCard selected={!unique} onClick={() => setS({ paper_mode: "shared" })} title="Questions may be shared (default)">Everyone draws from the same questions; two people may see the same question.</ChoiceCard>
          <ChoiceCard selected={unique} onClick={() => { setS({ paper_mode: "unique" }); if (d.question_mode !== "blueprint") set({ question_mode: "blueprint" }); }} title="Strict: no shared questions">
            Each person in a session gets questions nobody else sees. Needs a blueprint and a large enough pool; papers are allocated automatically.
          </ChoiceCard>
        </ChoiceGroup>
        {unique && (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label="Skip questions used in the last … days" hint="0 = no look-back. Larger values need a bigger pool.">
              <Input type="number" min={0} max={3650} value={s.lookback_days ?? 0} onChange={(e) => setS({ lookback_days: e.target.value })} />
            </Field>
            <div className="md:pt-6"><Checkbox label="Keep retakes disjoint too (reserve a fresh paper per attempt)" checked={s.retakes_disjoint ?? true} onChange={(v) => setS({ retakes_disjoint: v })} /></div>
          </div>
        )}
        {unique && d.question_mode !== "blueprint" && <p className="text-xs text-red-600">Unique papers need a blueprint. Switch to a blueprint in the Questions step.</p>}
      </Section>
      <Section title="Validate the question pool"
        description="Saves the draft, then checks that every rule can be filled, how many employees are eligible and, for unique papers, whether the pool can give everyone a disjoint paper."
        actions={<Button onClick={onValidate} loading={validating}>Save and validate</Button>}>
        {!validation ? <p className="text-sm text-slate-500">Not validated yet.</p> : (
          <div className="space-y-3">
            {stale && <p className="text-xs text-amber-700">The draft changed since this check. Validate again before publishing.</p>}
            {validation.ok ? (
              <div className="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <span>Ready: {validation.question_count} question(s) per attempt for {validation.eligible_employees} eligible employee(s).
                  {validation.eligible_employees === 0 && <b> Nobody matches the audience yet.</b>}</span>
              </div>
            ) : (
              <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><span>{validation.message ?? validation.error ?? "Validation failed"}</span>
              </div>
            )}
            {cap && (
              <>
                <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  <Fact label="Employees" value={cap.employees} /><Fact label="Questions per paper" value={cap.per_paper} />
                  <Fact label="Questions required" value={cap.required} /><Fact label="Eligible in pool" value={cap.eligible} bad={cap.eligible < cap.required} />
                </div>
                {cap.rows?.length > 0 && (
                  <Table className="rounded-md border border-slate-200">
                    <THead><Th>Rule</Th><Th className="text-right">Needed</Th><Th className="text-right">Available</Th><Th className="text-right">Shortage</Th></THead>
                    <TBody>
                      {cap.rows.map((r, i) => (
                        <tr key={i}>
                          <Td>{r.label}</Td><Td className="text-right tabular-nums">{r.need}</Td><Td className="text-right tabular-nums">{r.have}</Td>
                          <Td className={cn("text-right tabular-nums", r.have < r.need && "font-semibold text-red-700")}>{r.have < r.need ? r.need - r.have : "—"}</Td>
                        </tr>
                      ))}
                    </TBody>
                  </Table>
                )}
                {cap.suggestions?.length > 0 && (
                  <div><div className="label">How to fix the shortage</div>
                    <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{cap.suggestions.map((x, i) => <li key={i}>{x}</li>)}</ul>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </Section>
    </div>
  );
}

function Fact({ label, value, bad }: { label: string; value: ReactNode; bad?: boolean }) {
  return (
    <div className="rounded-md border border-slate-200 px-3 py-2">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn("text-lg font-semibold tabular-nums", bad ? "text-red-700" : "text-slate-900")}>{value ?? "—"}</div>
    </div>
  );
}

// ======================================================================== 6. scoring

export function ScoringStep({ d, setS }: StepProps) {
  const s = d.settings;
  const fixed = d.question_mode === "fixed";
  const rows = useQuestionDetails(fixed ? s.question_ids ?? [] : []);
  const mix = useMemo(() => fixed
    ? difficultyMix(rows.map((r) => ({ difficulty: r.data?.difficulty })))
    : difficultyMix((s.blueprint ?? []).map((r: any) => ({ difficulty: r.difficulty, count: Number(r.count) || 0 }))),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  [fixed, rows.map((r) => r.data?.difficulty).join(","), JSON.stringify(s.blueprint)]);
  const marks = rows.reduce((n, r) => n + (r.data?.marks ?? 0), 0);
  const count = fixed ? (s.question_ids ?? []).length : blueprintTotal(s.blueprint);
  return (
    <div className="space-y-4">
      <Section title="Questions, marks and difficulty" description={fixed ? "From the fixed list." : "Per attempt, from the blueprint rules (marks depend on the questions drawn)."}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Fact label="Questions" value={count} />
          <Fact label="Total marks" value={fixed ? marks : "Varies"} />
          <Fact label="Easy" value={mix.easy} /><Fact label="Medium" value={mix.medium} /><Fact label="Hard" value={mix.hard} />
          <Fact label="Any difficulty" value={mix.any} />
        </div>
        <p className="text-xs text-slate-500">Change the difficulty mix in the Questions step ({fixed ? "pick questions of each level" : "set a difficulty on each rule"}).</p>
      </Section>
      <Section title="Timing and scoring">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Duration (minutes)" hint="Deadline = start + duration, or the window close if earlier.">
            <Input type="number" min={1} max={600} value={s.duration_minutes ?? ""} onChange={(e) => setS({ duration_minutes: e.target.value })} />
          </Field>
          <Field label="Pass percentage"><Input type="number" min={0} max={100} value={s.pass_percentage ?? ""} onChange={(e) => setS({ pass_percentage: e.target.value })} /></Field>
          <Field label="Max attempts" hint="Per person per session; retakes can be granted later."><Input type="number" min={1} max={20} value={s.max_attempts ?? ""} onChange={(e) => setS({ max_attempts: e.target.value })} /></Field>
          <div className="sm:pt-6"><Checkbox label="Negative marking" checked={!!s.negative_marking} onChange={(v) => setS({ negative_marking: v })} /></div>
        </div>
      </Section>
      <Section title="Multiple-select scoring">
        <ChoiceGroup label="Multiple-select scoring" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <ChoiceCard selected={s.multi_select?.mode !== "partial"} onClick={() => setS({ multi_select: { ...s.multi_select, mode: "exact" } })} title="Exact match">Full marks only when exactly the correct options are selected.</ChoiceCard>
          <ChoiceCard selected={s.multi_select?.mode === "partial"} onClick={() => setS({ multi_select: { ...s.multi_select, mode: "partial" } })} title="Partial credit">Each correct option earns a share; each wrong option deducts share × penalty.</ChoiceCard>
        </ChoiceGroup>
        {s.multi_select?.mode === "partial" && (
          <Field label="Wrong-option penalty (× share)" hint="1 = a wrong pick cancels a right pick; 0 = no deduction." className="md:w-1/3">
            <Input type="number" step="0.25" min={0} value={s.multi_select?.wrong_penalty ?? 1} onChange={(e) => setS({ multi_select: { ...s.multi_select, wrong_penalty: e.target.value } })} />
          </Field>
        )}
      </Section>
      <Section title="Results">
        <Field label="When employees see their result" className="md:w-1/2">
          <Select value={s.result_policy} onChange={(e) => setS({ result_policy: e.target.value })}>
            <option value="immediate">Immediately after evaluation</option>
            <option value="after_close">After the session window closes</option>
            <option value="manual">When an admin releases them</option>
          </Select>
        </Field>
        <Checkbox label="Show correct answers and explanations with the result" checked={!!s.show_correct_answers} onChange={(v) => setS({ show_correct_answers: v })} />
      </Section>
    </div>
  );
}

// ======================================================================== 7. exam mode & proctoring

const POLICY_STEPS = ["log", "warn", "final_warn", "submit"];
const STEP_LABEL: Record<string, string> = { log: "Log only", logged: "Log only", warn: "Warn", final_warn: "Final warning", submit: "Auto-submit" };

function PolicyEditor({ policy, onChange }: { policy: Record<string, string[]>; onChange: (p: Record<string, string[]>) => void }) {
  const [adding, setAdding] = useState("");
  const events = Object.keys(policy);
  const setSteps = (ev: string, steps: string[]) => onChange({ ...policy, [ev]: steps });
  return (
    <div>
      <p className="mb-2 text-xs text-slate-500">What happens on the 1st, 2nd, 3rd… occurrence of each event; after the last step the last action repeats. Events not listed are only logged. AI-detected events never act automatically; they go to human review.</p>
      <div className="space-y-2">
        {events.map((ev) => (
          <div key={ev} className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200 px-3 py-2">
            <span className="w-full font-mono text-xs text-slate-700 sm:w-40">{ev}</span>
            {policy[ev].map((st, i) => (
              <div key={i} className="flex items-center gap-1">
                {i > 0 && <span className="text-slate-300" aria-hidden>→</span>}
                <Select className="h-8 w-36 py-1 text-xs" value={st === "logged" ? "log" : st} aria-label={`${ev} step ${i + 1}`}
                  onChange={(e) => setSteps(ev, policy[ev].map((x, j) => (j === i ? e.target.value : x)))}>
                  {POLICY_STEPS.map((p) => <option key={p} value={p}>{i + 1}. {STEP_LABEL[p]}</option>)}
                </Select>
                {policy[ev].length > 1 && <Button size="icon" variant="ghost" className="h-7 w-7" aria-label={`Remove ${ev} step ${i + 1}`} onClick={() => setSteps(ev, policy[ev].filter((_, j) => j !== i))}><Trash2 className="h-3.5 w-3.5" /></Button>}
              </div>
            ))}
            <Button size="sm" variant="ghost" disabled={policy[ev].length >= 6} onClick={() => setSteps(ev, [...policy[ev], "submit"])}><Plus className="h-3 w-3" /> Step</Button>
            <Button size="sm" variant="ghost" className="ml-auto text-red-600" onClick={() => { const { [ev]: _drop, ...rest } = policy; void _drop; onChange(rest); }}>Remove</Button>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Select className="w-64" value={adding} onChange={(e) => setAdding(e.target.value)} aria-label="Add an event type">
          <option value="">Add an event type…</option>
          {PROCTOR_EVENTS.filter((e) => !events.includes(e)).map((e) => <option key={e} value={e}>{e}</option>)}
        </Select>
        <Button variant="secondary" disabled={!adding} onClick={() => { onChange({ ...policy, [adding]: ["warn", "final_warn", "submit"] }); setAdding(""); }}>Add</Button>
      </div>
    </div>
  );
}

export function ProctoringStep({ d, set, setS }: StepProps) {
  const s = d.settings;
  const sec = s.security ?? {};
  const setSec = (patch: Settings) => setS({ security: { ...sec, ...patch } });
  const proctored = d.mode === "proctored";
  return (
    <div className="space-y-4">
      <Section title="Exam mode">
        <ChoiceGroup label="Exam mode" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <ChoiceCard selected={!proctored} onClick={() => set({ mode: "normal" })} title="Normal">Browser-only. The camera and microphone are never used; copy/paste blocking and other browser rules still apply.</ChoiceCard>
          <ChoiceCard selected={proctored} onClick={() => set({ mode: "proctored" })} title="Proctored">Camera and microphone required, with a device check and explicit consent before starting. Violations follow the policy below.</ChoiceCard>
        </ChoiceGroup>
      </Section>
      <Section title="Navigation">
        <ChoiceGroup label="Navigation" className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <ChoiceCard selected={s.navigation === "free"} onClick={() => setS({ navigation: "free" })} title="Free">Move between any questions and change answers until submitting.</ChoiceCard>
          <ChoiceCard selected={s.navigation === "sequential"} onClick={() => setS({ navigation: "sequential" })} title="Sequential">Answer in order; earlier questions can be revisited, later ones cannot be skipped to.</ChoiceCard>
          <ChoiceCard selected={s.navigation === "locked"} onClick={() => setS({ navigation: "locked" })} title="Locked">Forward only; earlier questions cannot be reopened.</ChoiceCard>
        </ChoiceGroup>
        <div className="flex flex-wrap gap-6">
          <Checkbox label="Shuffle question order" checked={!!s.shuffle_questions} onChange={(v) => setS({ shuffle_questions: v })} />
          <Checkbox label="Shuffle option order" checked={!!s.shuffle_options} onChange={(v) => setS({ shuffle_options: v })} />
        </div>
      </Section>
      {proctored && (
        <>
          <Section title="Browser restrictions">
            <div className="flex flex-wrap gap-6">
              <Checkbox label="Block copy / paste / cut" checked={!!sec.block_copy_paste} onChange={(v) => setSec({ block_copy_paste: v })} />
              <Checkbox label="Block right-click" checked={!!sec.block_right_click} onChange={(v) => setSec({ block_right_click: v })} />
              <Checkbox label="Require fullscreen" checked={!!sec.require_fullscreen} onChange={(v) => setSec({ require_fullscreen: v })} />
            </div>
          </Section>
          <Section title="Snapshots" description="A camera snapshot is taken when one of these events occurs (rate-limited). Failed captures are recorded as failed, never faked.">
            <Chips options={PROCTOR_EVENTS.map((e) => ({ value: e, label: e }))} value={sec.snapshot_events ?? []}
              onToggle={(e) => setSec({ snapshot_events: toggle(sec.snapshot_events ?? [], e) })} />
            <Field label="Minimum seconds between snapshots" className="sm:w-1/3 lg:w-1/4">
              <Input type="number" min={1} value={sec.snapshot_min_interval_seconds ?? 10} onChange={(e) => setSec({ snapshot_min_interval_seconds: e.target.value })} />
            </Field>
          </Section>
          <Section title="Tab switching"><TabSwitchRuleField sec={sec} onChange={(next) => setSec(next)} /></Section>
          <Section title="Violation policy"><PolicyEditor policy={sec.policy ?? {}} onChange={(p) => setSec({ policy: p })} /></Section>
          <Section title="Continuous recording">
            <Checkbox label="Record camera and microphone continuously during the attempt" checked={!!s.recording_enabled} onChange={(v) => setS({ recording_enabled: v })} />
            <p className="text-xs text-slate-500">Only with the candidate’s separate, explicit recording consent. Recordings are encrypted, access is audited, and they are deleted under the retention policy.</p>
          </Section>
        </>
      )}
    </div>
  );
}

// ======================================================================== 8. schedule

export function ScheduleStep({ d, set, setS, assessment, ensureSaved, onChanged }: StepProps & {
  assessment: any | null; ensureSaved: () => Promise<number | null>; onChanged: () => void;
}) {
  const tzs = useMemo(() => timezones(), []);
  const tz = d.settings.timezone || getOrgTimezone();
  const [opensAt, setOpensAt] = useState("");
  const [closesAt, setClosesAt] = useState("");
  const [publishMode, setPublishMode] = useState<"now" | "at">("at");
  const [publishAt, setPublishAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recurring, setRecurring] = useState<number | null>(null);
  const schedules: any[] = assessment?.schedules ?? [];
  const windowMinutes = opensAt && closesAt ? Math.round((Date.parse(closesAt) - Date.parse(opensAt)) / 60000) : 0;

  async function addOnce() {
    setError(null);
    if (!opensAt) return setError("Choose when the assessment opens");
    if (!closesAt) return setError("Choose when it closes");
    if (windowMinutes < 1) return setError("The closing time must be after the opening time");
    if (windowMinutes > 60 * 24 * 31) return setError("A window can be at most 31 days");
    if (publishMode === "at" && !publishAt) return setError("Choose the publication time, or publish when the session is created");
    if (publishMode === "at" && publishAt > opensAt) return setError("Publication must be on or before the opening time");
    await createSchedule({ frequency: "once", timezone: tz, rule: { once_at: opensAt, window_minutes: windowMinutes, ...(publishMode === "at" ? { publish_at: publishAt } : {}) } });
  }

  async function createSchedule(body: any) {
    setBusy(true);
    try {
      const id = await ensureSaved();
      if (!id) return;
      await post(`/assessments/${id}/schedules`, body);
      toast.success("Schedule saved. Sessions are created when you publish.");
      setOpensAt(""); setClosesAt(""); setPublishAt(""); setRecurring(null);
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <Section title="Publication and opening times"
        description="Three separate moments: when the session is published (employees can see it and are notified), when it opens (they can start), and when it closes. The server clock decides all three.">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <Field label="Opens at" hint={`Local time in ${tz}.`}><Input type="datetime-local" value={opensAt} onChange={(e) => setOpensAt(e.target.value)} /></Field>
          <Field label="Closes at" hint={windowMinutes > 0 ? `Window: ${fmtWindow(windowMinutes)}` : "Must be after opening."}><Input type="datetime-local" value={closesAt} min={opensAt || undefined} onChange={(e) => setClosesAt(e.target.value)} /></Field>
          <Field label="Published (visible to employees)">
            <Select value={publishMode} onChange={(e) => setPublishMode(e.target.value as "now" | "at")}>
              <option value="at">At a set time before opening</option>
              <option value="now">As soon as the session is created</option>
            </Select>
          </Field>
        </div>
        {publishMode === "at" && (
          <Field label="Publication time" hint="On or before the opening time. Nothing is sent to employees before this." className="md:w-1/3">
            <Input type="datetime-local" value={publishAt} max={opensAt || undefined} onChange={(e) => setPublishAt(e.target.value)} />
          </Field>
        )}
        {error && <p className="text-sm text-red-600">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={addOnce} loading={busy}><Plus className="h-4 w-4" /> Add this session</Button>
          <Button variant="secondary" onClick={() => setRecurring(Date.now())}>Repeat on a schedule…</Button>
        </div>
      </Section>
      <Section title="Schedules" description={d.id ? "Sessions are generated from the published version, up to three weeks ahead." : "Saved with the draft when you add the first one."}>
        {!schedules.length ? <p className="text-sm text-slate-500">No schedules yet.</p> : (
          <Table className="rounded-md border border-slate-200">
            <THead><Th>Recurrence</Th><Th>Publication</Th><Th>Time zone</Th><Th>Status</Th><Th><span className="sr-only">Actions</span></Th></THead>
            <TBody>
              {schedules.map((x) => (
                <tr key={x.id}>
                  <Td><div className="font-medium text-slate-800">{titleCase(x.frequency)}</div><div className="text-xs text-slate-500">{describeSchedule(x.frequency, x.rule ?? {})}</div></Td>
                  <Td className="text-xs">{describePublication(x.frequency, x.rule ?? {})}</Td>
                  <Td className="text-xs">{x.timezone}</Td>
                  <Td><StatusBadge status={x.is_active ? "active" : "inactive"} /></Td>
                  <Td className="text-right">
                    {x.is_active && <ConfirmButton variant="ghost" title="Deactivate schedule" confirmLabel="Deactivate"
                      message="No more sessions are generated and future sessions that have not started are cancelled."
                      onConfirm={async () => { try { await post(`/schedules/${x.id}/deactivate`); toast.success("Schedule deactivated"); onChanged(); } catch (e) { toast.error((e as Error).message); } }}>Deactivate</ConfirmButton>}
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Section>
      <Section title="Reminders and time zone">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Field label="Reminder e-mails (minutes before opening)" hint="Comma separated, e.g. 1440, 60, 15.">
            <Input value={d.reminders_text} onChange={(e) => set({ reminders_text: e.target.value })} />
          </Field>
          <Field label="Time zone" hint={`Used for e-mails and new schedules. Organisation default: ${getOrgTimezone()}.`}>
            <Input list="studio-tz" value={d.settings.timezone ?? ""} placeholder={getOrgTimezone()} onChange={(e) => setS({ timezone: e.target.value })} />
            <datalist id="studio-tz">{tzs.map((t) => <option key={t} value={t} />)}</datalist>
          </Field>
        </div>
      </Section>
      {recurring && (
        <ScheduleDialog key={recurring} open onOpenChange={(o) => !o && setRecurring(null)} schedule={null} defaultTz={tz} busy={busy}
          onSave={(body) => createSchedule(body)} />
      )}
    </div>
  );
}

