import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Flag, Gauge, FolderTree, HelpCircle, History, Pencil, Plus, SearchX, SlidersHorizontal, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  Badge, Button, Card, CardHeader, Checkbox, ConfirmButton, DataPagination, Dialog, DialogClose, EmptyState, ErrorBox, Field, Input, Loading, MoreOptions, PageHeader,
  ProgressBar, SearchField, SearchSelect, Select, StatCard, StatGrid, StatusBadge, TBody, Td, Textarea, Th, THead, Table, Tabs, TabsContent, TabsList, TabsTrigger,
} from "@/components/ui";
import { ApiError, api, get, post, put, qs } from "@/services/api-client";
import { useAction, useQuestionCategories, useSkills } from "@/hooks/useApi";
import { useAuth } from "@/contexts/AuthContext";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { fmtDateTime, pct } from "@/utils";
import { DIFFICULTIES, DIFF_TONE, QTYPES, QUESTION_STATUSES, qtypeLabel, questionStatusLabel } from "@/components/shared/assessment";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { QualityView } from "@/features/questions/QualityView";
import { SortTh } from "@/features/performance-centre/PerformanceCentre";
import { BulkBar, BulkSummary, type BulkResult } from "./BulkBar";
import { bulkBody, emptySelection, headerState, isSelected, selectAllMatching, selectedCount, syncFilter, togglePage, toggleOne, type Selection } from "./selection";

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

const numOrNull = (s: string) => (s ? Number(s) : null);

// ======================================================================== question dialog

