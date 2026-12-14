/**
 * Manager view of one learning module: overview (objectives, topics/subtopics, skills), learning materials
 * (upload with progress, reference links), assignments to departments / designations / people, and completion.
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, ExternalLink, FileText, Link2, SearchX, Send, ShieldCheck, Trash2, Undo2, Upload, Users } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import {
  Badge, Button, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, ProgressBar, Select, StatusBadge,
  Table, TBody, Td, Th, THead, Tabs, TabsContent, TabsList, TabsTrigger, Textarea,
} from "@/components/ui";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { useSearchParam } from "@/hooks/useListParams";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { clearFilters, hasFilters, SortTh } from "@/features/organization/listing";
import { useLocalListParams, type LocalListParams } from "@/features/modules/useLocalListParams";
import { checkFile, fmtBytes, modulesApi, uploadMaterial, type Material } from "@/features/modules/api";
import type { WorkModule } from "@/features/modules/components";
import { ConfirmButton as DeleteConfirm } from "@/components/ui";
import { post as postApi } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { DEFAULT_PAGE_SIZE } from "@/components/ui/pagination";

export function ModuleManager({ m, onClose, onEdit, listKey }: { m: WorkModule; onClose: () => void; onEdit: () => void; listKey: unknown[] }) {
  // List state for the paged tabs is held here (not in the URL, which belongs to the modules page underneath),
  // so filters and page survive switching tabs.
  const learnersLp = useLocalListParams();
  const [assignSt, setAssignSt] = useState<AssignmentState>({ page: 1, pageSize: DEFAULT_PAGE_SIZE, targetType: "", sort: "-created" });
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} title={m.name}
      description={`${m.owner_name}${m.department ? ` · ${m.department}` : ""} · ${m.status === "pending" ? "awaiting approval" : m.status}`}
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="materials">Materials</TabsTrigger>
          <TabsTrigger value="assignments">Assignments</TabsTrigger>
          <TabsTrigger value="learners">Completion</TabsTrigger>
        </TabsList>
        <TabsContent value="overview"><Overview m={m} onEdit={onEdit} /></TabsContent>
        <TabsContent value="materials"><Materials m={m} listKey={listKey} /></TabsContent>
        <TabsContent value="assignments"><Assignments m={m} listKey={listKey} st={assignSt} setSt={setAssignSt} /></TabsContent>
        <TabsContent value="learners"><Learners m={m} lp={learnersLp} /></TabsContent>
      </Tabs>
    </Dialog>
  );
}

function Overview({ m, onEdit }: { m: WorkModule; onEdit: () => void }) {
  return (
    <div className="space-y-5">
      <KeyValue items={[
        ["Description", m.description || "—"],
        ["Skills", m.skills?.length ? m.skills.map((s) => s.name).join(", ") : "—"],
        ["Questions", `${m.question_counts.active} live · ${m.question_counts.draft} drafts`],
        ["Approved", m.approved_at ? fmtDate(m.approved_at) : "Not yet"],
      ]} />
      <div>
        <div className="label">Learning objectives</div>
        <p className="whitespace-pre-line text-sm text-slate-700">{m.objectives || <span className="text-slate-400">None set</span>}</p>
      </div>
      <div>
        <div className="label">Topics and subtopics</div>
        <ul className="space-y-1.5">
          {(m.topic_tree ?? m.topics.map((t) => ({ name: t, subtopics: [] }))).map((t) => (
            <li key={t.name} className="text-sm">
              <span className="font-medium text-slate-800">{t.name}</span>
              {t.subtopics.length > 0 && <span className="text-slate-500"> — {t.subtopics.join(", ")}</span>}
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {m.status !== "archived" && <Button variant="secondary" size="sm" onClick={onEdit}>Edit details, topics and skills</Button>}
        {m.status !== "archived" && <DeleteModule m={m} />}
      </div>
    </div>
  );
}

type UploadRow = { key: string; name: string; pct: number; error?: string; done?: boolean };

function Materials({ m, listKey }: { m: WorkModule; listKey: unknown[] }) {
  const key = ["module-materials", m.id];
  const qc = useQueryClient();
  const q = useQuery({ queryKey: key, queryFn: () => modulesApi.materials(m.id) });
  const [uploads, setUploads] = useState<UploadRow[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const [link, setLink] = useState({ title: "", url: "" });
  const [editing, setEditing] = useState<Material | null>(null);
  const readOnly = m.status === "archived";
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: listKey as any }); };

  const addUrl = useAction(() => modulesApi.addUrl(m.id, { title: link.title.trim(), url: link.url.trim() }), {
    success: "Link added", onSuccess: () => { setLink({ title: "", url: "" }); refresh(); },
  });
  const remove = async (x: Material) => {
    await modulesApi.deleteMaterial(m.id, x.id);
    toast.success(`${x.title} deleted`);
    refresh();
  };

  const onFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    const list = Array.from(files);
    const rows: UploadRow[] = list.map((f, i) => ({ key: `${Date.now()}-${i}`, name: f.name, pct: 0, error: checkFile(f) ?? undefined }));
    setUploads((u) => [...rows, ...u]);
    for (let i = 0; i < list.length; i++) {
      const row = rows[i];
      if (row.error) continue;
      try {
        const res = await uploadMaterial(m.id, list[i], null, (pct) => setUploads((u) => u.map((r) => (r.key === row.key ? { ...r, pct } : r))));
        setUploads((u) => u.map((r) => (r.key === row.key ? { ...r, pct: 100, done: true, error: res.has_text ? undefined : "Uploaded, but no text could be extracted (scanned PDF?). It cannot be used for question generation." } : r)));
      } catch (e) {
        setUploads((u) => u.map((r) => (r.key === row.key ? { ...r, error: e instanceof Error ? e.message : String(e) } : r)));
      }
    }
    if (fileRef.current) fileRef.current.value = "";
    refresh();
  };

  return (
    <div className="space-y-5">
      {!readOnly && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-dashed border-slate-300 p-4">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-800"><Upload className="h-4 w-4" /> Upload documents</div>
            <p className="mt-1 text-xs text-slate-500">PDF, TXT, MD or DOCX, up to 20 MB each. Text is extracted for source-based question generation.</p>
            <input ref={fileRef} type="file" multiple accept=".pdf,.txt,.md,.docx" className="hidden" aria-label="Documents to upload" tabIndex={-1} onChange={(e) => onFiles(e.target.files)} />
            <Button size="sm" className="mt-3" onClick={() => fileRef.current?.click()}>Choose files</Button>
            {uploads.length > 0 && (
              <ul className="mt-3 space-y-2">
                {uploads.map((u) => (
                  <li key={u.key} className="text-xs">
                    <div className="flex justify-between gap-2"><span className="truncate text-slate-700">{u.name}</span><span className="tabular-nums text-slate-500">{u.error && !u.done ? "failed" : `${u.pct}%`}</span></div>
                    {!(u.error && !u.done) && <div className="mt-1"><ProgressBar value={u.pct} /></div>}
                    {u.error && <p className={u.done ? "mt-1 text-amber-700" : "mt-1 text-red-600"}>{u.error}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-800"><Link2 className="h-4 w-4" /> Add a reference link</div>
            <div className="mt-3 space-y-2">
              <Input aria-label="Link title" placeholder="Title" value={link.title} onChange={(e) => setLink({ ...link, title: e.target.value })} maxLength={200} />
              <Input aria-label="Link URL" placeholder="https://…" value={link.url} onChange={(e) => setLink({ ...link, url: e.target.value })} maxLength={1000} />
              <Button size="sm" variant="secondary" loading={addUrl.isPending}
                disabled={!link.title.trim() || !/^https?:\/\/\S+$/.test(link.url.trim())} onClick={() => addUrl.mutate(undefined)}>Add link</Button>
            </div>
          </div>
        </div>
      )}
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !q.data?.length ? (
        <EmptyState icon={<FileText className="h-6 w-6" />} title="No learning material yet" description="Upload documents or add links. Source-based question generation needs at least one document with readable text." />
      ) : (
        <Table>
          <THead><Th>Material</Th><Th>Type</Th><Th>Size</Th><Th>Text for generation</Th><Th>Added</Th><Th /></THead>
          <TBody>
            {q.data.map((x) => (
              <tr key={x.id}>
                <Td className="font-medium text-slate-800">{x.title}{x.filename && x.filename !== x.title && <div className="text-xs font-normal text-slate-500">{x.filename}</div>}</Td>
                <Td><Badge>{x.kind === "url" ? "Link" : (x.filename ?? "").split(".").pop()?.toUpperCase()}</Badge></Td>
                <Td className="tabular-nums text-xs">{x.kind === "file" ? fmtBytes(x.size_bytes) : "—"}</Td>
                <Td className="text-xs">{x.kind === "url" ? <span className="text-slate-400">Not used</span> : x.has_text ? `${x.text_chars.toLocaleString()} characters` : <span className="text-amber-700">No text extracted</span>}</Td>
                <Td className="whitespace-nowrap text-xs">{fmtDate(x.created_at)}</Td>
                <Td className="whitespace-nowrap text-right">
                  {x.kind === "file"
                    ? <Button size="sm" variant="ghost" onClick={() => modulesApi.downloadMaterial(x).catch((e) => toast.error(e.message))}><Download className="h-3.5 w-3.5" /> Download</Button>
                    : <Button size="sm" variant="ghost" asChild><a href={x.url ?? undefined} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-3.5 w-3.5" /> Open</a></Button>}
                  {!readOnly && <Button size="sm" variant="ghost" onClick={() => setEditing(x)}>Rename</Button>}
                  {!readOnly && (
                    <ConfirmButton variant="danger" size="sm" title="Delete material" confirmLabel="Delete"
                      message={<>Delete <b>{x.title}</b>? The file and its extracted text are removed. Questions already generated from it are kept.</>}
                      onConfirm={() => remove(x).catch((e) => toast.error(e.message))}><Trash2 className="h-3.5 w-3.5" /></ConfirmButton>
                  )}
                </Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      {editing && <RenameMaterial m={m} x={editing} onClose={() => setEditing(null)} onSaved={refresh} />}
    </div>
  );
}

function RenameMaterial({ m, x, onClose, onSaved }: { m: WorkModule; x: Material; onClose: () => void; onSaved: () => void }) {
  const [title, setTitle] = useState(x.title);
  const [url, setUrl] = useState(x.url ?? "");
  const save = useAction(() => modulesApi.updateMaterial(m.id, x.id, { title: title.trim(), ...(x.kind === "url" ? { url: url.trim() } : {}) }), {
    success: "Material updated", onSuccess: () => { onSaved(); onClose(); },
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Edit material"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} disabled={!title.trim()} onClick={() => save.mutate(undefined)}>Save</Button></>}>
      <div className="space-y-3">
        <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} /></Field>
        {x.kind === "url" && <Field label="URL"><Input value={url} onChange={(e) => setUrl(e.target.value)} maxLength={1000} /></Field>}
      </div>
    </Dialog>
  );
}

const TARGET_LABEL: Record<string, string> = { department: "Department", designation: "Designation", user: "Person" };

const ASSIGNMENT_SORTS = [
  ["-created", "Newest first"], ["created", "Oldest first"], ["due_date", "Due date (earliest first)"], ["-due_date", "Due date (latest first)"], ["type", "Type"],
] as const;

/** Assignments list state lives in the manager (not the URL) so it survives switching tabs and never clashes with the modules page. */
type AssignmentState = { page: number; pageSize: number; targetType: string; sort: string };

