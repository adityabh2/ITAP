/**
 * Modules & exams: the one operational page for modules and the fortnightly module exam (15th and 30th).
 *
 * Top: the exam (on / paused, next two dates, questions per exam, AI connected or not, links to sessions and
 * results). Below: the module list with owner, skills, topics, the question pool (approved unused / drafts / needed),
 * a Ready / Questions needed chip and one row of actions: Assign, Generate (AI or built-in templates), Approve
 * drafts, Write question, Pause/Resume, Edit, More (materials and learners).
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Bot, Boxes, CalendarDays, Check, ChevronDown, ChevronUp, ClipboardCheck, FolderOpen, PenLine, Settings2, Upload, UserPlus, Wand2, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Badge, Button, Card, Checkbox, DataPagination, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, Textarea,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { cn } from "@/utils";
import type { Page } from "@/features/organization/listing";
import { AddModuleButton, ModuleDialog, type WorkModule } from "@/features/modules/components";
import { ModuleManager } from "@/features/modules/ModuleManager";
import { GenerateDialog } from "@/features/modules/generation";
import { examApi, fmtExamDate, modulesApi, type ExamOverview, type PoolModule, type QuestionDraftBody } from "@/features/modules/api";
import { AssignDialog } from "@/features/modules/AssignDialog";
import { CreateModuleDialog } from "@/features/modules/CreateModuleDialog";
import { cardCounts, createAssessmentHref, modulePageHref } from "@/features/modules/helpers";

const KEY = ["modules", "all"];
const EXAM_KEY = ["module-exams"];
const INVALIDATE = [KEY, EXAM_KEY];

export default function ModulesAdmin() {
  const { can } = useAuth();
  const examAdmin = can("assessments.manage");
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const q = useQuery({
    queryKey: [...KEY, "page", lp.query], queryFn: () => get<Page<WorkModule>>(`/modules${qs(lp.query)}`),
    placeholderData: keepPreviousData,
  });
  const ov = useQuery({ queryKey: [...EXAM_KEY, "overview"], queryFn: examApi.overview, enabled: examAdmin });
  const gen = useQuery({ queryKey: ["question-generator"], queryFn: () => get<{ ai_available: boolean; model: string | null }>("/question-generator") });
  const aiOn = !!(ov.data?.ai_available ?? gen.data?.ai_available);
  const [editing, setEditing] = useState<WorkModule | null | undefined>(undefined);
  const [creating, setCreating] = useState(false);
  const [managed, setManaged] = useState<WorkModule | null>(null);

  // Pool per module from the exam overview (people who sit the exam × their modules).
  const pool = new Map<number, PoolModule & { needed: number }>();
  for (const p of ov.data?.people ?? []) {
    for (const m of p.modules) {
      const prev = pool.get(m.id);
      const needed = m.unused + m.gap;
      if (!prev || m.gap > prev.gap) pool.set(m.id, { ...m, needed });
    }
  }
  const list = q.data?.items ?? [];

  return (
    <div>
      <PageHeader title="Modules & exams"
        description="Add a module, assign people, keep its questions ready. Everyone with a module sits the fortnightly exam on the 15th and 30th."
        actions={<AddModuleButton label="Create module" onClick={() => setCreating(true)} />} />

      {examAdmin && <ExamCard ov={ov.data} loading={ov.isLoading} error={ov.error} aiOn={aiOn} />}

      <Card className="mb-3 flex flex-wrap items-end gap-3 p-3">
        <Field label="Search" className="min-w-[220px] flex-1">
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Module or topic" aria-label="Search modules" />
        </Field>
        <Field label="Status">
          <Select value={lp.get("status")} onChange={(e) => lp.set({ status: e.target.value })} aria-label="Filter by status">
            <option value="">All</option>
            <option value="active">Active</option>
            <option value="pending">Awaiting approval</option>
            <option value="paused">Paused</option>
            <option value="archived">Archived</option>
          </Select>
        </Field>
      </Card>

      {q.isLoading ? <Card><Loading /></Card> : q.error ? <ErrorBox error={q.error} /> : !list.length ? (
        <Card>
          <EmptyState icon={<Boxes className="h-6 w-6" />} title="No modules yet"
            description="Type a name and drop in its documents. ITAP reads them, suggests topics, and you assign people."
            action={<AddModuleButton label="Create module" onClick={() => setCreating(true)} />} />
        </Card>
      ) : (
        <Card className={cn("divide-y divide-slate-100", q.isPlaceholderData && "opacity-60")}>
          {list.map((m) => (
            <ModuleRow key={m.id} m={m} pool={pool.get(m.id)} aiOn={aiOn} shortLabel={ov.data?.short_label}
              onEdit={() => setEditing(m)} onManage={() => setManaged(m)} />
          ))}
          <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="modules" className="border-t-0" />
        </Card>
      )}

      {creating && <CreateModuleDialog forOthers onClose={() => setCreating(false)} invalidate={INVALIDATE} />}
      {editing !== undefined && <ModuleDialog open forOthers onOpenChange={(o) => !o && setEditing(undefined)} module={editing} invalidate={INVALIDATE} />}
      {managed && <ModuleManager m={list.find((x) => x.id === managed.id) ?? managed} listKey={KEY} onClose={() => setManaged(null)}
        onEdit={() => { setEditing(managed); setManaged(null); }} />}
    </div>
  );
}

/* ------------------------------------------------------------------ the fortnightly exam */

