import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarDays, CheckCircle2, FileText, Plus, Search, ShieldCheck, Trash2 } from "lucide-react";
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import {
  Badge, Button, Card, CardHeader, Checkbox, ChoiceCard, ChoiceGroup, ConfirmButton, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select,
  StatusBadge, TBody, Td, Textarea, Th, THead, Table, Tabs, TabsContent, TabsList, TabsTrigger,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useEmployeeOptions, useQuestionCategories, useSkills } from "@/hooks/useApi";
import { cn, fmtDateTime, getOrgTimezone, titleCase } from "@/utils";
import { Chips, DIFFICULTIES, DIFF_TONE, ModeBadge, MultiPicker, PROCTOR_EVENTS, ServerClockNote, TabSwitchRuleField, parseIntList, qtypeLabel, toggle } from "@/components/shared/assessment";
import { ScheduleDialog, describeSchedule, timezones } from "@/features/assessments/ScheduleEditor";
import { ASSESSMENT_KINDS, LifecycleBadge } from "@/features/assessments/lifecycle";
import { HybridBuilder } from "@/features/assessments/HybridBuilder";
import { AdaptivePlan } from "@/features/assessments/AdaptivePlan";
import { DeleteExamDialog } from "@/features/assessments/DeleteExamDialog";

type Settings = Record<string, any>;
type Targets = { department_ids?: number[]; designation_ids?: number[]; user_ids?: number[] };
type Form = {
  name: string; description: string; kind: string; department_id: number | null; mode: string; is_template: boolean;
  settings: Settings; targets: Targets;
};

const POLICY_STEPS = ["log", "warn", "final_warn", "submit"];
const STEP_LABEL: Record<string, string> = { log: "Log only", logged: "Log only", warn: "Warn", final_warn: "Final warning", submit: "Auto-submit" };

function fromServer(a: any): Form {
  return {
    name: a.name, description: a.description ?? "", kind: a.kind, department_id: a.department_id ?? null, mode: a.mode,
    is_template: !!a.is_template, settings: a.settings ?? {},
    targets: { department_ids: a.targets?.department_ids ?? [], designation_ids: a.targets?.designation_ids ?? [], user_ids: a.targets?.user_ids ?? [] },
  };
}

function Section({ title, description, children }: { title: string; description?: ReactNode; children: ReactNode }) {
  return (
    <Card>
      <CardHeader title={title} description={description} />
      <div className="space-y-4 p-5">{children}</div>
    </Card>
  );
}

// ======================================================================== questions section

