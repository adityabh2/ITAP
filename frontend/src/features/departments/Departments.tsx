import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Building2, Plus, SearchX } from "lucide-react";
import {
  Badge, Button, Card, ConfirmButton, DataPagination, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatusBadge, Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { DepartmentDialog } from "@/features/departments/DepartmentDialog";

export default function Departments() {
  const { can } = useAuth();
  const manage = can("departments.manage");
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const [editing, setEditing] = useState<any | null>(null);
  const [open, setOpen] = useState(false);
  const q = useQuery({
    queryKey: ["departments", "paged", lp.query],
    queryFn: () => get<Page<any>>(`/departments${qs({ status: "active", ...lp.query })}`),
    placeholderData: keepPreviousData,
  });
  const filtered = hasFilters(lp, ["q", "status"]);
  const rows = q.data?.items ?? [];
  const toggle = useAction(({ id, action }: { id: number; action: string }) => post(`/departments/${id}/${action}`), {
    success: (r: any) => (r.is_active ? "Department activated" : "Department deactivated"), invalidate: [["departments"], ["department"]],
  });

  return (
    <div>
      <PageHeader title="Departments" description="Organizational units, their leadership and the categories used for work and assessments."
        actions={manage && <Button onClick={() => { setEditing(null); setOpen(true); }}><Plus className="h-4 w-4" /> New department</Button>} />
      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Search" className="lg:col-span-2">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by name or code" aria-label="Search departments" />
          </Field>
          <Field label="Status">
            <Select value={lp.get("status", "active")} onChange={(e) => lp.set({ status: e.target.value === "active" ? "" : e.target.value })}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
              <option value="all">All</option>
            </Select>
          </Field>
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !rows.length ? (
          filtered ? (
            <EmptyState icon={<SearchX />} title="No departments match these filters" description="Try clearing a filter."
              action={<Button variant="secondary" onClick={() => { setSearch(""); clearFilters(lp, ["q", "status"]); }}>Clear filters</Button>} />
          ) : (
            <EmptyState icon={<Building2 />} title="No departments yet" description="Create departments to group employees and define competency requirements."
              action={manage && <Button onClick={() => { setEditing(null); setOpen(true); }}>New department</Button>} />
          )
        ) : (
          <Table>
            <THead>
              <SortTh lp={lp} k="name" defaultSort="name">Name</SortTh><Th>Head</Th><Th>Manager</Th>
              <SortTh lp={lp} k="members" defaultSort="name" defaultDesc className="text-right">Members</SortTh><Th>Categories</Th><Th>Status</Th>{manage && <Th />}
            </THead>
            <TBody>
              {rows.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50/60">
                  <Td>
                    <Link to={`/admin/departments/${d.id}`} className="font-medium text-slate-900 hover:text-accent-700">{d.name}</Link>
                    {d.code && <code className="ml-1.5 rounded bg-slate-100 px-1 text-[11px] text-slate-600">{d.code}</code>}
                    {d.parent_name && <div className="text-xs text-slate-500">Under {d.parent_name}</div>}
                    {d.description && <div className="max-w-xs truncate text-xs text-slate-500">{d.description}</div>}
                  </Td>
                  <Td>{d.head_name ?? "—"}</Td>
                  <Td>{d.manager_name ?? "—"}</Td>
                  <Td className="text-right tabular-nums">{d.member_count}</Td>
                  <Td>
                    <div className="flex max-w-xs flex-wrap gap-1">
                      {(d.work_categories ?? []).map((c: string) => <Badge key={`w-${c}`}>{c}</Badge>)}
                      {(d.assessment_categories ?? []).map((c: string) => <Badge key={`a-${c}`} tone="teal">{c}</Badge>)}
                      {!d.work_categories?.length && !d.assessment_categories?.length && <span className="text-slate-400">—</span>}
                    </div>
                  </Td>
                  <Td><StatusBadge status={d.is_active ? "active" : "inactive"} /></Td>
                  {manage && (
                    <Td className="whitespace-nowrap text-right">
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" variant="ghost" onClick={() => { setEditing(d); setOpen(true); }}>Edit</Button>
                        {d.is_active ? (
                          <ConfirmButton title={`Deactivate ${d.name}?`} variant="danger" confirmLabel="Deactivate"
                            message={<>The department will be hidden from pickers. Its {d.member_count} member(s) keep their current placement and history is preserved.</>}
                            onConfirm={() => toggle.mutateAsync({ id: d.id, action: "deactivate" })}>Deactivate</ConfirmButton>
                        ) : (
                          <ConfirmButton title={`Activate ${d.name}?`} confirmLabel="Activate" message="The department will be available again for placements and reports."
                            onConfirm={() => toggle.mutateAsync({ id: d.id, action: "activate" })}>Activate</ConfirmButton>
                        )}
                      </div>
                    </Td>
                  )}
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="departments" />}
      </Card>
      <DepartmentDialog open={open} onOpenChange={setOpen} dept={editing} />
    </div>
  );
}
