/**
 * Quick Create: who, what, when, then one last look. A one-time examination goes through the same endpoint as the five-step builder, a repeating one becomes
 * an automation rule, so nothing here has rules of its own. Everything not asked is taken from the chosen template, the standard one
 * to begin with: proctored, two warnings.
 */
import { useEffect, useRef, useState } from "react";
import { useQueryClient, useMutation } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, BookmarkPlus, Repeat, Rocket, Save, SlidersHorizontal, Users } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Button, Checkbox, ChoiceCard, ChoiceGroup, EmptyState, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { FlowSteps } from "@/components/shared/FlowSteps";
import { MultiPicker } from "@/components/shared/assessment";
import { UpcomingDates } from "@/features/assessment-automation/UpcomingDates";
import { useAuth } from "@/contexts/AuthContext";
import { useDesignations, useSkills } from "@/hooks/useApi";
import { post } from "@/services/api-client";
import { cn, newRequestKey } from "@/utils";
import { AudienceChoice } from "./AudienceChoice";
import { CampaignField, useExamCampaigns, type ExamCampaign } from "./ExamCampaigns";
import { OwnQuestions } from "./OwnQuestions";
import { cleanTargets, hasTargets, useAudiencePreview } from "./studio/Audience";
import { cfgBody, levelMix, LEVELS, proctoredSecurity, suggestLevel, toCfg, useDesignationProfile, usePrecheck, useTemplateList, type Cfg, type FixKind, type Mix, type Template } from "./studio/api";
import { GenerateDialog, GeneratedReview, splitByMix, type GenItem } from "./studio/GenerateQuestions";
import { SaveTemplateDialog } from "./studio/SaveTemplate";
import { ShortfallPanel } from "./studio/ShortfallPanel";
import { QuickReview } from "./QuickReview";
import { FREQUENCIES, audienceTargets, endsMonth, newQuick, pickOf, quickProblem, ruleBody, whenOf, type Often, type Quick } from "./quick";

const STEPS = ["Audience", "Skills & questions", "Schedule", "Review"] as const;
const LAST = STEPS.length - 1;

export default function QuickCreate() {
  const { can } = useAuth();
  const templates = useTemplateList();
  if (!can("assessments.manage")) return <EmptyState icon={<Users />} title="You cannot create examinations" description="Creating and publishing needs the assessment management permission." />;
  if (templates.error) return <ErrorBox error={templates.error} onRetry={() => templates.refetch()} />;
  if (!templates.data) return <Loading />;
  return <Quick3 list={templates.data} />;
}