function ExamCard({ ov, loading, error, aiOn }: { ov?: ExamOverview; loading: boolean; error: unknown; aiOn: boolean }) {
  const s = ov?.settings;
  const [editing, setEditing] = useState(false);
  const save = useAction((body: any) => examApi.save(body), {
    success: (r: any) => (r.enabled ? "Fortnightly exam is on" : "Fortnightly exam paused"), invalidate: INVALIDATE,
    onSuccess: () => setEditing(false),
  });
  const supply = useAction(() => examApi.supply(), { success: "Question pools checked", invalidate: INVALIDATE });
  if (loading) return <Card className="mb-4"><Loading /></Card>;
  if (error) return <div className="mb-4"><ErrorBox error={error} /></div>;
  if (!s) return null;
  return (
    <Card className="mb-4 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <CalendarDays className="h-4 w-4 text-accent-600" />
            <h2 className="text-[15px] font-semibold text-slate-900">Fortnightly module exam</h2>
            <Badge tone={s.enabled ? "green" : "slate"}>{s.enabled ? "On" : "Paused"}</Badge>
            <Badge tone={aiOn ? "green" : "amber"}>{aiOn ? "AI: connected" : "AI: not connected — questions need manual approval"}</Badge>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            15th and 30th (last day in February) at {s.time} ({s.timezone}) · {s.questions_per_exam} questions · {s.duration_minutes} min
            {s.ai_auto_approve && aiOn ? " · AI-reviewed questions are approved automatically" : ""}
          </p>
          <p className="mt-1 text-sm text-slate-700">
            Next: {ov!.next_exams.map((d) => <b key={d.date} className="mr-2">{fmtExamDate(d.date)}</b>)}
            {ov!.short_count > 0
              ? <span className="text-amber-700">· {ov!.short_count} {ov!.short_count === 1 ? "person needs" : "people need"} questions</span>
              : ov!.people.length ? <span className="text-emerald-700">· all {ov!.people.length} ready</span> : <span className="text-slate-500">· nobody has a module yet</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant={s.enabled ? "secondary" : "primary"} loading={save.isPending && !editing}
            onClick={() => save.mutate({ ...pick(s), enabled: !s.enabled })}>{s.enabled ? "Pause" : "Turn on"}</Button>
          <Button size="sm" variant="secondary" onClick={() => setEditing((v) => !v)}><Settings2 className="h-3.5 w-3.5" /> Settings</Button>
          {s.enabled && <Button size="sm" variant="ghost" loading={supply.isPending} onClick={() => supply.mutate(undefined)}>Check pools now</Button>}
          <Button size="sm" variant="ghost" asChild><Link to="/admin/exams/calendar">Sessions</Link></Button>
          <Button size="sm" variant="ghost" asChild><Link to="/admin/results/review">Results</Link></Button>
        </div>
      </div>
      {editing && <ExamSettingsForm s={s} saving={save.isPending} onSave={(b) => save.mutate(b)} />}
      {ov!.sessions.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2 text-xs text-slate-600">
          {ov!.sessions.map((x) => (
            <span key={x.id} className="rounded-full bg-slate-100 px-2 py-0.5">{fmtExamDate(x.opens_at)} · {x.status} · {x.papers} papers</span>
          ))}
        </div>
      )}
    </Card>
  );
}

const pick = (s: ExamOverview["settings"]) => ({
  enabled: s.enabled, questions_per_exam: s.questions_per_exam, time: s.time, window_minutes: s.window_minutes,
  duration_minutes: s.duration_minutes, ai_auto_approve: s.ai_auto_approve,
});