function Assignments({ m, listKey, st, setSt }: {
  m: WorkModule; listKey: unknown[]; st: AssignmentState; setSt: (fn: (s: AssignmentState) => AssignmentState) => void;
}) {
  const params = { page: st.page, page_size: st.pageSize, target_type: st.targetType, sort: st.sort === "-created" ? "" : st.sort };
  const q = useQuery({
    queryKey: ["module-assignments", m.id, params], queryFn: () => modulesApi.assignments(m.id, params),
    placeholderData: keepPreviousData, enabled: m.status === "active",
  });
  const depts = useDepartments();
  const desigs = useDesignations();
  const people = useEmployeeOptions();
  const [type, setType] = useState<"department" | "designation" | "user">("department");
  const [picked, setPicked] = useState<number[]>([]);
  const [due, setDue] = useState("");
  const options: { id: number; name: string }[] = type === "department" ? (depts.data ?? []).map((d: any) => ({ id: d.id, name: d.name }))
    : type === "designation" ? (desigs.data ?? []).map((d: any) => ({ id: d.id, name: d.name }))
      : (people.data ?? []).map((p) => ({ id: p.id, name: p.full_name }));
  const invalidate = [["module-assignments", m.id], ["module-learners", m.id], listKey as any];
  const assign = useAction(() => modulesApi.assign(m.id, { target_type: type, target_ids: picked, due_date: due || null }), {
    success: (r) => (r.length ? `${r.length} assignment${r.length === 1 ? "" : "s"} added` : "Already assigned; due date updated"),
    invalidate, onSuccess: () => setPicked([]),
  });
  const unassign = useAction((aid: number) => modulesApi.unassign(m.id, aid), { success: "Assignment removed", invalidate });
  if (m.status !== "active") return <EmptyState icon={<ShieldCheck />} title="Approve the module first" description="Only active modules can be assigned." />;
  const rows = q.data?.items ?? [];
  const total = q.data?.total ?? 0;
  const filtered = !!st.targetType;
  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-slate-200 p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field label="Assign to">
            <Select value={type} onChange={(e) => { setType(e.target.value as any); setPicked([]); }}>
              <option value="department">Departments</option><option value="designation">Designations</option><option value="user">People</option>
            </Select>
          </Field>
          <Field label={`${TARGET_LABEL[type]}s`} hint="Hold Ctrl / Cmd to pick several.">
            <select multiple className="input h-28" value={picked.map(String)} aria-label={`${TARGET_LABEL[type]}s to assign`}
              onChange={(e) => setPicked(Array.from(e.target.selectedOptions).map((o) => Number(o.value)))}>
              {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          </Field>
          <Field label="Due date (optional)"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        </div>
        <Button className="mt-3" size="sm" disabled={!picked.length} loading={assign.isPending} onClick={() => assign.mutate(undefined)}>Assign</Button>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <Field label="Type" className="w-44">
          <Select value={st.targetType} aria-label="Filter assignments by type" onChange={(e) => setSt((s) => ({ ...s, targetType: e.target.value, page: 1 }))}>
            <option value="">All types</option><option value="department">Departments</option><option value="designation">Designations</option><option value="user">People</option>
          </Select>
        </Field>
        <Field label="Sort by" className="w-56">
          <Select value={st.sort} aria-label="Sort assignments" onChange={(e) => setSt((s) => ({ ...s, sort: e.target.value, page: 1 }))}>
            {ASSIGNMENT_SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
        </Field>
        {filtered && <Button size="sm" variant="ghost" className="mb-0.5" onClick={() => setSt((s) => ({ ...s, targetType: "", page: 1 }))}>Clear filters</Button>}
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-200">
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !rows.length ? (
          filtered && total === 0
            ? <EmptyState icon={<SearchX />} title="No assignments match these filters" action={<Button size="sm" variant="secondary" onClick={() => setSt((s) => ({ ...s, targetType: "", page: 1 }))}>Clear filters</Button>} />
            : <EmptyState icon={<Send />} title="Not assigned yet" description="Assigned modules appear in each person's My learning page." />
        ) : (
          <div className={cn(q.isPlaceholderData && "opacity-60 transition-opacity")} aria-busy={q.isFetching}>
            <Table>
              <THead><Th>Type</Th><Th>Assigned to</Th><Th className="text-right">People now</Th><Th>Due</Th><Th>Since</Th><Th><span className="sr-only">Actions</span></Th></THead>
              <TBody>
                {rows.map((a) => (
                  <tr key={a.id}>
                    <Td><Badge>{TARGET_LABEL[a.target_type]}</Badge></Td>
                    <Td className="font-medium text-slate-800">{a.target_name ?? `#${a.target_id}`}</Td>
                    <Td className="text-right tabular-nums">{a.people}</Td>
                    <Td className="text-xs">{a.due_date ? fmtDate(a.due_date) : "—"}</Td>
                    <Td className="text-xs">{fmtDate(a.created_at)}</Td>
                    <Td className="text-right">
                      <ConfirmButton size="sm" variant="danger" title="Remove assignment" confirmLabel="Remove"
                        message={<>Remove this module from the learning of <b>{a.target_name}</b>? Progress already recorded is kept and returns if it is assigned again.</>}
                        onConfirm={() => unassign.mutateAsync(a.id)}>Remove</ConfirmButton>
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </div>
        )}
        {total > 0 && (
          <DataPagination page={st.page} pageSize={st.pageSize} total={total} noun="assignments"
            onPage={(p) => setSt((s) => ({ ...s, page: p }))} onPageSize={(n) => setSt((s) => ({ ...s, pageSize: n, page: 1 }))} />
        )}
      </div>
    </div>
  );
}

const LEARNER_STATUSES = [
  ["not_started", "Not started"], ["in_progress", "In progress"], ["awaiting_verification", "Awaiting verification"],
  ["completed", "Completed"], ["verified", "Verified"],
] as const;
const LEARNER_FILTERS = ["q", "status", "department_id"];

function Learners({ m, lp }: { m: WorkModule; lp: LocalListParams }) {
  const depts = useDepartments();
  const [term, setTerm] = useSearchParam(lp);
  const q = useQuery({
    queryKey: ["module-learners", m.id, lp.query], queryFn: () => modulesApi.learners(m.id, lp.query), placeholderData: keepPreviousData,
  });
  const [returning, setReturning] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const verify = useAction((v: { uid: number; approve: boolean; note?: string }) => modulesApi.verify(m.id, v.uid, { approve: v.approve, note: v.note ?? null }), {
    success: "Saved", invalidate: [["module-learners", m.id]], onSuccess: () => { setReturning(null); setNote(""); },
  });
  const filtered = hasFilters(lp, LEARNER_FILTERS);
  const clear = () => { setTerm(""); clearFilters(lp, LEARNER_FILTERS); };
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const rows = d.items ?? d.learners ?? [];
  const total = d.total ?? rows.length;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
        {([["Learners", d.summary.learners], ["Completed", d.summary.completed], ["Verified", d.summary.verified], ["In progress", d.summary.in_progress], ["Not started", d.summary.not_started]] as const).map(([k, v]) => (
          <div key={k} className="rounded-lg border border-slate-200 px-3 py-2"><div className="text-xs text-slate-500">{k}</div><div className="text-lg font-semibold tabular-nums text-slate-900">{v}</div></div>
        ))}
      </div>
      <div><div className="mb-1 text-xs text-slate-500">Completion {d.summary.completion_pct}% (whole audience)</div><ProgressBar value={d.summary.completion_pct} /></div>

      {d.summary.learners > 0 && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <Field label="Search" className="sm:col-span-2">
            <Input value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Learner name" aria-label="Search learners" />
          </Field>
          <Field label="Status">
            <Select value={lp.get("status")} onChange={(e) => lp.set({ status: e.target.value })} aria-label="Filter learners by status">
              <option value="">All statuses</option>
              {LEARNER_STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </Select>
          </Field>
          <Field label="Department">
            <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })} aria-label="Filter learners by department">
              <option value="">All departments</option>
              {(depts.data ?? []).map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>
        </div>
      )}
      {filtered && <div className="-mt-1"><Button size="sm" variant="ghost" onClick={clear}>Clear filters</Button></div>}

      <div className="overflow-hidden rounded-lg border border-slate-200">
        {!rows.length ? (
          filtered
            ? <EmptyState icon={<SearchX />} title="No learners match these filters" action={<Button size="sm" variant="secondary" onClick={clear}>Clear filters</Button>} />
            : <EmptyState icon={<Users />} title="Nobody is assigned yet" description="Assign the module to departments, designations or people to see their progress here." />
        ) : (
          <div className={cn(q.isPlaceholderData && "opacity-60 transition-opacity")} aria-busy={q.isFetching}>
            <Table>
              <THead>
                <SortTh lp={lp} k="name" defaultSort="">Person</SortTh>
                <SortTh lp={lp} k="status" defaultSort="">Status</SortTh>
                <SortTh lp={lp} k="percent" defaultSort="" defaultDesc>Progress</SortTh>
                <Th>Materials</Th>
                <Th>Due</Th>
                <SortTh lp={lp} k="completed" defaultSort="" defaultDesc>Completed</SortTh>
                <Th><span className="sr-only">Actions</span></Th>
              </THead>
              <TBody>
                {rows.map((r) => {
                  const pct = r.status === "completed" ? 100 : r.percent ?? 0;
                  return (
                    <tr key={r.user_id}>
                      <Td>
                        <div className="font-medium text-slate-800">{r.full_name}</div>
                        <div className="text-xs text-slate-500">{r.department ?? "—"} · via {r.via.join(", ")}</div>
                        {r.last_accessed_at && <div className="text-[11px] text-slate-400">Last active {fmtDateTime(r.last_accessed_at)}</div>}
                      </Td>
                      <Td><StatusBadge status={r.status} />{r.verified_at && <div className="mt-1 text-[11px] text-emerald-700">Verified by {r.verified_by_name}</div>}</Td>
                      <Td className="w-40"><div className="flex items-center gap-2"><ProgressBar value={pct} /><span className="w-9 text-right text-xs tabular-nums">{pct}%</span></div></Td>
                      <Td className="whitespace-nowrap text-xs tabular-nums">{r.materials_total ? `${r.materials_viewed ?? 0} of ${r.materials_total} opened` : "—"}</Td>
                      <Td className="whitespace-nowrap text-xs">
                        {r.due_date ? fmtDate(r.due_date) : "—"}
                        {r.overdue && r.status !== "completed" && <div><Badge tone="red">Overdue</Badge></div>}
                      </Td>
                      <Td className="text-xs">{r.completed_at ? fmtDateTime(r.completed_at) : "—"}</Td>
                      <Td className="whitespace-nowrap text-right">
                        {r.status === "completed" && !r.verified_at && r.can_verify && <>
                          <Button size="sm" loading={verify.isPending && verify.variables?.uid === r.user_id && verify.variables?.approve} onClick={() => verify.mutate({ uid: r.user_id, approve: true })}><CheckCircle2 className="h-3.5 w-3.5" /> Verify</Button>
                          <Button size="sm" variant="ghost" onClick={() => setReturning(r.user_id)}><Undo2 className="h-3.5 w-3.5" /> Return</Button>
                        </>}
                      </Td>
                    </tr>
                  );
                })}
              </TBody>
            </Table>
          </div>
        )}
        {total > 0 && <DataPagination {...lp.pager(total)} noun="learners" />}
      </div>
      {returning != null && (
        <Dialog open onOpenChange={(o) => !o && setReturning(null)} title="Return for more work"
          description="The module goes back to in progress and the person is notified with your note."
          footer={<><Button variant="secondary" onClick={() => setReturning(null)}>Cancel</Button>
            <Button loading={verify.isPending} onClick={() => verify.mutate({ uid: returning, approve: false, note: note.trim() || undefined })}>Return</Button></>}>
          <Field label="Note"><Textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} placeholder="What should they revisit?" /></Field>
        </Dialog>
      )}
    </div>
  );
}

/** Deleting a module archives it (past results keep their module). Only a Super Administrator sees the button; the
 * server refuses everyone else. */
function DeleteModule({ m }: { m: WorkModule }) {
  const { me } = useAuth();
  const del = useAction(() => postApi(`/modules/${m.id}/archive`), { success: "Module deleted", invalidate: [["modules"], ["learning"]] });
  if (!me?.roles.includes("super_admin")) return null;
  return (
    <DeleteConfirm size="sm" variant="ghost" title={`Delete “${m.name}”?`} confirmLabel="Delete module"
      message="The module is archived: nobody is examined on it any more and it leaves the lists. Past results stay. This cannot be undone from this screen."
      onConfirm={() => del.mutateAsync(undefined)}><Trash2 className="h-3.5 w-3.5" /> Delete module</DeleteConfirm>
  );
}
