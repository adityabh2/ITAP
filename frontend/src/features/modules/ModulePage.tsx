/**
 * One module on one scrolling page: Overview, Files (honest reading status, Retry / Replace / Remove, what was
 * read), Topics & skills (suggested from headings, never applied on their own), People (assign with a headcount;
 * removed assignments kept as history), Assessments ("Create examination" opens the Exam Studio builder pre-filled)
 * and Progress (per person and per department).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ClipboardCheck, FileText, Pencil, Plus, RefreshCw, Sparkles, Trash2, Upload, UserPlus, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import {
  Badge, Button, Card, Checkbox, ConfirmButton, EmptyState, ErrorBox, Input, Loading, ProgressBar, Select, StatusBadge,
  Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { useAction, useSkills } from "@/hooks/useApi";
import { cn, fmtDate } from "@/utils";
import { modulesApi, type Material } from "@/features/modules/api";
import { AssignDialog } from "@/features/modules/AssignDialog";
import { ModuleDialog, TopicInput, type WorkModule } from "@/features/modules/components";
import { FileDrop, UploadList, useUploads } from "@/features/modules/FileDrop";
import { cardCounts, createAssessmentHref, statusLabel } from "@/features/modules/helpers";

type Detail = WorkModule & {
  topic_skills?: Record<string, number[]>; objectives_list?: string[]; files_ready?: number; files_total?: number;
  people_count?: number; can_manage?: boolean;
};

export default function ModulePage() {
  const mid = Number(useParams().id);
  const key = ["module", mid];
  const q = useQuery({ queryKey: key, queryFn: () => modulesApi.detail(mid) as Promise<Detail> });
  const [editing, setEditing] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const filesRef = useRef<HTMLDivElement>(null);
  const invalidate = [key, ["modules"], ["module-materials", mid], ["module-assignments", mid], ["module-progress", mid]];
  useEffect(() => { if (location.hash === "#files") setTimeout(() => filesRef.current?.scrollIntoView({ behavior: "smooth" }), 200); }, [q.isSuccess]);
  if (q.isLoading) return <Card><Loading /></Card>;
  if (q.error) return <ErrorBox error={q.error} />;
  const m = q.data!;
  const active = m.status === "active";
  const readOnly = m.status === "archived";
  return (
    <div className="space-y-4">
      <Link to="/admin/learning/modules" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> Modules</Link>
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-semibold text-slate-900">{m.name}</h1>
              <StatusBadge status={m.status === "pending" ? "pending_approval" : m.status} label={m.status === "pending" ? "awaiting approval" : undefined} />
            </div>
            <p className="mt-0.5 text-sm text-slate-500">{m.owner_name}{m.department ? ` · ${m.department}` : ""} · added {fmtDate(m.created_at)}</p>
            {m.description && <p className="mt-2 max-w-3xl text-sm text-slate-700">{m.description}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {!readOnly && <Button size="sm" variant="secondary" onClick={() => filesRef.current?.scrollIntoView({ behavior: "smooth" })}><Upload className="h-3.5 w-3.5" /> Add files</Button>}
            {!readOnly && <Button size="sm" variant="secondary" onClick={() => setEditing(true)}><Pencil className="h-3.5 w-3.5" /> Edit</Button>}
            {active && <Button size="sm" variant="secondary" onClick={() => setAssigning(true)}><UserPlus className="h-3.5 w-3.5" /> Assign</Button>}
            {active && <Button size="sm" asChild><Link to={createAssessmentHref(m.id)}><ClipboardCheck className="h-3.5 w-3.5" /> Create examination</Link></Button>}
          </div>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          {cardCounts(m).map((c) => (
            <div key={c.key} className="rounded-lg border border-slate-200 px-3 py-2">
              <dt className="text-xs text-slate-500">{c.label}</dt><dd className="text-lg font-semibold tabular-nums text-slate-900">{c.value}</dd>
            </div>
          ))}
        </dl>
        {!!m.objectives_list?.length && (
          <div className="mt-4">
            <div className="label">Learning objectives</div>
            <ul className="list-disc space-y-0.5 pl-5 text-sm text-slate-700">{m.objectives_list.map((o) => <li key={o}>{o}</li>)}</ul>
          </div>
        )}
      </Card>

      <div ref={filesRef} id="files"><Section title="Files" icon={<FileText className="h-4 w-4" />}><Files m={m} readOnly={readOnly} invalidate={invalidate} /></Section></div>
      <Section title="Topics & skills" icon={<Sparkles className="h-4 w-4" />}><Topics m={m} readOnly={readOnly} invalidate={invalidate} /></Section>
      <Section title="People" icon={<UserPlus className="h-4 w-4" />} action={active && <Button size="sm" variant="secondary" onClick={() => setAssigning(true)}><Plus className="h-3.5 w-3.5" /> Assign</Button>}>
        <People m={m} invalidate={invalidate} />
      </Section>
      <Section title="Assessments" icon={<ClipboardCheck className="h-4 w-4" />} action={active && <Button size="sm" asChild><Link to={createAssessmentHref(m.id)}>Create examination</Link></Button>}>
        <Assessments mid={m.id} />
      </Section>
      <Section title="Progress"><Progress mid={m.id} /></Section>

      {editing && <ModuleDialog open forOthers onOpenChange={(o) => !o && setEditing(false)} module={m} invalidate={invalidate as any} />}
      {assigning && <AssignDialog m={m} onClose={() => setAssigning(false)} invalidate={invalidate} />}
    </div>
  );
}

function Section({ title, icon, action, children }: { title: string; icon?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <Card className="p-5">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-semibold text-slate-900">{icon}{title}</h2>{action}
      </div>
      {children}
    </Card>
  );
}

/* ------------------------------------------------------------------ files */