function Quick3({ list }: { list: Template[] }) {
  const [params] = useSearchParams();
  const [t, setT] = useState<Template>(() => list.find((x) => x.key === params.get("template")) ?? list.find((x) => x.standard) ?? list.find((x) => x.key === "custom") ?? list[0]);
  const nav = useNavigate();
  const qc = useQueryClient();
  const { can } = useAuth();
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [q, setQ] = useState<Quick>(() => {
    const often = FREQUENCIES.find((x) => x.key === params.get("often"))?.key as Often | undefined;
    return { ...newQuick(), ...(often ? { often } : {}), ...(t.skill_ids.length ? { personal: false, skill_ids: t.skill_ids } : {}) };
  });
  const [cfg, setCfg] = useState<Cfg>(() => toCfg(t));
  const [touched, setTouched] = useState(false);
  const [tried, setTried] = useState(false);
  const [gen, setGen] = useState<Mix | null>(null);
  const [made, setMade] = useState<GenItem[]>([]);
  const [keep, setKeep] = useState(false);
  const key = useRef(newRequestKey());
  const top = useRef<HTMLDivElement>(null);
  const set = (p: Partial<Quick>) => setQ((x) => ({ ...x, ...p }));
  const desigs = useDesignations(), skills = useSkills();
  const targets = audienceTargets(q);
  // A campaign brings its people; they can still be changed for this examination.
  const choose = (c: ExamCampaign | null) => {
    const pick = c && hasTargets(c.audience) ? pickOf(c.audience) : null;
    set({ campaign_id: c?.id ?? null, ...pick });
    if (c && hasTargets(c.audience) && !pick) toast.message("The people of this campaign were chosen in more than one way. Choose them here, or use the full builder.");
  };
  // Another template brings its own settings and skills; the name, the people and the dates stay.
  const start = (k: string) => {
    const next = list.find((x) => x.key === k);
    if (!next) return;
    setT(next); setCfg(toCfg(next)); setTouched(false);
    if (next.skill_ids.length) set({ personal: false, own: false, skill_ids: next.skill_ids });
  };
  const wanted = Number(params.get("campaign")) || null, campaigns = useExamCampaigns(), filled = useRef(false);
  useEffect(() => {
    const c = campaigns.data?.find((x) => x.id === wanted);
    if (c && !filled.current) { filled.current = true; choose(c); }
  }, [campaigns.data, wanted]); // eslint-disable-line react-hooks/exhaustive-deps
  const aud = useAudiencePreview(targets);
  const total = hasTargets(targets) ? aud.data?.total ?? null : 0;
  const bare = q.personal && !q.own ? (aud.data?.incomplete ?? []).filter((x) => x.missing.includes("topics")) : [];
  const suggested = useDesignationProfile(targets.designation_ids, []).data?.suggested_level ?? null;
  useEffect(() => { const next = suggestLevel({ level: cfg.level, touched }, suggested); if (next !== cfg.level) setCfg((c) => ({ ...c, level: next, mix_shares: levelMix(next) })); }, [suggested]); // eslint-disable-line react-hooks/exhaustive-deps
  const paper = { template: t.key, questions: cfg.questions, mix: cfg.mix_shares, level: cfg.level, qtypes: cfg.qtypes, unique_papers: cfg.unique_papers && !q.own, allow_repeats: cfg.allow_repeats, max_attempts: cfg.max_attempts,
    skill_ids: q.personal || q.own ? [] : q.skill_ids, ...(q.personal && !q.own ? { personal_topics: true } : {}), ...cleanTargets(targets) };
  const [asked, setAsked] = useState<typeof paper | null>(null);
  const paperKey = JSON.stringify(paper), ready = step >= 1 && !!total && !q.own && (q.personal ? !bare.length : q.skill_ids.length > 0);
  useEffect(() => { const id = setTimeout(() => setAsked(ready ? paper : null), 350); return () => clearTimeout(id); }, [paperKey, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const check = usePrecheck(q.own ? null : asked);
  const problem = (s: number) => quickProblem(s, q, { total, bare: bare.length, short: !q.own && check.data && !check.data.ok ? check.data.message : null, minutes: cfg.duration_minutes, questions: cfg.questions, mine: t.scope === "personal" });
  const go = (n: number) => {
    if (n > step) { setTried(true); for (let s = step; s < n; s++) if (problem(s)) return; }
    setTried(false); setStep(n); setReached((r) => Math.max(r, n)); top.current?.scrollIntoView({ block: "start" });
  };
  const send = useMutation({
    mutationFn: async (mode: "publish" | "draft") => {
      if (q.often === "once") {
        const now = q.start === "now";
        return post<any>("/assessments/quick-create", { ...cfgBody(cfg), ...paper, ...(q.own ? { question_ids: q.question_ids } : {}), ...(q.campaign_id ? { exam_campaign_id: q.campaign_id } : {}), name: q.name.trim(), kind: t.kind || "skill", publish_mode: mode === "draft" ? "draft" : now ? "now" : "schedule", window_hours: q.window_hours,
          recurrence: "once", reminders_minutes: [1440, 60], request_key: key.current, ...(mode === "publish" && !now ? { opens_at: `${q.date}T${q.time}` } : {}) });
      }
      return post<any>("/assessment-automation/rules", { ...ruleBody(q, cfg, t.key), ...cleanTargets(targets), is_active: mode === "publish" });
    },
    onSuccess: (r, mode) => {
      for (const k of ["assessments", "instances", "dashboard-home", "upcoming-sessions", "assessment-automation", "exam-campaigns"]) qc.invalidateQueries({ queryKey: [k] });
      const name = `“${q.name.trim()}”`;
      if (q.often !== "once") { toast.success(mode === "draft" ? `${name} is saved and switched off` : `${name} is running`); nav("/admin/exams/automation?view=rules"); return; }
      toast.success(mode === "draft" ? `${name} is saved as a draft` : r.status === "queued" ? `${name} is being prepared` : q.start === "now" ? `${name} is open` : `${name} is scheduled`);
      if (r.warning && !r.warning.ok) toast.warning(r.warning.message);
      nav(r.status === "queued" ? "/admin/exams/assessments" : r.instance_id ? `/admin/instances/${r.instance_id}` : `/admin/assessments/${r.assessment_id}`);
    },
  });
  const submit = (mode: "publish" | "draft") => {
    setTried(true);
    for (const s of mode === "draft" ? [0, 1] : [0, 1, 2]) if (problem(s)) { setStep(s); return; }
    send.mutate(mode);
  };
  const fix = (kind: FixKind, value: number | null) => {
    if (kind === "generate") { const s = check.data?.shortage?.[0]; setGen(s && s.missing <= 50 ? s.mix : splitByMix(Math.min(50, s?.missing ?? value ?? 5), cfg.mix_shares)); }
    else if (kind === "allow_repeats") setCfg({ ...cfg, allow_repeats: true });
    else if (kind === "shared_paper") setCfg({ ...cfg, unique_papers: false });
    else if (kind === "lower" && value) setCfg({ ...cfg, questions: value });
    else nav(`/admin/assess/create?template=${encodeURIComponent(t.key)}`);
  };
  const names = new Map<number, string>((skills.data ?? []).map((s: any) => [s.id, s.name]));
  const why = tried ? problem(step) : null;
  const repeat = q.often !== "once";
  const genSkills = q.personal ? (check.data?.shortage ?? []).map((s) => ({ id: s.skill_id, name: s.skill })) : q.skill_ids.map((id) => ({ id, name: names.get(id) ?? "" }));

  return (
    <div ref={top} className="mx-auto max-w-4xl">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <h1>Quick Create</h1>
        <Button variant="ghost" size="sm" asChild><Link to={`/admin/assess/create?template=${encodeURIComponent(t.key)}`}><SlidersHorizontal className="h-4 w-4" aria-hidden /> Full builder</Link></Button>
      </div>
      <FlowSteps steps={STEPS} current={step} reached={reached} onStep={go} />
      <section key={step} className="flow-body mt-8 rounded-card border border-slate-200 bg-white p-6 shadow-card sm:p-8">
        {step === 0 && <div className="space-y-6">
          <h2 className="text-xl font-semibold text-slate-900">Who takes it?</h2>
          <CampaignField value={q.campaign_id} onChange={choose} start={q} />
          <AudienceChoice value={q} onChange={set} />
          <div role="status" className="flex items-center gap-4 border-t border-slate-100 pt-5">
            <b key={total ?? "-"} className="count-pop text-4xl font-semibold tabular-nums text-slate-900">{total ?? "…"}</b>
            <span className="text-sm text-slate-600">{total === 1 ? "person takes" : "people take"} this examination{aud.data?.rows.length ? <span className="block text-xs text-slate-500">{[...new Set(aud.data.rows.map((r) => r.department ?? "No department"))].slice(0, 6).join(", ")}</span> : null}</span>
          </div>
        </div>}

        {step === 1 && <div className="space-y-6">
          <h2 className="text-xl font-semibold text-slate-900">What is it about?</h2>
          <Field label="Template" hint={t.description || undefined}><Select value={t.key} onChange={(e) => start(e.target.value)}>
            {([["system", "Ready-made"], ["organization", "Your organisation"], ["personal", "Only yours"]] as const).map(([scope, label]) => { const own = list.filter((x) => x.scope === scope); return own.length ? <optgroup key={scope} label={label}>{own.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}</optgroup> : null; })}
          </Select></Field>
          <Field label="Name"><Input autoFocus maxLength={150} value={q.name} onChange={(e) => set({ name: e.target.value })} placeholder="Monthly skills check" /></Field>
          <ChoiceGroup label="Questions" className="grid gap-2 sm:grid-cols-3">
            <ChoiceCard title="Each person's own skills" selected={q.personal && !q.own} onClick={() => set({ personal: true, own: false })}>What their role requires and what they declared</ChoiceCard>
            <ChoiceCard title="The same skills for everyone" selected={!q.personal && !q.own} onClick={() => set({ personal: false, own: false })}>You choose them</ChoiceCard>
            <ChoiceCard title="My own questions" selected={q.own} onClick={() => set({ own: true, often: "once" })}>Write them now or pick from the bank. Everybody gets the same paper</ChoiceCard>
          </ChoiceGroup>
          {q.own && <OwnQuestions ids={q.question_ids} onChange={(v) => set({ question_ids: v })} audience={cleanTargets(targets)} repeats={cfg.allow_repeats} onRepeats={(v) => setCfg({ ...cfg, allow_repeats: v })} />}
          {!q.personal && !q.own && <Field label="Skills"><MultiPicker loading={skills.isLoading} error={skills.error} items={skills.data} value={q.skill_ids} onChange={(v) => set({ skill_ids: v.slice(0, 20) })} getLabel={(x: any) => x.name} placeholder="Search skills…" /></Field>}
          {bare.length > 0 && <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <span>{bare.length} {bare.length === 1 ? "person has" : "people have"} no skills on their profile: {bare.slice(0, 3).map((x) => x.name).join(", ")}{bare.length > 3 ? "…" : ""}</span>
            <Button size="sm" variant="secondary" onClick={() => set({ exclude_user_ids: [...new Set([...q.exclude_user_ids, ...bare.map((x) => x.user_id)])] })}>Leave them out</Button></div>}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {!q.own && <Field label="Questions"><Input type="number" min={1} max={100} value={cfg.questions || ""} onChange={(e) => setCfg({ ...cfg, questions: Number(e.target.value) })} /></Field>}
            <Field label="Minutes"><Input type="number" min={5} max={480} value={cfg.duration_minutes || ""} onChange={(e) => setCfg({ ...cfg, duration_minutes: Number(e.target.value) })} /></Field>
            {!q.own && <Field label="Level"><Select value={cfg.level} onChange={(e) => { const level = e.target.value as Cfg["level"]; setTouched(true); setCfg({ ...cfg, level, mix_shares: levelMix(level) }); }}>{LEVELS.map((l) => <option key={l.key} value={l.key}>{l.label}</option>)}</Select></Field>}
          </div>
          <Checkbox label="Proctored: camera, microphone and fullscreen stay on" checked={cfg.mode === "proctored"} onChange={(v) => setCfg({ ...cfg, mode: v ? "proctored" : "normal", security: v ? proctoredSecurity(cfg.security) : cfg.security })} />
          {ready && <ShortfallPanel check={check.data} loading={check.isFetching} onFix={fix} repeats={cfg.allow_repeats} />}
          {made.length > 0 && <GeneratedReview items={made} setItems={setMade} canApprove={can("questions.manage")} onChanged={() => { for (const k of ["exam-precheck", "skill-pool"]) qc.invalidateQueries({ queryKey: [k] }); }} />}
        </div>}

        {step === 2 && <div className="space-y-6">
          <h2 className="text-xl font-semibold text-slate-900">When does it run?</h2>
          <ChoiceGroup label="How often" className="grid grid-cols-2 gap-2 sm:grid-cols-4">{FREQUENCIES.map((x) => <ChoiceCard key={x.key} title={x.label} selected={q.often === x.key} disabled={q.own && x.key !== "once"} onClick={() => set({ often: x.key, start: "date" })} />)}</ChoiceGroup>
          {q.own && <p className="text-xs text-slate-600">Your own questions are given one time only, so nobody meets them twice.</p>}
          {!repeat && <ChoiceGroup label="Start" className="grid gap-2 sm:grid-cols-2"><ChoiceCard title="On a date" selected={q.start === "date"} onClick={() => set({ start: "date" })} /><ChoiceCard title="As soon as it is published" selected={q.start === "now"} onClick={() => set({ start: "now" })} /></ChoiceGroup>}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {q.start === "date" && <><Field label={repeat ? "First date" : "Date"}><Input type="date" value={q.date} onChange={(e) => set({ date: e.target.value })} /></Field>
              <Field label="Opens at"><Input type="time" value={q.time} onChange={(e) => e.target.value && set({ time: e.target.value })} /></Field></>}
            <Field label="Stays open"><Select value={q.window_hours} onChange={(e) => set({ window_hours: Number(e.target.value) })}>{[[4, "4 hours"], [8, "8 hours"], [24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "7 days"]].map(([h, l]) => <option key={h} value={h}>{l}</option>)}</Select></Field>
            {repeat && <Field label="Last date" hint="Empty: no end"><Input type="date" min={q.date} value={q.until} onChange={(e) => set({ until: e.target.value })} /></Field>}
          </div>
          {q.often === "monthly" && endsMonth(q.date) && <Checkbox label="Always on the last day of the month" checked={q.last_day} onChange={(v) => set({ last_day: v })} />}
          {repeat && <>
            <div><div className="label mb-2">Next six dates</div><UpcomingDates when={q.date && (!q.until || q.until >= q.date) ? whenOf(q) : null} /></div>
            <ChoiceGroup label="Approval" className="grid gap-2 sm:grid-cols-2">
              <ChoiceCard title="Approval required" selected={q.approval} onClick={() => set({ approval: true })}>Three days before each date you see the paper and who takes it, and approve</ChoiceCard>
              <ChoiceCard title="Fully automatic" selected={!q.approval} onClick={() => set({ approval: false })}>Published by itself. If questions are missing, it waits and tells you</ChoiceCard>
            </ChoiceGroup>
          </>}
        </div>}

        {step === LAST && <QuickReview q={q} cfg={cfg} total={total} departments={[...new Set((aud.data?.rows ?? []).map((r) => r.department ?? "No department"))]} skills={q.skill_ids.map((id) => names.get(id) ?? `#${id}`)}
          campaign={campaigns.data?.find((c) => c.id === q.campaign_id)?.name} template={t.name} onEdit={go} />}

        {step >= 2 && repeat && check.data && !check.data.ok && <p className="mt-5 rounded-control border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">There are not enough questions yet. An examination that lacks questions waits, and you are told; nobody gets an incomplete paper.</p>}
        {why && <p role="alert" className="mt-5 text-sm font-medium text-red-700">{why}</p>}
        <div className="mt-4"><ErrorBox error={send.error} /></div>
        <div className={cn("mt-8 flex flex-wrap items-center gap-2", step ? "justify-between" : "justify-end")}>
          {step > 0 && <Button variant="ghost" onClick={() => go(step - 1)}><ArrowLeft className="h-4 w-4" aria-hidden /> Back</Button>}
          {step < LAST ? <Button size="lg" onClick={() => go(step + 1)}>{step === LAST - 1 ? "Review" : "Continue"} <ArrowRight className="h-4 w-4" aria-hidden /></Button> : <span className="flex flex-wrap gap-2">
            <Button size="lg" variant="ghost" onClick={() => setKeep(true)}><BookmarkPlus className="h-4 w-4" aria-hidden /> Save as template</Button>
            <Button size="lg" variant="secondary" disabled={send.isPending} loading={send.isPending && send.variables === "draft"} onClick={() => submit("draft")}><Save className="h-4 w-4" aria-hidden /> Save draft</Button>
            <Button size="lg" disabled={send.isPending} loading={send.isPending && send.variables === "publish"} onClick={() => submit("publish")}>{repeat ? <><Repeat className="h-4 w-4" aria-hidden /> Start automation</> : <><Rocket className="h-4 w-4" aria-hidden /> Publish</>}</Button></span>}
        </div>
      </section>
      {keep && <SaveTemplateDialog name={q.name.trim()} cfg={cfg} skillIds={q.personal || q.own ? [] : q.skill_ids} kind={t.kind} from={t} onClose={() => setKeep(false)} />}
      <GenerateDialog open={!!gen} onClose={() => setGen(null)} counts={gen ?? { easy: 0, medium: 0, hard: 0 }} qtypes={cfg.qtypes} skills={genSkills} modules={[]} moduleIds={[]} designationIds={targets.designation_ids}
        designations={(desigs.data ?? []).map((x: any) => ({ id: x.id, name: x.name }))} onGenerated={(items) => setMade((g) => [...items, ...g])} />
    </div>
  );
}
