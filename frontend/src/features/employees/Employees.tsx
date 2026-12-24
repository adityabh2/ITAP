import { useState } from "react";
import { TopicFilter } from "@/features/expertise/Expertise";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search, SearchX, UserPlus, Users } from "lucide-react";
import {
  Badge, Button, Card, DataPagination, Dialog, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, Table, TBody, Tabs, TabsContent, TabsList, TabsTrigger, Td, THead, DialogClose,
} from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useDesignations } from "@/hooks/useApi";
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
  if (tab === "registrations") return <Navigate to="/admin/onboarding?view=requests" replace />;  // links in older e-mails
  return (
    <div>
      <PageHeader title="Employees" description="Everyone in your organisation. Click a row to open the profile."
        actions={manage && <Button onClick={() => setAdding(true)}><UserPlus className="h-4 w-4" /> Add employee</Button>} />
      <Tabs value={tab} onValueChange={(v) => setParams(v === "employees" ? {} : { tab: v }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="employees">Employees</TabsTrigger>
          {manage && <TabsTrigger value="import">Import</TabsTrigger>}
        </TabsList>
        <TabsContent value="employees"><EmployeeList onAdd={manage ? () => setAdding(true) : undefined} /></TabsContent>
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
