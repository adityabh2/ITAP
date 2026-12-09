/** Question generation from a module (topics or uploaded learning material) and review of generated drafts. */
import { useQuery } from "@tanstack/react-query";
import { CheckCheck, FileWarning, RefreshCw, Wand2, X } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Checkbox, ConfirmButton, Dialog, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { useAction, useDepartments, useDesignations, useSkills } from "@/hooks/useApi";
import { cn } from "@/utils";
import { modulesApi, type GenerateBody } from "@/features/modules/api";
import type { WorkModule } from "@/features/modules/components";

const QTYPES = [
  { id: "single", label: "Single choice" }, { id: "multiple", label: "Multiple choice" },
  { id: "true_false", label: "True / false" }, { id: "scenario", label: "Scenario" },
];

export function GenerateDialog({ m, aiOn, canPublish, onClose, invalidate }: {
  m: WorkModule; aiOn: boolean; canPublish: boolean; onClose: () => void; invalidate: unknown[][];
}) {
  const skills = useSkills();
  const depts = useDepartments();
  const desigs = useDesignations();
  const materials = useQuery({ queryKey: ["module-materials", m.id], queryFn: () => modulesApi.materials(m.id) });
  const withText = (materials.data ?? []).filter((x) => x.kind === "file" && x.has_text);
  const [mix, setMix] = useState({ easy: 4, medium: 4, hard: 2 });
  const [types, setTypes] = useState<string[]>(QTYPES.map((t) => t.id));
  const [topic, setTopic] = useState("");
  const [skillId, setSkillId] = useState("");
  const [deptId, setDeptId] = useState("");
  const [desigId, setDesigId] = useState("");
  const [complexity, setComplexity] = useState("");
  const [useMaterial, setUseMaterial] = useState(false);
  const [publish, setPublish] = useState(false);
  const [result, setResult] = useState<{ text: string; notice: string | null } | null>(null);
  const count = mix.easy + mix.medium + mix.hard;
  const materialTypesOk = aiOn || types.some((t) => t === "single" || t === "true_false");
  const body: GenerateBody = {
    count, difficulty_mix: mix, publish, question_types: types, topic: topic || null,
    skill_id: skillId ? Number(skillId) : null, department_id: deptId ? Number(deptId) : null,
    designation_id: desigId ? Number(desigId) : null, scenario_complexity: (complexity || null) as GenerateBody["scenario_complexity"],
    use_material: useMaterial,
  };
  const run = useAction(() => modulesApi.generate(m.id, body), {
    invalidate: invalidate as any,
    onSuccess: (r) => setResult({
      text: `${r.created} question${r.created === 1 ? "" : "s"} generated${r.skipped_duplicates ? `, ${r.skipped_duplicates} duplicates skipped` : ""} (${r.generator === "ai" ? "AI" : "templates"}${r.material_used ? ", from learning material" : ""}).`,
      notice: r.notice,
    }),
  });
  if (result) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()} title={`Generated · ${m.name}`}
        footer={<Button onClick={onClose}>Done</Button>}>
        <p className="text-sm text-slate-700">{result.text}</p>
        {result.notice && <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">{result.notice}</p>}
        <p className="mt-2 text-xs text-slate-500">They are drafts unless you chose to publish. Review them under Questions.</p>
      </Dialog>
    );
  }
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} title={`Generate questions · ${m.name}`}
      description={aiOn ? "Claude writes objective questions. Invalid items are dropped and duplicates are skipped." : "No AI key is set on the server, so the built-in template generator is used."}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={run.isPending} disabled={count < 1 || count > 50 || !types.length || (useMaterial && (!withText.length || !materialTypesOk))}
          onClick={() => run.mutate(undefined)}><Wand2 className="h-4 w-4" /> Generate {count}</Button>
      </>}>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="space-y-4">
          <div className="rounded-lg border border-slate-200 p-3">
            <Checkbox checked={useMaterial} onChange={setUseMaterial} disabled={!withText.length}
              label={<span className="font-medium">Use learning material as the only source</span>} />
            {materials.isLoading ? <p className="mt-2 text-xs text-slate-500">Checking materials…</p> : withText.length ? (
              <p className="mt-2 text-xs text-slate-500">Questions use only facts in: {withText.map((x) => x.title).join(", ")}.{" "}
                {!aiOn && "Without AI, fill-in-the-blank and true/false questions are built from the material's own sentences."}</p>
            ) : (
              <p className="mt-2 flex items-start gap-1.5 text-xs text-amber-800"><FileWarning className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                This module has no learning material with readable text. Upload a PDF, TXT, MD or DOCX under Manage → Materials to generate from source.</p>
            )}
            {useMaterial && !materialTypesOk && <p className="mt-2 text-xs text-red-600">Without AI, material questions can only be single choice or true/false.</p>}
          </div>
          <div>
            <div className="label">Difficulty mix</div>
            <div className="grid grid-cols-3 gap-3">
              {(["easy", "medium", "hard"] as const).map((d) => (
                <Field key={d} label={d[0].toUpperCase() + d.slice(1)}>
                  <Input type="number" min={0} max={50} value={mix[d]} onChange={(e) => setMix({ ...mix, [d]: Math.max(0, Number(e.target.value) || 0) })} />
                </Field>
              ))}
            </div>
            <p className={cn("mt-1 text-xs", count > 50 ? "text-red-600" : "text-slate-500")}>Total {count} (1–50 per run).</p>
          </div>
          <div>
            <div className="label">Question types</div>
            <div className="grid grid-cols-2 gap-1.5">
              {QTYPES.map((t) => (
                <Checkbox key={t.id} label={t.label} checked={types.includes(t.id)}
                  onChange={(v) => setTypes(v ? [...types, t.id] : types.filter((x) => x !== t.id))} />
              ))}
            </div>
          </div>
        </div>
        <div className="space-y-4">
          <Field label="Topic">
            <Select value={topic} onChange={(e) => setTopic(e.target.value)}>
              <option value="">All topics</option>
              {m.topics.map((t) => <option key={t} value={t}>{t}</option>)}
            </Select>
          </Field>
          <Field label="Skill for these questions" hint="Defaults to the module's primary skill.">
            <Select value={skillId} onChange={(e) => setSkillId(e.target.value)}>
              <option value="">{m.skill ? `Module skill (${m.skill})` : "None"}</option>
              {(skills.data ?? []).map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Audience department">
              <Select value={deptId} onChange={(e) => setDeptId(e.target.value)}>
                <option value="">Any</option>
                {(depts.data ?? []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
            <Field label="Audience designation">
              <Select value={desigId} onChange={(e) => setDesigId(e.target.value)}>
                <option value="">Any</option>
                {(desigs.data ?? []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
          </div>
          <Field label="Scenario complexity" hint={aiOn ? "Applies to scenario questions." : "Used by the AI generator only."}>
            <Select value={complexity} onChange={(e) => setComplexity(e.target.value)} disabled={!types.includes("scenario")}>
              <option value="">Default</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
            </Select>
          </Field>
          {canPublish && <Checkbox checked={publish} onChange={setPublish} label="Publish straight to the question bank (skip draft review)" />}
        </div>
      </div>
    </Dialog>
  );
}

export function QuestionsDialog({ m, onClose, invalidate }: { m: WorkModule; onClose: () => void; invalidate: unknown[][] }) {
  const key = ["module-questions", m.id];
  const [showRejected, setShowRejected] = useState(false);
  const q = useQuery({ queryKey: key, queryFn: () => modulesApi.questions(m.id) });
  const inv = [key, ...invalidate] as any;
  const approve = useAction((ids?: number[]) => modulesApi.approveQuestions(m.id, ids), {
    success: (r) => `${r.approved} question${r.approved === 1 ? "" : "s"} approved`, invalidate: inv,
  });
  const regenerate = useAction((qid: number) => modulesApi.regenerateDraft(qid), {
    success: (r) => (r.notice ? `Draft replaced. ${r.notice}` : "Draft replaced with a new question"), invalidate: inv,
  });
  const all = q.data ?? [];
  const drafts = all.filter((x) => x.status === "draft");
  const rejected = all.filter((x) => x.status === "rejected").length;
  const shown = all.filter((x) => showRejected || x.status !== "rejected");
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} title={`Questions · ${m.name}`} description={`${m.owner_name}'s module. Correct answers are marked; only managers see this.`}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Close</Button>
        {drafts.length > 0 && (
          <ConfirmButton variant="primary" size="md" title="Approve all drafts" confirmLabel="Approve all"
            message={`Approve all ${drafts.length} draft questions? Approved questions can be used in assessments.`}
            onConfirm={() => approve.mutateAsync(undefined)}><CheckCheck className="h-4 w-4" /> Approve all {drafts.length} drafts</ConfirmButton>
        )}
      </>}>
      {rejected > 0 && <div className="mb-3"><Checkbox checked={showRejected} onChange={setShowRejected} label={`Show ${rejected} rejected`} /></div>}
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !shown.length ? <p className="text-sm text-slate-500">No questions yet.</p> : (
        <ol className="space-y-3">
          {shown.map((x, i) => (
            <li key={x.id} className={cn("rounded-lg border border-slate-200 p-3", x.status === "rejected" && "opacity-60")}>
              <div className="flex items-start gap-3">
                <span className="text-sm font-semibold text-slate-400">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <Badge tone={x.status === "draft" ? "amber" : x.status === "rejected" ? "red" : "green"}>{x.status}</Badge>
                    <Badge>{(x.qtype ?? "").replace(/_/g, " ")}</Badge>
                    <Badge tone={x.difficulty === "hard" ? "red" : x.difficulty === "medium" ? "amber" : "green"}>{x.difficulty}</Badge>
                    {x.source && <Badge tone="teal">{x.source === "ai" ? "AI" : x.source}</Badge>}
                    {(x.tags ?? []).includes("from-material") && <Badge tone="blue">from material</Badge>}
                  </div>
                  <div className="mt-1.5 text-sm font-medium text-slate-800">{x.title}</div>
                  {x.scenario && <div className="mt-1 text-xs text-slate-500">{x.scenario}</div>}
                  <ul className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
                    {(x.options ?? []).map((o: any) => (
                      <li key={o.id ?? o.position} className={cn("rounded-md px-2 py-1 text-xs", o.is_correct ? "bg-emerald-50 font-semibold text-emerald-700" : "bg-slate-50 text-slate-600")}>
                        {o.is_correct && "✓ "}{o.text}
                      </li>
                    ))}
                  </ul>
                  {x.explanation && <p className="mt-2 text-xs text-slate-500">{x.explanation}</p>}
                </div>
                {x.status === "draft" && (
                  <div className="flex shrink-0 flex-col gap-1.5">
                    <Button size="sm" variant="secondary" loading={approve.isPending && approve.variables?.[0] === x.id} onClick={() => approve.mutate([x.id])}>Approve</Button>
                    <ConfirmButton size="sm" title="Regenerate this draft" confirmLabel="Regenerate"
                      message="This draft is rejected and replaced by one new draft of the same type and difficulty, from the same source."
                      onConfirm={() => regenerate.mutateAsync(x.id)}><RefreshCw className="h-3.5 w-3.5" /> Regenerate</ConfirmButton>
                    <RejectButton qid={x.id} invalidate={inv} />
                  </div>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  );
}

function RejectButton({ qid, invalidate }: { qid: number; invalidate: any }) {
  const [reason, setReason] = useState("");
  const reject = useAction(() => modulesApi.rejectDraft(qid, reason.trim() || undefined), { success: "Draft rejected", invalidate });
  return (
    <ConfirmButton size="sm" variant="danger" title="Reject draft" confirmLabel="Reject"
      message={<div className="space-y-2"><p>Rejected questions are never approved or used in an exam. This cannot be undone.</p>
        <Input aria-label="Reason (optional)" placeholder="Reason (optional)" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} /></div>}
      onConfirm={() => reject.mutateAsync(undefined)}><X className="h-3.5 w-3.5" /> Reject</ConfirmButton>
  );
}
