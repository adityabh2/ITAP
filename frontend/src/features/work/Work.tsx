import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, FolderKanban, Plus, SearchX } from "lucide-react";
import {
  Badge, Button, Card, Checkbox, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, ProgressBar, Select,
  StatusBadge, Table, TBody, Td, Textarea, Th, THead,
} from "@/components/ui";
import { ApiError, get, post, put, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { fmtDate, titleCase } from "@/utils";
import { DIFFICULTY, groupBy, PRIORITIES, PriorityBadge, QualityValue, WORK_STATUSES } from "@/components/shared/performance";
import { DataPagination } from "@/components/ui";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { useListParams, useSearchParam } from "@/hooks/useListParams";

type Paged<T> = { items: T[]; total: number; page: number; page_size: number };
const WORK_SORTS = [
  ["due_date", "Due date (earliest first)"], ["-due_date", "Due date (latest first)"], ["-priority", "Priority (highest first)"],
  ["title", "Title (A–Z)"], ["assignee", "Employee (A–Z)"], ["status", "Status"], ["-updated", "Recently updated"],
] as const;

type Grouping = "none" | "project" | "category" | "employee";

export default function Work() {
  const { can } = useAuth();
  const lp = useListParams();
  const assigneeId = lp.get("assignee_id");
  const statuses = lp.get("status").split(",").filter(Boolean);
  const setStatuses = (fn: (cur: string[]) => string[]) => lp.set({ status: fn(statuses).join(",") });
  const projectId = lp.get("project_id");
  const month = lp.get("month");
  const sort = lp.get("sort", "due_date");
  const view = (lp.get("view") === "awaiting" ? "awaiting" : "all") as "all" | "awaiting";
  const [search, setSearch] = useSearchParam(lp);
  const [grouping, setGrouping] = useState<Grouping>("none");
  const [assignOpen, setAssignOpen] = useState(false);
  const [projectsOpen, setProjectsOpen] = useState(false);

  const employees = useEmployeeOptions();
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => get<any[]>("/projects") });

  const statusParam = view === "awaiting" ? "awaiting_verification" : statuses.join(",");
  const filters = { assignee_id: assigneeId, status: statusParam, project_id: projectId, month, q: lp.get("q"), sort };
  const work = useQuery({
    queryKey: ["work-items", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<Paged<any>>(`/work-items${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: (prev) => prev,
  });
  const awaitingCount = useQuery({
    queryKey: ["work-items", "awaiting-count", assigneeId],
    queryFn: () => get<Paged<any>>(`/work-items${qs({ assignee_id: assigneeId, status: "awaiting_verification", page: 1, page_size: 1 })}`),
  });
  const items = work.data?.items ?? [];

  const setAssignee = (v: string) => lp.set({ assignee_id: v });
  const setView = (v: "all" | "awaiting") => lp.set({ view: v === "all" ? "" : v });

  const groups = useMemo(() => {
    if (grouping === "none") return [["", items]] as [string, any[]][];
    const key = (w: any) =>
      grouping === "project" ? w.project ?? "No project" : grouping === "category" ? w.work_category ?? "Uncategorised" : w.assignee ?? "—";
    return groupBy(items, key).sort((a, b) => a[0].localeCompare(b[0]));
  }, [items, grouping]);

  const canManage = can("work.manage");
  const awaitingN = awaitingCount.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        title="Work & Responsibilities"
        description="Assign work, track progress and verify completed tasks. Completion, timeliness and quality are measured separately — only verified work counts towards performance."
        actions={canManage && <>
          <Button variant="secondary" onClick={() => setProjectsOpen(true)}><FolderKanban className="h-4 w-4" />Projects</Button>
          <Button onClick={() => setAssignOpen(true)}><Plus className="h-4 w-4" />Assign work</Button>
        </>}
      />

      <div className="mb-4 flex gap-1 border-b border-slate-200">
        {([["all", "All work"], ["awaiting", `Awaiting verification${awaitingN ? ` (${awaitingN})` : ""}`]] as const).map(([k, l]) => (
          <button key={k} onClick={() => setView(k)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${view === k ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            {l}
          </button>
        ))}
      </div>

      <Card className="mb-4 p-4">
        <div className="mb-3 grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label="Search" className="md:col-span-2">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Task title or employee name" aria-label="Search work" />
          </Field>
          <Field label="Sort by">
            <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "due_date" ? "" : e.target.value })}>
              {WORK_SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </Select>
          </Field>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label="Employee">
            <Select value={assigneeId} onChange={(e) => setAssignee(e.target.value)}>
              <option value="">All employees</option>
              {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </Select>
          </Field>
          <Field label="Project">
            <Select value={projectId} onChange={(e) => lp.set({ project_id: e.target.value })}>
              <option value="">All projects</option>
              {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label="Month (due or assigned)">
            <div className="flex gap-2">
              <Input aria-label="Month" type="month" value={month} onChange={(e) => lp.set({ month: e.target.value })} />
              {month && <Button variant="ghost" size="sm" className="h-9" onClick={() => lp.set({ month: "" })}>Clear</Button>}
            </div>
          </Field>
          <Field label="Group by">
            <Select value={grouping} onChange={(e) => setGrouping(e.target.value as Grouping)}>
              <option value="none">No grouping</option>
              <option value="project">Project</option>
              <option value="category">Work category</option>
              <option value="employee">Employee</option>
            </Select>
          </Field>
        </div>
        {view === "all" && (
          <div className="mt-3">
            <div className="label">Status</div>
            <div className="flex flex-wrap gap-x-4 gap-y-1.5">
              {WORK_STATUSES.map((s) => (
                <Checkbox key={s} label={titleCase(s)} checked={statuses.includes(s)}
                  onChange={(v) => setStatuses((cur) => (v ? [...cur, s] : cur.filter((x) => x !== s)))} />
              ))}
              {statuses.length > 0 && <button className="text-xs text-accent-700 hover:underline" onClick={() => setStatuses(() => [])}>Clear</button>}
            </div>
          </div>
        )}
      </Card>

      <Card>
        {work.isLoading ? <Loading /> : work.error ? <div className="p-4"><ErrorBox error={work.error} /></div> :
          !items.length ? (
            <EmptyState
              icon={view === "awaiting" ? <CheckCircle2 /> : <SearchX />}
              title={view === "awaiting" ? "Nothing awaiting verification" : "No work items match these filters"}
              description={view === "awaiting" ? "Tasks submitted by employees for verification will appear here." : "Adjust the filters or assign new work to an employee."}
              action={canManage && view === "all" ? <Button onClick={() => setAssignOpen(true)}><Plus className="h-4 w-4" />Assign work</Button> : undefined}
            />
          ) : (
            <Table>
              <THead>
                <Th>Task</Th><Th>Employee</Th><Th>Priority</Th><Th>Difficulty</Th><Th>Due</Th><Th>Status</Th><Th>Progress</Th><Th>Quality</Th>
              </THead>
              <TBody>
                {groups.map(([g, items]) => (
                  <WorkGroup key={g || "all"} label={g} items={items} />
                ))}
              </TBody>
            </Table>
          )}
        {work.data && work.data.total > 0 && (
          <DataPagination {...lp.pager(work.data.total)} />
        )}
      </Card>

      {assignOpen && <AssignDialog open onOpenChange={setAssignOpen} projects={projects.data ?? []} defaultAssignee={assigneeId}
        categories={[...new Set(items.map((w) => w.work_category).filter(Boolean))] as string[]} />}
      {projectsOpen && <ProjectsDialog open onOpenChange={setProjectsOpen} projects={projects.data ?? []} />}
    </div>
  );
}

function WorkGroup({ label, items }: { label: string; items: any[] }) {
  return (
    <>
      {label && (
        <tr className="bg-slate-50">
          <td colSpan={8} className="px-3 py-1.5 text-xs font-semibold text-slate-600">{label} <span className="font-normal text-slate-400">· {items.length}</span></td>
        </tr>
      )}
      {items.map((w) => (
        <tr key={w.id}>
          <Td>
            <Link to={`/admin/work/${w.id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{w.title}</Link>
            <div className="text-[11px] text-slate-500">{[w.project, w.work_category, w.skill].filter(Boolean).join(" · ") || "—"}</div>
          </Td>
          <Td>{w.assignee ? <span className="inline-flex items-center gap-2 whitespace-nowrap"><PersonAvatar name={w.assignee} seed={w.assignee_id} size="sm" />{w.assignee}</span> : "—"}</Td>
          <Td><PriorityBadge priority={w.priority} /></Td>
          <Td className="text-xs">{DIFFICULTY[w.difficulty] ?? w.difficulty}</Td>
          <Td className="whitespace-nowrap">
            {fmtDate(w.due_date)}
            {w.overdue && <div><Badge tone="red"><AlertTriangle className="mr-0.5 h-3 w-3" />Overdue</Badge></div>}
          </Td>
          <Td><StatusBadge status={w.status} /></Td>
          <Td className="w-32">
            <div className="flex items-center gap-2"><ProgressBar value={w.progress ?? 0} tone={w.status === "blocked" ? "red" : "accent"} /><span className="figure w-9 text-right text-xs text-slate-500">{w.progress ?? 0}%</span></div>
          </Td>
          <Td><QualityValue value={w.quality_rating} /></Td>
        </tr>
      ))}
    </>
  );
}

