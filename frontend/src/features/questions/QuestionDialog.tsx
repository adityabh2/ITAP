/** The form to write or change one question, used by the question bank and while creating an examination. */
import { AlertTriangle, Plus, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button, Dialog, DialogClose, Field, Input, MoreOptions, SearchField, Select, Textarea } from "@/components/ui";
import { ApiError, post, put } from "@/services/api-client";
import { useQuestionCategories, useSkills } from "@/hooks/useApi";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { DIFFICULTIES, QTYPES } from "@/components/shared/assessment";

type Opt = { text: string; is_correct: boolean };
type QForm = {
  qtype: string; title: string; description: string; scenario: string; category_id: string; subcategory_id: string; skill_id: string;
  difficulty: string; marks: string; negative_marks: string; explanation: string; image_url: string; tags: string; options: Opt[];
};

const emptyForm = (): QForm => ({
  qtype: "single", title: "", description: "", scenario: "", category_id: "", subcategory_id: "", skill_id: "", difficulty: "medium",
  marks: "1", negative_marks: "0", explanation: "", image_url: "", tags: "",
  options: [{ text: "", is_correct: true }, { text: "", is_correct: false }, { text: "", is_correct: false }, { text: "", is_correct: false }],
});

const TF_OPTIONS = (correctTrue = true): Opt[] => [{ text: "True", is_correct: correctTrue }, { text: "False", is_correct: !correctTrue }];

function toForm(q: any): QForm {
  return {
    qtype: q.qtype, title: q.title ?? "", description: q.description ?? "", scenario: q.scenario ?? "",
    category_id: q.category_id ? String(q.category_id) : "", subcategory_id: q.subcategory_id ? String(q.subcategory_id) : "",
    skill_id: q.skill_id ? String(q.skill_id) : "", difficulty: q.difficulty ?? "medium", marks: String(q.marks ?? 1),
    negative_marks: String(q.negative_marks ?? 0), explanation: q.explanation ?? "", image_url: q.image_url ?? "",
    tags: (q.tags ?? []).join(", "), options: (q.options ?? []).map((o: any) => ({ text: o.text, is_correct: !!o.is_correct })),
  };
}

export const numOrNull = (s: string) => (s ? Number(s) : null);

// ======================================================================== question dialog

