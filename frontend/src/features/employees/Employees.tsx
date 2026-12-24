import { useEffect, useState } from "react";
import { TopicFilter } from "@/features/expertise/Expertise";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search, SearchX, UserPlus, Users } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatusBadge,
  Table, TBody, Tabs, TabsContent, TabsList, TabsTrigger, Td, Textarea, Th, THead,
  DialogClose,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { fmtDateTime } from "@/utils";
import { accountState } from "@/features/setup/model";
import { ImportFlow } from "./ImportFlow";
import { QuickAddPerson } from "./QuickAddPerson";
import { PersonAvatar } from "./PersonAvatar";

export default function Employees() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "employees";
  const [adding, setAdding] = useState(false);
  const [addDirty, setAddDirty] = useState(false);
  const manage = can("employees.manage");
  return (
    <div>
      <PageHeader title="Employees" description="Everyone in your organisation. Click a row to open the profile."
        actions={manage && <Button onClick={() => setAdding(true)}><UserPlus className="h-4 w-4" /> Add employee</Button>} />
      <Tabs value={tab} onValueChange={(v) => setParams(v === "employees" ? {} : { tab: v }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="employees">Employees</TabsTrigger>
          {can("registrations.approve") && <TabsTrigger value="registrations">Registrations</TabsTrigger>}
          {manage && <TabsTrigger value="import">Import</TabsTrigger>}
        </TabsList>
        <TabsContent value="employees"><EmployeeList onAdd={manage ? () => setAdding(true) : undefined} /></TabsContent>
        {can("registrations.approve") && <TabsContent value="registrations"><Registrations /></TabsContent>}
        {manage && <TabsContent value="import"><ImportFlow /></TabsContent>}
      </Tabs>
      <Dialog open={adding} onOpenChange={(o) => { setAdding(o); if (!o) setAddDirty(false); }} wide title="Add employee" dirty={addDirty}
        description="Code, name, e-mail, department and designation. Everything else is under More details."
        footer={<DialogClose asChild><Button variant="secondary">Close</Button></DialogClose>}>
        <QuickAddPerson onDirtyChange={setAddDirty} />
      </Dialog>
    </div>
  );
}

// ---------------------------------------------------------------- list

const EMP_STATES = [["", "All"], ["active", "Active"], ["pending", "Pending activation"], ["inactive", "Inactive"]] as const;
const EMP_FILTERS = ["q", "account", "department_id", "designation_id", "topic_id"];

export function EmployeeList({ onAdd }: { onAdd?: () => void }) {
  const lp = useListParams();
  const nav = useNavigate();
  const [search, setSearch] = useSearchParam(lp);
  const dept = lp.get("department_id");
  const depts = useDepartments(true);
  const desigs = useDesignations(dept ? Number(dept) : null);
  const filtered = hasFilters(lp, EMP_FILTERS);
  const q = useQuery({
    queryKey: ["employees", lp.query],
    queryFn: () => get<Page<any> & { counts?: Record<string, number> }>(`/employees${qs(lp.query)}`),
    placeholderData: keepPreviousData,
  });
  const clear = () => { setSearch(""); clearFilters(lp, EMP_FILTERS); };

  return (
    <Card>
      <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-100 px-3 pt-2" role="group" aria-label="Account status">
        {EMP_STATES.map(([k, label]) => {
          const on = lp.get("account") === k;
          return (
            <button key={k} type="button" aria-pressed={on} onClick={() => lp.set({ account: k })}
              className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors ${on ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {label}{q.data?.counts && <span className="ml-1.5 tabular-nums text-slate-500">{q.data.counts[k || "all"]}</span>}
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-end gap-3 border-b border-slate-100 px-4 py-3">
        <div className="relative min-w-[14rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <Input className="pl-8" placeholder="Search code, name or e-mail" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search employees" />
        </div>
        <Select className="w-48" aria-label="Department" value={dept} onChange={(e) => lp.set({ department_id: e.target.value, designation_id: "" })}>
          <option value="">All departments</option>
          {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select>
        <Select className="w-48" aria-label="Designation" value={lp.get("designation_id")} onChange={(e) => lp.set({ designation_id: e.target.value })}>
          <option value="">All designations</option>
          {desigs.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select>
        <TopicFilter value={lp.get("topic_id")} onChange={(v) => lp.set({ topic_id: v })} />
        {filtered && <Button variant="ghost" size="sm" onClick={clear}>Clear</Button>}
      </div>
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !q.data?.items?.length ? (
        <EmptyState icon={filtered ? <SearchX /> : <Users />} title={filtered ? "No employees match" : "No employees yet"}
          description={filtered ? "Try clearing the search or filters." : "Add your first employee, or import a spreadsheet."}
          action={filtered ? <Button variant="secondary" onClick={clear}>Clear filters</Button>
            : onAdd ? <Button onClick={onAdd}><UserPlus className="h-4 w-4" /> Add employee</Button> : undefined} />
      ) : (
        <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          <Table>
            <THead>
              <SortTh lp={lp} k="code" defaultSort="name">Employee code</SortTh>
              <SortTh lp={lp} k="name" defaultSort="name">Name</SortTh>
              <SortTh lp={lp} k="email" defaultSort="name">Email</SortTh>
              <SortTh lp={lp} k="department" defaultSort="name">Department</SortTh>
              <SortTh lp={lp} k="designation" defaultSort="name">Designation</SortTh>
              <SortTh lp={lp} k="status" defaultSort="name">Status</SortTh>
            </THead>
            <TBody>
              {q.data.items.map((e: any) => {
                const st = accountState(e);
                return (
                  <tr key={e.id} className="cursor-pointer" onClick={() => nav(`/admin/employees/${e.id}`)}>
                    <Td className="whitespace-nowrap font-mono text-xs">{e.employee_code ?? "—"}</Td>
                    <Td>
                      <div className="flex items-center gap-2.5">
                        <PersonAvatar name={e.full_name} seed={e.id} size="sm" />
                        <Link to={`/admin/employees/${e.id}`} onClick={(ev) => ev.stopPropagation()} className="font-medium text-slate-900 hover:text-accent-700">{e.full_name}</Link>
                      </div>
                    </Td>
                    <Td className="text-xs text-slate-500">{e.email}</Td>
                    <Td>{e.department ?? "—"}</Td>
                    <Td>{e.designation ?? "—"}</Td>
                    <Td><Badge tone={st.tone}>{st.label}</Badge></Td>
                  </tr>
                );
              })}
            </TBody>
          </Table>
        </div>
      )}
      {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="employees" />}
    </Card>
  );
}

// ---------------------------------------------------------------- registrations

const REG_FILTERS = ["q", "status", "department_id", "start", "end"];

function Registrations() {
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const depts = useDepartments(true);
  const status = lp.get("status", "pending");
  const filtered = hasFilters(lp, REG_FILTERS.filter((k) => k !== "status"));
  const q = useQuery({
    queryKey: ["registrations", lp.query],
    queryFn: () => get<Page<any>>(`/registrations${qs({ ...lp.query, status })}`),
    placeholderData: keepPreviousData,
  });
  const [approving, setApproving] = useState<any | null>(null);
  const [rejecting, setRejecting] = useState<any | null>(null);
  return (
    <Card>
      <CardHeader title="Registrations" description="Self-registered people. Approving someone lets them sign in, whether or not they verified their e-mail." />
      <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-5">
        <Field label="Search" className="lg:col-span-2">
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name, e-mail or employee ID" aria-label="Search registrations" />
        </Field>
        <Field label="Status">
          <Select value={status} onChange={(e) => lp.set({ status: e.target.value === "pending" ? "" : e.target.value })}>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="all">All</option>
          </Select>
        </Field>
        <Field label="Requested department">
          <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
            <option value="">Any department</option>
            {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="From"><Input type="date" value={lp.get("start")} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
          <Field label="To"><Input type="date" value={lp.get("end")} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
        </div>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items.length ? (
        <EmptyState icon={filtered ? <SearchX /> : <UserPlus />} title={filtered ? "No registrations match these filters" : status === "pending" ? "No pending registrations" : "No registrations"}
          description={filtered ? "Try clearing a filter." : "New self-registrations will appear here."}
          action={filtered ? <Button variant="secondary" onClick={() => { setSearch(""); clearFilters(lp, REG_FILTERS); }}>Clear filters</Button> : undefined} />
      ) : (
        <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          <Table>
            <THead>
              <SortTh lp={lp} k="name" defaultSort="-created">Applicant</SortTh>
              <Th>Employee ID</Th><Th>Requested department</Th><Th>E-mail verified</Th>
              <SortTh lp={lp} k="status" defaultSort="-created">Status</SortTh>
              <SortTh lp={lp} k="created" defaultSort="-created" defaultDesc>Submitted</SortTh>
              <Th />
            </THead>
            <TBody>
              {q.data.items.map((r) => (
                <tr key={r.id}>
                  <Td><div className="font-medium text-slate-900">{r.full_name}</div><div className="text-xs text-slate-500">{r.email}</div></Td>
                  <Td>{r.employee_code ?? "—"}</Td>
                  <Td>{r.requested_department ?? "—"}</Td>
                  <Td>{r.email_verified ? <Badge tone="green">Verified</Badge> : <Badge tone="amber">Not verified</Badge>}</Td>
                  <Td><StatusBadge status={r.status} /></Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDateTime(r.created_at)}</Td>
                  <Td>
                    {r.status === "pending" && (
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" onClick={() => setApproving(r)}>Approve</Button>
                        <Button size="sm" variant="secondary" onClick={() => setRejecting(r)}>Reject</Button>
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        </div>
      )}
      {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="registrations" />}
      <ApproveDialog req={approving} onClose={() => setApproving(null)} />
      <RejectDialog req={rejecting} onClose={() => setRejecting(null)} />
    </Card>
  );
}

function ApproveDialog({ req, onClose }: { req: any | null; onClose: () => void }) {
  const [dept, setDept] = useState("");
  const [desig, setDesig] = useState("");
  const [mgr, setMgr] = useState("");
  const [note, setNote] = useState("");
  const depts = useDepartments();
  const desigs = useDesignations(dept ? Number(dept) : null);
  const people = useEmployeeOptions();
  useEffect(() => {
    setDept(req?.requested_department_id ? String(req.requested_department_id) : "");
    setDesig(""); setMgr(""); setNote("");
  }, [req]);
  const save = useAction((b: any) => post(`/registrations/${req?.id}/approve`, b), {
    success: "Registration approved", invalidate: [["registrations"], ["employees"], ["employee-options"]], onSuccess: onClose,
  });
  return (
    <Dialog open={!!req} onOpenChange={(o) => !o && onClose()} title={`Approve ${req?.full_name ?? ""}`} description={req?.email}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={save.isPending} onClick={() => save.mutate({
          department_id: dept ? Number(dept) : null, designation_id: desig ? Number(desig) : null, manager_id: mgr ? Number(mgr) : null, note: note.trim() || null,
        })}>Approve</Button></>}>
      <div className="space-y-4">
        {req?.requested_department_name && !req?.requested_department_id && (
          <p className="text-xs text-slate-500">Applicant typed department: <span className="font-medium text-slate-700">{req.requested_department_name}</span></p>
        )}
        <Field label="Department">
          <Select value={dept} onChange={(e) => { setDept(e.target.value); setDesig(""); }}>
            <option value="">Unassigned</option>
            {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Designation">
          <Select value={desig} onChange={(e) => setDesig(e.target.value)}>
            <option value="">Unassigned</option>
            {desigs.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Manager">
          <Select value={mgr} onChange={(e) => setMgr(e.target.value)}>
            <option value="">None</option>
            {people.data?.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Note (optional)"><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}

function RejectDialog({ req, onClose }: { req: any | null; onClose: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setNote(""); setErr(null); }, [req]);
  const save = useAction((b: any) => post(`/registrations/${req?.id}/reject`, b), {
    success: "Registration rejected", invalidate: [["registrations"]], onSuccess: onClose,
  });
  return (
    <Dialog open={!!req} onOpenChange={(o) => !o && onClose()} title={`Reject ${req?.full_name ?? ""}`} description="The account will be marked rejected and cannot sign in."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" loading={save.isPending} onClick={() => {
          if (!note.trim()) return setErr("Add a short reason for the rejection");
          save.mutate({ note: note.trim() });
        }}>Reject registration</Button></>}>
      <Field label="Reason *" error={err ?? undefined}><Textarea value={note} onChange={(e) => setNote(e.target.value)} autoFocus /></Field>
    </Dialog>
  );
}

