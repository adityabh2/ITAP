/** "Generate questions" from the exam builder: the AI (or, without AI, the template generator) writes questions for
 * the exam's skills or from a module's learning material, at the exam's level and for the chosen designation. The
 * new drafts are reviewed right here (approve / reject / regenerate); only approved questions are used in exams. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCheck, ExternalLink, RefreshCw, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, Dialog, ErrorBox, Field, Input, Select } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { cn } from "@/utils";
import { qtypeLabel, type Mix, type QType } from "./api";
import { DiffChip } from "./QuestionPicker";

export type GenItem = { id: number; title: string; qtype: string; difficulty: string; status: string };
type RunResult = { created: number; skipped_duplicates: number; generator: "ai" | "template"; notice?: string | null; questions: GenItem[] };
const GEN_TYPES: QType[] = ["single", "multiple", "true_false", "scenario"];

/** Split `total` over easy / medium / hard by the mix (largest remainder), e.g. 8 at 30/50/20 → 2 / 4 / 2. */
export function splitByMix(total: number, mix: Mix): Mix {
  const keys = ["easy", "medium", "hard"] as const;
  const raw = keys.map((k) => total * mix[k]);
  const out = raw.map(Math.floor);
  let left = total - out.reduce((a, b) => a + b, 0);
  const order = keys.map((_, i) => i).sort((a, b) => (raw[b] - out[b]) - (raw[a] - out[a]));
  for (const i of order) { if (left <= 0) break; out[i] += 1; left -= 1; }
  return { easy: out[0], medium: out[1], hard: out[2] };
}

export function useGeneratorStatus() {
  return useQuery({ queryKey: ["question-generator"], staleTime: 60_000, queryFn: () => get<{ ai_available: boolean; model: string | null }>("/question-generator") });
}