function ExamSettingsForm({ s, saving, onSave }: { s: ExamOverview["settings"]; saving: boolean; onSave: (b: any) => void }) {
  const [v, setV] = useState(pick(s));
  return (
    <div className="mt-3 grid grid-cols-2 gap-3 border-t border-slate-100 pt-3 md:grid-cols-6">
      <Field label="Questions"><Input type="number" min={1} max={50} value={v.questions_per_exam} onChange={(e) => setV({ ...v, questions_per_exam: Number(e.target.value) || 1 })} /></Field>
      <Field label="Opens at"><Input type="time" value={v.time} onChange={(e) => setV({ ...v, time: e.target.value })} /></Field>
      <Field label="Open for (min)" hint="Empty = rest of the day">
        <Input type="number" min={15} max={1440} value={v.window_minutes ?? ""} onChange={(e) => setV({ ...v, window_minutes: e.target.value ? Number(e.target.value) : null })} />
      </Field>
      <Field label="Duration (min)"><Input type="number" min={5} max={180} value={v.duration_minutes} onChange={(e) => setV({ ...v, duration_minutes: Number(e.target.value) || 20 })} /></Field>
      <div className="col-span-2 flex items-end gap-3">
        <Checkbox label="Approve AI-reviewed questions automatically" checked={v.ai_auto_approve} onChange={(x) => setV({ ...v, ai_auto_approve: x })} disabled={!s.ai_available} />
        <Button size="sm" loading={saving} onClick={() => onSave(v)}>Save</Button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ one module */

function ModuleRow({ m, pool, aiOn, shortLabel, onEdit, onManage }: {
  m: WorkModule; pool?: PoolModule & { needed: number }; aiOn: boolean; shortLabel?: string; onEdit: () => void; onManage: () => void;
}) {
  const { can } = useAuth();
  const [panel, setPanel] = useState<"drafts" | "write" | null>(null);
  const [assigning, setAssigning] = useState(false);
  const [generating, setGenerating] = useState(false);
  const approve = useAction(() => post(`/modules/${m.id}/approve`), { success: "Module approved", invalidate: INVALIDATE });
  const pause = useAction((on: boolean) => post(`/modules/${m.id}/${on ? "pause" : "resume"}`), { success: (r: any) => (r.status === "paused" ? "Module paused" : "Module resumed"), invalidate: INVALIDATE });
  const templates = useAction(() => modulesApi.generate(m.id, { count: Math.max(3, Math.min(20, pool?.gap || 5)), use_material: false }), {
    success: (r) => `${r.created} template questions added as drafts`, invalidate: INVALIDATE, onSuccess: () => setPanel("drafts"),
  });
  const c = m.question_counts;
  const needs = pool?.status === "needs_questions";
  const active = m.status === "active";
  const chip = m.status === "pending" ? <Badge tone="amber">Awaiting approval</Badge>
    : m.status === "paused" ? <Badge>Paused</Badge>
      : m.status === "archived" ? <Badge>Archived</Badge>
        : needs ? <Badge tone="red">{aiOn ? "Questions needed" : shortLabel ?? "Questions needed"}</Badge>
          : <Badge tone="green">Ready</Badge>;
  return (
    <div className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px] font-semibold text-slate-900">{m.name}</h3>{chip}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            {m.owner_name}{m.department ? ` · ${m.department}` : ""}
            {m.skills?.length ? ` · Skills: ${m.skills.map((s) => s.name).join(", ")}` : ""}
          </div>
          <dl className="mt-1.5 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-slate-500">
            {cardCounts(m).map((x) => <div key={x.key} className="flex gap-1"><dt>{x.label}</dt><dd className="font-semibold tabular-nums text-slate-800">{x.value}</dd></div>)}
          </dl>
          <div className="mt-1.5 flex flex-wrap gap-1">{m.topics.slice(0, 8).map((t) => <Badge key={t} tone="teal">{t}</Badge>)}</div>
        </div>
        <div className="text-right text-xs text-slate-500">
          <div><b className="text-sm text-slate-900">{pool ? pool.unused : c.active}</b> approved unused</div>
          <div><b className="text-amber-700">{c.draft}</b> drafts{pool && pool.needed ? <> · <b>{pool.needed}</b> needed</> : null}</div>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Button size="sm" asChild><Link to={modulePageHref(m.id)}><FolderOpen className="h-3.5 w-3.5" /> Open</Link></Button>
        {m.status !== "archived" && <Button size="sm" variant="secondary" asChild><Link to={`${modulePageHref(m.id)}#files`}><Upload className="h-3.5 w-3.5" /> Add files</Link></Button>}
        {active && <Button size="sm" variant="secondary" asChild><Link to={createAssessmentHref(m.id)}><ClipboardCheck className="h-3.5 w-3.5" /> Create assessment</Link></Button>}
        {m.status === "pending" && <Button size="sm" loading={approve.isPending} onClick={() => approve.mutate(undefined)}><Check className="h-3.5 w-3.5" /> Approve module</Button>}
        {active && <Button size="sm" variant="secondary" onClick={() => setAssigning(true)}><UserPlus className="h-3.5 w-3.5" /> Assign</Button>}
        {active && (aiOn
          ? <Button size="sm" variant="secondary" onClick={() => setGenerating(true)}><Bot className="h-3.5 w-3.5" /> Generate with AI</Button>
          : <Button size="sm" variant="secondary" loading={templates.isPending} onClick={() => templates.mutate(undefined)}><Wand2 className="h-3.5 w-3.5" /> Use built-in templates</Button>)}
        {(active || m.status === "paused") && <>
          <Button size="sm" variant={panel === "drafts" ? "primary" : "secondary"} onClick={() => setPanel(panel === "drafts" ? null : "drafts")}>
            Approve{c.draft ? ` (${c.draft})` : ""} {panel === "drafts" ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </Button>
          <Button size="sm" variant={panel === "write" ? "primary" : "secondary"} onClick={() => setPanel(panel === "write" ? null : "write")}><PenLine className="h-3.5 w-3.5" /> Write question</Button>
        </>}
        {(active || m.status === "paused") && can("modules.manage") && (
          <Button size="sm" variant="ghost" loading={pause.isPending} onClick={() => pause.mutate(active)}>{active ? "Pause" : "Resume"}</Button>
        )}
        <Button size="sm" variant="ghost" onClick={onEdit}>Edit</Button>
        <Button size="sm" variant="ghost" onClick={onManage}>More</Button>
      </div>
      {panel === "drafts" && <DraftsPanel mid={m.id} />}
      {panel === "write" && <QuestionForm mid={m.id} onDone={() => setPanel(null)} />}
      {assigning && <AssignDialog m={m} onClose={() => setAssigning(false)} invalidate={INVALIDATE} />}
      {generating && <GenerateDialog m={m} aiOn={aiOn} canPublish={can("questions.manage")} onClose={() => setGenerating(false)} invalidate={INVALIDATE} />}
    </div>
  );
}

/* ------------------------------------------------------------------ drafts + writing */

function DraftsPanel({ mid }: { mid: number }) {
  const key = ["module-questions", mid, "draft"];
  const q = useQuery({ queryKey: key, queryFn: () => modulesApi.questions(mid, "draft") });
  const [editing, setEditing] = useState<number | null>(null);
  const inv = [key, ...INVALIDATE];
  const approve = useAction((ids?: number[]) => modulesApi.approveQuestions(mid, ids), { success: (r) => `${r.approved} approved`, invalidate: inv });
  const reject = useAction((qid: number) => modulesApi.rejectDraft(qid), { success: "Rejected", invalidate: inv });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const drafts = q.data ?? [];
  return (
    <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm font-semibold text-slate-700">{drafts.length} draft{drafts.length === 1 ? "" : "s"}</span>
        {drafts.length > 1 && <Button size="sm" loading={approve.isPending} onClick={() => approve.mutate(undefined)}>Approve all</Button>}
      </div>
      {!drafts.length && <p className="text-sm text-slate-500">No drafts. Generate or write questions first.</p>}
      <ol className="space-y-2">
        {drafts.map((d: any) => editing === d.id ? (
          <li key={d.id}><QuestionForm mid={mid} draft={d} onDone={() => setEditing(null)} /></li>
        ) : (
          <li key={d.id} className="rounded-md bg-white p-2.5 text-sm ring-1 ring-slate-200">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="mb-1 flex flex-wrap gap-1">
                  <Badge tone={d.source === "ai" ? "teal" : d.source === "template" ? "amber" : "slate"}>{d.source === "template" ? "Template" : d.source === "ai" ? "AI" : "Written"}</Badge>
                  <Badge>{d.qtype.replace("_", "/")}</Badge><Badge>{d.difficulty}</Badge>
                  {d.source_ref?.ai_review && !d.source_ref.ai_review.passed && <Badge tone="red">AI review: {d.source_ref.ai_review.reason}</Badge>}
                </div>
                {d.scenario && <p className="text-slate-600">{d.scenario}</p>}
                <p className="font-medium text-slate-900">{d.title}</p>
                <ul className="mt-1 grid grid-cols-1 gap-0.5 sm:grid-cols-2">
                  {d.options.map((o: any) => <li key={o.id} className={cn("text-xs", o.is_correct ? "font-semibold text-emerald-700" : "text-slate-600")}>{o.is_correct ? "✓ " : "• "}{o.text}</li>)}
                </ul>
              </div>
              <div className="flex gap-1">
                <Button size="sm" onClick={() => approve.mutate([d.id])}><Check className="h-3.5 w-3.5" /> Approve</Button>
                <Button size="sm" variant="secondary" onClick={() => setEditing(d.id)}>Edit</Button>
                <Button size="sm" variant="ghost" onClick={() => reject.mutate(d.id)} aria-label="Reject"><X className="h-3.5 w-3.5" /></Button>
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

const QTYPE_LABELS: Record<QuestionDraftBody["qtype"], string> = { single: "Single choice", multiple: "Multiple choice", true_false: "True / false", scenario: "Scenario" };

function QuestionForm({ mid, draft, onDone }: { mid: number; draft?: any; onDone: () => void }) {
  const [v, setV] = useState<QuestionDraftBody>(() => ({
    qtype: draft?.qtype ?? "single", title: draft?.title ?? "", scenario: draft?.scenario ?? "", difficulty: draft?.difficulty ?? "medium",
    explanation: draft?.explanation ?? "", approve: true,
    options: draft?.options?.map((o: any) => ({ text: o.text, is_correct: o.is_correct })) ?? [0, 1, 2, 3].map((i) => ({ text: "", is_correct: i === 0 })),
  }));
  const save = useAction((body: QuestionDraftBody) => (draft ? examApi.editDraft(draft.id, body) : examApi.write(mid, body)), {
    success: (r: any) => (r.status === "active" ? "Question approved" : "Draft saved"),
    invalidate: [["module-questions", mid, "draft"], ...INVALIDATE], onSuccess: onDone,
  });
  const setType = (qtype: QuestionDraftBody["qtype"]) => setV({
    ...v, qtype, options: qtype === "true_false" ? [{ text: "True", is_correct: true }, { text: "False", is_correct: false }]
      : v.options.length === 4 ? v.options : [0, 1, 2, 3].map((i) => ({ text: "", is_correct: i === 0 })),
  });
  const mark = (i: number, on: boolean) => setV({
    ...v, options: v.options.map((o, k) => ({ ...o, is_correct: v.qtype === "multiple" ? (k === i ? on : o.is_correct) : k === i })),
  });
  const ok = v.title.trim() && v.options.every((o) => o.text.trim()) && (v.qtype !== "scenario" || v.scenario?.trim());
  return (
    <div className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-white p-3">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Field label="Type">
          <Select value={v.qtype} onChange={(e) => setType(e.target.value as QuestionDraftBody["qtype"])}>
            {Object.entries(QTYPE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
        </Field>
        <Field label="Difficulty">
          <Select value={v.difficulty} onChange={(e) => setV({ ...v, difficulty: e.target.value as QuestionDraftBody["difficulty"] })}>
            <option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
          </Select>
        </Field>
      </div>
      {v.qtype === "scenario" && <Field label="Scenario"><Textarea value={v.scenario ?? ""} onChange={(e) => setV({ ...v, scenario: e.target.value })} /></Field>}
      <Field label="Question"><Input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} maxLength={2000} /></Field>
      <div className="space-y-1.5">
        <span className="label">Options — tick the correct {v.qtype === "multiple" ? "answers (2 or 3)" : "answer"}</span>
        {v.options.map((o, i) => (
          <div key={i} className="flex items-center gap-2">
            <Checkbox label={<span className="sr-only">Correct answer {i + 1}</span>} checked={o.is_correct} onChange={(on) => mark(i, on)} />
            <Input value={o.text} disabled={v.qtype === "true_false"} aria-label={`Option ${i + 1}`}
              onChange={(e) => setV({ ...v, options: v.options.map((x, k) => (k === i ? { ...x, text: e.target.value } : x)) })} />
          </div>
        ))}
      </div>
      <Field label="Why the answer is right (optional)"><Input value={v.explanation ?? ""} onChange={(e) => setV({ ...v, explanation: e.target.value })} /></Field>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onDone}>Cancel</Button>
        <Button size="sm" variant="secondary" disabled={!ok} loading={save.isPending} onClick={() => save.mutate({ ...v, approve: false })}>Save as draft</Button>
        <Button size="sm" disabled={!ok} loading={save.isPending} onClick={() => save.mutate({ ...v, approve: true })}>Save and approve</Button>
      </div>
    </div>
  );
}
