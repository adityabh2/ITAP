/**
 * Assessment Studio: guided, step-by-step creation of an assessment.
 *
 * The draft is a normal assessment in "draft" status: the first "Save draft" creates it (POST /assessments), later
 * saves update it (PUT /assessments/{id}), and /admin/assess/new?id={id} reopens it at the step it was saved on.
 * Validation (POST /assessments/{id}/validate), schedules (POST /assessments/{id}/schedules) and publishing
 * (POST /assessments/{id}/publish) use the same endpoints as the assessment detail page.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, ArrowRight, Check, CheckCircle2, FileText, Lock, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, Card, ConfirmButton, EmptyState, ErrorBox, KeyValue, Loading } from "@/components/ui";
import { ApiError, get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useDesignations, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { cn, fmtTime, titleCase } from "@/utils";
import { describePublication, describeSchedule } from "@/features/assessments/ScheduleEditor";
import {
  AllocationStep, AudienceStep, BasicsStep, ProctoringStep, QuestionsStep, ScheduleStep, ScoringStep, Section, SkillsStep,
  type ValidationResult,
} from "./steps";
import { STEPS, blueprintTotal, emptyDraft, fromServer, issues, stepIndex, toBody, type Draft, type Issue, type Settings, type StepKey } from "./model";

export default function AssessmentStudio() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const idParam = params.get("id");
  const existing = useQuery({ queryKey: ["assessment", idParam], enabled: !!idParam, queryFn: () => get<any>(`/assessments/${idParam}`) });
  if (!can("assessments.manage")) {
    return <Card><EmptyState icon={<Lock />} title="You cannot create assessments" description="Creating and publishing assessments needs the assessment management permission." /></Card>;
  }
  if (idParam && existing.isLoading) return <Loading />;
  if (idParam && existing.error) return <ErrorBox error={existing.error} />;
  if (existing.data && (existing.data.status !== "draft" || existing.data.is_template)) {
    return (
      <Card>
        <EmptyState icon={<FileText />} title="This assessment is no longer a draft"
          description="Published, archived and template assessments are edited on their own page, where versions and sessions are managed."
          action={<Button asChild><Link to={`/admin/assessments/${existing.data.id}`}>Open the assessment</Link></Button>} />
      </Card>
    );
  }
  return <Studio key={idParam ?? "new"} initial={existing.data ? fromServer(existing.data) : emptyDraft()} server={existing.data ?? null}
    onCreated={(id) => setParams({ id: String(id) }, { replace: true })} />;
}

function Studio({ initial, server, onCreated }: { initial: Draft; server: any | null; onCreated: (id: number) => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [d, setD] = useState<Draft>(initial);
  const [baseline, setBaseline] = useState(() => JSON.stringify(toBody(initial)));
  const [step, setStep] = useState<StepKey>(() => {
    const saved = server?.settings?.studio?.step as StepKey | undefined;
    return saved && stepIndex(saved) >= 0 ? saved : "basics";
  });
  const [visited, setVisited] = useState<Set<StepKey>>(() => new Set(STEPS.slice(0, stepIndex(step) + 1).map((s) => s.key)));
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [validation, setValidation] = useState<ValidationResult | null>(null);
  const [validatedBody, setValidatedBody] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const detail = useQuery({ queryKey: ["assessment", d.id ? String(d.id) : null], enabled: !!d.id, queryFn: () => get<any>(`/assessments/${d.id}`) });
  const assessment = detail.data ?? server;

  const body = useMemo(() => JSON.stringify(toBody(d)), [d]);
  const dirty = body !== baseline || !d.id;
  const stale = !!validation && validatedBody !== body;
  const serverValidation = assessment?.validation && !dirty ? assessment.validation : null;
  const allIssues = issues(d, {
    schedules: d.id ? (assessment?.schedules ?? []).filter((s: any) => s.is_active).length : 0,
    validation: validation && !stale ? validation : serverValidation,
  });
  const blocking = allIssues.filter((i) => i.blocking);

  // Warn before leaving with unsaved changes.
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const set = (patch: Partial<Draft>) => setD((p) => ({ ...p, ...patch }));
  const setS = (patch: Settings) => setD((p) => ({ ...p, settings: { ...p.settings, ...patch } }));

  /** Save the draft; returns its id (null when the save was refused). */
  async function save(quiet = false, atStep: StepKey = step): Promise<number | null> {
    if (!d.name.trim()) {
      toast.error("Give the assessment a name before saving");
      go("basics");
      return null;
    }
    setSaving(true);
    try {
      const b = toBody(d, atStep);
      const res = d.id ? await put<any>(`/assessments/${d.id}`, b) : await post<any>("/assessments", b);
      const next = { ...d, id: res.id };
      setD(next);
      setBaseline(JSON.stringify(toBody(next)));
      setSavedAt(new Date().toISOString());
      qc.setQueryData(["assessment", String(res.id)], (old: any) => (old ? { ...old, ...res } : old));
      qc.invalidateQueries({ queryKey: ["assessments"] });
      qc.invalidateQueries({ queryKey: ["assessment", String(res.id)] });
      if (!d.id) onCreated(res.id);
      if (!quiet) toast.success(d.id ? "Draft saved" : "Draft created");
      return res.id;
    } catch (e) {
      toast.error((e as Error).message);
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function validate() {
    const id = dirty ? await save(true) : d.id;
    if (!id) return;
    setValidating(true);
    const snapshot = JSON.stringify(toBody(d));
    try {
      const r = await post<ValidationResult>(`/assessments/${id}/validate`);
      setValidation(r);
      if (r.ok) toast.success(`Valid: ${r.question_count} question(s) per attempt`);
      else toast.error(r.message ?? "Validation failed");
    } catch (e) {
      const detailMsg = e instanceof ApiError ? e.message : (e as Error).message;
      setValidation({ ok: false, message: detailMsg, error: detailMsg });
      toast.error(detailMsg);
    } finally {
      setValidatedBody(snapshot);
      setValidating(false);
      qc.invalidateQueries({ queryKey: ["assessment", String(id)] });
    }
  }

  async function publish() {
    if (blocking.length) return;
    const id = dirty ? await save(true, "review") : d.id;
    if (!id) return;
    setPublishing(true);
    try {
      const r = await post<any>(`/assessments/${id}/publish`);
      qc.invalidateQueries({ queryKey: ["assessments"] });
      qc.invalidateQueries({ queryKey: ["assessment", String(id)] });
      qc.invalidateQueries({ queryKey: ["instances"] });
      toast.success(`Published version ${r.published_version}`);
      nav(`/admin/assessments/${id}`);
    } catch (e) {
      const msg = (e as Error).message;
      setValidation({ ok: false, message: msg, error: msg, ...(e instanceof ApiError && (e.detail as any)?.capacity ? { capacity: (e.detail as any).capacity } : {}) });
      setValidatedBody(JSON.stringify(toBody(d)));
      toast.error(msg);
      go("allocation");
    } finally {
      setPublishing(false);
    }
  }

  function go(k: StepKey) {
    setStep(k);
    setVisited((v) => new Set([...v, k]));
    document.querySelector("main")?.scrollTo({ top: 0, behavior: "smooth" });
  }
  const idx = stepIndex(step);
  const stepIssues = (k: StepKey) => allIssues.filter((i) => i.step === k && i.blocking);
  const props = { d, set, setS };

  return (
    <div>
      <Link to="/admin/exams/assessments" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
        <ArrowLeft className="h-3.5 w-3.5" /> Assessments
      </Link>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-display text-2xl font-bold leading-tight text-slate-900">Assessment studio</h1>
          <p className="mt-1 truncate text-sm text-slate-500">
            {d.name.trim() || "New assessment"} · {d.id ? <>Draft #{d.id}</> : "not saved yet"}
            {savedAt && !dirty && <> · saved {fmtTime(savedAt)}</>}
            {d.id && dirty && <Badge tone="amber" className="ml-2">Unsaved changes</Badge>}
          </p>
        </div>
        <Button variant="secondary" onClick={() => save()} loading={saving} disabled={!dirty && !!d.id}><Save className="h-4 w-4" /> Save draft</Button>
      </div>

      <Stepper current={step} visited={visited} issuesFor={stepIssues} onGo={go} />

      <div key={step} className="mt-4 animate-fade-in">
        <h2 className="mb-3 text-sm font-semibold text-slate-500">Step {idx + 1} of {STEPS.length} · {STEPS[idx].title}</h2>
        {step === "basics" && <BasicsStep {...props} />}
        {step === "audience" && <AudienceStep {...props} />}
        {step === "skills" && <SkillsStep {...props} />}
        {step === "questions" && <QuestionsStep {...props} />}
        {step === "allocation" && <AllocationStep {...props} validation={validation} validating={validating} onValidate={validate} stale={stale} />}
        {step === "scoring" && <ScoringStep {...props} />}
        {step === "proctoring" && <ProctoringStep {...props} />}
        {step === "schedule" && <ScheduleStep {...props} assessment={assessment} ensureSaved={() => (dirty ? save(true) : Promise.resolve(d.id))}
          onChanged={() => qc.invalidateQueries({ queryKey: ["assessment", String(d.id)] })} />}
        {step === "review" && <Review d={d} assessment={assessment} issues={allIssues} onGo={go} validation={stale ? null : validation} />}
        {stepIssues(step).length > 0 && step !== "review" && visited.has(step) && (
          <IssueList items={stepIssues(step)} className="mt-4" />
        )}
      </div>

      {/* Sticky footer: back / save / next or publish */}
      <div className="sticky bottom-0 z-20 -mx-4 -mb-5 mt-6 border-t border-slate-200 bg-white sm:-mx-6 sm:-mb-6">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
          <Button variant="ghost" disabled={idx === 0} onClick={() => go(STEPS[idx - 1].key)}><ArrowLeft className="h-4 w-4" /> Back</Button>
          <span className="hidden text-xs text-slate-500 sm:inline">
            {blocking.length ? `${blocking.length} issue(s) to fix before publishing` : "Ready to publish"}
          </span>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => save()} loading={saving} disabled={!dirty && !!d.id}>Save draft</Button>
            {step !== "review" ? (
              <Button onClick={() => go(STEPS[idx + 1].key)}>Next <ArrowRight className="h-4 w-4" /></Button>
            ) : (
              <ConfirmButton size="md" variant="primary" title="Publish assessment" confirmLabel="Publish" disabled={blocking.length > 0 || publishing}
                message={<div className="space-y-2">
                  {dirty && <p>Your unsaved changes are saved first.</p>}
                  <p>Publishing freezes the questions, rules and audience as version 1 and generates sessions from the schedules.</p>
                  <p>Employees see a session only from its publication time, and can start it only between its opening and closing times.</p>
                </div>}
                onConfirm={publish}>Publish</ConfirmButton>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Stepper({ current, visited, issuesFor, onGo }: { current: StepKey; visited: Set<StepKey>; issuesFor: (k: StepKey) => Issue[]; onGo: (k: StepKey) => void }) {
  const ci = stepIndex(current);
  return (
    <nav aria-label="Assessment studio steps" className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-2 shadow-card">
      <div className="mb-2 h-1 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label="Progress" aria-valuemin={1} aria-valuemax={STEPS.length} aria-valuenow={ci + 1}>
        <div className="h-full rounded-full bg-accent-600 transition-[width] duration-300" style={{ width: `${((ci + 1) / STEPS.length) * 100}%` }} />
      </div>
      <ol className="flex min-w-max gap-1">
        {STEPS.map((s, i) => {
          const bad = visited.has(s.key) && issuesFor(s.key).length > 0;
          const done = visited.has(s.key) && !bad && i < ci;
          return (
            <li key={s.key}>
              <button type="button" onClick={() => onGo(s.key)} aria-current={s.key === current ? "step" : undefined}
                className={cn("flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors",
                  s.key === current ? "bg-accent-50 text-accent-700" : "text-slate-600 hover:bg-slate-50")}>
                <span className={cn("grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] font-bold",
                  bad ? "bg-amber-100 text-amber-800" : done ? "bg-accent-600 text-white" : s.key === current ? "border-2 border-accent-600 text-accent-700" : "border border-slate-300 text-slate-500")}>
                  {bad ? "!" : done ? <Check className="h-3 w-3" /> : i + 1}
                </span>
                {s.short}
                {bad && <span className="sr-only"> (needs attention)</span>}
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function IssueList({ items, onGo, className }: { items: Issue[]; onGo?: (k: StepKey) => void; className?: string }) {
  if (!items.length) return null;
  return (
    <ul className={cn("space-y-1.5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900", className)} role="status">
      {items.map((i, n) => (
        <li key={n} className="flex items-start gap-2">
          <AlertTriangle className={cn("mt-0.5 h-4 w-4 shrink-0", i.blocking ? "text-amber-700" : "text-slate-400")} />
          <span className="flex-1">{i.message}{!i.blocking && <span className="text-xs text-amber-700"> (warning)</span>}</span>
          {onGo && <button type="button" className="shrink-0 text-xs font-semibold text-accent-700 hover:underline" onClick={() => onGo(i.step)}>
            Fix in {STEPS[stepIndex(i.step)].short}</button>}
        </li>
      ))}
    </ul>
  );
}

function Review({ d, assessment, issues: all, onGo, validation }: {
  d: Draft; assessment: any | null; issues: Issue[]; onGo: (k: StepKey) => void; validation: ValidationResult | null;
}) {
  const depts = useDepartments();
  const desigs = useDesignations();
  const emps = useEmployeeOptions();
  const skills = useSkills();
  const s = d.settings;
  const names = (ids: number[], list: any[] | undefined, key = "name") => ids.map((id) => list?.find((x) => x.id === id)?.[key] ?? `#${id}`).join(", ") || "—";
  const schedules: any[] = (assessment?.schedules ?? []).filter((x: any) => x.is_active);
  const row = (k: StepKey, items: [string, React.ReactNode][]) => (
    <Section title={STEPS[stepIndex(k)].title} actions={<Button size="sm" variant="ghost" onClick={() => onGo(k)}>Edit</Button>}>
      <KeyValue items={items} />
    </Section>
  );
  const blocking = all.filter((i) => i.blocking);
  return (
    <div className="space-y-4">
      {blocking.length ? (
        <IssueList items={all} onGo={onGo} />
      ) : (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800" role="status">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>Ready to publish. The server checks the question pool{s.paper_mode === "unique" ? " and unique-paper capacity" : ""} again when you publish.
            {all.length > 0 && <> {all.length} warning(s): {all.map((i) => i.message).join("; ")}.</>}</span>
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {row("basics", [["Name", d.name || "—"], ["Type", titleCase(d.kind)], ["Owning department", names(d.department_id ? [d.department_id] : [], depts.data)]])}
        {row("audience", [["Departments", names(d.targets.department_ids, depts.data)], ["Designations", names(d.targets.designation_ids, desigs.data)],
          ["Employees", names(d.targets.user_ids, emps.data, "full_name")]])}
        {row("skills", [["Skills", names(d.focus_skill_ids, skills.data)], ["Learning modules", d.module_ids.length ? `${d.module_ids.length} selected` : "—"]])}
        {row("questions", [["Selection", d.question_mode === "fixed" ? "Fixed list" : "Blueprint (random per attempt)"],
          ["Questions per attempt", d.question_mode === "fixed" ? (s.question_ids ?? []).length : blueprintTotal(s.blueprint)]])}
        {row("allocation", [["Paper mode", s.paper_mode === "unique" ? "Unique (zero overlap)" : "Shared"],
          ["Last validation", validation ? (validation.ok ? `Passed · ${validation.eligible_employees} eligible employee(s)` : "Failed") : assessment?.validation
            ? (assessment.validation.ok ? "Passed" : "Failed") : "Not run"]])}
        {row("scoring", [["Duration", `${s.duration_minutes} min`], ["Pass mark", `${s.pass_percentage}%`], ["Max attempts", s.max_attempts],
          ["Negative marking", s.negative_marking ? "Yes" : "No"], ["Results", titleCase(s.result_policy)]])}
        {row("proctoring", [["Mode", d.mode === "proctored" ? "Proctored" : "Normal"], ["Navigation", titleCase(s.navigation)],
          ...(d.mode === "proctored" ? [["Recording", s.recording_enabled ? "On (with consent)" : "Off"] as [string, string]] : [])])}
        {row("schedule", [["Schedules", schedules.length ? schedules.map((x) => `${describeSchedule(x.frequency, x.rule ?? {})}, ${describePublication(x.frequency, x.rule ?? {})}`).join("; ") : "None"],
          ["Reminders", d.reminders_text || "None"]])}
      </div>
    </div>
  );
}