const emptyWork = {
  title: "", description: "", assignee_id: "", project_id: "", work_category: "", skill_id: "", priority: "medium",
  difficulty: "2", due_date: "", expected_outcome: "", acceptance_criteria: "",
};

function AssignDialog({ open, onOpenChange, projects, categories, defaultAssignee }: {
  open: boolean; onOpenChange: (o: boolean) => void; projects: any[]; categories: string[]; defaultAssignee?: string;
}) {
  const qc = useQueryClient();
  const employees = useEmployeeOptions();
  const skills = useSkills();
  const [f, setF] = useState({ ...emptyWork, assignee_id: defaultAssignee ?? "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [duplicate, setDuplicate] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof emptyWork) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));

  const submit = async (force = false) => {
    const errs: Record<string, string> = {};
    if (!f.title.trim()) errs.title = "Title is required";
    if (!f.assignee_id) errs.assignee_id = "Choose an employee";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      await post("/work-items", {
        title: f.title.trim(), description: f.description || null, assignee_id: Number(f.assignee_id),
        project_id: f.project_id ? Number(f.project_id) : null, work_category: f.work_category.trim() || null,
        skill_id: f.skill_id ? Number(f.skill_id) : null, priority: f.priority, difficulty: Number(f.difficulty),
        due_date: f.due_date || null, expected_outcome: f.expected_outcome || null, acceptance_criteria: f.acceptance_criteria || null,
        force,
      });
      toast.success("Work assigned");
      qc.invalidateQueries({ queryKey: ["work-items"] });
      onOpenChange(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setDuplicate(e.message);
      else toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Assign work" wide
      description="The employee is notified. Quality is rated only when the manager verifies the completed task."
      footer={<>
        <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
        {duplicate ? <Button variant="accent" loading={busy} onClick={() => submit(true)}>Create anyway</Button>
          : <Button loading={busy} onClick={() => submit(false)}>Assign</Button>}
      </>}>
      {duplicate && (
        <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          <div className="font-medium">Possible duplicate</div>
          <div>{duplicate}. Change the title, or choose "Create anyway" if this is genuinely a separate task.</div>
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Title *" error={errors.title} className="md:col-span-2">
          <Input value={f.title} onChange={(e) => { set("title")(e); setDuplicate(null); }} maxLength={200} />
        </Field>
        <Field label="Description" className="md:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
        <Field label="Employee *" error={errors.assignee_id}>
          <Select value={f.assignee_id} onChange={(e) => { set("assignee_id")(e); setDuplicate(null); }}>
            <option value="">Select…</option>
            {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Project">
          <Select value={f.project_id} onChange={set("project_id")}>
            <option value="">None</option>
            {projects.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Work category" hint="e.g. Development, Support, Documentation">
          <Input value={f.work_category} onChange={set("work_category")} list="work-categories" />
          <datalist id="work-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
        </Field>
        <Field label="Related skill" hint="Verified work becomes evidence for this skill">
          <Select value={f.skill_id} onChange={set("skill_id")}>
            <option value="">None</option>
            {skills.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Priority">
          <Select value={f.priority} onChange={set("priority")}>
            {PRIORITIES.map((p) => <option key={p} value={p}>{titleCase(p)}</option>)}
          </Select>
        </Field>
        <Field label="Difficulty" hint="Harder tasks carry more weight in the work score">
          <Select value={f.difficulty} onChange={set("difficulty")}>
            <option value="1">Easy</option><option value="2">Normal</option><option value="3">Hard</option>
          </Select>
        </Field>
        <Field label="Due date"><Input type="date" value={f.due_date} onChange={set("due_date")} /></Field>
        <div />
        <Field label="Expected outcome" className="md:col-span-2"><Textarea value={f.expected_outcome} onChange={set("expected_outcome")} /></Field>
        <Field label="Acceptance criteria" hint="What the reviewer will check when verifying" className="md:col-span-2">
          <Textarea value={f.acceptance_criteria} onChange={set("acceptance_criteria")} />
        </Field>
      </div>
    </Dialog>
  );
}

function ProjectsDialog({ open, onOpenChange, projects }: { open: boolean; onOpenChange: (o: boolean) => void; projects: any[] }) {
  const depts = useDepartments();
  const [edit, setEdit] = useState<any | null>(null);
  const [error, setError] = useState("");
  const save = useAction(
    (p: any) => (p.id ? put(`/projects/${p.id}`, p.body) : post("/projects", p.body)),
    { success: "Project saved", invalidate: [["projects"]], onSuccess: () => setEdit(null) },
  );
  const deptName = (id?: number | null) => depts.data?.find((d) => d.id === id)?.name ?? "—";

  const submit = () => {
    if (!edit.name?.trim()) return setError("Name is required");
    setError("");
    save.mutate({
      id: edit.id,
      body: { name: edit.name.trim(), department_id: edit.department_id ? Number(edit.department_id) : null, description: edit.description || null, is_active: edit.is_active },
    });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Projects" wide description="Projects group related work items.">
      {edit ? (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Field label="Name *" error={error}><Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Department">
              <Select value={edit.department_id ?? ""} onChange={(e) => setEdit({ ...edit, department_id: e.target.value })}>
                <option value="">Organization-wide</option>
                {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
            <Field label="Description" className="md:col-span-2"><Textarea value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <Checkbox label="Active" checked={!!edit.is_active} onChange={(v) => setEdit({ ...edit, is_active: v })} />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setEdit(null)}>Back</Button>
            <Button loading={save.isPending} onClick={submit}>Save project</Button>
          </div>
        </div>
      ) : (
        <div>
          <div className="mb-3 flex justify-end">
            <Button size="sm" onClick={() => setEdit({ name: "", department_id: "", description: "", is_active: true })}><Plus className="h-3.5 w-3.5" />New project</Button>
          </div>
          {!projects.length ? <EmptyState icon={<FolderKanban />} title="No projects yet" description="Create a project to group related work." /> : (
            <Table>
              <THead><Th>Name</Th><Th>Department</Th><Th>Status</Th><Th /></THead>
              <TBody>
                {projects.map((p) => (
                  <tr key={p.id}>
                    <Td className="font-medium text-slate-900">{p.name}<div className="text-[11px] font-normal text-slate-500">{p.description}</div></Td>
                    <Td>{deptName(p.department_id)}</Td>
                    <Td><StatusBadge status={p.is_active ? "active" : "inactive"} /></Td>
                    <Td className="text-right"><Button variant="ghost" size="sm" onClick={() => setEdit({ ...p, department_id: p.department_id ?? "" })}>Edit</Button></Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          )}
        </div>
      )}
    </Dialog>
  );
}