function FixedQuestionPicker({ ids, onChange }: { ids: number[]; onChange: (ids: number[]) => void }) {
  const [q, setQ] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const search = useQuery({
    queryKey: ["questions", "picker", q, difficulty],
    queryFn: () => get<{ items: any[]; total: number }>(`/questions${qs({ q, difficulty, status: "active", page_size: 20 })}`),
  });
  const selected = useQueries({
    queries: ids.map((id) => ({ queryKey: ["questions", "one", id], queryFn: () => get<any>(`/questions/${id}`), staleTime: 60_000 })),
  });
  const totalMarks = selected.reduce((s, r) => s + (r.data?.marks ?? 0), 0);

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div>
        <div className="label">Search the bank (active questions)</div>
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <Input className="pl-8" aria-label="Search questions" placeholder="Search title or scenario…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select className="w-32" value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
            <option value="">Any</option>{DIFFICULTIES.map((d) => <option key={d} value={d}>{d}</option>)}
          </Select>
        </div>
        <div className="mt-2 max-h-80 overflow-y-auto rounded-md border border-slate-200">
          {search.isLoading ? <Loading /> : search.error ? <div className="p-2"><ErrorBox error={search.error} /></div> : !search.data?.items.length ? (
            <div className="p-4 text-center text-xs text-slate-500">No active questions match.</div>
          ) : search.data.items.map((x) => {
            const added = ids.includes(x.id);
            return (
              <div key={x.id} className="flex items-start justify-between gap-2 border-b border-slate-100 px-3 py-2 last:border-0">
                <div className="min-w-0">
                  <div className="line-clamp-2 text-sm text-slate-800">{x.title}</div>
                  <div className="mt-0.5 flex gap-1.5 text-[11px] text-slate-500">
                    <span>#{x.id}</span><span>{qtypeLabel(x.qtype)}</span><Badge tone={DIFF_TONE[x.difficulty]}>{x.difficulty}</Badge><span>{x.marks} mk</span>
                  </div>
                </div>
                <Button size="sm" variant={added ? "ghost" : "secondary"} disabled={added} onClick={() => onChange([...ids, x.id])}>{added ? "Added" : "Add"}</Button>
              </div>
            );
          })}
        </div>
        {search.data && search.data.total > 20 && <p className="mt-1 text-xs text-slate-500">Showing 20 of {search.data.total}. Refine the search to find more.</p>}
      </div>
      <div>
        <div className="label">Selected ({ids.length} questions · {totalMarks} marks)</div>
        {!ids.length ? (
          <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">No questions selected yet.</div>
        ) : (
          <ol className="max-h-[22rem] overflow-y-auto rounded-md border border-slate-200">
            {ids.map((id, i) => {
              const d = selected[i]?.data;
              const inactive = d && d.status !== "active";
              return (
                <li key={id} className={cn("flex items-start justify-between gap-2 border-b border-slate-100 px-3 py-2 last:border-0", inactive && "bg-red-50/60")}>
                  <div className="min-w-0 text-sm">
                    <span className="mr-1 text-xs text-slate-400">{i + 1}.</span>
                    {d ? d.title : selected[i]?.isError ? <span className="text-red-600">Question #{id} not found</span> : <span className="text-slate-400">Loading #{id}…</span>}
                    {inactive && <div className="text-xs text-red-700">This question is {d.status}; replace it or validation will fail.</div>}
                  </div>
                  <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => onChange(ids.filter((x) => x !== id))}><Trash2 className="h-4 w-4" /></Button>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </div>
  );
}

function BlueprintEditor({ rules, onChange }: { rules: any[]; onChange: (r: any[]) => void }) {
  const cats = useQuestionCategories();
  const skills = useSkills();
  const upd = (i: number, patch: any) => onChange(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const total = rules.reduce((s, r) => s + (Number(r.count) || 0), 0);
  return (
    <div>
      <p className="mb-3 text-xs text-slate-500">Each attempt draws random active questions per rule (no repeats across rules). Leave a filter empty to accept any value. Use “Validate” to check the pool is large enough.</p>
      {!rules.length ? (
        <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">No rules yet.</div>
      ) : (
        <Table className="rounded-md border border-slate-200">
          <THead><Th>Category</Th><Th>Skill</Th><Th>Difficulty</Th><Th>Count</Th><Th /></THead>
          <TBody>
            {rules.map((r, i) => (
              <tr key={i}>
                <Td>
                  <Select aria-label={`Rule ${i + 1} category`} value={r.category_id ?? ""} onChange={(e) => upd(i, { category_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">Any category</option>
                    {(cats.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.parent_id ? `— ${c.name}` : c.name}</option>)}
                  </Select>
                </Td>
                <Td>
                  <Select aria-label={`Rule ${i + 1} skill`} value={r.skill_id ?? ""} onChange={(e) => upd(i, { skill_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">Any skill</option>
                    {(skills.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </Select>
                </Td>
                <Td>
                  <Select aria-label={`Rule ${i + 1} difficulty`} value={r.difficulty ?? ""} onChange={(e) => upd(i, { difficulty: e.target.value || null })}>
                    <option value="">Any</option>{DIFFICULTIES.map((d) => <option key={d} value={d}>{d}</option>)}
                  </Select>
                </Td>
                <Td className="w-28"><Input aria-label={`Rule ${i + 1} count`} type="number" min={1} value={r.count ?? ""} onChange={(e) => upd(i, { count: e.target.value === "" ? "" : Number(e.target.value) })} /></Td>
                <Td className="w-12"><Button size="icon" variant="ghost" aria-label="Remove rule" onClick={() => onChange(rules.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button></Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      <div className="mt-3 flex items-center justify-between">
        <Button size="sm" variant="secondary" onClick={() => onChange([...rules, { category_id: null, skill_id: null, difficulty: null, count: 5 }])}><Plus className="h-3.5 w-3.5" /> Add rule</Button>
        <span className="text-sm text-slate-600">{total} question(s) per attempt</span>
      </div>
    </div>
  );
}

// ======================================================================== proctoring policy editor

function PolicyEditor({ policy, onChange }: { policy: Record<string, string[]>; onChange: (p: Record<string, string[]>) => void }) {
  const [adding, setAdding] = useState("");
  const events = Object.keys(policy);
  const setSteps = (ev: string, steps: string[]) => onChange({ ...policy, [ev]: steps });
  return (
    <div>
      <p className="mb-2 text-xs text-slate-500">
        What happens on the 1st, 2nd, 3rd… occurrence of each event. After the last step, the last action repeats. Events not listed are only logged.
        AI-detected events never trigger automatic action — they go to human review.
      </p>
      <div className="space-y-2">
        {events.map((ev) => (
          <div key={ev} className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200 px-3 py-2">
            <span className="w-40 font-mono text-xs text-slate-700">{ev}</span>
            {policy[ev].map((s, i) => (
              <div key={i} className="flex items-center gap-1">
                {i > 0 && <span className="text-slate-300">→</span>}
                <Select className="h-8 w-36 py-1 text-xs" value={s === "logged" ? "log" : s} aria-label={`${ev} step ${i + 1}`}
                  onChange={(e) => setSteps(ev, policy[ev].map((x, j) => (j === i ? e.target.value : x)))}>
                  {POLICY_STEPS.map((p) => <option key={p} value={p}>{i + 1}. {STEP_LABEL[p]}</option>)}
                </Select>
                {policy[ev].length > 1 && (
                  <button type="button" className="text-slate-400 hover:text-red-600" aria-label="Remove step" onClick={() => setSteps(ev, policy[ev].filter((_, j) => j !== i))}>×</button>
                )}
              </div>
            ))}
            <Button size="sm" variant="ghost" disabled={policy[ev].length >= 6} onClick={() => setSteps(ev, [...policy[ev], "submit"])}><Plus className="h-3 w-3" /> Step</Button>
            <Button size="sm" variant="ghost" className="ml-auto text-red-600" onClick={() => { const { [ev]: _drop, ...rest } = policy; void _drop; onChange(rest); }}>Remove</Button>
          </div>
        ))}
      </div>
      <div className="mt-3 flex gap-2">
        <Select className="w-64" value={adding} onChange={(e) => setAdding(e.target.value)} aria-label="Add event">
          <option value="">Add an event type…</option>
          {PROCTOR_EVENTS.filter((e) => !events.includes(e)).map((e) => <option key={e} value={e}>{e}</option>)}
        </Select>
        <Button size="md" variant="secondary" disabled={!adding} onClick={() => { onChange({ ...policy, [adding]: ["warn", "final_warn", "submit"] }); setAdding(""); }}>Add</Button>
      </div>
    </div>
  );
}

// ======================================================================== schedules + instances

function SchedulesPanel({ a, canManage }: { a: any; canManage: boolean }) {
  const [editing, setEditing] = useState<{ s: any | null; key: number } | null>(null);
  const instances = useQuery({ queryKey: ["instances", "assessment", a.id], queryFn: () => get<any[]>(`/instances?assessment_id=${a.id}`) });
  const invalidate = [["assessment", String(a.id)], ["instances"], ["assessments"]];
  const save = useAction(({ id, body }: { id?: number; body: any }) => (id ? put(`/schedules/${id}`, body) : post(`/assessments/${a.id}/schedules`, body)), {
    success: (r: any) => `Schedule saved · ${r.instances_created ?? 0} session(s) generated${r.future_instances_replaced ? `, ${r.future_instances_replaced} future session(s) replaced` : ""}`,
    invalidate, onSuccess: () => setEditing(null),
  });
  const deactivate = useAction((id: number) => post(`/schedules/${id}/deactivate`), {
    success: (r: any) => `Schedule deactivated · ${r.cancelled_instances} future session(s) cancelled`, invalidate,
  });
  const defaultTz = a.settings?.timezone || getOrgTimezone();
  const now = Date.now();
  const upcoming = (instances.data ?? []).filter((i) => new Date(i.closes_at).getTime() >= now - 7 * 864e5);

  return (
    <div className="space-y-4">
      {a.status !== "published" && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Sessions are generated only after the assessment is published. You can create schedules now; they start producing sessions on publish.
        </div>
      )}
      <Card>
        <CardHeader title="Schedules" description="Sessions are generated automatically up to 3 weeks ahead. Each schedule uses its own time zone."
          actions={canManage && a.status !== "archived" && !a.is_template && <Button size="sm" onClick={() => setEditing({ s: null, key: Date.now() })}><Plus className="h-3.5 w-3.5" /> New schedule</Button>} />
        {!a.schedules?.length ? (
          <EmptyState icon={<CalendarDays />} title="No schedules" description="Add a one-time or recurring schedule to create assessment sessions." />
        ) : (
          <Table>
            <THead><Th>Recurrence</Th><Th>Time zone</Th><Th>Status</Th><Th>Generated until</Th><Th /></THead>
            <TBody>
              {a.schedules.map((s: any) => (
                <tr key={s.id}>
                  <Td><div className="font-medium text-slate-800">{titleCase(s.frequency)}</div><div className="text-xs text-slate-500">{describeSchedule(s.frequency, s.rule ?? {})}</div></Td>
                  <Td className="text-xs">{s.timezone}</Td>
                  <Td><StatusBadge status={s.is_active ? "active" : "inactive"} /></Td>
                  <Td className="text-xs text-slate-500">{fmtDateTime(s.generated_until)}</Td>
                  <Td className="whitespace-nowrap text-right">
                    {canManage && s.is_active && <>
                      <Button size="sm" variant="ghost" onClick={() => setEditing({ s, key: Date.now() })}>Edit</Button>
                      <ConfirmButton variant="ghost" title="Deactivate schedule" confirmLabel="Deactivate"
                        message="No more sessions will be generated, and future sessions that have not started will be cancelled (assignees are notified). Completed sessions and their results are kept."
                        onConfirm={() => deactivate.mutateAsync(s.id)}>Deactivate</ConfirmButton>
                    </>}
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <Card>
        <CardHeader title="Sessions" description={<>Recent and upcoming sessions for this assessment. <Link className="text-accent-700 hover:underline" to="/admin/calendar">Open calendar</Link></>} />
        {instances.isLoading ? <Loading /> : instances.error ? <div className="p-4"><ErrorBox error={instances.error} /></div> : !upcoming.length ? (
          <EmptyState icon={<CalendarDays />} title="No sessions" description="Sessions appear here once a schedule generates them from the published version." />
        ) : (
          <Table>
            <THead><Th>Publishes</Th><Th>Opens</Th><Th>Closes</Th><Th>Version</Th><Th>Mode</Th><Th>State</Th><Th>Assigned</Th><Th /></THead>
            <TBody>
              {upcoming.map((i) => (
                <tr key={i.id} className="hover:bg-slate-50/60">
                  <Td className="whitespace-nowrap text-slate-600">{fmtDateTime(i.publish_at)}</Td>
                  <Td className="whitespace-nowrap">{fmtDateTime(i.opens_at)}</Td>
                  <Td className="whitespace-nowrap">{fmtDateTime(i.closes_at)}</Td>
                  <Td>v{i.version}</Td>
                  <Td><ModeBadge mode={i.mode} /></Td>
                  <Td><LifecycleBadge state={i.lifecycle} /></Td>
                  <Td className="tabular-nums">{i.assigned}</Td>
                  <Td className="text-right"><Link className="text-sm text-accent-700 hover:underline" to={`/admin/instances/${i.id}`}>Open</Link></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        <div className="border-t border-slate-100 px-5 py-2.5"><ServerClockNote /></div>
      </Card>
      {editing && (
        <ScheduleDialog key={editing.key} open onOpenChange={(o) => !o && setEditing(null)} schedule={editing.s} defaultTz={defaultTz}
          busy={save.isPending} onSave={(body) => save.mutate({ id: editing.s?.id, body })} />
      )}
    </div>
  );
}

function VersionsPanel({ versions }: { versions: any[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!versions?.length) return <Card><EmptyState icon={<FileText />} title="Not published yet" description="Publishing freezes the current settings, questions and targets as version 1." /></Card>;
  return (
    <Card>
      <CardHeader title="Published versions" description="Versions are immutable. Each session records the version it was generated from." />
      <Table>
        <THead><Th>Version</Th><Th>Mode</Th><Th>Published</Th><Th>Questions</Th><Th>Duration</Th><Th>Pass %</Th><Th /></THead>
        <TBody>
          {versions.map((v) => {
            const s = v.settings ?? {};
            return (
              <Fragment key={v.id}>
                <tr>
                  <Td><Badge tone="navy">v{v.version}</Badge></Td>
                  <Td><ModeBadge mode={v.mode} /></Td>
                  <Td className="whitespace-nowrap">{fmtDateTime(v.published_at)}</Td>
                  <Td>{s.question_ids?.length ? `${s.question_ids.length} fixed` : `${(s.blueprint ?? []).reduce((n: number, r: any) => n + (Number(r.count) || 0), 0)} via blueprint`}</Td>
                  <Td>{s.duration_minutes} min</Td>
                  <Td>{s.pass_percentage}%</Td>
                  <Td className="text-right"><Button size="sm" variant="ghost" onClick={() => setOpen(open === v.id ? null : v.id)}>{open === v.id ? "Hide" : "Settings"}</Button></Td>
                </tr>
                {open === v.id && (
                  <tr><Td colSpan={7}><pre className="max-h-72 overflow-auto rounded bg-slate-50 p-3 text-xs text-slate-700">{JSON.stringify({ settings: v.settings, targets: v.targets }, null, 2)}</pre></Td></tr>
                )}
              </Fragment>
            );
          })}
        </TBody>
      </Table>
    </Card>
  );
}

// ======================================================================== page

export default function AssessmentDetail() {
  const { id } = useParams();
  const qc = useQueryClient();
  const { can } = useAuth();
  const canManage = can("assessments.manage");
  const detail = useQuery({ queryKey: ["assessment", id], queryFn: () => get<any>(`/assessments/${id}`) });
  const depts = useDepartments();
  const desigs = useDesignations();
  const emps = useEmployeeOptions();
  const [form, setForm] = useState<Form | null>(null);
  const [baseline, setBaseline] = useState("");
  const [tab, setTab] = useState("basics");
  const [validation, setValidation] = useState<{ question_count: number; eligible_employees: number } | null>(null);
  const [remindersText, setRemindersText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!detail.data) return;
    const f = fromServer(detail.data);
    const fs = JSON.stringify(f);
    // Initialise once; afterwards only resync from the server when there are no local edits.
    if (!form || (JSON.stringify(form) === baseline && fs !== baseline)) {
      setForm(f);
      setBaseline(fs);
      setRemindersText((f.settings.reminders_minutes ?? []).join(", "));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.data]);

  const dirty = form ? JSON.stringify(form) !== baseline : false;
  const qSource: "fixed" | "blueprint" = form?.settings.question_ids?.length ? "fixed" : form?.settings.blueprint?.length ? "blueprint" : "fixed";
  const [qsrc, setQsrc] = useState<"fixed" | "blueprint" | null>(null);
  const source = qsrc ?? qSource;
  const tzs = useMemo(() => timezones(), []);
  // Hooks must run on every render, so they live above the loading/error returns below.
  const [deleting, setDeleting] = useState(false);
  const nav = useNavigate();

  if (detail.isLoading || (!form && !detail.error)) return <Loading />;
  if (detail.error) return <ErrorBox error={detail.error} />;
  const a = detail.data;
  const f = form!;
  const s = f.settings;
  const sec = s.security ?? {};
  const locked = !canManage || a.status === "archived";

  const setF = (patch: Partial<Form>) => setForm((p) => ({ ...p!, ...patch }));
  const setS = (patch: Settings) => setForm((p) => ({ ...p!, settings: { ...p!.settings, ...patch } }));
  const setSec = (patch: Settings) => setS({ security: { ...sec, ...patch } });
  const setT = (patch: Targets) => setForm((p) => ({ ...p!, targets: { ...p!.targets, ...patch } }));

  function clientErrors(): string | null {
    if (!f.name.trim()) return "Name is required";
    const d = Number(s.duration_minutes);
    if (!(d >= 1 && d <= 600)) return "Duration must be between 1 and 600 minutes";
    const p = Number(s.pass_percentage);
    if (!(p >= 0 && p <= 100)) return "Pass percentage must be 0–100";
    const m = Number(s.max_attempts);
    if (!(Number.isInteger(m) && m >= 1 && m <= 20)) return "Max attempts must be 1–20";
    if (s.blueprint?.some((r: any) => !(Number(r.count) >= 1))) return "Every blueprint rule needs a count of at least 1";
    if (s.paper_mode === "unique" && source !== "blueprint") return "Unique papers need a blueprint question source, not fixed questions";
    if (parseIntList(remindersText) === null) return "Reminders must be a comma-separated list of minutes";
    if (sec.snapshot_min_interval_seconds !== undefined && !(Number(sec.snapshot_min_interval_seconds) >= 1)) return "Snapshot interval must be at least 1 second";
    return null;
  }

  async function save(quiet = false): Promise<boolean> {
    const e = clientErrors();
    if (e) { toast.error(e); return false; }
    const settings = {
      ...s,
      duration_minutes: Number(s.duration_minutes), pass_percentage: Number(s.pass_percentage), max_attempts: Number(s.max_attempts),
      reminders_minutes: parseIntList(remindersText) ?? [],
      lookback_days: Number(s.lookback_days ?? 0),
      question_ids: source === "fixed" ? s.question_ids ?? [] : [],
      blueprint: source === "blueprint" ? (s.blueprint ?? []).map((r: any) => ({ ...r, count: Number(r.count) })) : [],
      multi_select: { ...s.multi_select, wrong_penalty: Number(s.multi_select?.wrong_penalty ?? 1) },
      security: { ...sec, snapshot_min_interval_seconds: Number(sec.snapshot_min_interval_seconds ?? 10) },
      timezone: s.timezone || undefined,
    };
    setBusy("save");
    try {
      const res = await put(`/assessments/${id}`, { name: f.name.trim(), description: f.description || null, kind: f.kind, department_id: f.department_id, mode: f.mode, is_template: f.is_template, settings, targets: f.targets });
      qc.setQueryData(["assessment", id], (old: any) => ({ ...old, ...res }));
      qc.invalidateQueries({ queryKey: ["assessments"] });
      const nf = fromServer(res);
      setForm(nf);
      setBaseline(JSON.stringify(nf));
      setRemindersText((nf.settings.reminders_minutes ?? []).join(", "));
      if (!quiet) toast.success("Saved");
      return true;
    } catch (err) {
      toast.error((err as Error).message);
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function validate() {
    if (dirty && !(await save(true))) return;
    setBusy("validate");
    setValidation(null);
    try {
      const r = await post(`/assessments/${id}/validate`);
      setValidation(r);
      toast.success(`Valid: ${r.question_count} questions per attempt, ${r.eligible_employees} eligible employees`);
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function publish() {
    if (dirty && !(await save(true))) return;
    try {
      const r = await post(`/assessments/${id}/publish`);
      toast.success(`Published version ${r.published_version}`);
      qc.invalidateQueries({ queryKey: ["assessment", id] });
      qc.invalidateQueries({ queryKey: ["assessments"] });
      qc.invalidateQueries({ queryKey: ["instances"] });
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  const archive = async () => {
    try {
      await post(`/assessments/${id}/archive`);
      toast.success("Assessment archived");
      qc.invalidateQueries({ queryKey: ["assessment", id] });
      qc.invalidateQueries({ queryKey: ["assessments"] });
    } catch (err) { toast.error((err as Error).message); }
  };

  const nextVersion = (a.versions?.[0]?.version ?? 0) + 1;
  const proctored = f.mode === "proctored";

  return (
    <div>
      <Link to="/admin/assessments" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> Assessments</Link>
      <PageHeader title={f.name || "Untitled assessment"}
        description={<span className="flex flex-wrap items-center gap-2">
          <LifecycleBadge state={a.lifecycle} /> <ModeBadge mode={a.mode} /> <span>{titleCase(a.kind)}</span>
          {a.is_template && <Badge tone="teal">Template</Badge>}
          {a.exam_campaign && <Badge tone="blue">{a.exam_campaign}</Badge>}
          {a.published_version ? <span>Published v{a.published_version}</span> : <span>Not published</span>}
          {a.has_unpublished_changes && <Badge tone="amber">Unpublished changes</Badge>}
          {dirty && <Badge tone="amber">Unsaved edits</Badge>}
        </span>}
        actions={canManage && <>
          <Button variant="secondary" asChild><Link to={`/admin/security/policies?assessment_id=${id}`}><ShieldCheck className="h-4 w-4" /> Security settings</Link></Button>
          <Button variant="ghost" className="text-rose-600 hover:bg-rose-50 hover:text-rose-700" onClick={() => setDeleting(true)}><Trash2 className="h-4 w-4" /> Delete</Button>
          <DeleteExamDialog id={Number(id)} name={a.name} open={deleting} onOpenChange={setDeleting} onDeleted={() => nav("/admin/exams/assessments")} />
          {a.status !== "archived" && <ConfirmButton size="md" variant="ghost" title="Archive assessment" confirmLabel="Archive"
            message="All schedules are deactivated and future sessions that have not started are cancelled. Past sessions, attempts and results are kept."
            onConfirm={archive}>Archive</ConfirmButton>}
          <Button variant="secondary" loading={busy === "validate"} disabled={locked} onClick={validate}>Validate</Button>
          <Button variant="secondary" loading={busy === "save"} disabled={locked || !dirty} onClick={() => save()}>Save</Button>
          {!a.is_template && a.status !== "archived" && (
            <ConfirmButton size="md" variant="primary" title={`Publish version ${nextVersion}`} confirmLabel={`Publish v${nextVersion}`}
              message={<div className="space-y-2">
                {dirty && <p>Your unsaved edits will be saved first.</p>}
                <p>Publishing freezes the current questions, rules and targets as <b>version {nextVersion}</b>.</p>
                <p>Only future sessions that have not opened yet use the new version. Sessions already open or completed, and all existing attempts and results, keep the version they started with.</p>
              </div>}
              onConfirm={publish}>Publish</ConfirmButton>
          )}
        </>} />

      {a.validation && a.validation.ok === false && !validation && (
        <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Last validation failed ({fmtDateTime(a.validation.checked_at)}): {a.validation.message ?? "the question pool cannot serve this assessment"}. Fix the questions or targets and validate again.
        </div>
      )}
      {validation && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4" /> Ready: {validation.question_count} question(s) per attempt · {validation.eligible_employees} eligible employee(s) from the current targets.
          {validation.eligible_employees === 0 && <span className="text-amber-700"> No one is targeted yet — add departments, designations or employees.</span>}
        </div>
      )}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="basics">Basics</TabsTrigger>
          <TabsTrigger value="questions">Questions</TabsTrigger>
          <TabsTrigger value="builder">Hybrid builder</TabsTrigger>
          <TabsTrigger value="rules">Rules</TabsTrigger>
          {proctored && <TabsTrigger value="proctoring">Proctoring</TabsTrigger>}
          <TabsTrigger value="targets">Targets</TabsTrigger>
          <TabsTrigger value="notifications">Notifications</TabsTrigger>
          <TabsTrigger value="schedules">Schedules</TabsTrigger>
          <TabsTrigger value="versions">Versions</TabsTrigger>
          {!a.is_template && <TabsTrigger value="adaptive">Adaptive plan</TabsTrigger>}
        </TabsList>

        <fieldset disabled={locked} className="contents">
          <TabsContent value="basics">
            <Section title="Basics">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <Field label="Name" className="md:col-span-2"><Input value={f.name} onChange={(e) => setF({ name: e.target.value })} /></Field>
                <Field label="Kind">
                  <Select value={f.kind} onChange={(e) => setF({ kind: e.target.value })}>{ASSESSMENT_KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}</Select>
                </Field>
              </div>
              <Field label="Description"><Textarea value={f.description} onChange={(e) => setF({ description: e.target.value })} /></Field>
              <Field label="Owning department" hint="For organisation only — who takes the assessment is set under Targets.">
                <Select className="md:w-1/3" value={f.department_id ?? ""} onChange={(e) => setF({ department_id: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">— None —</option>
                  {(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </Select>
              </Field>
              <div>
                <div className="label" id="assessment-mode-label">Mode</div>
                <ChoiceGroup labelledBy="assessment-mode-label" className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <ChoiceCard selected={f.mode === "normal"} onClick={() => !locked && setF({ mode: "normal", settings: { ...s, recording_enabled: false } })} title="Normal">
                    Browser-only exam. The camera and microphone are <b>never</b> used. Copy/paste blocking and other browser rules still apply.
                  </ChoiceCard>
                  <ChoiceCard selected={f.mode === "proctored"} onClick={() => !locked && setF({ mode: "proctored" })} title="Proctored">
                    Requires a working camera and microphone, a device check and the candidate’s explicit consent before starting. Violations are logged and handled per the policy you set.
                  </ChoiceCard>
                </ChoiceGroup>
              </div>
            </Section>
          </TabsContent>

          <TabsContent value="questions">
            <Section title="Questions" description="Choose a fixed list of questions, or a blueprint that draws random questions per attempt.">
              <ChoiceGroup label="Question selection" className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <ChoiceCard selected={source === "fixed"} onClick={() => setQsrc("fixed")} title="Fixed questions">Everyone receives the same questions (order can still be shuffled).</ChoiceCard>
                <ChoiceCard selected={source === "blueprint"} onClick={() => setQsrc("blueprint")} title="Blueprint">Random questions per attempt by category, skill and difficulty rules.</ChoiceCard>
              </ChoiceGroup>
              {source === "fixed" && (s.blueprint?.length ?? 0) > 0 && <p className="text-xs text-amber-700">Saving with fixed questions clears the blueprint rules.</p>}
              {source === "blueprint" && (s.question_ids?.length ?? 0) > 0 && <p className="text-xs text-amber-700">Saving with a blueprint clears the fixed question list.</p>}
              {source === "fixed"
                ? <FixedQuestionPicker ids={s.question_ids ?? []} onChange={(ids) => setS({ question_ids: ids })} />
                : <BlueprintEditor rules={s.blueprint ?? []} onChange={(r) => setS({ blueprint: r })} />}
            </Section>
            <Section title="Paper mode">
              <ChoiceGroup label="Paper mode" className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <ChoiceCard selected={(s.paper_mode ?? "shared") === "shared"} onClick={() => setS({ paper_mode: "shared" })} title="Questions may be shared (default)">Everyone draws from the same blueprint, so two people may see the same question.</ChoiceCard>
                <ChoiceCard selected={s.paper_mode === "unique"} onClick={() => setS({ paper_mode: "unique" })} title="Strict: no shared questions">Each employee in a session gets questions nobody else sees. Needs a blueprint and a large enough pool; papers are allocated automatically.</ChoiceCard>
              </ChoiceGroup>
              {s.paper_mode === "unique" && (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <Field label="Skip questions seen in the last … days" hint="0 = no look-back. Larger values need a bigger pool.">
                    <Input type="number" min={0} max={365} value={s.lookback_days ?? 0} onChange={(e) => setS({ lookback_days: e.target.value })} />
                  </Field>
                  <div className="pt-6"><Checkbox label="Keep retakes disjoint too (reserve a fresh paper per attempt)" checked={s.retakes_disjoint ?? true} onChange={(v) => setS({ retakes_disjoint: v })} /></div>
                </div>
              )}
            </Section>
          </TabsContent>

          <TabsContent value="rules">
            <div className="space-y-4">
              <Section title="Timing and scoring">
                <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                  <Field label="Duration (minutes)" hint="Deadline = start + duration, or window close if earlier.">
                    <Input type="number" min={1} max={600} value={s.duration_minutes ?? ""} onChange={(e) => setS({ duration_minutes: e.target.value })} />
                  </Field>
                  <Field label="Pass percentage"><Input type="number" min={0} max={100} value={s.pass_percentage ?? ""} onChange={(e) => setS({ pass_percentage: e.target.value })} /></Field>
                  <Field label="Max attempts" hint="Per person per session; retakes can be granted."><Input type="number" min={1} max={20} value={s.max_attempts ?? ""} onChange={(e) => setS({ max_attempts: e.target.value })} /></Field>
                  <div className="pt-6"><Checkbox label="Negative marking" checked={!!s.negative_marking} onChange={(v) => setS({ negative_marking: v })} /></div>
                </div>
              </Section>
              <Section title="Navigation">
                <ChoiceGroup label="Navigation" className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <ChoiceCard selected={s.navigation === "free"} onClick={() => setS({ navigation: "free" })} title="Free (default)">Move between any questions in any order and change answers until submitting.</ChoiceCard>
                  <ChoiceCard selected={s.navigation === "sequential"} onClick={() => setS({ navigation: "sequential" })} title="Sequential">Questions are answered in order; candidates can go back to earlier questions but cannot skip ahead.</ChoiceCard>
                  <ChoiceCard selected={s.navigation === "locked"} onClick={() => setS({ navigation: "locked" })} title="Locked">Forward only. Once a candidate moves on, earlier questions cannot be revisited.</ChoiceCard>
                </ChoiceGroup>
                <div className="flex flex-wrap gap-6">
                  <Checkbox label="Shuffle question order" checked={!!s.shuffle_questions} onChange={(v) => setS({ shuffle_questions: v })} />
                  <Checkbox label="Shuffle option order" checked={!!s.shuffle_options} onChange={(v) => setS({ shuffle_options: v })} />
                </div>
              </Section>
              <Section title="Multiple-select scoring">
                <ChoiceGroup label="Multiple-select scoring" className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <ChoiceCard selected={s.multi_select?.mode === "exact"} onClick={() => setS({ multi_select: { ...s.multi_select, mode: "exact" } })} title="Exact match">Full marks only when exactly the correct options are selected; otherwise treated as wrong.</ChoiceCard>
                  <ChoiceCard selected={s.multi_select?.mode === "partial"} onClick={() => setS({ multi_select: { ...s.multi_select, mode: "partial" } })} title="Partial credit">Each correct option earns a share of the marks; each wrong option deducts share × penalty.</ChoiceCard>
                </ChoiceGroup>
                {s.multi_select?.mode === "partial" && (
                  <Field label="Wrong-option penalty (× share)" hint="1 = a wrong pick cancels a right pick; 0 = no deduction." className="md:w-1/3">
                    <Input type="number" step="0.25" min={0} value={s.multi_select?.wrong_penalty ?? 1} onChange={(e) => setS({ multi_select: { ...s.multi_select, wrong_penalty: e.target.value } })} />
                  </Field>
                )}
              </Section>
              <Section title="Results">
                <Field label="Result publication" className="md:w-1/2">
                  <Select value={s.result_policy} onChange={(e) => setS({ result_policy: e.target.value })}>
                    <option value="immediate">Immediately after evaluation</option>
                    <option value="after_close">After the session window closes</option>
                    <option value="manual">Manually released by an admin</option>
                  </Select>
                </Field>
                <Checkbox label="Show correct answers and explanations to candidates with their result" checked={!!s.show_correct_answers} onChange={(v) => setS({ show_correct_answers: v })} />
              </Section>
            </div>
          </TabsContent>

          {proctored && (
            <TabsContent value="proctoring">
              <div className="space-y-4">
                <Section title="Browser restrictions">
                  <div className="flex flex-wrap gap-6">
                    <Checkbox label="Block copy / paste / cut" checked={!!sec.block_copy_paste} onChange={(v) => setSec({ block_copy_paste: v })} />
                    <Checkbox label="Block right-click" checked={!!sec.block_right_click} onChange={(v) => setSec({ block_right_click: v })} />
                    <Checkbox label="Require fullscreen" checked={!!sec.require_fullscreen} onChange={(v) => setSec({ require_fullscreen: v })} />
                  </div>
                </Section>
                <Section title="Snapshots" description="A camera snapshot is captured when one of these events occurs (rate-limited). Failed captures are recorded as failed, never faked.">
                  <Chips options={PROCTOR_EVENTS.map((e) => ({ value: e, label: e }))} value={sec.snapshot_events ?? []}
                    onToggle={(e) => setSec({ snapshot_events: toggle(sec.snapshot_events ?? [], e) })} />
                  <Field label="Minimum seconds between snapshots" className="md:w-1/4">
                    <Input type="number" min={1} value={sec.snapshot_min_interval_seconds ?? 10} onChange={(e) => setSec({ snapshot_min_interval_seconds: e.target.value })} />
                  </Field>
                </Section>
                <Section title="Tab switching">
                  <TabSwitchRuleField sec={sec} onChange={(next) => setSec(next)} />
                </Section>
                <Section title="Violation policy">
                  <PolicyEditor policy={sec.policy ?? {}} onChange={(p) => setSec({ policy: p })} />
                </Section>
                <Section title="Continuous recording">
                  <Checkbox label="Record camera and microphone continuously during the attempt" checked={!!s.recording_enabled} onChange={(v) => setS({ recording_enabled: v })} />
                  <p className="text-xs text-slate-500">Optional. Recording only happens when the candidate gives separate, explicit recording consent before starting. Recordings are encrypted, access is audited, and they are deleted under the retention policy.</p>
                </Section>
              </div>
            </TabsContent>
          )}

          <TabsContent value="targets">
            <Section title="Who takes this assessment" description="Anyone matching a department, designation, or listed individually is assigned to each new session. If both departments and designations are set, the designation must be within those departments.">
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                <Field label="Departments">
                  <MultiPicker loading={depts.isLoading} error={depts.error} items={depts.data} value={f.targets.department_ids ?? []} onChange={(v) => setT({ department_ids: v })} getLabel={(d: any) => d.name} placeholder="Search departments…" />
                </Field>
                <Field label="Designations">
                  <MultiPicker loading={desigs.isLoading} error={desigs.error} items={desigs.data} value={f.targets.designation_ids ?? []} onChange={(v) => setT({ designation_ids: v })} getLabel={(d: any) => d.name} placeholder="Search designations…" />
                </Field>
                <Field label="Individual employees">
                  <MultiPicker loading={emps.isLoading} error={emps.error} items={emps.data} value={f.targets.user_ids ?? []} onChange={(v) => setT({ user_ids: v })} getLabel={(u) => u.full_name} getSub={(u) => u.email} placeholder="Search employees…" />
                </Field>
              </div>
              <p className="text-xs text-slate-500">Target changes take effect for sessions generated after the next publish. Use “Validate” to see how many employees are eligible.</p>
            </Section>
          </TabsContent>

          <TabsContent value="notifications">
            <Section title="Notifications and time zone">
              <Field label="Reminder e-mails (minutes before opening)" hint="Comma separated, e.g. 1440, 60, 15 = one day, one hour and 15 minutes before." className="md:w-1/2">
                <Input value={remindersText} onChange={(e) => setRemindersText(e.target.value)} />
              </Field>
              <Field label="Default time zone" hint={`Used for e-mails and new schedules. Organisation default: ${getOrgTimezone()}.`} className="md:w-1/2">
                <Input aria-label="Time zone" list="tz-list-a" value={s.timezone ?? ""} placeholder={getOrgTimezone()} onChange={(e) => setS({ timezone: e.target.value })} />
                <datalist id="tz-list-a">{tzs.map((t) => <option key={t} value={t} />)}</datalist>
              </Field>
              <p className="text-xs text-slate-500">Employees are notified in-app and by e-mail when a session is published to them (set the publication time on each schedule), and when published sessions are rescheduled or cancelled. Nothing is sent before publication.</p>
            </Section>
          </TabsContent>
        </fieldset>

        <TabsContent value="schedules"><SchedulesPanel a={a} canManage={canManage} /></TabsContent>
        <TabsContent value="versions"><VersionsPanel versions={a.versions ?? []} /></TabsContent>
        <TabsContent value="builder">
          <HybridBuilder settings={s} source={source} locked={locked}
            onAdd={(ids) => { setQsrc("fixed"); setS({ question_ids: [...new Set([...(s.question_ids ?? []), ...ids])] }); }} />
        </TabsContent>
        {!a.is_template && <TabsContent value="adaptive"><AdaptivePlan a={a} canManage={canManage} dirty={dirty} /></TabsContent>}
      </Tabs>

      {dirty && !locked && (
        <div className="sticky bottom-0 mt-4 flex items-center justify-end gap-2 rounded-md border border-slate-200 bg-white px-4 py-2.5 shadow-card">
          <span className="mr-auto text-sm text-slate-600">You have unsaved changes.</span>
          <Button variant="ghost" onClick={() => { setForm(JSON.parse(baseline)); setRemindersText((JSON.parse(baseline).settings.reminders_minutes ?? []).join(", ")); setQsrc(null); }}>Discard</Button>
          <Button loading={busy === "save"} onClick={() => save()}>Save changes</Button>
        </div>
      )}
    </div>
  );
}
