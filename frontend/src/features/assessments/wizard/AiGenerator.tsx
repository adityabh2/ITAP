/**
 * AI question generator: generate questions for a skill (+ topic) or a learning module, then review the drafts.
 * Endpoints: GET /question-generator, POST /question-generator/generate, GET /question-generator/drafts,
 * POST /question-generator/drafts/{id}/reject|regenerate, POST /questions/{id}/quality-action (approve),
 * GET /modules. Generated questions start as drafts unless "add as active" is chosen; drafts are never served in
 * an exam until a question-bank reviewer approves them.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, FileText, RefreshCw, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, Card, CardHeader, Checkbox, EmptyState, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useSkills } from "@/hooks/useApi";
import { DIFF_TONE, qtypeLabel } from "@/components/shared/assessment";

type Generated = { id: number; title: string; qtype: string; difficulty: string; status: string };
type RunResult = { generator: string; created: number; skipped_duplicates: number; notice: string | null; questions: Generated[] };

export type GeneratorDefaults = { moduleId?: number; designationId?: number; mix?: { easy: number; medium: number; hard: number }; types?: string[] };

export function AiGeneratePanel({ defaultSkillIds = [], onAdd, addLabel = "Add to this assessment", defaults }: {
  defaultSkillIds?: number[]; onAdd?: (ids: number[]) => void; addLabel?: string; defaults?: GeneratorDefaults;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const bank = can("questions.manage");
  const status = useQuery({ queryKey: ["question-generator"], queryFn: () => get<{ ai_available: boolean; model: string | null }>("/question-generator") });
  const skills = useSkills();
  const modules = useQuery({ queryKey: ["modules", "active-options"], enabled: can("modules.manage", "questions.manage"),
    queryFn: () => get<any[]>(`/modules${qs({ status: "active" })}`) });
  const [by, setBy] = useState<"skill" | "module">(defaults?.moduleId || !bank ? "module" : "skill");
  const [skillId, setSkillId] = useState<string>(defaultSkillIds[0] ? String(defaultSkillIds[0]) : "");
  const [moduleId, setModuleId] = useState(defaults?.moduleId ? String(defaults.moduleId) : "");
  const [topic, setTopic] = useState("");
  const [mix, setMix] = useState(defaults?.mix ? { easy: String(defaults.mix.easy), medium: String(defaults.mix.medium), hard: String(defaults.mix.hard) }
    : { easy: "2", medium: "2", hard: "1" });
  const [publish, setPublish] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const total = Number(mix.easy || 0) + Number(mix.medium || 0) + Number(mix.hard || 0);

  async function generate() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const body: any = {
        count: total, difficulty_mix: { easy: Number(mix.easy || 0), medium: Number(mix.medium || 0), hard: Number(mix.hard || 0) },
        publish: publish && bank, ...(defaults?.designationId ? { designation_id: defaults.designationId } : {}), ...(defaults?.types?.length ? { question_types: defaults.types } : {}),
      };
      if (by === "skill") { body.skill_id = Number(skillId); if (topic.trim()) body.topic = topic.trim(); }
      else body.module_id = Number(moduleId);
      const r = await post<RunResult>("/question-generator/generate", body);
      setResult(r);
      qc.invalidateQueries({ queryKey: ["questions"] });
      qc.invalidateQueries({ queryKey: ["ai-drafts"] });
      toast.success(`${r.created} question(s) generated${r.skipped_duplicates ? `, ${r.skipped_duplicates} duplicate(s) skipped` : ""}`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const ready = total >= 1 && total <= 50 && (by === "skill" ? !!skillId : !!moduleId);
  const active = (result?.questions ?? []).filter((q) => q.status === "active").map((q) => q.id);

  return (
    <Card>
      <CardHeader title="Generate questions" description={status.data
        ? (status.data.ai_available ? `AI generator ready${status.data.model ? ` (${status.data.model})` : ""}.` : "AI is not configured: questions are built from templates and module material instead.")
        : "Checking the generator…"} />
      <div className="space-y-4 p-5">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <Field label="Generate for">
            <Select value={by} onChange={(e) => setBy(e.target.value as "skill" | "module")}>
              {bank && <option value="skill">A skill (question bank)</option>}
              <option value="module">A learning module</option>
            </Select>
          </Field>
          {by === "skill" ? (
            <>
              <Field label="Skill">
                <Select value={skillId} onChange={(e) => setSkillId(e.target.value)}>
                  <option value="">Choose a skill…</option>
                  {(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              </Field>
              <Field label="Topic (optional)" hint="Narrows the questions to one topic.">
                <Input value={topic} maxLength={80} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. File permissions" />
              </Field>
            </>
          ) : (
            <Field label="Learning module" className="md:col-span-2">
              <Select value={moduleId} onChange={(e) => setModuleId(e.target.value)}>
                <option value="">Choose a module…</option>
                {(modules.data ?? []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </Select>
            </Field>
          )}
        </div>
        <div className="grid grid-cols-3 gap-3 md:w-2/3">
          {(["easy", "medium", "hard"] as const).map((k) => (
            <Field key={k} label={`${k[0].toUpperCase()}${k.slice(1)} questions`}>
              <Input type="number" min={0} max={50} value={mix[k]} onChange={(e) => setMix((m) => ({ ...m, [k]: e.target.value }))} />
            </Field>
          ))}
        </div>
        {bank && <Checkbox checked={publish} onChange={setPublish}
          label="Add straight to the question bank as active (skip draft review)" />}
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={generate} loading={busy} disabled={!ready}><Sparkles className="h-4 w-4" /> Generate {total || ""} question{total === 1 ? "" : "s"}</Button>
          {total > 50 && <span className="text-xs text-red-600">At most 50 questions per run.</span>}
        </div>
        <ErrorBox error={error} />
        {result && (
          <div className="rounded-lg border border-slate-200">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5 text-sm">
              <span>
                <b>{result.created}</b> created by the {result.generator === "ai" ? "AI generator" : "template generator"}
                {result.skipped_duplicates ? ` · ${result.skipped_duplicates} duplicate(s) skipped` : ""}
              </span>
              {onAdd && active.length > 0 && <Button size="sm" onClick={() => onAdd(active)}>{addLabel} ({active.length})</Button>}
            </div>
            {result.notice && <p className="border-b border-slate-100 px-4 py-2 text-xs text-amber-800">{result.notice}</p>}
            <ul className="divide-y divide-slate-100">
              {result.questions.map((q) => (
                <li key={q.id} className="flex items-start justify-between gap-3 px-4 py-2 text-sm">
                  <span className="min-w-0"><span className="mr-1 text-xs text-slate-400">#{q.id}</span>{q.title}</span>
                  <span className="flex shrink-0 gap-1.5"><Badge tone={DIFF_TONE[q.difficulty]}>{q.difficulty}</Badge><Badge tone={q.status === "active" ? "green" : "amber"}>{q.status}</Badge></span>
                </li>
              ))}
            </ul>
            {result.questions.some((q) => q.status === "draft") && (
              <p className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
                Drafts are not used in exams until approved{bank ? " below" : <> by a question-bank reviewer</>}.
                {by === "module" && <> Module drafts are reviewed from <Link className="text-accent-700 hover:underline" to="/admin/learning/modules">Modules</Link>.</>}
              </p>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

/** Skill/topic drafts awaiting review (question-bank reviewers only). */
export function DraftReview({ skillId, onAdd }: { skillId?: number; onAdd?: (ids: number[]) => void }) {
  const qc = useQueryClient();
  const drafts = useQuery({ queryKey: ["ai-drafts", skillId ?? null], queryFn: () => get<any[]>(`/question-generator/drafts${qs({ skill_id: skillId })}`) });
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast.success(ok); qc.invalidateQueries({ queryKey: ["ai-drafts"] }); qc.invalidateQueries({ queryKey: ["questions"] }); }
    catch (e) { toast.error((e as Error).message); }
    finally { setBusy(null); }
  };
  return (
    <Card>
      <CardHeader title="Drafts awaiting review" description="Generated for a skill or topic. Approve a draft to make it active in the question bank; rejected drafts are never used." />
      {drafts.isLoading ? <Loading /> : drafts.error ? <div className="p-4"><ErrorBox error={drafts.error} /></div> : !drafts.data?.length ? (
        <EmptyState icon={<FileText />} title="No drafts waiting" description="Generated drafts appear here until they are approved or rejected." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {drafts.data.map((q) => (
            <li key={q.id} className="px-5 py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium text-slate-900">{q.title}</div>
                  <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
                    <span>#{q.id}</span><span>{qtypeLabel(q.qtype)}</span><Badge tone={DIFF_TONE[q.difficulty]}>{q.difficulty}</Badge><span>{q.marks} mk</span>
                  </div>
                  <ul className="mt-2 grid gap-1 text-xs text-slate-600 sm:grid-cols-2">
                    {(q.options ?? []).map((o: any) => (
                      <li key={o.id} className={o.is_correct ? "font-semibold text-emerald-700" : ""}>{o.is_correct ? "✓ " : "· "}{o.text}</li>
                    ))}
                  </ul>
                </div>
                <div className="flex shrink-0 flex-wrap gap-1.5">
                  <Button size="sm" loading={busy === `a${q.id}`} disabled={!!busy}
                    onClick={() => act(`a${q.id}`, async () => {
                      await post(`/questions/${q.id}/quality-action`, { action: "approve" });
                      onAdd?.([q.id]);
                    }, onAdd ? "Approved and added" : "Approved")}>
                    <Check className="h-3.5 w-3.5" /> {onAdd ? "Approve & add" : "Approve"}
                  </Button>
                  <Button size="sm" variant="secondary" loading={busy === `g${q.id}`} disabled={!!busy} aria-label={`Regenerate draft ${q.id}`}
                    onClick={() => act(`g${q.id}`, () => post(`/question-generator/drafts/${q.id}/regenerate`), "Draft regenerated")}>
                    <RefreshCw className="h-3.5 w-3.5" /> Regenerate
                  </Button>
                  <Button size="sm" variant="ghost" className="text-red-600" loading={busy === `r${q.id}`} disabled={!!busy}
                    onClick={() => act(`r${q.id}`, () => post(`/question-generator/drafts/${q.id}/reject`, { reason: "Rejected in review" }), "Draft rejected")}>
                    <X className="h-3.5 w-3.5" /> Reject
                  </Button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Standalone "AI generator" screen (Assessments hub tab). */
export default function AiGeneratorPage() {
  const { can } = useAuth();
  const [params] = useSearchParams();
  const num = (k: string) => (params.get(k) && Number.isFinite(Number(params.get(k))) ? Number(params.get(k)) : undefined);
  const skillId = num("skill_id");
  const back = params.get("return");
  const mix = params.has("easy") || params.has("medium") || params.has("hard")
    ? { easy: num("easy") ?? 0, medium: num("medium") ?? 0, hard: num("hard") ?? 0 } : undefined;
  return (
    <div className="space-y-5">
      {back?.startsWith("/admin/") && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-accent-100 bg-accent-50/60 px-4 py-3 text-sm text-slate-700">
          <span className="flex-1">Filled in from your exam. Approve the drafts below, then go back — your exam is saved as you left it.</span>
          <Link to={`${back}${back.includes("?") ? "&" : "?"}resume=1`} className="font-semibold text-accent-700 hover:underline">Back to your exam →</Link>
        </div>
      )}
      <AiGeneratePanel key={params.toString()} defaultSkillIds={skillId ? [skillId] : []}
        defaults={{ moduleId: num("module_id"), designationId: num("designation_id"), mix,
          types: (params.get("types") ?? "").split(",").filter((t) => ["single", "multiple", "true_false", "scenario"].includes(t)) }} />
      {can("questions.manage") && <DraftReview />}
    </div>
  );
}