export function GenerateDialog({ open, onClose, skills, modules, moduleIds, designationIds, designations, counts, qtypes, onGenerated }: {
  open: boolean; onClose: () => void; skills: { id: number; name: string }[]; modules: { id: number; name: string }[];
  moduleIds: number[]; designationIds: number[]; designations: { id: number; name: string }[]; counts: Mix; qtypes: QType[];
  onGenerated: (items: GenItem[]) => void;
}) {
  const qc = useQueryClient();
  const status = useGeneratorStatus();
  const [by, setBy] = useState<"skill" | "module">("skill");
  const [skillId, setSkillId] = useState("");
  const [moduleId, setModuleId] = useState("");
  const [material, setMaterial] = useState(true);
  const [designationId, setDesignationId] = useState("");
  const [n, setN] = useState({ easy: "0", medium: "0", hard: "0" });
  const [types, setTypes] = useState<QType[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!open) return;
    setBy(moduleIds.length && !skills.length ? "module" : "skill");
    setSkillId(skills[0] ? String(skills[0].id) : "");
    setModuleId(moduleIds[0] ? String(moduleIds[0]) : "");
    setDesignationId(designationIds[0] ? String(designationIds[0]) : "");
    setN({ easy: String(counts.easy), medium: String(counts.medium), hard: String(counts.hard) });
    setTypes(qtypes.filter((t) => GEN_TYPES.includes(t)));
    setError(null);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const total = Number(n.easy || 0) + Number(n.medium || 0) + Number(n.hard || 0);
  const ready = total >= 1 && total <= 50 && (by === "skill" ? !!skillId : !!moduleId);
  const mixParams = `easy=${Number(n.easy || 0)}&medium=${Number(n.medium || 0)}&hard=${Number(n.hard || 0)}`;
  const generatorUrl = `/admin/bank/generator?${by === "skill" && skillId ? `skill_id=${skillId}&` : ""}${by === "module" && moduleId ? `module_id=${moduleId}&` : ""}`
    + `${designationId ? `designation_id=${designationId}&` : ""}${mixParams}${types.length ? `&types=${types.join(",")}` : ""}&return=${encodeURIComponent("/admin/assess/create")}`;

  async function generate() {
    setBusy(true); setError(null);
    try {
      const body: Record<string, unknown> = {
        count: total, difficulty_mix: { easy: Number(n.easy || 0), medium: Number(n.medium || 0), hard: Number(n.hard || 0) }, publish: false,
        ...(designationId ? { designation_id: Number(designationId) } : {}), ...(types.length ? { question_types: types } : {}),
      };
      if (by === "skill") body.skill_id = Number(skillId);
      else { body.module_id = Number(moduleId); body.use_material = material; }
      const r = await post<RunResult>("/question-generator/generate", body);
      qc.invalidateQueries({ queryKey: ["ai-drafts"] });
      qc.invalidateQueries({ queryKey: ["questions"] });
      if (!r.created) { setError(new Error(r.notice || "No new questions could be generated from this source (they would duplicate existing ones).")); return; }
      onGenerated(r.questions);
      toast.success(`${r.created} draft question${r.created === 1 ? "" : "s"} ready for review${r.skipped_duplicates ? ` · ${r.skipped_duplicates} duplicate(s) skipped` : ""}`);
      if (r.notice) toast.message(r.notice);
      onClose();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  const ai = status.data?.ai_available;
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }} wide title="Generate questions for this exam"
      description="New questions arrive as drafts. Review them below the pool — only approved questions are used in exams."
      footer={<>
        <Button variant="ghost" asChild className="mr-auto"><Link to={generatorUrl}><ExternalLink className="h-4 w-4" /> Open in AI generator</Link></Button>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={generate} loading={busy} disabled={!ready}><Sparkles className="h-4 w-4" /> Generate {total || ""} and review here</Button>
      </>}>
      <div className="space-y-4">
        <p className={cn("flex items-center gap-2 rounded-lg px-3 py-2 text-xs", ai ? "bg-teal-50 text-teal-800" : "bg-amber-50 text-amber-900")}>
          <span className={cn("h-2 w-2 shrink-0 rounded-full", ai ? "bg-teal-500" : "bg-amber-500")} />
          {status.isLoading ? "Checking the generator…" : ai ? `AI connected${status.data?.model ? ` (${status.data.model})` : ""}: questions are written from the skill or the module's material.`
            : "AI not connected — the template generator writes simple fill-in-the-blank questions from the material."}
        </p>
        <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-xs font-medium" role="group" aria-label="Generate from">
          {([["skill", "The exam's skills"], ["module", "A module's material"]] as const).map(([v, l]) => (
            <button key={v} type="button" aria-pressed={by === v} onClick={() => setBy(v)}
              className={cn("rounded-md px-3 py-1.5 transition-all", by === v ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>{l}</button>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {by === "skill" ? (
            <Field label="Skill">
              <Select value={skillId} onChange={(e) => setSkillId(e.target.value)}>
                {!skills.length && <option value="">Choose skills in step 1 first</option>}
                {skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            </Field>
          ) : (
            <Field label="Module" hint={material ? "Questions come only from its uploaded learning material" : undefined}>
              <Select value={moduleId} onChange={(e) => setModuleId(e.target.value)}>
                <option value="">Choose a module…</option>
                {modules.map((m) => <option key={m.id} value={m.id}>{m.name}{moduleIds.includes(m.id) ? " (this exam)" : ""}</option>)}
              </Select>
              <label className="mt-2 flex items-center gap-2 text-xs text-slate-600">
                <input type="checkbox" checked={material} onChange={(e) => setMaterial(e.target.checked)} /> Scan the uploaded material only
              </label>
            </Field>
          )}
          <Field label="Written for" hint="Pitches the questions at this role's work">
            <Select value={designationId} onChange={(e) => setDesignationId(e.target.value)}>
              <option value="">Any role</option>
              {designations.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-3 gap-3">
          {(["easy", "medium", "hard"] as const).map((k) => (
            <Field key={k} label={`${k[0].toUpperCase()}${k.slice(1)}`}>
              <Input type="number" min={0} max={50} value={n[k]} onChange={(e) => setN((m) => ({ ...m, [k]: e.target.value }))} />
            </Field>
          ))}
        </div>
        {total > 50 && <p className="text-xs text-red-600">At most 50 questions per run.</p>}
        <div>
          <div className="label">Question types <span className="font-normal normal-case text-slate-400">(none chosen = any)</span></div>
          <div className="flex flex-wrap gap-1.5">
            {GEN_TYPES.map((t) => {
              const on = types.includes(t);
              return <button key={t} type="button" aria-pressed={on} onClick={() => setTypes(on ? types.filter((x) => x !== t) : [...types, t])}
                className={cn("rounded-full border px-3 py-1 text-xs font-medium transition-colors", on ? "border-accent-500 bg-accent-50 text-accent-800" : "border-slate-200 text-slate-500 hover:bg-slate-50")}>{qtypeLabel(t)}</button>;
            })}
          </div>
        </div>
        <ErrorBox error={error} />
      </div>
    </Dialog>
  );
}

/** Drafts generated from this builder, reviewed in place. */
export function GeneratedReview({ items, setItems, onChanged, canApprove = true }: {
  items: GenItem[]; setItems: (f: (x: GenItem[]) => GenItem[]) => void; onChanged: () => void; canApprove?: boolean;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const drafts = items.filter((x) => x.status === "draft");
  const patch = (id: number, p: Partial<GenItem>) => setItems((xs) => xs.map((x) => (x.id === id ? { ...x, ...p } : x)));
  const approve = (id: number) => post(`/questions/${id}/quality-action`, { action: "approve" }).then(() => patch(id, { status: "active" }));
  async function act(key: string, fn: () => Promise<unknown>, ok?: string) {
    setBusy(key);
    try { await fn(); if (ok) toast.success(ok); onChanged(); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  }
  if (!items.length) return null;
  const approved = items.filter((x) => x.status === "active").length;
  return (
    <div className="mt-4 overflow-hidden rounded-xl border border-accent-200 animate-fade-in">
      <div className="flex flex-wrap items-center gap-2 bg-accent-50/70 px-3 py-2">
        <Sparkles className="h-4 w-4 text-accent-700" />
        <span className="flex-1 text-sm font-semibold text-slate-900">Generated for this exam
          <span className="ml-2 text-xs font-normal text-slate-500">{drafts.length} to review · {approved} approved</span></span>
        {!canApprove && drafts.length > 0 && <span className="text-xs text-slate-500">A question-bank reviewer approves these</span>}
        {canApprove && drafts.length > 0 && <Button size="sm" loading={busy === "all"} disabled={!!busy}
          onClick={() => act("all", async () => { for (const d of drafts) await approve(d.id); }, `${drafts.length} approved — they join the pool now`)}>
          <CheckCheck className="h-3.5 w-3.5" /> Approve all</Button>}
        {!drafts.length && <Button size="sm" variant="ghost" onClick={() => setItems(() => [])}>Hide</Button>}
      </div>
      <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
        {items.map((q) => (
          <li key={q.id} className="flex flex-wrap items-center gap-2 px-3 py-2">
            <span className={cn("min-w-0 flex-1 truncate text-sm", q.status === "rejected" ? "text-slate-400 line-through" : "text-slate-800")} title={q.title}>{q.title}</span>
            <Badge tone="slate" className="hidden sm:inline-flex">{qtypeLabel(q.qtype)}</Badge>
            <DiffChip d={q.difficulty} />
            {q.status === "draft" ? (
              <span className="flex gap-1">
                {canApprove && <Button size="sm" loading={busy === `a${q.id}`} disabled={!!busy} onClick={() => act(`a${q.id}`, () => approve(q.id))}><Check className="h-3.5 w-3.5" /> Approve</Button>}
                <Button size="sm" variant="secondary" loading={busy === `g${q.id}`} disabled={!!busy} aria-label={`Regenerate ${q.title}`}
                  onClick={() => act(`g${q.id}`, async () => {
                    const r = await post<{ question: GenItem }>(`/question-generator/drafts/${q.id}/regenerate`);
                    setItems((xs) => xs.map((x) => (x.id === q.id ? { id: r.question.id, title: r.question.title, qtype: r.question.qtype, difficulty: r.question.difficulty, status: r.question.status } : x)));
                  }, "Replaced with a new draft")}><RefreshCw className="h-3.5 w-3.5" /></Button>
                <Button size="sm" variant="ghost" className="text-red-600" loading={busy === `r${q.id}`} disabled={!!busy} aria-label={`Reject ${q.title}`}
                  onClick={() => act(`r${q.id}`, () => post(`/question-generator/drafts/${q.id}/reject`, { reason: "Rejected in exam builder" }).then(() => patch(q.id, { status: "rejected" })))}><X className="h-3.5 w-3.5" /></Button>
              </span>
            ) : <Badge tone={q.status === "active" ? "green" : "slate"}>{q.status === "active" ? "Approved" : "Rejected"}</Badge>}
          </li>
        ))}
      </ul>
    </div>
  );
}
