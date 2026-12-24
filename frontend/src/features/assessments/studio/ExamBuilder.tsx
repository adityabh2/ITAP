/**
 * Five-step exam builder: 01 Exam details → 02 Assign employees → 03 Questions → 04 Schedule → 05 Review & publish.
 *
 * Starts from a template (?template=key; default: the standard examination from behavior.json) with every setting filled in. Work in progress
 * is saved in this browser after each change (draft.ts) and restored with ?resume=1. Creating the exam calls
 * POST /assessments/quick-create, which re-validates everything on the server: the question pool ("Questions
 * needed"), unique papers, the people chosen, times and recurrence.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowLeft, ArrowRight, BookOpenCheck, CalendarClock, Check, CheckCircle2, CircleDashed, Clock, Eye, FileText,
  Layers, ListChecks, Lock, PenLine, Repeat, Rocket, Save, Send, Shuffle, Sparkles, Users, Wand2, X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, EmptyState, ErrorBox, Field, Input, Select, Skeleton } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useDesignations, useExamCandidates, useSkills } from "@/hooks/useApi";
import { MultiPicker } from "@/components/shared/assessment";
import { ASSESSMENT_KINDS } from "@/features/assessments/lifecycle";
import { cn, getOrgTimezone, titleCase, newRequestKey } from "@/utils";
import {
  cfgBody, difficultyOf, levelLabel, levelMix, mixCounts, qtypeLabel, suggestLevel, templatesKey, toCfg, useDesignationProfile, usePrecheck,
  useSeen, useTemplateList, usePool, usePoolQuestions, type Cfg, type FixKind, type Mix, type PrecheckBody, type Template,
} from "./api";
import { AdvancedSettings, DifficultyMix, Essentials, LevelPicker, QuestionTypes } from "./ConfigEditor";
import { GenerateDialog, GeneratedReview, splitByMix, type GenItem } from "./GenerateQuestions";
import { DiffChip, QuestionPicker, useBankQuestions } from "./QuestionPicker";
import { ShortfallPanel } from "./ShortfallPanel";
import { CampaignProgress } from "@/components/shared/CampaignProgress";
import { AudienceBreakdown, cleanTargets, hasTargets, useAudiencePreview } from "./Audience";
import { TemplateIcon } from "./Templates";
import { clearLocalDraft, readLocalDraft, writeLocalDraft, type BuilderDraft } from "./draft";
import { LAST_STEP, STEPS, stepForErrors } from "./steps";

const REMINDERS = [[1440, "1 day before"], [60, "1 hour before"], [15, "15 minutes before"]] as const;

function localInput(d: Date) {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

const closingFor = (opens: string, t: Template) => localInput(new Date(new Date(opens).getTime() + t.window_hours * 3600_000));

/** A new examination: personal papers from each person's own topics, unless the template or a module names the skills. */
export function fresh(t: Template, module = false): BuilderDraft {
  const opens = new Date(Date.now() + 24 * 3600_000); opens.setMinutes(0, 0, 0); opens.setHours(10);
  return {
    v: 1, steps: 5, template: t.key, templateVersion: t.version, step: 0, name: "", kind: t.kind || "skill", module_ids: [],
    skill_ids: [...t.skill_ids], department_ids: [], designation_ids: [], user_ids: [], cfg: toCfg(t), publish_mode: "now",
    opens_at: localInput(opens), closes_at: closingFor(localInput(opens), t), recurrence: "once", recurrence_until: "", reminders: [1440, 60, 15],
    levelTouched: false, question_mode: "auto", question_ids: [], personal_topics: !module && !t.skill_ids.length, savedAt: new Date().toISOString(),
  };
}

/** Another template replaces every setting it owns; the name, the people and the opening time stay. */
export function withTemplate(d: BuilderDraft, t: Template): BuilderDraft {
  const cfg = toCfg(t);
  if (d.question_mode === "manual") cfg.unique_papers = false;  // one shared paper, chosen by hand
  return { ...d, template: t.key, templateVersion: t.version, kind: t.kind || d.kind, cfg, levelTouched: false,
    skill_ids: t.skill_ids.length ? [...t.skill_ids] : d.skill_ids, personal_topics: t.skill_ids.length ? false : d.personal_topics,
    closes_at: d.opens_at ? closingFor(d.opens_at, t) : d.closes_at };
}

/** By hand = one paper for everybody. Going back restores the template's rule and, with no skills chosen, personal papers. */
export function withQuestionMode(d: BuilderDraft, mode: "auto" | "manual", t?: Template): BuilderDraft {
  if ((d.question_mode ?? "auto") === mode) return d;
  return mode === "manual" ? { ...d, question_mode: mode, personal_topics: false, cfg: { ...d.cfg, unique_papers: false } }
    : { ...d, question_mode: mode, personal_topics: !d.skill_ids.length, cfg: { ...d.cfg, unique_papers: t?.unique_papers ?? true } };
}

export default function ExamBuilder() {
  const { can } = useAuth();
  const [params] = useSearchParams();
  const templates = useTemplateList();
  const resume = params.get("resume") === "1";
  const requested = params.get("template");
  const local = useMemo(() => readLocalDraft(), []);
  if (!can("assessments.manage")) {
    return <Card><EmptyState icon={<Lock />} title="You cannot create exams" description="Creating and publishing exams needs the assessment management permission." /></Card>;
  }
  if (templates.error) return <ErrorBox error={templates.error} onRetry={() => templates.refetch()} />;
  if (!templates.data) return <div className="space-y-4"><Skeleton className="h-20" /><Skeleton className="h-96" /></div>;
  const list = templates.data;
  const start = resume && local ? local : null;
  const wanted = start?.template ?? requested;
  const tpl = (wanted ? list.find((t) => t.key === wanted) : undefined) ?? list.find((t) => t.standard) ?? list.find((t) => t.key === "custom") ?? list[0];
  // "Create assessment" on a module: ?template=module_completion&module_id=<id> pre-fills the module, its skills and people.
  const moduleId = !start ? Number(params.get("module_id")) || null : null;
  return <Builder key={`${tpl.key}-${start ? "resume" : "new"}-${moduleId ?? ""}`} templates={list} initial={start ?? fresh(tpl, !!moduleId)}
    offerResume={!resume && !!local && !moduleId ? local : null} prefillModule={moduleId} />;
}

/** A draft without its step and save time: what "changed" is measured on. */
const contentOf = (d: BuilderDraft) => JSON.stringify({ ...d, step: 0, savedAt: "" });