/** `onSaved` is told about each question that was written, and offers to write another one straight away. */
export function QuestionDialog({ open, onOpenChange, question, skillId, onSaved }: {
  open: boolean; onOpenChange: (o: boolean) => void; question: any | null; skillId?: number; onSaved?: (q: { id: number; skill_id: number | null }) => void;
}) {
  const qc = useQueryClient();
  const cats = useQuestionCategories();
  const skills = useSkills();
  const [f, setF] = useState<QForm>(() => (question ? toForm(question) : { ...emptyForm(), skill_id: skillId ? String(skillId) : "" }));
  const [base, setBase] = useState(f);
  const [done, setDone] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [dup, setDup] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof QForm>(k: K, v: QForm[K]) => setF((p) => ({ ...p, [k]: v }));

  const top = (cats.data ?? []).filter((c) => !c.parent_id);
  const subs = (cats.data ?? []).filter((c) => c.parent_id && String(c.parent_id) === f.category_id);
  const single = f.qtype !== "multiple";

  function changeType(t: string) {
    setF((p) => {
      let options = p.options;
      if (t === "true_false") options = TF_OPTIONS(true);
      else if (p.qtype === "true_false") options = emptyForm().options;
      else if (t !== "multiple") {
        // collapse to exactly one correct option
        const first = options.findIndex((o) => o.is_correct);
        options = options.map((o, i) => ({ ...o, is_correct: i === (first < 0 ? 0 : first) }));
      }
      return { ...p, qtype: t, options };
    });
  }

  function validate(): boolean {
    const e: Record<string, string> = {};
    if (!f.title.trim()) e.title = "Title is required";
    if ((f.qtype === "scenario" || f.qtype === "situation") && !f.scenario.trim()) e.scenario = "Scenario text is required for this type";
    const marks = Number(f.marks), neg = Number(f.negative_marks);
    if (!(marks > 0)) e.marks = "Marks must be greater than 0";
    if (!(neg >= 0)) e.negative_marks = "Cannot be negative";
    else if (neg > marks) e.negative_marks = "Cannot exceed marks";
    if (f.image_url && !/^(https?:\/\/|\/)/.test(f.image_url)) e.image_url = "Must be an http(s) URL or start with /";
    const opts = f.options.map((o) => ({ ...o, text: o.text.trim() }));
    const nCorrect = opts.filter((o) => o.is_correct).length;
    if (opts.some((o) => !o.text)) e.options = "Every option needs text (remove empty ones)";
    else if (opts.length < 2) e.options = "Provide at least two options";
    else if (opts.length > 10) e.options = "At most ten options";
    else if (new Set(opts.map((o) => o.text.toLowerCase().replace(/\s+/g, " "))).size !== opts.length) e.options = "Options must be distinct";
    else if (f.qtype === "multiple" && nCorrect < 1) e.options = "Mark at least one correct option";
    else if (f.qtype !== "multiple" && nCorrect !== 1) e.options = "Mark exactly one correct option";
    setErrors(e);
    const first = ["title", "scenario", "marks", "options", "negative_marks", "image_url"].find((k) => e[k]);
    if (first) requestAnimationFrame(() => document.getElementById(`qf-${first}`)?.focus());
    return !first;
  }

  async function save(allowDuplicate = false, another = false) {
    if (!validate()) return;
    const body = {
      qtype: f.qtype, title: f.title.trim(), description: f.description || null, scenario: f.scenario || null,
      category_id: numOrNull(f.category_id), subcategory_id: numOrNull(f.subcategory_id), skill_id: numOrNull(f.skill_id),
      difficulty: f.difficulty, marks: Number(f.marks), negative_marks: Number(f.negative_marks), explanation: f.explanation || null,
      image_url: f.image_url || null, tags: f.tags.split(/[,;]/).map((t) => t.trim()).filter(Boolean),
      options: f.options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct })), allow_duplicate: allowDuplicate,
    };
    setBusy(true);
    try {
      const res = question ? await put(`/questions/${question.id}`, body) : await post("/questions", body);
      if (question && res.id !== question.id) toast.success(`Saved as version ${res.version}. Earlier attempts keep the version they were served.`);
      else toast.success(question ? "Question updated" : onSaved ? "Question added to the examination" : "Question created");
      qc.invalidateQueries({ queryKey: ["questions"] });
      qc.invalidateQueries({ queryKey: ["question-analytics"] });
      if (onSaved) for (const k of ["exam-precheck", "skill-pool", "pool-questions", "question-picker"]) qc.invalidateQueries({ queryKey: [k] });
      onSaved?.(res);
      setDup(null);
      if (another) {  // the next one is usually about the same thing
        const next = { ...emptyForm(), skill_id: f.skill_id, difficulty: f.difficulty, marks: f.marks };
        setF(next); setBase(next); setErrors({});
        requestAnimationFrame(() => document.getElementById("qf-title")?.focus());
        return;
      }
      setDone(true);
      onOpenChange(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && /duplicate/i.test(e.message)) setDup(e.message);
      else toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const used = question && question.usage_count > 0;

  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={question ? `Edit question #${question.id} (v${question.version})` : "New question"}
      dirty={!done && isDirty(base, f)}
      description={used ? undefined : "Choose the type, write the question and mark the correct answer."}
      footer={<>
        <DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose>
        {onSaved && !question && <Button variant="secondary" disabled={busy} onClick={() => save(false, true)}>Save and write another</Button>}
        <Button loading={busy} onClick={() => save(false)}>{used ? "Save as new version" : "Save"}</Button>
      </>}>
      <div className="space-y-4">
        {used && (
          <div className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
            This question has been served in {question.usage_count} attempt(s). Saving creates version {question.version + 1} and
            supersedes this one. Historical attempts keep the exact question they were shown — history is never altered.
          </div>
        )}
        {dup && (
          <div className="flex items-start justify-between gap-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
            <div className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><div><b>Possible duplicate.</b> {dup}.</div></div>
            <Button size="sm" variant="secondary" loading={busy} onClick={() => save(true)}>Allow duplicate</Button>
          </div>
        )}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
          <Field label="Type">
            <Select value={f.qtype} onChange={(e) => changeType(e.target.value)}>
              {QTYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </Select>
          </Field>
          <Field label="Difficulty">
            <Select value={f.difficulty} onChange={(e) => set("difficulty", e.target.value)}>
              {DIFFICULTIES.map((d) => <option key={d} value={d}>{d}</option>)}
            </Select>
          </Field>
          <SearchField label="Skill" options={(skills.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
            value={numOrNull(f.skill_id)} onChange={(v) => set("skill_id", v ? String(v) : "")} />
          <Field label="Marks" error={errors.marks}>
            <Input id="qf-marks" type="number" min={0} step="0.5" value={f.marks} onChange={(e) => set("marks", e.target.value)} />
          </Field>
        </div>
        <Field label="Question" error={errors.title}>
          <Textarea id="qf-title" className="min-h-[60px]" value={f.title} onChange={(e) => set("title", e.target.value)}
            onBlur={() => setErrors((x) => ({ ...x, title: f.title.trim() ? "" : "Title is required" }))} />
        </Field>
        {(f.qtype === "scenario" || f.qtype === "situation") && (
          <Field label="Scenario text" error={errors.scenario} hint="Shown to the candidate above the question.">
            <Textarea id="qf-scenario" value={f.scenario} onChange={(e) => set("scenario", e.target.value)} />
          </Field>
        )}
        <div>
          <div className="mb-1 flex items-center justify-between">
            <span className="label mb-0">Options — {single ? "select the one correct answer" : "tick every correct answer"}</span>
            {f.qtype !== "true_false" && (
              <Button size="sm" variant="ghost" disabled={f.options.length >= 10}
                onClick={() => set("options", [...f.options, { text: "", is_correct: false }])}><Plus className="h-3.5 w-3.5" /> Add option</Button>
            )}
          </div>
          <div className="space-y-2">
            {f.options.map((o, i) => (
              <div key={i} className="flex items-center gap-2">
                <span className="w-5 text-xs font-medium text-slate-400">{String.fromCharCode(65 + i)}</span>
                <input type={single ? "radio" : "checkbox"} name="correct" aria-label={`Option ${i + 1} correct`}
                  className="h-4 w-4 border-slate-300 text-accent-600 focus:ring-accent-500" checked={o.is_correct}
                  onChange={(e) => set("options", f.options.map((x, j) => single ? { ...x, is_correct: j === i } : j === i ? { ...x, is_correct: e.target.checked } : x))} />
                <Input aria-label={`Option ${i + 1} text`} value={o.text} disabled={f.qtype === "true_false"} placeholder={`Option ${i + 1}`}
                  onChange={(e) => set("options", f.options.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
                {f.qtype !== "true_false" && (
                  <Button size="icon" variant="ghost" aria-label="Remove option" disabled={f.options.length <= 2}
                    onClick={() => set("options", f.options.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
                )}
              </div>
            ))}
          </div>
          {errors.options && <p id="qf-options" tabIndex={-1} className="mt-1 text-xs text-red-600" role="alert">{errors.options}</p>}
        </div>

        <MoreOptions label="More details" open={!!(errors.negative_marks || errors.image_url || f.description || f.category_id || f.explanation || f.image_url || f.tags || Number(f.negative_marks) > 0) || undefined}>
          <Field label="Description">
            <Textarea className="min-h-[50px]" value={f.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <SearchField label="Category" options={top.map((c) => ({ value: c.id, label: c.name }))}
              value={numOrNull(f.category_id)} onChange={(v) => setF((p) => ({ ...p, category_id: v ? String(v) : "", subcategory_id: "" }))} />
            <SearchField label="Subcategory" disabled={!subs.length} options={subs.map((c) => ({ value: c.id, label: c.name }))}
              value={numOrNull(f.subcategory_id)} onChange={(v) => set("subcategory_id", v ? String(v) : "")} />
            <Field label="Negative marks" error={errors.negative_marks} hint="Deducted when wrong (if enabled).">
              <Input id="qf-negative_marks" type="number" min={0} step="0.25" value={f.negative_marks} onChange={(e) => set("negative_marks", e.target.value)} />
            </Field>
          </div>
          <Field label="Explanation" hint="Shown after results when allowed.">
            <Textarea className="min-h-[50px]" value={f.explanation} onChange={(e) => set("explanation", e.target.value)} />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Image URL" error={errors.image_url}>
              <Input id="qf-image_url" value={f.image_url} placeholder="https://…" onChange={(e) => set("image_url", e.target.value)} />
            </Field>
            <Field label="Tags" hint="Comma separated">
              <Input value={f.tags} onChange={(e) => set("tags", e.target.value)} />
            </Field>
          </div>
        </MoreOptions>
      </div>
    </Dialog>
  );
}
