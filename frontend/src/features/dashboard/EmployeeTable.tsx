/** Who is doing how: the dashboard's employee table, using the dashboard's filters. A name opens the full profile. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Card, CardHeader, DataPagination, ErrorBox, Table, TableEmpty, TableLoading, TBody, Td, Th, THead } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { cn } from "@/utils";
import { Score, SortTh, TrendBadge, Who } from "@/features/performance-centre/PerformanceCentre";
import { pct, statusOf, type EmployeesOut } from "@/features/performance-centre/centre";
import type { Filters } from "./summary";

const SIZE = 10;

export function EmployeeTable({ filters }: { filters: Filters }) {
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("average");
  const key = JSON.stringify(filters);
  useEffect(() => setPage(1), [key, sort]);
  const params = { ...filters, sort: sort.replace(/^-/, ""), order: sort.startsWith("-") ? "desc" : "asc", page, page_size: SIZE };
  const q = useQuery({ queryKey: ["performance-centre", "dashboard", params], queryFn: () => get<EmployeesOut>(`/performance-centre/employees${qs(params)}`), placeholderData: (p) => p });
  const flags = q.data?.items.some((r) => r.flags != null) ?? false;
  const cols = flags ? 9 : 8;
  const h = (k: string, label: string, cls?: string) => <SortTh k={k} sort={sort} onSort={setSort} className={cls}>{label}</SortTh>;
  return (
    <Card className="overflow-hidden">
      <CardHeader title="Employee performance" description="Lowest average first. Select a name to open the full profile."
        actions={<Link to={`/admin/results/employees${qs(filters)}`} className="inline-flex items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">All details <ArrowRight aria-hidden className="h-3 w-3" /></Link>} />
      {q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : (
        <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")} aria-busy={q.isFetching}>
          <Table>
            <THead>
              {h("name", "Employee", "min-w-[13rem]")}{h("department", "Department")}{h("completed", "Completed", "text-right")}{h("average", "Average marks", "whitespace-nowrap")}
              {h("latest", "Latest score", "whitespace-nowrap text-right")}<Th className="whitespace-nowrap">Skill level</Th><Th>Trend</Th>{flags && <Th>Flags</Th>}<Th>Status</Th>
            </THead>
            <TBody>
              {q.isLoading ? <TableLoading cols={cols} rows={6} /> : !q.data?.items.length ? (
                <TableEmpty colSpan={cols} icon={<Users />} title="No employees match" description="Change or clear the filters to see more people." />
              ) : q.data.items.map((r) => {
                const st = statusOf(r.status);
                return (
                  <tr key={r.id}>
                    <Td><Who p={r} /></Td>
                    <Td className="text-slate-600">{r.department ?? "—"}</Td>
                    <Td className="whitespace-nowrap text-right tabular-nums">{r.completed} <span className="text-slate-500">of {r.total}</span></Td>
                    <Td><Score v={r.average} bar /></Td>
                    <Td className="text-right tabular-nums">{pct(r.latest)}</Td>
                    <Td className="whitespace-nowrap">{r.verified_level == null ? <span className="text-xs text-slate-500">Not verified</span>
                      : <span className="tabular-nums">{r.verified_level} of 5 <span className="text-xs text-slate-500">· {r.verified_skills} skill{r.verified_skills === 1 ? "" : "s"}</span></span>}</Td>
                    <Td className="whitespace-nowrap"><TrendBadge t={r.trend} /></Td>
                    {flags && <Td className="whitespace-nowrap">{!r.flags ? <span className="text-xs text-slate-500">None</span>
                      : <Link className="hover:underline" to={`/admin/security/incidents${qs({ user_id: r.id })}`}>{r.flags_open ? <Badge tone="amber">{r.flags_open} to review</Badge> : <Badge tone="slate">{r.flags} reviewed</Badge>}</Link>}</Td>}
                    <Td className="whitespace-nowrap"><Badge tone={st.tone}>{st.label}</Badge></Td>
                  </tr>
                );
              })}
            </TBody>
          </Table>
          <DataPagination page={page} pageSize={SIZE} total={q.data?.total ?? 0} onPage={setPage} noun="employees" />
        </div>
      )}
    </Card>
  );
}