function QuestionDialog({ open, onOpenChange, question }: { open: boolean; onOpenChange: (o: boolean) => void; question: any | null }) {
  const qc = useQueryClient();
  const cats = useQuestionCategories();
  const skills = useSkills();
  const [f, setF] = useState<QForm>(() => (question ? toForm(question) : emptyForm()));
  const [base] = useState(f);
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

  async function save(allowDuplicate = false) {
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
      else toast.success(question ? "Question updated" : "Question created");
      qc.invalidateQueries({ queryKey: ["questions"] });
      qc.invalidateQueries({ queryKey: ["question-analytics"] });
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

function HistoryDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["questions", "history", id], queryFn: () => get<any[]>(`/questions/${id}/history`), enabled: !!id });
  return (
    <Dialog open={!!id} onOpenChange={(o) => !o && onClose()} wide title="Version history"
      description="Each version is kept intact. Attempts reference the exact version they were served.">
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !q.data?.length ? <EmptyState icon={<History />} title="No versions" /> : (
        <div className="space-y-3">
          {[...q.data].reverse().map((v) => (
            <div key={v.id} className="rounded-md border border-slate-200 p-3">
              <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <Badge tone="navy">v{v.version}</Badge> <StatusBadge status={v.status} /> <span>#{v.id}</span>
                <span>· used in {v.usage_count} attempt(s)</span> <span>· {fmtDateTime(v.updated_at ?? v.created_at)}</span>
              </div>
              <div className="text-sm font-medium text-slate-800">{v.title}</div>
              <ul className="mt-1.5 space-y-0.5 text-sm">
                {v.options.map((o: any) => (
                  <li key={o.id} className={o.is_correct ? "font-medium text-emerald-700" : "text-slate-600"}>
                    {o.is_correct ? "✓ " : "· "}{o.text}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </Dialog>
  );
}

// ======================================================================== bank tab

const BANK_KEYS = ["q", "qtype", "category_id", "skill_id", "module_id", "difficulty", "status", "tag", "sort"] as const;

function BankTab({ onEdit, canManage }: { onEdit: (q: any | null) => void; canManage: boolean }) {
  const cats = useQuestionCategories();
  const skills = useSkills();
  // Filters, sort and page live in the URL (shareable, survive refresh); the server pages the bank.
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const filters = Object.fromEntries(BANK_KEYS.map((k) => [k, lp.get(k, k === "status" ? "active" : "")])) as Record<(typeof BANK_KEYS)[number], string>;
  const [historyId, setHistoryId] = useState<number | null>(null);
  const setFilter = (k: (typeof BANK_KEYS)[number], v: string) => lp.set({ [k]: k === "status" && v === "active" ? "" : v });
  const query = { ...filters, q: lp.get("q") };
  const list = useQuery({
    queryKey: ["questions", query, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/questions${qs({ ...query, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData,
  });
  const catName = useMemo(() => new Map((cats.data ?? []).map((c) => [c.id, c.name])), [cats.data]);
  const skillName = useMemo(() => new Map((skills.data ?? []).map((s) => [s.id, s.name])), [skills.data]);
  const mods = useQuery({ queryKey: ["opt-modules"], queryFn: () => get<any>("/modules?page_size=200"), staleTime: 60_000 });
  const moduleRows: any[] = Array.isArray(mods.data) ? mods.data : mods.data?.items ?? [];
  const [more, setMore] = useState(!!(filters.qtype || filters.category_id || filters.tag));
  const sort = lp.get("sort", "-id");
  const setSort = (v: string) => lp.set({ sort: v === "-id" ? "" : v });
  const act = useAction(({ id, action }: { id: number; action: string }) => post(`/questions/${id}/${action}`),
    { success: "Question updated", invalidate: [["questions"]] });
  // Selection survives paging; any filter or search change clears it (nothing outside the filters stays selected).
  const filterKey = JSON.stringify({ ...filters, sort: undefined, q: lp.get("q") });
  const [selRaw, setSel] = useState<Selection>(() => emptySelection(filterKey));
  const sel = syncFilter(selRaw, filterKey);
  // The last bulk summary belongs to the filters it ran under; it disappears when they change.
  const [lastRun, setLastRun] = useState<{ key: string; result: BulkResult } | null>(null);
  const lastBulk = lastRun?.key === filterKey ? lastRun.result : null;
  const setLastBulk = (result: BulkResult | null) => setLastRun(result ? { key: filterKey, result } : null);
  // While the table still shows the previous filter's rows, nothing on it can be picked.
  const stale = list.isPlaceholderData;
  const pageIds: number[] = (list.data?.items ?? []).map((q: any) => q.id);
  const total = list.data?.total ?? 0;
  const head = headerState(sel, pageIds);

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 p-3">
        <Input className="w-full sm:w-64 sm:flex-1" aria-label="Search questions" placeholder="Search questions" value={term} onChange={(e) => setTerm(e.target.value)} />
        <SearchSelect className="w-full sm:w-44" aria-label="Skill" placeholder="All skills" options={(skills.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
          value={numOrNull(filters.skill_id)} onChange={(v) => setFilter("skill_id", v ? String(v) : "")} />
        <SearchSelect className="w-full sm:w-44" aria-label="Module" placeholder="All modules" options={moduleRows.map((m) => ({ value: m.id, label: m.name }))}
          value={numOrNull(filters.module_id)} onChange={(v) => setFilter("module_id", v ? String(v) : "")} />
        <Select className="w-[calc(50%-4px)] sm:w-40" value={filters.difficulty} onChange={(e) => setFilter("difficulty", e.target.value)} aria-label="Difficulty">
          <option value="">Any difficulty</option>
          {DIFFICULTIES.map((d) => <option key={d} value={d}>{d[0].toUpperCase() + d.slice(1)}</option>)}
        </Select>
        <Select className="w-[calc(50%-4px)] sm:w-40" value={filters.status} onChange={(e) => setFilter("status", e.target.value)} aria-label="Status">
          {QUESTION_STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          <option value="all">All statuses</option>
        </Select>
        <Button variant="secondary" aria-expanded={more} onClick={() => setMore(!more)}><SlidersHorizontal className="h-4 w-4" /> More filters</Button>
      </div>
      {more && (
        <div className="grid gap-2 border-b border-slate-100 bg-slate-50/60 p-3 sm:grid-cols-3">
          <Select value={filters.qtype} onChange={(e) => setFilter("qtype", e.target.value)} aria-label="Type">
            <option value="">All types</option>
            {QTYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </Select>
          <Select value={filters.category_id} onChange={(e) => setFilter("category_id", e.target.value)} aria-label="Category">
            <option value="">All categories</option>
            {(cats.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.parent_id ? `— ${c.name}` : c.name}</option>)}
          </Select>
          <Input aria-label="Filter by tag" placeholder="Tag" value={filters.tag} onChange={(e) => setFilter("tag", e.target.value)} />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs text-slate-500">
        <span aria-live="polite">{list.data ? `${total.toLocaleString("en-IN")} question${total === 1 ? "" : "s"}` : ""}</span>
        <label className="inline-flex items-center gap-2">Sort by
          <Select className="h-8 w-auto py-0 text-xs" value={["-id", "id", "-updated"].includes(sort) ? sort : ""} onChange={(e) => e.target.value && setSort(e.target.value)} aria-label="Sort questions">
            <option value="-id">Newest first</option><option value="id">Oldest first</option><option value="-updated">Recently changed</option>
            <option value="" disabled>Column</option>
          </Select>
        </label>
      </div>
      {canManage && (
        <BulkBar count={selectedCount(sel, total)} all={sel.all} total={total} pageFull={head === "all"}
          body={() => bulkBody(sel, { ...filters, q: lp.get("q") }, total)}
          onSelectAll={() => setSel(selectAllMatching(sel))} onClear={() => setSel(emptySelection(filterKey))}
          onDone={(r) => { setLastBulk(r); setSel(emptySelection(filterKey)); }} />
      )}
      <BulkSummary result={lastBulk} onClose={() => setLastBulk(null)} />
      {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} /></div> : !list.data?.items.length ? (
        <EmptyState icon={<SearchX />} title="No questions match" description="Adjust the filters, or add questions individually or by importing a file."
          action={canManage ? <Button onClick={() => onEdit(null)}><Plus className="h-4 w-4" /> New question</Button> : undefined} />
      ) : (
        <>
          <Table>
            <THead>
              {canManage && (
                <Th className="w-10">
                  <input type="checkbox" aria-label="Select all questions on this page" className="h-4 w-4 rounded accent-accent-500"
                    checked={head === "all"} ref={(el) => { if (el) el.indeterminate = head === "some"; }}
                    disabled={stale} onChange={(e) => setSel(togglePage(sel, pageIds, e.target.checked))} />
                </Th>
              )}
              <SortTh k="title" sort={sort} onSort={setSort} first="asc">Question</SortTh>
              <SortTh k="skill" sort={sort} onSort={setSort} first="asc">Skill</SortTh>
              <SortTh k="module" sort={sort} onSort={setSort} first="asc">Module</SortTh>
              <SortTh k="difficulty" sort={sort} onSort={setSort} first="asc">Difficulty</SortTh>
              <SortTh k="status" sort={sort} onSort={setSort} first="asc">Status</SortTh>
              <Th className="text-right">Times used</Th><Th className="text-right"><span className="sr-only">Actions</span></Th>
            </THead>
            <TBody>
              {list.data.items.map((q) => (
                <tr key={q.id} className={isSelected(sel, q.id) ? "bg-accent-50/60" : "hover:bg-slate-50/60"}>
                  {canManage && (
                    <Td className="w-10">
                      <input type="checkbox" aria-label={`Select question ${q.id}`} className="h-4 w-4 rounded accent-accent-500"
                        checked={isSelected(sel, q.id)} disabled={stale} onChange={() => setSel(toggleOne(sel, q.id))} />
                    </Td>
                  )}
                  <Td className="min-w-[260px] max-w-md">
                    <div className="line-clamp-2 font-medium text-slate-800">{q.title}</div>
                    <div className="mt-1 text-xs text-slate-500">
                      {[`#${q.id}`, qtypeLabel(q.qtype), `${q.marks} mark${q.marks === 1 ? "" : "s"}`, q.version > 1 ? `version ${q.version}` : "", catName.get(q.category_id) ?? "", ...(q.tags ?? [])].filter(Boolean).join(" · ")}
                    </div>
                  </Td>
                  <Td>{skillName.get(q.skill_id) ?? <span className="text-slate-400">None</span>}</Td>
                  <Td>{q.module_name ?? <span className="text-slate-400">None</span>}</Td>
                  <Td><Badge tone={DIFF_TONE[q.difficulty]}>{q.difficulty[0].toUpperCase() + q.difficulty.slice(1)}</Badge></Td>
                  <Td>{q.status === "draft" ? <Badge tone="amber">Waiting for approval</Badge> : <StatusBadge status={q.status} label={questionStatusLabel(q.status)} />}</Td>
                  <Td className="text-right tabular-nums">{q.usage_count}</Td>
                  <Td className="whitespace-nowrap text-right">
                    {canManage && q.status === "active" && <Button size="sm" variant="ghost" onClick={() => onEdit(q)}><Pencil className="h-3.5 w-3.5" /> Edit</Button>}
                    {canManage && (q.status === "archived" || q.status === "blocked") && (
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: q.id, action: "restore" })}>Restore</Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => setHistoryId(q.id)}><History className="h-3.5 w-3.5" /> History</Button>
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
          <DataPagination {...lp.pager(list.data.total)} noun="questions" />
        </>
      )}
      <HistoryDialog id={historyId} onClose={() => setHistoryId(null)} />
    </Card>
  );
}

// ======================================================================== categories tab

function CategoriesTab({ canManage }: { canManage: boolean }) {
  const cats = useQuestionCategories();
  const [edit, setEdit] = useState<{ id?: number; name: string; parent_id: string } | null>(null);
  const [err, setErr] = useState("");
  const save = useAction((b: { id?: number; name: string; parent_id: number | null }) =>
    b.id ? put(`/question-categories/${b.id}`, { name: b.name, parent_id: b.parent_id }) : post("/question-categories", { name: b.name, parent_id: b.parent_id }),
  { success: "Category saved", invalidate: [["question-categories"]], onSuccess: () => setEdit(null) });

  const top = (cats.data ?? []).filter((c) => !c.parent_id);
  const childrenOf = (id: number) => (cats.data ?? []).filter((c) => c.parent_id === id);

  return (
    <Card>
      <CardHeader title="Question categories" description="Group questions by topic. A category can have subcategories."
        actions={canManage && <Button size="sm" onClick={() => { setErr(""); setEdit({ name: "", parent_id: "" }); }}><Plus className="h-3.5 w-3.5" /> New category</Button>} />
      {cats.isLoading ? <Loading /> : cats.error ? <div className="p-4"><ErrorBox error={cats.error} /></div> : !top.length ? (
        <EmptyState icon={<FolderTree />} title="No categories yet" description="Add a category to group your questions." />
      ) : (
        <Table>
          <THead><Th>Name</Th><Th>Subcategories</Th><Th className="text-right">Actions</Th></THead>
          <TBody>
            {top.map((c) => (
              <tr key={c.id}>
                <Td className="font-medium">{c.name}</Td>
                <Td>
                  <div className="flex flex-wrap gap-1.5">
                    {childrenOf(c.id).map((s) => (
                      <button key={s.id} disabled={!canManage} className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-200"
                        onClick={() => { setErr(""); setEdit({ id: s.id, name: s.name, parent_id: String(c.id) }); }}>{s.name}</button>
                    ))}
                    {!childrenOf(c.id).length && <span className="text-xs text-slate-400">None</span>}
                  </div>
                </Td>
                <Td className="whitespace-nowrap text-right">
                  {canManage && <>
                    <Button size="sm" variant="ghost" onClick={() => { setErr(""); setEdit({ name: "", parent_id: String(c.id) }); }}>Add subcategory</Button>
                    <Button size="sm" variant="ghost" onClick={() => { setErr(""); setEdit({ id: c.id, name: c.name, parent_id: "" }); }}>Rename</Button>
                  </>}
                </Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={edit?.id ? "Edit category" : "New category"}
        footer={<>
          <Button variant="secondary" onClick={() => setEdit(null)}>Cancel</Button>
          <Button loading={save.isPending} onClick={() => {
            if (!edit?.name.trim()) return setErr("Name is required");
            save.mutate({ id: edit.id, name: edit.name.trim(), parent_id: edit.parent_id ? Number(edit.parent_id) : null });
          }}>Save</Button>
        </>}>
        {edit && (
          <div className="space-y-4">
            <Field label="Name" error={err}><Input autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Parent category" hint="Leave empty for a top-level category.">
              <Select value={edit.parent_id} onChange={(e) => setEdit({ ...edit, parent_id: e.target.value })}>
                <option value="">— Top level —</option>
                {top.filter((c) => c.id !== edit.id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

// ======================================================================== import tab

const IMPORT_COLUMNS: [string, string][] = [
  ["type", "single, true_false, multiple, scenario or situation"],
  ["title", "Question text (required)"],
  ["description", "Optional"],
  ["scenario", "Required for scenario/situation"],
  ["category / subcategory", "Existing category names"],
  ["skill", "Existing skill name"],
  ["difficulty", "easy, medium or hard"],
  ["marks / negative_marks", "Numbers"],
  ["explanation", "Optional"],
  ["tags", "Separated by ;"],
  ["options", "Separated by |  (true_false may be blank)"],
  ["correct", "1-based numbers or letters, ; separated (e.g. 2 or A;C)"],
];

function ImportTab() {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run(dry: boolean) {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    setError(null);
    try {
      const r = await api(`/questions/import?dry_run=${dry}`, { method: "POST", form });
      setResult(r);
      if (!dry) {
        toast.success(`${r.valid} question(s) imported`);
        qc.invalidateQueries({ queryKey: ["questions"] });
        setFile(null);
      }
    } catch (e) {
      if (e instanceof ApiError && (e.detail as any)?.rows) setResult({ dry_run: false, rows: (e.detail as any).rows, failed: true });
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const rows: any[] = result?.rows ?? [];
  const invalid = rows.filter((r) => r.errors.length).length;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader title="Import questions" description="Upload a CSV or Excel file. Every row is checked first. If one row has an error, nothing is imported." />
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <input type="file" aria-label="Question import file (CSV or XLSX)" accept=".csv,.xlsx" className="text-sm" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); setError(null); }} />
            <Button variant="secondary" loading={busy && !result} disabled={!file} onClick={() => run(true)}><Upload className="h-4 w-4" /> Check the file</Button>
            <ConfirmButton size="md" variant="primary" disabled={!file || !result?.dry_run || invalid > 0 || rows.length === 0}
              title="Import questions" confirmLabel="Import"
              message={`Import ${rows.length} question(s)? If any row fails on the server, nothing is imported.`}
              onConfirm={() => run(false)}>Import</ConfirmButton>
          </div>
          <ErrorBox error={error} />
          {result && (
            <>
              <div className="flex gap-3 text-sm">
                <Badge tone="green">{rows.length - invalid} valid</Badge>
                <Badge tone={invalid ? "red" : "slate"}>{invalid} with errors</Badge>
                {result.dry_run ? <span className="text-xs text-slate-500">Nothing is saved yet.</span>
                  : result.failed ? <span className="text-xs text-red-600">Nothing was imported.</span>
                  : <span className="text-xs text-emerald-700">Imported.</span>}
              </div>
              <Table className="max-h-96 overflow-y-auto rounded-md border border-slate-200">
                <THead><Th>Row</Th><Th>Title</Th><Th>Result</Th></THead>
                <TBody>
                  {rows.map((r) => (
                    <tr key={r.row} className={r.errors.length ? "bg-red-50/50" : ""}>
                      <Td className="tabular-nums">{r.row}</Td>
                      <Td className="max-w-md truncate">{r.title || <span className="text-slate-400">(no title)</span>}</Td>
                      <Td>{r.errors.length ? <span className="text-xs text-red-700">{r.errors.map((x: any) => (typeof x === "string" ? x : JSON.stringify(x))).join("; ")}</span> : <Badge tone="green">OK</Badge>}</Td>
                    </tr>
                  ))}
                </TBody>
              </Table>
            </>
          )}
        </div>
      </Card>
      <Card>
        <CardHeader title="File columns" description="First row is the header. Column names are case-sensitive." />
        <dl className="divide-y divide-slate-100 text-sm">
          {IMPORT_COLUMNS.map(([k, v]) => (
            <div key={k} className="px-5 py-2"><dt className="font-mono text-xs text-slate-800">{k}</dt><dd className="text-xs text-slate-500">{v}</dd></div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

// ======================================================================== analytics tab

function AnalyticsTab({ onEdit, canManage }: { onEdit: (q: any) => void; canManage: boolean }) {
  const [minServed, setMinServed] = useState(3);
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const a = useQuery({ queryKey: ["question-analytics", minServed], queryFn: () => get<any>(`/question-analytics?min_served=${minServed}`) });
  const [loadingId, setLoadingId] = useState<number | null>(null);

  async function openEdit(id: number) {
    setLoadingId(id);
    try { onEdit(await get(`/questions/${id}`)); } catch (e) { toast.error((e as Error).message); } finally { setLoadingId(null); }
  }

  if (a.isLoading) return <Loading />;
  if (a.error) return <ErrorBox error={a.error} />;
  const rows: any[] = (a.data?.questions ?? []).filter((q: any) => !onlyFlagged || q.flags.length);
  const flagged = (a.data?.questions ?? []).filter((q: any) => q.flags.length).length;

  return (
    <div className="space-y-4">
      <StatGrid className="md:grid-cols-5">
        <StatCard icon={<HelpCircle />} label="Questions with data" value={a.data?.questions.length ?? 0} />
        <StatCard icon={<Flag />} label="Flagged for attention" value={flagged} tone={flagged ? "warn" : "default"} />
        {DIFFICULTIES.map((d) => (
          <StatCard key={d} icon={<Gauge />} label={`Success on ${d}`} value={pct(a.data?.by_difficulty?.[d])} />
        ))}
      </StatGrid>
      <Card>
        <CardHeader title="Question quality" description="Computed from evaluated attempts. Editing a used question creates a new version — results already recorded are never changed."
          actions={<>
            <Checkbox label="Flagged only" checked={onlyFlagged} onChange={setOnlyFlagged} />
            <Select className="w-auto" value={minServed} onChange={(e) => setMinServed(Number(e.target.value))} aria-label="Minimum served">
              {[1, 3, 5, 10, 20].map((n) => <option key={n} value={n}>Flag after ≥ {n} served</option>)}
            </Select>
          </>} />
        {!rows.length ? (
          <EmptyState icon={<HelpCircle />} title={onlyFlagged ? "No flagged questions" : "No question data yet"}
            description="Statistics appear once attempts containing bank questions are evaluated." />
        ) : (
          <Table>
            <THead><Th>Question</Th><Th>Difficulty</Th><Th>Served</Th><Th>Success</Th><Th>Wrong</Th><Th>Skipped</Th><Th>Flags</Th><Th /></THead>
            <TBody>
              {rows.map((q) => (
                <tr key={q.question_id} className={q.flags.length ? "bg-amber-50/40" : ""}>
                  <Td className="max-w-sm">
                    <div className="line-clamp-2 font-medium text-slate-800">{q.title}</div>
                    <div className="text-xs text-slate-400">#{q.question_id} · v{q.version} · {qtypeLabel(q.qtype)} {q.status !== "active" && <StatusBadge status={q.status} />}</div>
                  </Td>
                  <Td><Badge tone={DIFF_TONE[q.difficulty]}>{q.difficulty}</Badge></Td>
                  <Td className="tabular-nums">{q.served}</Td>
                  <Td className="w-32">
                    <div className="mb-1 text-xs tabular-nums">{pct(q.success_rate)}</div>
                    <ProgressBar value={q.success_rate} tone={q.success_rate < 25 ? "red" : q.success_rate < 50 ? "amber" : "accent"} />
                  </Td>
                  <Td className="tabular-nums">{pct(q.wrong_rate)}</Td>
                  <Td className={q.skip_rate > 30 ? "font-medium tabular-nums text-amber-700" : "tabular-nums"}>{pct(q.skip_rate)}</Td>
                  <Td className="max-w-xs">
                    {q.flags.length ? <ul className="space-y-0.5 text-xs text-amber-800">{q.flags.map((f: string) => <li key={f}>• {f}</li>)}</ul> : <span className="text-xs text-slate-400">—</span>}
                  </Td>
                  <Td className="text-right">
                    {canManage && q.status === "active" && (
                      <Button size="sm" variant="secondary" loading={loadingId === q.question_id} onClick={() => openEdit(q.question_id)}>Revise</Button>
                    )}
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
    </div>
  );
}

// ======================================================================== page

export default function Questions() {
  const { can } = useAuth();
  const canManage = can("questions.manage");
  const [editing, setEditing] = useState<{ q: any | null; key: number } | null>(null);
  const [tab, setTab] = useState("bank");
  const openEdit = (q: any | null) => setEditing({ q, key: Date.now() });
  // ?new=1 (e.g. from the Exam Studio's "Add manually") opens the new-question form straight away.
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    if (params.get("new") === "1" && canManage) {
      openEdit(null);
      const next = new URLSearchParams(params); next.delete("new"); setParams(next, { replace: true });
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div>
      <PageHeader title="Question Bank" description="Write, import and approve the questions used in assessments."
        actions={canManage && <Button onClick={() => openEdit(null)}><Plus className="h-4 w-4" /> New question</Button>} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="bank">Questions</TabsTrigger>
          <TabsTrigger value="categories">Categories</TabsTrigger>
          {canManage && <TabsTrigger value="import">Import</TabsTrigger>}
          {canManage && <TabsTrigger value="quality">Quality</TabsTrigger>}
          <TabsTrigger value="analytics">Results by question</TabsTrigger>
        </TabsList>
        <TabsContent value="bank"><BankTab onEdit={openEdit} canManage={canManage} /></TabsContent>
        <TabsContent value="categories"><CategoriesTab canManage={canManage} /></TabsContent>
        {canManage && <TabsContent value="import"><ImportTab /></TabsContent>}
        {canManage && <TabsContent value="quality"><QualityView onEdit={openEdit} /></TabsContent>}
        <TabsContent value="analytics"><AnalyticsTab onEdit={openEdit} canManage={canManage} /></TabsContent>
      </Tabs>
      {editing && <QuestionDialog key={editing.key} open onOpenChange={(o) => !o && setEditing(null)} question={editing.q} />}
    </div>
  );
}