function Stepper({ step, setStep, done }: { step: number; setStep: (s: number) => void; done: boolean[] }) {
  return (
    <ol className="grid grid-cols-5 gap-2" aria-label="Progress">
      {STEPS.map((s, i) => {
        const active = i === step;
        const complete = done[i] && !active;
        return (
          <li key={s.title}>
            <button type="button" onClick={() => setStep(i)} aria-current={active ? "step" : undefined}
              aria-label={`Step ${i + 1}: ${s.title}${complete ? ", done" : ""}`}
              className={cn("group relative w-full overflow-hidden rounded-2xl border px-3 py-3 text-left transition-all duration-300 sm:px-4",
                active ? "border-accent-500 bg-white shadow-raised" : "border-slate-200 bg-white/70 hover:bg-white")}>
              <div className="flex items-center gap-3">
                <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-full font-display text-sm font-semibold transition-colors duration-300",
                  active ? "bg-accent-600 text-white" : complete ? "bg-teal-500 text-white" : "bg-slate-100 text-slate-500")}>
                  {complete ? <Check className="h-4 w-4" /> : `0${i + 1}`}
                </span>
                <span className="hidden min-w-0 md:block">
                  <span className={cn("block text-sm font-semibold leading-snug", active ? "text-slate-900" : "text-slate-600")}>{s.title}</span>
                </span>
              </div>
              <span className={cn("absolute bottom-0 left-0 h-0.5 bg-accent-600 transition-all duration-500", active ? "w-full" : complete ? "w-full bg-teal-500" : "w-0")} />
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function Panel({ title, icon, children, aside, className }: { title: string; icon: ReactNode; children: ReactNode; aside?: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-2xl border border-slate-200 bg-white p-5 shadow-card", className)}>
      <div className="mb-4 flex items-center gap-3">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent-50 text-accent-700 [&>svg]:h-4 [&>svg]:w-4">{icon}</span>
        <h2 className="flex-1 font-display text-base font-semibold text-slate-900">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="rounded-xl bg-slate-50 px-3 py-3">
      <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 font-display text-xl font-semibold tabular-nums text-slate-900">{value}</div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

type Errors = Partial<Record<"name" | "skills" | "people" | "opens" | "closes" | "until" | "pool", string>>;

function Builder({ templates, initial, offerResume, prefillModule = null }: {
  templates: Template[]; initial: BuilderDraft; offerResume: BuilderDraft | null; prefillModule?: number | null;
}) {
  const nav = useNavigate();
  const { can } = useAuth();
  const canGenerate = can("modules.manage", "questions.manage"); // the generator's own permission
  const canApprove = can("questions.manage");
  const qc = useQueryClient();
  const skills = useSkills();
  const depts = useDepartments();
  const desigs = useDesignations();
  // Only people who can sit an examination are offered (administrators and question managers see the answer keys).
  const sitters = useExamCandidates();
  const modules = useQuery({ queryKey: ["modules", "options"], staleTime: 60_000,
    queryFn: async () => { const r = await get<any>("/modules?status=active"); return (Array.isArray(r) ? r : r.items ?? []) as any[]; } });
  const [d, setD] = useState<BuilderDraft>(initial);
  const [resumeOffer, setResumeOffer] = useState(offerResume);
  const [saveState, setSaveState] = useState<"saved" | "saving">("saved");
  const [errors, setErrors] = useState<Errors>({});
  const [serverErr, setServerErr] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [preview, setPreview] = useState<any | null>(null);
  const [tplOpen, setTplOpen] = useState(false);
  const [saveTpl, setSaveTpl] = useState<{ name: string; scope: "organization" | "personal" } | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [genCounts, setGenCounts] = useState<Mix | null>(null);
  const [generated, setGenerated] = useState<GenItem[]>([]);
  const [queued, setQueued] = useState<number | null>(null);  // a large examination being made by the server
  const opened = useRef<string | null>(contentOf(d));  // null once something was changed
  const topRef = useRef<HTMLDivElement>(null);
  const requestKey = useRef(newRequestKey());  // a double click or a retry publishes one examination
  // The app scrolls inside a layout container, not the window: bring the builder's header back into view.
  const toTop = () => topRef.current?.scrollIntoView({ block: "start" });
  const tpl = templates.find((t) => t.key === d.template);

  // Autosave after every change (debounced), never on the first render.
  useEffect(() => {
    // Opening the page is not a draft: nothing is kept until something on it was changed.
    if (opened.current !== null && contentOf(d) === opened.current) return;
    opened.current = null;
    setSaveState("saving");
    const id = setTimeout(() => { writeLocalDraft({ ...d, savedAt: new Date().toISOString() }); setSaveState("saved"); }, 500);
    return () => clearTimeout(id);
  }, [d]);

  const ERR_OF: Record<string, keyof Errors> = { name: "name", skill_ids: "skills", module_ids: "skills", department_ids: "people", designation_ids: "people",
    user_ids: "people", opens_at: "opens", closes_at: "closes", recurrence_until: "until" };
  const set = (p: Partial<BuilderDraft>) => {
    setD((x) => ({ ...x, ...p }));
    setErrors((e) => { const n = { ...e }; for (const k of Object.keys(p)) if (ERR_OF[k]) delete n[ERR_OF[k]]; return n; });
  };
  const setCfg = (p: Partial<Cfg>) => {
    setD((x) => ({ ...x, cfg: { ...x.cfg, ...p } }));
    setErrors((e) => (e.pool ? { ...e, pool: undefined } : e)); // re-checked on Continue / publish
  };
  /** Level or difficulty sliders changed by the administrator: designation suggestions stop overwriting them. */
  const setMixCfg = (p: Partial<Cfg>) => { setD((x) => ({ ...x, levelTouched: true })); setCfg(p); };
  const manual = d.question_mode === "manual";
  const chosen = d.question_ids ?? [];
  const pool = usePool(d.skill_ids, d.cfg.qtypes);
  const poolQs = usePoolQuestions(d.skill_ids, d.cfg.qtypes, d.step === 2);
  const available = (pool.data ?? []).reduce((s, p) => s + p.total, 0);
  const targets = { department_ids: d.department_ids, designation_ids: d.designation_ids, user_ids: d.user_ids,
    all_employees: !!d.all_employees, exclude_user_ids: d.exclude_user_ids ?? [] };
  const hasAudience = hasTargets(targets);
  const personal = !!d.personal_topics;
  const audPreview = useAudiencePreview(targets);
  // People chosen earlier who can no longer sit an examination (role changed, account closed) drop out of the lists.
  useEffect(() => {
    if (!sitters.data) return;
    const ok = new Set(sitters.data.map((p) => p.id));
    const users = d.user_ids.filter((id) => ok.has(id));
    const out = (d.exclude_user_ids ?? []).filter((id) => ok.has(id));
    if (users.length !== d.user_ids.length || out.length !== (d.exclude_user_ids ?? []).length) set({ user_ids: users, exclude_user_ids: out });
  }, [sitters.data, d.user_ids, d.exclude_user_ids]);  // eslint-disable-line react-hooks/exhaustive-deps
  const people = hasAudience ? audPreview.data?.total ?? 0 : 0;
  const excluded = hasAudience ? audPreview.data?.excluded_answer_key_holders ?? 0 : 0;
  const needed = d.cfg.questions * (d.cfg.unique_papers ? Math.max(1, people) : 1);
  const audienceIds = cleanTargets(targets);

  // The role's competencies suggest the level (applied while the administrator has not picked one) and its skills.
  const profile = useDesignationProfile(d.designation_ids, []);
  const suggested = profile.data?.suggested_level ?? null;
  useEffect(() => {
    const next = suggestLevel({ level: d.cfg.level, touched: !!d.levelTouched }, suggested);
    if (next !== d.cfg.level) {
      setD((x) => ({ ...x, cfg: { ...x.cfg, level: next, mix_shares: levelMix(next) } }));
      toast.message(`Exam level set to ${levelLabel(next)} from the chosen designation`);
    }
  }, [suggested, d.template]); // eslint-disable-line react-hooks/exhaustive-deps
  const roleSkills = (profile.data?.skills ?? []).filter((s) => !d.skill_ids.includes(s.id));

  // "Questions needed": can every person get a full paper of new questions? (debounced; automatic selection only)
  const checkBody: PrecheckBody | null = !manual && (personal ? hasAudience : d.skill_ids.length) && d.step >= 2
    ? { template: d.template, questions: d.cfg.questions, mix: d.cfg.mix_shares, level: d.cfg.level, qtypes: d.cfg.qtypes,
        unique_papers: d.cfg.unique_papers, allow_repeats: d.cfg.allow_repeats, max_attempts: d.cfg.max_attempts,
        skill_ids: personal ? [] : d.skill_ids, ...(personal ? { personal_topics: true } : {}), ...audienceIds } : null;
  const [debounced, setDebounced] = useState<PrecheckBody | null>(checkBody);
  const checkKey = JSON.stringify(checkBody);
  useEffect(() => { const id = setTimeout(() => setDebounced(checkBody), 400); return () => clearTimeout(id); }, [checkKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const check = usePrecheck(debounced);
  const chosenQs = useBankQuestions(chosen);
  const chosenSeen = useSeen(manual ? chosen : [], audienceIds);
  const seenCount = (chosenSeen.data ?? []).filter((x) => x.count).length;
  const avgMarks = poolQs.data?.length ? poolQs.data.reduce((s, q) => s + q.marks, 0) / poolQs.data.length : 1;
  const counts = mixCounts(d.cfg);

  function chooseTemplate(t: Template) {
    setD((x) => withTemplate(x, t));
    setErrors({});
    setTplOpen(false);
    toast.success(`Settings from “${t.name}” applied`);
  }
  // Pre-fill from a module once: the module, its skills, a name, and everyone it is assigned to now (live targets).
  const prefilled = useRef(false);
  useEffect(() => {
    if (!prefillModule || prefilled.current) return;
    prefilled.current = true;
    (async () => {
      try {
        const [m, assigns] = await Promise.all([
          get<any>(`/modules/${prefillModule}`),
          get<any>(`/modules/${prefillModule}/assignments?page=1&page_size=500`),
        ]);
        const rows: { target_type: string; target_id: number }[] = assigns.items ?? assigns ?? [];
        const ids = (k: string) => rows.filter((a) => a.target_type === k).map((a) => a.target_id);
        const skillIds = [...(m.skills ?? []).map((s: any) => s.id), ...(m.skill_id ? [m.skill_id] : [])];
        setD((x) => ({
          ...x, module_ids: [m.id], name: x.name || `${m.name} assessment`,
          skill_ids: Array.from(new Set([...x.skill_ids, ...skillIds])),
          personal_topics: false, department_ids: ids("department"), designation_ids: ids("designation"), user_ids: ids("user"),
        }));
        toast.message(`Filled in from “${m.name}”: its skills and the ${rows.length} group${rows.length === 1 ? "" : "s"} it is assigned to`);
      } catch (e) {
        toast.error(e instanceof Error ? e.message : String(e));
      }
    })();
  }, [prefillModule]);

  function chooseModules(ids: number[]) {
    const added = (modules.data ?? []).filter((m) => ids.includes(m.id) && !d.module_ids.includes(m.id));
    const extra = added.flatMap((m) => (m.skills ?? []).map((s: any) => s.id).concat(m.skill_id ? [m.skill_id] : []));
    set({ module_ids: ids, skill_ids: Array.from(new Set([...d.skill_ids, ...extra])) });
    if (extra.length) toast.message(`Loaded ${new Set(extra).size} mapped skill${new Set(extra).size > 1 ? "s" : ""} from the module`);
  }

  function validate(upTo: number): Errors {
    const e: Errors = {};
    if (upTo >= 0) {
      if (!d.name.trim()) e.name = "Give the exam a name";
      if (!personal && !d.skill_ids.length) e.skills = "Choose at least one skill (or a module with mapped skills), or turn on personal papers";
    }
    if (upTo >= 1) {
      if (!hasAudience) e.people = "Choose the entire organisation, departments, designations or people";
      else if (audPreview.data && !people) e.people = "Nobody in this choice can sit the exam (no active employees, or only people who can see the answer keys)";
    }
    if (upTo >= LAST_STEP) { // publishing / scheduling only: a draft may be saved with a shortfall
      if (personal) {
        const bare = (audPreview.data?.incomplete ?? []).filter((x) => x.missing.includes("topics"));
        if (bare.length) e.people = `${bare.length} ${bare.length === 1 ? "person has" : "people have"} no topics to be asked about. Complete the profile or untick them.`;
        else if (check.data && !check.data.ok) e.pool = check.data.message;
      } else if (manual) {
        if (!chosen.length) e.pool = "Choose at least one question, or switch back to picking automatically";
        else if (seenCount && !d.cfg.allow_repeats) e.pool = `${seenCount} chosen question${seenCount === 1 ? " was" : "s were"} already seen by people sitting this exam. Remove ${seenCount === 1 ? "it" : "them"} or allow repeats.`;
      } else if (check.data && !check.data.ok) e.pool = check.data.message;
    }
    if (upTo >= 3 && d.publish_mode === "schedule") {
      if (!d.opens_at) e.opens = "Choose when the exam opens";
      else if (new Date(d.opens_at).getTime() < Date.now() - 60_000) e.opens = "The opening time is in the past";
      if (d.recurrence === "once" && d.closes_at && d.opens_at) {
        const mins = (new Date(d.closes_at).getTime() - new Date(d.opens_at).getTime()) / 60_000;
        if (mins <= 0) e.closes = "Closing must be after opening";
        else if (mins < d.cfg.duration_minutes) e.closes = `Keep it open at least ${d.cfg.duration_minutes} minutes (the exam length)`;
      }
      if (d.recurrence !== "once" && d.recurrence_until && d.recurrence_until < d.opens_at.slice(0, 10)) e.until = "The series must end after it starts";
    }
    return e;
  }
  function go(step: number) {
    if (step > d.step) {
      const e = validate(d.step);
      setErrors(e);
      if (Object.keys(e).length) {
        toast.error("Fix the highlighted fields first");
        // Bring the first problem into view once React has rendered the messages.
        setTimeout(() => document.querySelector('[aria-invalid="true"], .text-red-600')?.scrollIntoView({ block: "center" }), 50);
        return;
      }
    }
    set({ step });
    toTop();
  }
  const v1 = validate(1), v3 = validate(3);
  const done = [!v1.name && !v1.skills, !v1.people, manual ? chosen.length > 0 : !!check.data?.ok, d.step > 3 && !(v3.opens || v3.closes || v3.until), false];

  function fix(kind: FixKind, value: number | null) {
    if (kind === "generate") {
      const short = check.data?.shortage?.[0];
      setGenCounts(short && short.missing <= 50 ? short.mix : splitByMix(Math.min(50, short?.missing ?? value ?? 5), d.cfg.mix_shares));
    }
    else if (kind === "allow_repeats") { setCfg({ allow_repeats: true }); toast.success("Repeats allowed for this exam: people may see questions they had before"); }
    else if (kind === "shared_paper") { setCfg({ unique_papers: false }); toast.success("People may now share questions"); }
    else if (kind === "lower" && value) { setCfg({ questions: value }); toast.success(`Lowered to ${value} questions`); }
    else if (kind === "choose") { setD((x) => withQuestionMode(x, "manual", tpl)); setPickerOpen(true); }
  }
  const afterReview = () => { for (const k of ["exam-precheck", "skill-pool", "pool-questions", "question-picker"]) qc.invalidateQueries({ queryKey: [k] }); };

  async function submit(mode: "now" | "schedule" | "draft") {
    const all = validate(mode === "draft" ? 1 : LAST_STEP);
    const e: Errors = mode === "draft" ? { ...(all.name && { name: all.name }), ...(all.skills && { skills: all.skills }), ...(all.people && { people: all.people }) } : all;
    setErrors(e);
    if (Object.keys(e).length) { set({ step: stepForErrors(e) }); toTop(); toast.error("Some details need attention"); return; }
    setBusy(mode); setServerErr("");
    try {
      const body: any = {
        ...cfgBody(d.cfg), template: d.template, name: d.name.trim(), skill_ids: personal ? [] : d.skill_ids,
        ...cleanTargets(targets), ...(personal ? { personal_topics: true } : {}), kind: d.kind, publish_mode: mode, request_key: requestKey.current,
        recurrence: mode === "now" ? "once" : d.recurrence, reminders_minutes: d.reminders,
      };
      if (d.module_ids.length) body.module_ids = d.module_ids; // results then feed these modules' progress
      if (!personal && manual && chosen.length) { body.question_ids = chosen; body.unique_papers = false; }
      if (mode === "schedule") {
        body.opens_at = d.opens_at;
        if (d.recurrence === "once" && d.closes_at) body.closes_at = d.closes_at;
        if (d.recurrence !== "once" && d.recurrence_until) body.recurrence_until = `${d.recurrence_until}T23:59`;
      }
      const r = await post<any>("/assessments/quick-create", body);
      clearLocalDraft();
      if (r.status === "queued") { setQueued(r.campaign_id); return; }  // finished by the server; progress is shown here
      for (const k of ["assessments", "instances", "dashboard-kpis", "dashboard-home", "upcoming-sessions", "my-assessments"]) qc.invalidateQueries({ queryKey: [k] });
      qc.invalidateQueries({ queryKey: templatesKey });
      toast.success(mode === "now" ? `“${d.name}” is published and opening now — ${r.people} ${r.people === 1 ? "person has" : "people have"} been notified`
        : mode === "schedule" ? `“${d.name}” is scheduled` : `“${d.name}” saved as a draft`);
      for (const n of r.notes ?? []) toast.message(n);
      if (r.warning && !r.warning.ok) toast.warning(`Saved as a draft. ${r.warning.message} Fix this before publishing.`);
      nav(r.instance_id ? `/admin/instances/${r.instance_id}` : `/admin/assessments/${r.assessment_id}`);
    } catch (err) {
      const msg = (err as Error).message;
      setServerErr(msg);
      if (msg.startsWith("Questions needed") || msg.startsWith("Some chosen questions") || msg.startsWith("These questions are not approved")) {
        set({ step: 2 }); setErrors({ pool: msg });
        toTop(); qc.invalidateQueries({ queryKey: ["exam-precheck"] }); qc.invalidateQueries({ queryKey: ["audience-preview"] });
      }
    } finally { setBusy(null); }
  }

  async function saveAsTemplate() {
    if (!saveTpl) return;
    // The chosen skills become the new template's default skills.
    setBusy("tpl");
    try {
      const t = await post<Template>("/assessment-templates", { ...cfgBody({ ...d.cfg, skill_ids: d.skill_ids }), kind: d.kind, name: saveTpl.name.trim(), scope: saveTpl.scope, copy_from: d.template,
        description: tpl ? `Based on “${tpl.name}”.` : undefined });
      toast.success(`Template “${t.name}” saved — reuse it from the Exam Studio`);
      qc.invalidateQueries({ queryKey: templatesKey });
      setSaveTpl(null);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  }

  // Personal papers: the topics that are short first, then the rest of the catalogue.
  const shortIds = (check.data?.shortage ?? []).map((s) => s.skill_id);
  const genSkills = [...(check.data?.shortage ?? []).map((s) => ({ id: s.skill_id, name: s.skill })),
    ...(skills.data ?? []).filter((s: any) => !shortIds.includes(s.id)).map((s: any) => ({ id: s.id, name: s.name }))];
  const skillName = (id: number) => (skills.data ?? []).find((s: any) => s.id === id)?.name ?? `#${id}`;

  const summary = [
                ["Template", tpl?.name ?? "—"],
                ["Type", titleCase(d.kind)],
                ["Coverage", personal ? (audPreview.data?.topics.length ? `Each person's own topics: ${audPreview.data.topics.join(", ")}` : "Each person's own topics") : d.skill_ids.length ? d.skill_ids.map(skillName).join(", ") : <span className="text-red-500">Not chosen</span>],
                ["Audience", hasAudience ? `${people} ${people === 1 ? "person" : "people"}${audPreview.data ? ` in ${audPreview.data.departments} ${audPreview.data.departments === 1 ? "department" : "departments"}` : ""}${(d.exclude_user_ids?.length ?? 0) + excluded ? ` · ${(d.exclude_user_ids?.length ?? 0) + excluded} left out` : ""}` : <span className="text-red-500">Not chosen</span>],
                ["Questions", manual ? `${chosen.length} hand-picked` : `${d.cfg.questions} · ${difficultyOf(d.cfg.mix_shares)}`],
                ["Duration", `${d.cfg.duration_minutes} min · pass ${d.cfg.pass_percentage}%`],
                ["Types", d.cfg.qtypes.length ? d.cfg.qtypes.map(qtypeLabel).join(", ") : "Any"],
                ["Mode", d.cfg.mode === "proctored" ? "Proctored (camera & mic)" : "Normal"],
                ["Level", `${levelLabel(d.cfg.level)}${d.cfg.allow_repeats ? " · repeats allowed" : ""}`],
                ["Papers", manual || !d.cfg.unique_papers ? "Questions may be shared" : `No question given twice · ${needed} needed in all`],
                ["Capacity", manual ? `${chosen.length} chosen by hand` : check.data ? <span className={check.data.ok ? "text-teal-700" : "text-amber-700"}>{check.data.ok ? "Enough questions" : `${check.data.needed} more needed`}</span> : personal ? "Checked once people are chosen" : `${available} approved`],
                ["Release", d.publish_mode === "now" ? `Now, open ${d.cfg.window_hours} h` : d.publish_mode === "draft" ? "Draft" :
                  `${d.recurrence === "once" ? "" : d.recurrence === "weekly" ? "Weekly from " : "15th & 30th from "}${d.opens_at.replace("T", " ")}`],
              ] as [string, ReactNode][];
  const problems = Object.entries(validate(LAST_STEP)) as [keyof Errors, string][];

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      {/* Header */}
      <div ref={topRef} className="flex scroll-mt-24 flex-wrap items-center gap-3 animate-fade-in">
        <Button variant="ghost" size="sm" asChild><Link to="/admin/exams/assessments"><ArrowLeft className="h-4 w-4" /> Internal Campaigns</Link></Button>
        <div className="order-last w-full min-w-0 sm:order-none sm:w-auto sm:flex-1">
          <h1 className="truncate font-display text-xl font-semibold text-slate-900 sm:text-2xl">{d.name.trim() || "Create Assessment"}</h1>
          <p className="text-xs text-slate-500">From {tpl ? <b className="font-medium text-slate-700">{tpl.name}</b> : "a template"} · times in {getOrgTimezone()}</p>
        </div>
        <span className={cn("ml-auto inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition-colors", saveState === "saved" ? "bg-teal-50 text-teal-700" : "bg-slate-100 text-slate-500")} aria-live="polite">
          {saveState === "saved" ? <><CheckCircle2 className="h-3.5 w-3.5" /> All changes saved</> : <><CircleDashed className="h-3.5 w-3.5 animate-spin" /> Saving…</>}
        </span>
      </div>

      {resumeOffer && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 animate-fade-in">
          <PenLine className="h-4 w-4 text-amber-700" />
          <p className="flex-1 text-sm text-amber-900">You have an unfinished assessment: <b>{resumeOffer.name || "Untitled"}</b> (step {resumeOffer.step + 1}).</p>
          <Button size="sm" variant="ghost" onClick={() => setResumeOffer(null)}>Start fresh</Button>
          <Button size="sm" onClick={() => nav("/admin/assess/create?resume=1", { replace: true })}>Resume it</Button>
        </div>
      )}

      <Stepper step={d.step} setStep={go} done={done} />

      <div className={cn("grid grid-cols-1 gap-5", d.step !== LAST_STEP && "lg:grid-cols-[1fr_300px]")}>
        <div key={d.step} className="min-w-0 space-y-5 animate-slide-in">
          {d.step === 0 && (
            <>
              <Panel title="Template" icon={<Wand2 />} aside={<Button size="sm" variant="secondary" onClick={() => setTplOpen(true)}>Change</Button>}>
                {tpl && (
                  <div className="flex items-center gap-3">
                    <TemplateIcon t={tpl} />
                    <div className="min-w-0 flex-1"><div className="font-medium text-slate-900">{tpl.name}</div><div className="truncate text-xs text-slate-500">{tpl.description}</div></div>
                    <Badge tone={d.cfg.mode === "proctored" ? "red" : "slate"}>{d.cfg.mode === "proctored" ? "Proctored" : "Normal"}</Badge>
                  </div>
                )}
              </Panel>
              <Panel title="Basics" icon={<FileText />}>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                  <Field label="Assessment name" className="md:col-span-2" error={errors.name}>
                    <Input autoFocus value={d.name} maxLength={200} onChange={(e) => set({ name: e.target.value })}
                      placeholder={tpl ? `${tpl.name} — ${new Date().toLocaleDateString(undefined, { month: "long", year: "numeric" })}` : "Exam name"} />
                  </Field>
                  <Field label="Assessment type">
                    <Select value={d.kind} onChange={(e) => set({ kind: e.target.value })}>
                      {Array.from(new Set([d.kind, ...ASSESSMENT_KINDS])).map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}
                    </Select>
                  </Field>
                </div>
              </Panel>
              <Panel title="What it covers" icon={<Layers />}>
                <label className="mb-4 flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                  <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--brand)]" checked={personal}
                    onChange={(e) => set({ personal_topics: e.target.checked })} />
                  <span className="text-sm"><span className="font-medium text-slate-900">Personal papers from each person's own topics</span>
                    <span className="block text-xs text-slate-500">One examination for everyone. Each person's questions come from the skills their department and designation require and the topics in their My Expertise. Same number of questions, same marks and the same difficulty mix for all; nobody gets a question twice.</span></span>
                </label>
                {personal ? <p className="text-xs text-slate-500">Skills are taken from each person's profile, so there is nothing to choose here.</p> : null}
                <div className={personal ? "hidden" : undefined}>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div>
                    <div className="label">Module <span className="font-normal normal-case text-slate-400">(optional — loads its mapped skills)</span></div>
                    <MultiPicker loading={modules.isLoading} error={modules.error} items={modules.data} value={d.module_ids} onChange={chooseModules}
                      getLabel={(m: any) => m.name} getSub={(m: any) => m.skill ?? undefined} placeholder="Search modules…" />
                  </div>
                  <div>
                    <div className="label">Skills <span className="text-red-500">*</span></div>
                    <MultiPicker loading={skills.isLoading} error={skills.error} items={skills.data} value={d.skill_ids} onChange={(v) => set({ skill_ids: v })}
                      getLabel={(s: any) => s.name} placeholder="Search skills…" />
                    {errors.skills && <p className="mt-1 text-xs font-medium text-red-600">{errors.skills}</p>}
                  </div>
                </div>
                {d.skill_ids.length > 0 && (
                  <p className={cn("mt-3 flex items-center gap-1.5 text-xs font-medium", pool.isLoading ? "text-slate-400" : available >= needed ? "text-teal-700" : "text-amber-700")}>
                    <BookOpenCheck className="h-3.5 w-3.5" />
                    {pool.isLoading ? "Checking the question bank…" : `${available} approved question${available === 1 ? "" : "s"} found${d.cfg.qtypes.length ? " of the chosen types" : ""}; this exam needs ${needed}.`}
                  </p>
                )}
                </div>
              </Panel>
            </>
          )}

          {d.step === 1 && (
            <>
              <Panel title="Who sits it" icon={<Users />} aside={hasAudience ? <Badge tone={people ? "teal" : "amber"}>{audPreview.isFetching && !audPreview.data ? "Counting…" : `${people} ${people === 1 ? "person" : "people"}`}</Badge> : undefined}>
                <label className="mb-3 flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-900">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={!!d.all_employees}
                    onChange={(e) => set({ all_employees: e.target.checked })} />
                  Entire organisation <span className="font-normal text-slate-500">— everyone who can sit an examination</span>
                </label>
                <div className={cn("grid grid-cols-1 gap-4 md:grid-cols-3", d.all_employees && "hidden")}>
                  <div><div className="label">Departments</div>
                    <MultiPicker loading={depts.isLoading} error={depts.error} items={depts.data} value={d.department_ids} onChange={(v) => set({ department_ids: v })} getLabel={(x: any) => x.name} placeholder="Everyone in…" /></div>
                  <div><div className="label">Designations</div>
                    <MultiPicker loading={desigs.isLoading} error={desigs.error} items={desigs.data} value={d.designation_ids} onChange={(v) => set({ designation_ids: v })} getLabel={(x: any) => x.name} placeholder="Everyone with…" /></div>
                  <div><div className="label">People</div>
                    <MultiPicker loading={sitters.isLoading} error={sitters.error} items={sitters.data} value={d.user_ids} onChange={(v) => set({ user_ids: v })} getLabel={(e) => e.full_name} getSub={(e) => e.email} placeholder="Search people…" /></div>
                </div>
                {(hasAudience || (d.exclude_user_ids?.length ?? 0) > 0) && (
                  <button type="button" className="mt-2 text-xs font-medium text-accent-700 hover:underline"
                    onClick={() => set({ department_ids: [], designation_ids: [], user_ids: [], all_employees: false, exclude_user_ids: [] })}>Clear selection</button>
                )}
                {errors.people && <p className="mt-2 text-xs font-medium text-red-600">{errors.people}</p>}
                {hasAudience && <div className="mt-4"><AudienceBreakdown q={audPreview} personal={personal}
                  unticked={(d.exclude_user_ids ?? []).map((id) => ({ id, name: sitters.data?.find((p) => p.id === id)?.full_name ?? "…" }))}
                  onInclude={(id) => set({ exclude_user_ids: (d.exclude_user_ids ?? []).filter((x) => x !== id) })}
                  onExclude={(...ids) => set({ exclude_user_ids: Array.from(new Set([...(d.exclude_user_ids ?? []), ...ids])) })} /></div>}
                {profile.data && (profile.data.suggested_level || roleSkills.length > 0) && (
                  <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl bg-accent-50/60 px-3 py-2 text-xs text-slate-700 animate-fade-in">
                    <Sparkles className="h-3.5 w-3.5 text-accent-700" />
                    {profile.data.suggested_level && <span className="flex-1">Suggested from {profile.data.basis}: <b>{levelLabel(profile.data.suggested_level)}</b>
                      {d.cfg.level === profile.data.suggested_level ? " (applied)" : ""}</span>}
                    {profile.data.suggested_level && d.cfg.level !== profile.data.suggested_level && (
                      <Button size="sm" variant="secondary" onClick={() => { const l = profile.data!.suggested_level!; setCfg({ level: l, mix_shares: levelMix(l) }); }}>Apply level</Button>)}
                    {roleSkills.length > 0 && (
                      <Button size="sm" variant="secondary" onClick={() => { set({ skill_ids: [...d.skill_ids, ...roleSkills.map((s) => s.id)] }); toast.success(`Added ${roleSkills.map((s) => s.name).join(", ")}`); }}>
                        Use this role's skills ({roleSkills.length})</Button>)}
                  </div>
                )}
                <p className={cn("mt-2 text-xs", excluded ? "font-medium text-amber-700" : "text-slate-400")}>{excluded
                  ? `${excluded} chosen ${excluded === 1 ? "person can" : "people can"} see the answer keys (administrators / question managers) and will not be given this exam.`
                  : "Administrators and question managers can see the answer keys, so they are never given an exam."}</p>
              </Panel>
            </>
          )}

          {d.step === 2 && (
            <>
              <Panel title="Question summary" icon={<BookOpenCheck />}>
                <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                  <Stat label="Questions" value={d.cfg.questions} sub={manual ? "same for everyone" : d.cfg.unique_papers ? "none shared" : "own selection each"} />
                  <Stat label="Total marks" value={`≈${Math.round(d.cfg.questions * avgMarks)}`} sub={`pass at ${d.cfg.pass_percentage}%`} />
                  <Stat label="Duration" value={`${d.cfg.duration_minutes}m`} sub={`≈${Math.round((d.cfg.duration_minutes * 60) / Math.max(1, d.cfg.questions))}s per question`} />
                  <Stat label="Difficulty" value={difficultyOf(d.cfg.mix_shares)} sub={`${counts.easy} easy · ${counts.medium} med · ${counts.hard} hard`} />
                </div>
                <div className="mt-5 space-y-5">
                  <div>
                    <LevelPicker cfg={d.cfg} set={setMixCfg} />
                    {suggested && (
                      <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                        <Sparkles className="h-3.5 w-3.5 text-accent-600" /> Suggested from {profile.data?.basis}: <b className="text-slate-700">{levelLabel(suggested)}</b>
                        {d.cfg.level !== suggested && <button type="button" className="font-semibold text-accent-700 hover:underline" onClick={() => setMixCfg({ level: suggested, mix_shares: levelMix(suggested) })}>Apply</button>}
                      </p>
                    )}
                  </div>
                  <Essentials cfg={d.cfg} set={setCfg} />
                  <div><div className="label">Difficulty distribution</div><DifficultyMix cfg={d.cfg} set={setMixCfg} exact={personal} /></div>
                  <div><div className="label">Question types</div><QuestionTypes cfg={d.cfg} set={setCfg} /></div>
                </div>
              </Panel>

              <Panel title="Questions" icon={<Sparkles />} aside={manual
                ? <span className="rounded-full bg-accent-50 px-2.5 py-1 text-xs font-semibold text-accent-800">{chosen.length} chosen</span>
                : <span className={cn("rounded-full px-2.5 py-1 text-xs font-semibold", !check.data ? "bg-slate-100 text-slate-500" : check.data.ok ? "bg-teal-50 text-teal-700" : "bg-amber-50 text-amber-800")}>
                    {check.error ? "Check failed" : !checkBody ? "Choose people first" : !check.data ? "Checking…" : check.data.ok ? "Enough questions" : `${check.data.needed} more needed`}</span>}>
                <div className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup" aria-label="How questions are chosen">
                  {([["auto", "Pick automatically", personal ? "From each person's own topics, at this level and mix" : "By skill, level and type — each person gets their own selection", <Shuffle key="a" />],
                    ["manual", "I'll choose the questions", "Hand-pick from the approved bank — everyone gets the same paper", <ListChecks key="m" />]] as const).map(([v, l, h, icon]) => (
                    <button key={v} type="button" role="radio" aria-checked={(d.question_mode ?? "auto") === v}
                      onClick={() => { setD((x) => withQuestionMode(x, v, tpl)); setErrors((e) => ({ ...e, pool: undefined })); if (v === "manual" && !chosen.length) setPickerOpen(true); }}
                      className={cn("flex items-start gap-3 rounded-xl border p-3 text-left transition-all duration-200",
                        (d.question_mode ?? "auto") === v ? "border-accent-500 bg-accent-50/60 ring-1 ring-accent-500" : "border-slate-200 hover:border-slate-300 hover:bg-slate-50")}>
                      <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg [&>svg]:h-4 [&>svg]:w-4", (d.question_mode ?? "auto") === v ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-500")}>{icon}</span>
                      <span><span className="block text-sm font-semibold text-slate-900">{l}</span><span className="block text-xs text-slate-500">{h}</span></span>
                    </button>
                  ))}
                </div>
                {errors.pool && (
                  <div className="mb-4 flex gap-3 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900" role="alert">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><div>{errors.pool}</div>
                  </div>
                )}

                {manual ? (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button onClick={() => setPickerOpen(true)}><ListChecks className="h-4 w-4" /> {chosen.length ? "Change questions" : "Choose questions"}</Button>
                      {canGenerate && <Button variant="secondary" onClick={() => setGenCounts(splitByMix(5, d.cfg.mix_shares))}><Sparkles className="h-4 w-4" /> Generate questions</Button>}
                      <span className="text-xs text-slate-500">Everyone gets these same questions{d.cfg.shuffle_questions ? ", in a shuffled order" : ""}.</span>
                    </div>
                    {seenCount > 0 && (
                      <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        <span className="flex-1">{seenCount} chosen question{seenCount === 1 ? " was" : "s were"} already given to someone sitting this exam.</span>
                        <label className="flex items-center gap-1.5 font-medium"><input type="checkbox" checked={d.cfg.allow_repeats} onChange={(e) => setCfg({ allow_repeats: e.target.checked })} /> Allow repeats for this exam</label>
                      </div>
                    )}
                    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200">
                      {!chosen.length ? <p className="px-3 py-8 text-center text-sm text-slate-400">No questions chosen yet.</p> : (
                        <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
                          {chosen.map((id, i) => {
                            const q = chosenQs.data?.find((x) => x.id === id);
                            const s = chosenSeen.data?.find((x) => x.question_id === id);
                            return (
                              <li key={id} className="flex items-center gap-3 px-3 py-2">
                                <span className="w-6 text-right text-xs tabular-nums text-slate-400">{i + 1}</span>
                                <span className="min-w-0 flex-1 truncate text-sm text-slate-800" title={q?.title}>{q?.title ?? (chosenQs.isLoading ? "Loading…" : `Question #${id}`)}</span>
                                {s?.count ? <span title={s.seen_by.join(", ")}><Badge tone="amber">Seen by {s.count}</Badge></span> : null}
                                {q && <Badge tone="slate" className="hidden sm:inline-flex">{qtypeLabel(q.qtype)}</Badge>}
                                {q && <DiffChip d={q.difficulty} />}
                                <button type="button" onClick={() => set({ question_ids: chosen.filter((x) => x !== id) })} className="rounded-md p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove ${q?.title ?? id}`}><X className="h-4 w-4" /></button>
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    {check.error ? <div className="mb-4"><ErrorBox error={check.error} onRetry={() => check.refetch()} /></div>
                      : <ShortfallPanel check={check.data && !canGenerate ? { ...check.data, fixes: check.data.fixes.filter((x) => x.kind !== "generate") } : check.data}
                          loading={check.isFetching || (!!checkBody && !debounced)} onFix={fix} repeats={d.cfg.allow_repeats} />}
                    <div className={cn("grid grid-cols-1 gap-2", canGenerate ? "sm:grid-cols-3" : "sm:grid-cols-2")}>
                      {canGenerate && <button type="button" onClick={() => setGenCounts(splitByMix(Math.min(50, check.data && !check.data.ok ? check.data.needed : 5), d.cfg.mix_shares))}
                        className="rounded-xl border border-accent-200 bg-accent-50/40 p-3 text-left transition-all hover:-translate-y-0.5 hover:border-accent-400 hover:shadow-card">
                        <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-900"><Sparkles className="h-4 w-4 text-accent-600" /> Generate questions</div>
                        <div className="text-xs text-slate-500">From the skills or a module's material, at this level</div></button>}
                      <button type="button" onClick={() => fix("choose", null)}
                        className="rounded-xl border border-slate-200 p-3 text-left transition-all hover:-translate-y-0.5 hover:border-accent-300 hover:bg-accent-50/40">
                        <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-900"><ListChecks className="h-4 w-4 text-slate-500" /> Choose questions</div>
                        <div className="text-xs text-slate-500">Hand-pick from the approved bank</div></button>
                      <Link to="/admin/bank/questions?new=1" className="rounded-xl border border-slate-200 p-3 transition-all hover:-translate-y-0.5 hover:border-accent-300 hover:bg-accent-50/40">
                        <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-900"><PenLine className="h-4 w-4 text-slate-500" /> Add manually</div>
                        <div className="text-xs text-slate-500">Write a question; it joins the pool once approved</div></Link>
                    </div>
                    {!personal && <><div className="mt-4">
                      {(pool.data ?? []).map((p) => (
                        <div key={p.skill_id} className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-slate-50 px-3 py-2 text-xs">
                          <b className="text-slate-900">{p.skill}</b>
                          <span className="text-slate-600">{p.total} approved</span>
                          <span className="text-slate-400">{p.by_difficulty.easy} easy · {p.by_difficulty.medium} medium · {p.by_difficulty.hard} hard</span>
                          <span className="ml-auto text-slate-400">{Object.entries(p.by_type).map(([k, v]) => `${v} ${qtypeLabel(k).toLowerCase()}`).join(" · ")}</span>
                        </div>
                      ))}
                    </div>
                    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200">
                      <div className="flex items-center justify-between bg-slate-50 px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                        <span>Questions this exam can draw from</span><span>{poolQs.data?.length ?? 0}{(poolQs.data?.length ?? 0) >= 60 ? "+" : ""}</span>
                      </div>
                      {poolQs.isLoading ? <Skeleton className="m-3 h-24" /> : !poolQs.data?.length ? (
                        <p className="px-3 py-6 text-center text-sm text-slate-400">No approved questions match yet. Generate some or add them with the options above.</p>
                      ) : (
                        <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
                          {poolQs.data.map((q, i) => (
                            <li key={q.id} className="flex items-center gap-3 px-3 py-2 animate-fade-in" style={{ animationDelay: `${Math.min(i, 12) * 20}ms` }}>
                              <span className="min-w-0 flex-1 truncate text-sm text-slate-800" title={q.title}>{q.title}</span>
                              <Badge tone="slate">{qtypeLabel(q.qtype)}</Badge>
                              <span className="hidden sm:inline"><DiffChip d={q.difficulty} /></span>
                              <span className="hidden w-14 text-right text-xs tabular-nums text-slate-500 md:inline">{q.marks} mk</span>
                              <span className="hidden w-28 truncate text-xs text-slate-400 lg:inline">{q.skill}</span>
                              <button type="button" onClick={() => setPreview(q)} className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label={`Preview ${q.title}`}><Eye className="h-4 w-4" /></button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div></>}
                    <p className="mt-3 text-xs text-slate-500">
                      Each person gets their own selection when the exam opens: {d.cfg.unique_papers ? "no two people share a question, " : "two people may share some questions, "}{d.cfg.allow_repeats ? "repeats of earlier questions are allowed, " : "nobody sees a question they have answered before, "}near-duplicates are never paired, and correct answers are never sent to employees. Individual papers can be reviewed or a question replaced on the session's Allocation tab.
                    </p>
                  </>
                )}
                <GeneratedReview items={generated} setItems={setGenerated} onChanged={afterReview} canApprove={canApprove} />
              </Panel>
              <div>
                <div className="mb-2 text-xs font-semibold text-slate-900">More Options <span className="font-normal text-slate-500">— optional; the template's defaults are already applied</span></div>
                <AdvancedSettings cfg={d.cfg} set={setCfg} />
              </div>
            </>
          )}

          {d.step === 3 && (
            <>
              <Panel title="How to release it" icon={<Rocket />}>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Publication">
                  {([["now", "Publish now", "Opens in a minute; people are notified", <Send key="s" />],
                    ["schedule", "Schedule for later", "Pick dates, or repeat weekly / monthly", <CalendarClock key="c" />],
                    ["draft", "Save as draft", "Keep it to finish or publish later", <Save key="d" />]] as const).map(([v, l, h, icon]) => (
                    <button key={v} type="button" role="radio" aria-checked={d.publish_mode === v} onClick={() => set({ publish_mode: v })}
                      className={cn("flex flex-col items-start gap-2 rounded-xl border p-4 text-left transition-all duration-200",
                        d.publish_mode === v ? "border-accent-500 bg-accent-50/60 ring-1 ring-accent-500" : "border-slate-200 hover:border-slate-300 hover:bg-slate-50")}>
                      <span className={cn("grid h-9 w-9 place-items-center rounded-lg [&>svg]:h-4 [&>svg]:w-4", d.publish_mode === v ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-500")}>{icon}</span>
                      <span className="text-sm font-semibold text-slate-900">{l}</span><span className="text-xs text-slate-500">{h}</span>
                    </button>
                  ))}
                </div>
                {d.publish_mode === "now" && (
                  <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 animate-fade-in">
                    <Field label="Open for (hours)" hint="How long people have to start it">
                      <Input type="number" min={1} max={720} value={d.cfg.window_hours} onChange={(e) => setCfg({ window_hours: Math.max(1, Math.min(720, Number(e.target.value) || 1)) })} />
                    </Field>
                  </div>
                )}
                {d.publish_mode === "schedule" && (
                  <div className="mt-4 space-y-4 animate-fade-in">
                    <Field label="Repeat">
                      <div className="inline-flex flex-wrap rounded-lg bg-slate-100 p-0.5 text-xs font-medium" role="group">
                        {([["once", "One time"], ["weekly", "Every week"], ["monthly_15_30", "15th & 30th monthly"]] as const).map(([v, l]) => (
                          <button key={v} type="button" aria-pressed={d.recurrence === v} onClick={() => set({ recurrence: v })}
                            className={cn("rounded-md px-3 py-1.5 transition-all", d.recurrence === v ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>{l}</button>
                        ))}
                      </div>
                    </Field>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <Field label={d.recurrence === "once" ? "Opens" : "First session opens"} error={errors.opens}>
                        <Input type="datetime-local" value={d.opens_at} onChange={(e) => set({ opens_at: e.target.value })} />
                      </Field>
                      {d.recurrence === "once" ? (
                        <Field label="Closes" error={errors.closes} hint="People can start any time in between">
                          <Input type="datetime-local" value={d.closes_at} onChange={(e) => set({ closes_at: e.target.value })} />
                        </Field>
                      ) : (
                        <>
                          <Field label="Each session stays open (hours)">
                            <Input type="number" min={1} max={144} value={d.cfg.window_hours} onChange={(e) => setCfg({ window_hours: Math.max(1, Math.min(144, Number(e.target.value) || 1)) })} />
                          </Field>
                          <Field label="Repeat until (optional)" error={errors.until}>
                            <Input type="date" value={d.recurrence_until} onChange={(e) => set({ recurrence_until: e.target.value })} />
                          </Field>
                        </>
                      )}
                    </div>
                    {d.recurrence === "monthly_15_30" && (
                      <p className="flex items-center gap-1.5 text-xs text-slate-500"><Repeat className="h-3.5 w-3.5" /> Runs on the 15th and 30th at the same time; in February the second session is on the last day (28th or 29th).</p>
                    )}
                    {d.recurrence === "weekly" && d.opens_at && (
                      <p className="flex items-center gap-1.5 text-xs text-slate-500"><Repeat className="h-3.5 w-3.5" /> Every {new Date(d.opens_at).toLocaleDateString(undefined, { weekday: "long" })} at {d.opens_at.slice(11, 16)}.</p>
                    )}
                  </div>
                )}
                {d.publish_mode !== "draft" && (
                  <div className="mt-5">
                    <div className="label">Remind employees</div>
                    <div className="flex flex-wrap gap-1.5">
                      {REMINDERS.map(([m, l]) => {
                        const on = d.reminders.includes(m);
                        return <button key={m} type="button" aria-pressed={on} onClick={() => set({ reminders: on ? d.reminders.filter((x) => x !== m) : [...d.reminders, m] })}
                          className={cn("rounded-full border px-3 py-1 text-xs font-medium transition-colors", on ? "border-accent-500 bg-accent-50 text-accent-800" : "border-slate-200 text-slate-500 hover:bg-slate-50")}>{l}</button>;
                      })}
                    </div>
                    <p className="mt-1 text-xs text-slate-400">Everyone assigned is notified when the exam is published; reminders go out before it opens.</p>
                  </div>
                )}
              </Panel>
            </>
          )}

          {d.step === LAST_STEP && (
            <>
              <Panel title="Review" icon={<ListChecks />}>
                {d.publish_mode !== "draft" && <p className="mb-3 text-sm text-slate-600">This creates one campaign for everyone chosen. Each person is counted once.</p>}
                <dl className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
                  {summary.map(([k, v]) => (
                    <div key={k} className="flex gap-3 border-b border-slate-100 py-2">
                      <dt className="w-24 shrink-0 text-xs text-slate-500">{k}</dt>
                      <dd className="min-w-0 flex-1 break-words text-sm font-medium text-slate-800">{v}</dd>
                    </div>
                  ))}
                </dl>
              </Panel>
              <Panel title="Before you publish" icon={<CheckCircle2 />}>
                {problems.length ? (
                  <ul className="space-y-2">
                    {problems.map(([k, msg]) => (
                      <li key={k} className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                        <span className="min-w-0 flex-1">{msg}</span>
                        <Button size="sm" variant="secondary" onClick={() => go(stepForErrors({ [k]: msg }))}>Fix</Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="flex items-center gap-2 text-sm text-teal-800"><CheckCircle2 className="h-4 w-4" /> Everything needed is filled in. The server checks the question pool again when you publish.</p>
                )}
                <ul className="mt-4 space-y-1 text-xs text-slate-500">
                  <li>The timer runs on the server and the exam is submitted automatically when time runs out; there is no extra time after the deadline.</li>
                  <li>{manual ? "Everyone gets the questions you chose." : d.cfg.unique_papers ? "Every employee gets their own questions; none is given to two people." : "Every employee gets their own selection. Two people may share some questions; nobody gets one twice."}</li>
                  <li>{d.cfg.mode === "proctored" ? "Proctored: employees give consent and pass a camera and microphone check before starting." : "Normal mode: no camera or microphone is needed."}</li>
                </ul>
              </Panel>
              {serverErr && <ErrorBox error={serverErr} />}
            </>
          )}

          {/* Footer navigation */}
          <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-4">
            {d.step > 0 && <Button variant="secondary" onClick={() => go(d.step - 1)}><ArrowLeft className="h-4 w-4" /> Back</Button>}
            <Button variant="ghost" onClick={() => setSaveTpl({ name: `${d.name.trim() || tpl?.name || "My"} template`, scope: "organization" })}>Save as new template</Button>
            <div className="ml-auto flex flex-wrap gap-2">
              {d.step < LAST_STEP ? <Button onClick={() => go(d.step + 1)}>Continue <ArrowRight className="h-4 w-4" /></Button> : (
                <>
                  {d.publish_mode !== "draft" && <Button variant="secondary" loading={busy === "draft"} onClick={() => submit("draft")}><Save className="h-4 w-4" /> Save draft</Button>}
                  {d.publish_mode === "draft" && <Button loading={busy === "draft"} onClick={() => submit("draft")}><Save className="h-4 w-4" /> Save draft</Button>}
                  {d.publish_mode === "schedule" && <Button loading={busy === "schedule"} onClick={() => submit("schedule")}><CalendarClock className="h-4 w-4" /> Schedule campaign</Button>}
                  {d.publish_mode === "now" && <Button loading={busy === "now"} onClick={() => submit("now")}><Send className="h-4 w-4" /> Publish campaign</Button>}
                </>
              )}
            </div>
          </div>
        </div>

        {/* Live summary; the review step shows the same facts in full */}
        <aside className={cn("lg:sticky lg:top-20 lg:self-start", d.step === LAST_STEP && "hidden")}>
          <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-card">
            <div className="bg-navy-900 px-4 py-3 text-white">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-indigo-200">Summary</div>
              <div className="truncate font-display font-semibold">{d.name.trim() || "No name yet"}</div>
            </div>
            <dl className="divide-y divide-slate-100 text-sm">
              {summary.map(([k, v]) => (
                <div key={k} className="flex gap-3 px-4 py-2"><dt className="w-20 shrink-0 text-xs text-slate-400">{k}</dt><dd className="min-w-0 flex-1 break-words text-xs font-medium text-slate-800">{v}</dd></div>
              ))}
            </dl>
            <div className="flex items-center gap-1.5 border-t border-slate-100 bg-slate-50 px-4 py-2 text-[11px] text-slate-500"><Clock className="h-3 w-3" /> The template is not changed by edits here.</div>
          </div>
        </aside>
      </div>

      <QuestionPicker open={pickerOpen} onClose={() => setPickerOpen(false)} selected={chosen} audience={audienceIds}
        skills={d.skill_ids.map((id) => ({ id, name: skillName(id) }))} onChange={(ids) => set({ question_ids: ids, question_mode: "manual" })} />
      <GenerateDialog open={!!genCounts} onClose={() => setGenCounts(null)} counts={genCounts ?? { easy: 0, medium: 0, hard: 0 }} qtypes={d.cfg.qtypes}
        skills={personal ? genSkills : d.skill_ids.map((id) => ({ id, name: skillName(id) }))} modules={(modules.data ?? []).map((m) => ({ id: m.id, name: m.name }))}
        moduleIds={d.module_ids} designationIds={d.designation_ids} designations={(desigs.data ?? []).map((x: any) => ({ id: x.id, name: x.name }))}
        onGenerated={(items) => setGenerated((g) => [...items, ...g])} />
      <Dialog open={!!queued} onOpenChange={(o) => { if (!o) nav("/admin/exams/assessments"); }} title="Preparing the examination"
        description="It is large, so the server makes it in the background. Nobody can start before it is complete.">
        {queued && <CampaignProgress id={queued} onDone={() => { for (const k of ["assessments", "instances", "dashboard-home", "upcoming-sessions", "my-assessments"]) qc.invalidateQueries({ queryKey: [k] }); }}>
          {(c) => c.status === "done" && c.instance_id ? <Button asChild><Link to={`/admin/instances/${c.instance_id}`}>Open the examination</Link></Button> : null}
        </CampaignProgress>}
      </Dialog>
      <Dialog open={tplOpen} onOpenChange={setTplOpen} wide title="Choose a template" description="Its settings replace the current ones; your name, skills and people stay.">
        <div className="grid max-h-[60vh] grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
          {templates.map((t) => (
            <button key={t.key} type="button" onClick={() => chooseTemplate(t)}
              className={cn("flex items-start gap-3 rounded-xl border p-3 text-left transition-all", t.key === d.template ? "border-accent-500 bg-accent-50/60" : "border-slate-200 hover:bg-slate-50")}>
              <TemplateIcon t={t} size="sm" />
              <span className="min-w-0"><span className="block text-sm font-semibold text-slate-900">{t.name}</span>
                <span className="block text-xs text-slate-500">{t.questions} q · {t.duration_minutes} min · {t.difficulty} · {t.mode === "proctored" ? "Proctored" : "Normal"}</span></span>
            </button>
          ))}
        </div>
      </Dialog>
      <Dialog open={!!preview} onOpenChange={(o) => { if (!o) setPreview(null); }} title="Question preview" description="Answers are hidden here and are never sent to employees.">
        {preview && (
          <div className="space-y-3">
            <p className="text-sm font-medium text-slate-900">{preview.title}</p>
            <div className="flex flex-wrap gap-1.5"><Badge tone="slate">{qtypeLabel(preview.qtype)}</Badge><Badge tone="teal">{preview.difficulty}</Badge><Badge tone="slate">{preview.marks} mark{preview.marks === 1 ? "" : "s"}</Badge>{preview.skill && <Badge tone="slate">{preview.skill}</Badge>}<Badge tone="slate">{preview.source}</Badge></div>
            <Button variant="secondary" size="sm" asChild><Link to={`/admin/bank/questions?q=${encodeURIComponent(preview.title.slice(0, 60))}`}>Open in the question bank to edit</Link></Button>
          </div>
        )}
      </Dialog>
      <Dialog open={!!saveTpl} onOpenChange={(o) => { if (!o) setSaveTpl(null); }} title="Save as a new template"
        description="Saves these settings (and the chosen skills) as a reusable template. This exam is not created yet."
        footer={<><Button variant="secondary" onClick={() => setSaveTpl(null)}>Cancel</Button><Button loading={busy === "tpl"} disabled={!saveTpl?.name.trim()} onClick={saveAsTemplate}>Save template</Button></>}>
        {saveTpl && (
          <div className="space-y-4">
            <Field label="Template name"><Input autoFocus maxLength={120} value={saveTpl.name} onChange={(e) => setSaveTpl({ ...saveTpl, name: e.target.value })} /></Field>
            <Field label="Who can use it">
              <Select value={saveTpl.scope} onChange={(e) => setSaveTpl({ ...saveTpl, scope: e.target.value as "organization" | "personal" })}>
                <option value="organization">Everyone who manages exams (Organization)</option>
                <option value="personal">Only me (My templates)</option>
              </Select>
            </Field>
          </div>
        )}
      </Dialog>
    </div>
  );
}