function Files({ m, readOnly, invalidate }: { m: Detail; readOnly: boolean; invalidate: unknown[][] }) {
  const key = ["module-materials", m.id];
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: key, queryFn: () => modulesApi.materials(m.id),
    // Keep asking while any file is still waiting or being read.
    refetchInterval: (query) => ((query.state.data ?? []).some((x) => statusLabel(x).busy) ? 3000 : false),
  });
  const uploads = useUploads();
  const [open, setOpen] = useState<number | null>(null);
  const replaceRef = useRef<HTMLInputElement>(null);
  const [replacing, setReplacing] = useState<Material | null>(null);
  const refresh = () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k as any }));
  const busyBefore = useRef(false);
  const busy = (q.data ?? []).some((x) => statusLabel(x).busy);
  useEffect(() => { if (busyBefore.current && !busy) refresh(); busyBefore.current = busy; }); // counts + suggestions once reading ends
  const retry = useAction((id: number) => modulesApi.retryMaterial(m.id, id), { success: "Reading it again", invalidate: [key] });
  const remove = async (x: Material) => { await modulesApi.deleteMaterial(m.id, x.id); toast.success(`${x.title} removed`); refresh(); };
  const add = async (files: File[]) => { await uploads.run(m.id, files); refresh(); };
  const replace = async (files: File[]) => {
    if (!replacing || !files[0]) return;
    await uploads.run(m.id, [files[0]], replacing.id);
    setReplacing(null);
    refresh();
  };
  const rows = q.data ?? [];
  return (
    <div className="space-y-4">
      {!readOnly && <><FileDrop compact onFiles={add} /><UploadList rows={uploads.rows} /></>}
      <input ref={replaceRef} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" tabIndex={-1} aria-label="Replacement file"
        onChange={(e) => { if (e.target.files?.length) replace(Array.from(e.target.files)); e.target.value = ""; }} />
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !rows.length ? (
        <EmptyState icon={<FileText className="h-6 w-6" />} title="No files yet" description="Drop documents above. Each one is read and split into sections by its headings." />
      ) : (
        <Table>
          <THead><Th>File</Th><Th>Status</Th><Th>What was read</Th><Th><span className="sr-only">Actions</span></Th></THead>
          <TBody>
            {rows.map((x) => {
              const s = statusLabel(x);
              return [
                <tr key={x.id}>
                  <Td className="font-medium text-slate-800">{x.title}{x.filename && x.filename !== x.title && <div className="text-xs font-normal text-slate-500">{x.filename}</div>}</Td>
                  <Td>
                    <Badge tone={s.tone}>{s.busy && <RefreshCw className="mr-1 h-3 w-3 animate-spin" />}{s.label}</Badge>
                    {x.status === "failed" && x.error && <div className="mt-1 max-w-xs text-xs text-red-700">{x.error}</div>}
                  </Td>
                  <Td className="text-xs text-slate-600">
                    {x.kind === "url" ? <a href={x.url ?? undefined} target="_blank" rel="noopener noreferrer" className="text-accent-700 underline">Open link</a>
                      : x.status === "ready" ? <>{x.text_chars.toLocaleString()} characters · {x.section_count ?? 0} section{x.section_count === 1 ? "" : "s"} · {x.heading_count ?? 0} heading{x.heading_count === 1 ? "" : "s"}
                        {" "}<button type="button" className="font-medium text-accent-700 hover:underline" onClick={() => setOpen(open === x.id ? null : x.id)}>{open === x.id ? "Hide" : "Preview"}</button></>
                        : "—"}
                  </Td>
                  <Td className="whitespace-nowrap text-right">
                    {!readOnly && x.kind === "file" && x.status === "failed" && <Button size="sm" variant="secondary" loading={retry.isPending && retry.variables === x.id} onClick={() => retry.mutate(x.id)}>Retry</Button>}
                    {!readOnly && x.kind === "file" && !s.busy && <Button size="sm" variant="ghost" onClick={() => { setReplacing(x); replaceRef.current?.click(); }}>Replace</Button>}
                    {!readOnly && (
                      <ConfirmButton variant="danger" size="sm" title="Remove file" confirmLabel="Remove"
                        message={<>Remove <b>{x.title}</b>? Its text and sections go with it. Questions already made from it are kept, and nobody's recorded progress is deleted.</>}
                        onConfirm={() => remove(x).catch((e) => toast.error(e.message))}><Trash2 className="h-3.5 w-3.5" /></ConfirmButton>
                    )}
                  </Td>
                </tr>,
                open === x.id && (
                  <tr key={`${x.id}-p`}><Td colSpan={4}><pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs text-slate-700">{x.preview || "—"}{(x.text_chars ?? 0) > 600 && "\n…"}</pre></Td></tr>
                ),
              ];
            })}
          </TBody>
        </Table>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ topics, skills, objectives */

function Topics({ m, readOnly, invalidate }: { m: Detail; readOnly: boolean; invalidate: unknown[][] }) {
  const skills = useSkills();
  const sug = useQuery({ queryKey: ["module-topic-suggestions", m.id, m.files_ready], queryFn: () => modulesApi.topicSuggestions(m.id), enabled: !readOnly });
  const [topics, setTopics] = useState<string[]>(m.topics);
  const [map, setMap] = useState<Record<string, number[]>>(m.topic_skills ?? {});
  const [objectives, setObjectives] = useState<string[]>(m.objectives_list?.length ? m.objectives_list : m.objectives ? [m.objectives] : []);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [renaming, setRenaming] = useState<{ from: string; to: string } | null>(null);
  useEffect(() => { setTopics(m.topics); setMap(m.topic_skills ?? {}); }, [m.topics.join("|"), JSON.stringify(m.topic_skills)]);
  const dirty = topics.join("|") !== m.topics.join("|") || JSON.stringify(map) !== JSON.stringify(m.topic_skills ?? {})
    || objectives.join("|") !== (m.objectives_list ?? []).join("|");
  const save = useAction(() => modulesApi.update(m.id, {
    topics, objectives_list: objectives,
    topic_skills: Object.fromEntries(Object.entries(map).filter(([t, ids]) => topics.includes(t) && ids.length)),
  }), { success: "Topics saved", invalidate: invalidate as any });
  const suggestions = (sug.data ?? []).filter((s) => !dismissed.includes(s.text) && !topics.some((t) => t.toLowerCase() === s.text.toLowerCase()));
  const addTopics = (list: string[]) => setTopics((cur) => [...cur, ...list.filter((t) => !cur.some((c) => c.toLowerCase() === t.toLowerCase()))].slice(0, 20));
  const rename = () => {
    if (!renaming) return;
    const to = renaming.to.trim();
    if (to && !topics.some((t) => t !== renaming.from && t.toLowerCase() === to.toLowerCase())) {
      setTopics(topics.map((t) => (t === renaming.from ? to : t)));
      const { [renaming.from]: ids, ...rest } = map;
      setMap(ids ? { ...rest, [to]: ids } : rest);
    }
    setRenaming(null);
  };
  const moduleSkills = m.skills?.length ? m.skills : (skills.data ?? []).map((s: any) => ({ id: s.id, name: s.name }));
  const skillName = (id: number) => (skills.data ?? []).find((s: any) => s.id === id)?.name ?? `#${id}`;
  return (
    <div className="space-y-4">
      {!readOnly && suggestions.length > 0 && (
        <div className="rounded-lg border border-accent-100 bg-accent-50/60 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-medium text-slate-800">Suggested from your files</span>
            <Button size="sm" variant="secondary" onClick={() => addTopics(suggestions.map((s) => s.text))}>Add all</Button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {suggestions.map((s) => (
              <span key={s.text} className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 text-xs ring-1 ring-slate-200" title={`From ${s.from.join(", ")}`}>
                {s.text}
                <button type="button" className="font-semibold text-accent-700" onClick={() => addTopics([s.text])} aria-label={`Add ${s.text}`}>Add</button>
                <button type="button" className="text-slate-400 hover:text-slate-700" onClick={() => setDismissed([...dismissed, s.text])} aria-label={`Dismiss ${s.text}`}><X className="h-3 w-3" /></button>
              </span>
            ))}
          </div>
        </div>
      )}
      {!topics.length && <p className="text-sm text-slate-500">No topics yet. Add suggestions above once files are read, or type your own below. Without topics, progress is measured per file.</p>}
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
        {topics.map((t) => (
          <li key={t} className="flex flex-wrap items-center gap-2 px-3 py-2">
            {renaming?.from === t ? (
              <Input value={renaming.to} autoFocus maxLength={80} className="h-8 w-56" aria-label={`Rename ${t}`}
                onChange={(e) => setRenaming({ from: t, to: e.target.value })} onBlur={rename} onKeyDown={(e) => e.key === "Enter" && rename()} />
            ) : <span className="min-w-[10rem] text-sm font-medium text-slate-800">{t}</span>}
            <div className="flex flex-1 flex-wrap items-center gap-1">
              {(map[t] ?? []).map((id) => (
                <Badge key={id} tone="teal">{skillName(id)}{!readOnly && <button type="button" className="ml-1" aria-label={`Remove ${skillName(id)} from ${t}`} onClick={() => setMap({ ...map, [t]: (map[t] ?? []).filter((x) => x !== id) })}><X className="h-3 w-3" /></button>}</Badge>
              ))}
              {!readOnly && (
                <Select className="h-7 w-40 py-0 text-xs" value="" aria-label={`Add a skill to ${t}`}
                  onChange={(e) => e.target.value && setMap({ ...map, [t]: [...new Set([...(map[t] ?? []), Number(e.target.value)])] })}>
                  <option value="">+ skill</option>
                  {moduleSkills.filter((s) => !(map[t] ?? []).includes(s.id)).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              )}
            </div>
            {!readOnly && <>
              <Button size="sm" variant="ghost" onClick={() => setRenaming({ from: t, to: t })}>Rename</Button>
              <Button size="sm" variant="ghost" aria-label={`Remove topic ${t}`} onClick={() => setTopics(topics.filter((x) => x !== t))}><Trash2 className="h-3.5 w-3.5" /></Button>
            </>}
          </li>
        ))}
        {!readOnly && <li className="px-3 py-2"><TopicInput value={[]} onChange={(v) => addTopics(v)} placeholder="Type a topic and press Enter" /></li>}
      </ul>
      <div>
        <div className="label">Learning objectives</div>
        {readOnly ? <ul className="list-disc pl-5 text-sm">{objectives.map((o) => <li key={o}>{o}</li>)}</ul>
          : <TopicInput value={objectives} onChange={setObjectives} maxLength={200} placeholder="e.g. Explain the 30-day refund rule" ariaLabel="Add a learning objective" />}
      </div>
      {!readOnly && <div className="flex justify-end"><Button disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save topics, skills and objectives</Button></div>}
    </div>
  );
}

/* ------------------------------------------------------------------ people */

const TARGET: Record<string, string> = { department: "Department", designation: "Designation", user: "Person" };

function People({ m, invalidate }: { m: Detail; invalidate: unknown[][] }) {
  const [showRemoved, setShowRemoved] = useState(false);
  const q = useQuery({
    queryKey: ["module-assignments", m.id, "all", showRemoved],
    queryFn: () => modulesApi.assignments(m.id, { page: 1, page_size: 200, include_removed: showRemoved ? 1 : undefined }),
  });
  const unassign = useAction((aid: number) => modulesApi.unassign(m.id, aid), { success: "Assignment removed — progress kept", invalidate: invalidate as any });
  if (m.status !== "active") return <p className="text-sm text-slate-500">Approve the module before assigning it.</p>;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const rows = q.data?.items ?? [];
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-600"><b>{m.people_count ?? 0}</b> {m.people_count === 1 ? "person has" : "people have"} this module now.</p>
        <Checkbox label="Show removed" checked={showRemoved} onChange={setShowRemoved} />
      </div>
      {!rows.length ? <EmptyState icon={<UserPlus />} title="Not assigned yet" description="Assign it to departments, designations or people." /> : (
        <Table>
          <THead><Th>Type</Th><Th>Assigned to</Th><Th className="text-right">People now</Th><Th>Due</Th><Th>Since</Th><Th><span className="sr-only">Actions</span></Th></THead>
          <TBody>
            {rows.map((a) => (
              <tr key={a.id} className={cn(a.removed_at && "text-slate-400")}>
                <Td><Badge>{TARGET[a.target_type]}</Badge></Td>
                <Td className="font-medium">{a.target_name ?? `#${a.target_id}`}{a.removed_at && <div className="text-xs font-normal">Removed {fmtDate(a.removed_at)}</div>}</Td>
                <Td className="text-right tabular-nums">{a.removed_at ? "—" : a.people}</Td>
                <Td className="text-xs">{a.due_date ? fmtDate(a.due_date) : "—"}</Td>
                <Td className="text-xs">{fmtDate(a.created_at)}</Td>
                <Td className="text-right">
                  {!a.removed_at && (
                    <ConfirmButton size="sm" variant="danger" title="Remove assignment" confirmLabel="Remove"
                      message={<>Remove this module from <b>{a.target_name}</b>? It stays in the history; progress and results are kept and return if it is assigned again.</>}
                      onConfirm={() => unassign.mutateAsync(a.id)}>Remove</ConfirmButton>
                  )}
                </Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ assessments and progress */

function Assessments({ mid }: { mid: number }) {
  const q = useQuery({ queryKey: ["module-assessments", mid], queryFn: () => modulesApi.assessments(mid) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data?.length) return <p className="text-sm text-slate-500">No assessment for this module yet. “Create examination” opens the builder with 20 questions, 30 minutes and a 70% pass mark filled in; nothing is published until you choose to.</p>;
  return (
    <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
      {q.data.map((a) => (
        <li key={a.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
          <Link to={`/admin/assessments/${a.id}`} className="font-medium text-accent-700 hover:underline">{a.name}</Link>
          <span className="flex items-center gap-2 text-xs text-slate-500"><StatusBadge status={a.status} />{fmtDate(a.created_at)}</span>
        </li>
      ))}
    </ul>
  );
}

function Progress({ mid }: { mid: number }) {
  const q = useQuery({ queryKey: ["module-progress", mid], queryFn: () => modulesApi.progress(mid) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  if (!d.people.length) return <p className="text-sm text-slate-500">Progress appears here once people are assigned.</p>;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {d.departments.map((x) => (
          <div key={x.department} className="rounded-lg border border-slate-200 p-3">
            <div className="text-sm font-medium text-slate-800">{x.department}</div>
            <div className="mt-1 text-xs text-slate-500">{x.people} {x.people === 1 ? "person" : "people"} · average learning {x.avg_learning}% · passed {x.pass_rate}%</div>
            <div className="mt-2"><ProgressBar value={x.avg_learning} /></div>
          </div>
        ))}
      </div>
      <Table>
        <THead><Th>Person</Th><Th>Learning</Th><Th>Topics</Th><Th>Last score</Th><Th>Assessment</Th></THead>
        <TBody>
          {d.people.map((p) => (
            <tr key={p.user_id}>
              <Td><div className="font-medium text-slate-800">{p.name}</div><div className="text-xs text-slate-500">{p.department ?? "—"}</div></Td>
              <Td className="w-44"><div className="flex items-center gap-2"><ProgressBar value={p.learning_percent} /><span className="w-9 text-right text-xs tabular-nums">{p.learning_percent}%</span></div></Td>
              <Td className="text-xs tabular-nums">{p.topics_total ? `${p.topics_done}/${p.topics_total}` : "—"}</Td>
              <Td className="text-xs tabular-nums">{p.last_score == null ? "—" : `${p.last_score}%`}</Td>
              <Td>{p.passed ? <Badge tone="green">Passed</Badge> : p.last_score != null ? <Badge tone="amber">Retake recommended</Badge> : <span className="text-xs text-slate-400">Not taken</span>}</Td>
            </tr>
          ))}
        </TBody>
      </Table>
    </div>
  );
}
