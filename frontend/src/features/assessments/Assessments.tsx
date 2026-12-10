import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ClipboardCheck, Copy, FileStack, FileText, Plus, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Badge, Button, Card, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, TBody, Td, Th,
  THead, Table, Tooltip,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import ResultsList from "@/features/assessments/ResultsList";
import { fmtDateTime, titleCase } from "@/utils";
import { ModeBadge } from "@/components/shared/assessment";
import { ASSESSMENT_KINDS, LifecycleBadge } from "@/features/assessments/lifecycle";
import { DeleteExamDialog } from "@/features/assessments/DeleteExamDialog";
import { UpcomingSessions } from "@/features/assessments/QuickExam";
import ExamHome from "@/features/assessments/studio/ExamHome";

export default function Assessments() {
  const nav = useNavigate();
  const { can } = useAuth();
  const canManage = can("assessments.manage");
  const { can: canFn } = useAuth();
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  // The Exam Creation Home is the default for exam managers; any list filter (or ?tab=list) shows the full list.
  const listFilters = ["status", "q", "view", "kind", "department_id", "sort", "page"].some((k) => lp.get(k));
  const tab: "home" | "definitions" | "results" = lp.get("tab") === "results" ? "results"
    : lp.get("tab") === "list" || listFilters || !canManage ? "definitions" : "home";
  const status = lp.get("status");
  const view = (lp.get("view") || "assessments") as "assessments" | "templates" | "all";
  const kindFilter = lp.get("kind");
  const deptFilter = lp.get("department_id");
  const sort = lp.get("sort", "-updated");
  const depts = useDepartments();
  const [createOpen, setCreateOpen] = useState(false);
  const [deleting, setDeleting] = useState<{ id: number; name: string } | null>(null);
  const [fromTemplate, setFromTemplate] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("weekly");
  const [templateId, setTemplateId] = useState("");
  const [err, setErr] = useState("");

  const filters = { status, templates: view === "all" ? undefined : view === "templates", q: lp.get("q"), kind: kindFilter,
    department_id: deptFilter, sort };
  const list = useQuery({
    queryKey: ["assessments", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/assessments${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData, enabled: tab === "definitions",
  });
  const templates = useQuery({ queryKey: ["assessments", "", "templates"], queryFn: () => get<any[]>("/assessments?templates=true"), enabled: createOpen && fromTemplate });

  const create = useAction(async () => {
    if (fromTemplate) {
      // Duplicating a template (without as_template) yields a regular draft with the same rules and questions.
      const copy = await post<any>(`/assessments/${templateId}/duplicate`);
      if (!name.trim()) return copy;
      const { description, kind: k, department_id, mode, settings, targets } = copy;
      return put<any>(`/assessments/${copy.id}`, { name: name.trim(), description, kind: k, department_id, mode, settings, targets, is_template: false });
    }
    return post<any>("/assessments", { name: name.trim(), kind, mode: "normal" });
  }, { success: "Draft created", invalidate: [["assessments"]], onSuccess: (a: any) => nav(`/admin/assessments/${a.id}`) });

  const dup = useAction(({ id, asTemplate }: { id: number; asTemplate: boolean }) => post(`/assessments/${id}/duplicate${asTemplate ? "?as_template=true" : ""}`),
    { success: (r: any) => (r.is_template ? "Saved as template" : "Duplicated"), invalidate: [["assessments"]], onSuccess: (r: any) => nav(`/admin/assessments/${r.id}`) });

  function submit() {
    if (fromTemplate && !templateId) return setErr("Choose a template");
    if (!fromTemplate && !name.trim()) return setErr("Name is required");
    setErr("");
    create.mutate(undefined);
  }

  const openCreate = (tpl: boolean) => { setFromTemplate(tpl); setName(""); setTemplateId(""); setErr(""); setCreateOpen(true); };

  return (
    <div>
      <PageHeader title="Examinations" description={tab === "home" ? "Create, schedule and follow examinations." : "Assessment definitions. Publishing freezes a version; schedules generate sessions from the published version."}
        actions={canManage && tab !== "home" && <>
          <Button variant="secondary" onClick={() => openCreate(true)}><FileStack className="h-4 w-4" /> From a saved exam</Button>
          <Button variant="secondary" onClick={() => nav("/admin/assess/templates")}><Plus className="h-4 w-4" /> Template library</Button>
          <Button onClick={() => nav("/admin/assess/create")}><Sparkles className="h-4 w-4" /> Create exam</Button>
        </>} />
      {canManage || canFn("assessments.results") || canFn("exams.review") ? (
        <div className="mb-5 flex gap-1 border-b border-slate-200" role="tablist" aria-label="Assessments view">
          {([...(canManage ? [["home", "Create"]] : []), ["definitions", "All exams"],
            ...(canFn("assessments.results") || canFn("exams.review") ? [["results", "Results"]] : [])] as [string, string][]).map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => lp.set({ tab: k === "home" ? "" : k === "definitions" ? "list" : k, status: "", q: "", sort: "", kind: "", department_id: "", view: "", page: "" })}
              className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors ${tab === k ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {l}
            </button>
          ))}
        </div>
      ) : null}
      {tab === "home" && <ExamHome onShowAll={() => lp.set({ tab: "list" })} />}
      {tab === "definitions" && canManage && <div className="mb-4"><UpcomingSessions /></div>}
      {tab === "home" ? null : tab === "results" ? <ResultsList lp={lp} /> : (
      <Card>
        <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-6">
          <Input className="md:col-span-2" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or description" aria-label="Search assessments" />
          <Select value={view} onChange={(e) => lp.set({ view: e.target.value === "assessments" ? "" : e.target.value })} aria-label="Type">
            <option value="assessments">Assessments</option><option value="templates">Templates</option><option value="all">All</option>
          </Select>
          <Select value={status} onChange={(e) => lp.set({ status: e.target.value })} aria-label="Status">
            <option value="">Any status</option><option value="draft">Draft</option><option value="published">Published</option><option value="archived">Archived</option>
          </Select>
          <Select value={kindFilter} onChange={(e) => lp.set({ kind: e.target.value })} aria-label="Kind">
            <option value="">Any kind</option>{ASSESSMENT_KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}
          </Select>
          <Select value={deptFilter} onChange={(e) => lp.set({ department_id: e.target.value })} aria-label="Department">
            <option value="">Any department</option>{depts.data?.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
          <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "-updated" ? "" : e.target.value })} aria-label="Sort" className="md:col-start-6">
            <option value="-updated">Recently updated</option><option value="name">Name (A–Z)</option><option value="-name">Name (Z–A)</option>
            <option value="kind">Kind</option><option value="status">Status</option><option value="-created">Newest</option>
          </Select>
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} /></div> : !list.data?.items.length ? (
          <EmptyState icon={view === "templates" ? <FileText /> : <ClipboardCheck />} title={view === "templates" ? "No templates" : "No assessments"}
            description={view === "templates" ? "Save any assessment as a template to reuse its rules and questions." : "Create a draft, configure questions and rules, then publish and schedule it."}
            action={canManage && view !== "templates" ? <Button onClick={() => nav("/admin/assess/new")}><Plus className="h-4 w-4" /> New assessment</Button> : undefined} />
        ) : (
          <Table>
            <THead><Th>Name</Th><Th>Kind</Th><Th>Mode</Th><Th>State</Th><Th>Published</Th><Th>Schedules</Th><Th>Sessions</Th><Th>Updated</Th><Th /></THead>
            <TBody>
              {list.data.items.map((a) => (
                <tr key={a.id} className="group">
                  <Td>
                    <div className="flex items-start gap-3">
                      <span aria-hidden className={`mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg transition-transform duration-300 group-hover:scale-105 ${a.is_template ? "bg-sky-50 text-sky-700" : "bg-accent-50 text-accent-700"}`}>
                        {a.is_template ? <FileText className="h-4 w-4" /> : <ClipboardCheck className="h-4 w-4" />}
                      </span>
                      <div className="min-w-0">
                        <Link to={`/admin/assessments/${a.id}`} className="font-medium text-slate-900 hover:text-accent-700">{a.name}</Link>
                        <div className="text-xs text-slate-500">{a.department ?? "All departments"}{a.is_template && <Badge tone="teal" className="ml-2">Template</Badge>}</div>
                      </div>
                    </div>
                  </Td>
                  <Td>{titleCase(a.kind)}</Td>
                  <Td><ModeBadge mode={a.mode} /></Td>
                  <Td><LifecycleBadge state={a.lifecycle} /></Td>
                  <Td>
                    {a.published_version ? <span className="figure rounded-md bg-slate-100 px-1.5 py-0.5 text-xs font-semibold text-slate-700">v{a.published_version}</span> : <span className="text-xs text-slate-400">Not published</span>}
                    {a.has_unpublished_changes && <Badge tone="amber" className="ml-2">Unpublished changes</Badge>}
                  </Td>
                  <Td className="figure">{a.schedule_count}</Td>
                  <Td className="figure">{a.instance_count}</Td>
                  <Td className="whitespace-nowrap text-xs text-slate-500">{fmtDateTime(a.updated_at)}</Td>
                  <Td className="w-px whitespace-nowrap text-right">
                    {canManage && (
                      <div className="inline-flex items-center gap-0.5">
                        <Tooltip content="Duplicate">
                          <Button size="icon" variant="ghost" aria-label={`Duplicate ${a.name}`} onClick={() => dup.mutate({ id: a.id, asTemplate: false })}><Copy className="h-4 w-4" /></Button>
                        </Tooltip>
                        {!a.is_template && (
                          <Tooltip content="Save as template">
                            <Button size="icon" variant="ghost" aria-label={`Save ${a.name} as template`} onClick={() => dup.mutate({ id: a.id, asTemplate: true })}><FileStack className="h-4 w-4" /></Button>
                          </Tooltip>
                        )}
                        <Tooltip content="Delete exam">
                          <Button size="icon" variant="ghost" className="text-slate-400 hover:bg-rose-50 hover:text-rose-600" aria-label={`Delete ${a.name}`}
                            onClick={() => setDeleting({ id: a.id, name: a.name })}><Trash2 className="h-4 w-4" /></Button>
                        </Tooltip>
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        <DataPagination {...lp.pager(list.data?.total ?? 0)} noun="assessments" />
        {deleting && <DeleteExamDialog id={deleting.id} name={deleting.name} open onOpenChange={(o) => { if (!o) setDeleting(null); }} />}
      </Card>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen} title={fromTemplate ? "Create from template" : "New assessment"}
        description="A draft is created; configure it, then publish to make it schedulable."
        footer={<>
          <Button variant="secondary" onClick={() => setCreateOpen(false)}>Cancel</Button>
          <Button loading={create.isPending} onClick={submit}>Create draft</Button>
        </>}>
        <div className="space-y-4">
          {fromTemplate && (
            <Field label="Template" error={!templateId ? err : undefined}>
              {templates.isLoading ? <Loading /> : templates.error ? <ErrorBox error={templates.error} /> : !templates.data?.length ? (
                <p className="text-sm text-slate-500">No templates yet. Use “Save as template” on an existing assessment.</p>
              ) : (
                <Select aria-label="Template" value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
                  <option value="">Choose…</option>
                  {templates.data.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </Select>
              )}
            </Field>
          )}
          <Field label={fromTemplate ? "Name (optional)" : "Name"} error={!fromTemplate ? err : undefined}>
            <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Weekly product knowledge check" />
          </Field>
          {!fromTemplate && (
            <Field label="Kind">
              <Select value={kind} onChange={(e) => setKind(e.target.value)}>{ASSESSMENT_KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}</Select>
            </Field>
          )}
        </div>
      </Dialog>
    </div>
  );
}
