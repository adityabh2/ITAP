import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ClipboardCheck, Copy, FileStack, FileText, PenLine, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Badge, Button, Card, DataPagination, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, TBody, Td, Th,
  THead, Table, Tooltip,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import ResultsList from "@/features/assessments/ResultsList";
import { fmtDateTime, titleCase } from "@/utils";
import { ModeBadge } from "@/components/shared/assessment";
import { ASSESSMENT_KINDS, LifecycleBadge } from "@/features/assessments/lifecycle";
import { CampaignList, useExamCampaigns } from "@/features/assessments/ExamCampaigns";
import { DeleteExamDialog } from "@/features/assessments/DeleteExamDialog";
import { UpcomingSessions } from "@/features/assessments/QuickExam";
import { TemplateGrid } from "@/features/assessments/studio/Templates";
import { clearLocalDraft, readLocalDraft } from "@/features/assessments/studio/draft";

export default function Assessments() {
  const nav = useNavigate();
  const { can } = useAuth();
  const canManage = can("assessments.manage");
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const wanted = lp.get("tab");
  const tab: "campaigns" | "groups" | "templates" | "results" = wanted === "results" ? "results" : (wanted === "templates" || wanted === "groups") && canManage ? wanted : "campaigns";
  const [draft, setDraft] = useState(() => (canManage ? readLocalDraft() : null));
  const status = lp.get("status");
  const view = (lp.get("view") || "assessments") as "assessments" | "templates" | "all";
  const kindFilter = lp.get("kind");
  const deptFilter = lp.get("department_id");
  const sort = lp.get("sort", "-updated");
  const depts = useDepartments();
  const campaign = lp.get("exam_campaign_id");
  const groups = useExamCampaigns(false, canManage);
  const [deleting, setDeleting] = useState<{ id: number; name: string } | null>(null);
  const filters = { internal: true, status, templates: view === "all" ? undefined : view === "templates", q: lp.get("q"), kind: kindFilter,
    department_id: deptFilter, exam_campaign_id: campaign, sort };
  const list = useQuery({
    queryKey: ["assessments", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/assessments${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData, enabled: tab === "campaigns",
  });
  const dup = useAction(({ id, asTemplate }: { id: number; asTemplate: boolean }) => post(`/assessments/${id}/duplicate${asTemplate ? "?as_template=true" : ""}`),
    { success: (r: any) => (r.is_template ? "Saved as template" : "Duplicated"), invalidate: [["assessments"]], onSuccess: (r: any) => nav(`/admin/assessments/${r.id}`) });

  const tabs = ([["campaigns", "Examinations"], canManage && ["groups", "Campaigns"], canManage && ["templates", "Templates"], (can("assessments.results") || can("exams.review")) && ["results", "Results"]] as ([string, string] | false)[])
    .filter(Boolean) as [string, string][];
  return (
    <div>
      <PageHeader title="Examination Campaigns" description="Create, schedule and follow examinations for employees." />
      {tabs.length > 1 && (
        <div className="mb-5 flex gap-1 border-b border-slate-200" role="tablist" aria-label="Campaign views">
          {tabs.map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k}
              onClick={() => lp.set({ tab: k === "campaigns" ? "" : k, status: "", q: "", sort: "", kind: "", department_id: "", view: "", assessment_id: "", exam_campaign_id: "" })}
              className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors ${tab === k ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {l}
            </button>
          ))}
        </div>
      )}
      {tab === "results" && <ResultsList lp={lp} />}
      {tab === "groups" && <CampaignList onOpen={(c) => lp.set({ tab: "", exam_campaign_id: String(c.id) })} />}
      {tab === "templates" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-600">Pick a template. Its settings are filled in for you, and you can change any of them.</p>
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" asChild><Link to="/admin/assess/new">Advanced set-up</Link></Button>
              <Button variant="secondary" asChild><Link to="/admin/assess/templates">Manage templates</Link></Button>
            </div>
          </div>
          <TemplateGrid />
        </div>
      )}
      {tab === "campaigns" && <>
      {draft && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3">
          <PenLine className="h-4 w-4 text-amber-700" aria-hidden />
          <p className="min-w-0 flex-1 text-sm text-amber-900">You started <b>{draft.name || "an assessment"}</b> and did not finish it. Saved {fmtDateTime(draft.savedAt)}.</p>
          <Button size="sm" variant="ghost" onClick={() => { clearLocalDraft(); setDraft(null); }}>Discard</Button>
          <Button size="sm" onClick={() => nav("/admin/assess/create?resume=1")}>Continue</Button>
        </div>
      )}
      {canManage && <div className="mb-4"><UpcomingSessions /></div>}
      <Card>
        <div className="grid grid-cols-2 gap-2 border-b border-slate-100 p-3 md:grid-cols-3 2xl:grid-cols-7">
          <Input className="col-span-2 md:col-span-1" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search examinations" aria-label="Search examinations" />
          <Select value={view} onChange={(e) => lp.set({ view: e.target.value === "assessments" ? "" : e.target.value })} aria-label="Type">
            <option value="assessments">Examinations</option><option value="templates">Saved templates</option><option value="all">All</option>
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
          {canManage && <Select value={campaign} onChange={(e) => lp.set({ exam_campaign_id: e.target.value })} aria-label="Campaign">
            <option value="">Any campaign</option>{campaign && !groups.data?.some((c) => String(c.id) === campaign) && <option value={campaign}>Archived campaign</option>}
            {groups.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>}
          <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "-updated" ? "" : e.target.value })} aria-label="Sort">
            <option value="-updated">Recently updated</option><option value="name">Name (A–Z)</option><option value="-name">Name (Z–A)</option>
            <option value="kind">Kind</option><option value="status">Status</option><option value="-created">Newest</option>
          </Select>
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} /></div> : !list.data?.items.length ? (
          <EmptyState icon={view === "templates" ? <FileText /> : <ClipboardCheck />} title={view === "templates" ? "No saved templates" : "No examinations found"}
            description={view === "templates" ? "Save any assessment as a template to reuse its rules and questions." : "Create an assessment, choose who takes it, and publish."}
            action={canManage && view !== "templates" ? <Button onClick={() => nav("/admin/assess/create")}><Plus className="h-4 w-4" /> Create Examination</Button> : undefined} />
        ) : (
          <Table>
            <THead><Th>Name</Th><Th>Kind</Th><Th>Mode</Th><Th>Status</Th><Th className="text-right">Dates</Th><Th>Updated</Th><Th className="text-right"><span className="sr-only">Actions</span></Th></THead>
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
                  <Td><LifecycleBadge state={a.lifecycle} />{a.has_unpublished_changes && <div className="mt-1 text-xs text-amber-700">Changes not published</div>}</Td>
                  <Td className="text-right tabular-nums">{a.instance_count}</Td>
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
                        <Tooltip content="Delete examination">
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
        <DataPagination {...lp.pager(list.data?.total ?? 0)} noun="examinations" />
        {deleting && <DeleteExamDialog id={deleting.id} name={deleting.name} open onOpenChange={(o) => { if (!o) setDeleting(null); }} />}
      </Card>
      </>}
    </div>
  );
}
