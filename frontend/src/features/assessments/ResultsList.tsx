/** Examination attempts and results (admin/reviewer list), paginated on the server with filters in the URL. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { Link } from "react-router-dom";
import {
  Badge, Card, DataPagination, EmptyState, ErrorBox, Input, Loading, Select, TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useDepartments } from "@/hooks/useApi";
import { useSearchParam, type useListParams } from "@/hooks/useListParams";
import { fmtDateTime, titleCase } from "@/utils";
import { CheckCircle2, ClipboardCheck, XCircle } from "lucide-react";

type LP = ReturnType<typeof useListParams>;

export function ScoreText({ raw, credited, max, pct }: { raw: number | null; credited: number | null; max: number | null; pct: number | null }) {
  if (raw == null || max == null) return <span className="text-slate-400">—</span>;
  return (
    <span className="tabular-nums">
      {raw < 0 && <span className="text-xs text-slate-500">Raw {raw} · </span>}
      {credited ?? raw} / {max}{pct != null && <span className="text-slate-500"> · {pct}%</span>}
    </span>
  );
}

export default function ResultsList({ lp }: { lp: LP }) {
  const [search, setSearch] = useSearchParam(lp);
  const depts = useDepartments();
  const filters = {
    q: lp.get("q"), department_id: lp.get("department_id"), status: lp.get("status"), passed: lp.get("passed"),
    start: lp.get("start"), end: lp.get("end"), sort: lp.get("sort", "-submitted_at"),
  };
  const res = useQuery({
    queryKey: ["results", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/results${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData,
  });
  return (
    <Card>
      <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-7">
        <Input className="md:col-span-2" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Employee or assessment" aria-label="Search results" />
        <Select value={filters.department_id} onChange={(e) => lp.set({ department_id: e.target.value })} aria-label="Department">
          <option value="">Any department</option>{depts.data?.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select>
        <Select value={filters.passed} onChange={(e) => lp.set({ passed: e.target.value })} aria-label="Outcome">
          <option value="">Any outcome</option><option value="true">Passed</option><option value="false">Not passed</option>
        </Select>
        <Input type="date" value={filters.start} onChange={(e) => lp.set({ start: e.target.value })} aria-label="Submitted from" />
        <Input type="date" value={filters.end} onChange={(e) => lp.set({ end: e.target.value })} aria-label="Submitted until" />
        <Select value={filters.sort} onChange={(e) => lp.set({ sort: e.target.value === "-submitted_at" ? "" : e.target.value })} aria-label="Sort">
          <option value="-submitted_at">Newest first</option><option value="submitted_at">Oldest first</option>
          <option value="employee">Employee (A–Z)</option><option value="assessment">Assessment (A–Z)</option>
          <option value="-percentage">Highest %</option><option value="percentage">Lowest %</option>
        </Select>
      </div>
      {res.isLoading ? <Loading /> : res.error ? <div className="p-4"><ErrorBox error={res.error} /></div> : !res.data?.items.length ? (
        <EmptyState icon={<ClipboardCheck />} title="No results" description="Submitted attempts in your scope appear here." />
      ) : (
        <Table>
          <THead><Th>Employee</Th><Th>Assessment</Th><Th>Submitted</Th><Th>Score</Th><Th>Correct / wrong / blank</Th><Th>Outcome</Th></THead>
          <TBody>
            {res.data.items.map((r) => (
              <tr key={r.attempt_id}>
                <Td>
                  <div className="flex items-center gap-2.5">
                    <PersonAvatar name={r.employee} size="sm" />
                    <Link to={`/admin/attempts/${r.attempt_id}`} className="font-medium text-slate-900 hover:text-accent-700">{r.employee}</Link>
                  </div>
                </Td>
                <Td>{r.assessment}<div className="text-xs text-slate-500">{titleCase(r.kind)} · attempt {r.attempt_number}</div></Td>
                <Td className="whitespace-nowrap text-xs text-slate-500">{fmtDateTime(r.submitted_at)}</Td>
                <Td><ScoreText raw={r.raw_score} credited={r.credited_score} max={r.max_score} pct={r.percentage} /></Td>
                <Td className="figure whitespace-nowrap text-xs">
                  <span className="text-emerald-700">{r.correct_count ?? "—"}</span><span className="text-slate-300"> / </span>
                  <span className="text-red-700">{r.wrong_count ?? "—"}</span><span className="text-slate-300"> / </span>
                  <span className="text-slate-500">{r.unanswered_count ?? "—"}</span>
                </Td>
                <Td>{r.passed == null ? <Badge tone="slate">{titleCase(r.status)}</Badge> : r.passed
                  ? <Badge tone="green" className="gap-1"><CheckCircle2 aria-hidden className="h-3 w-3" />Passed</Badge>
                  : <Badge tone="red" className="gap-1"><XCircle aria-hidden className="h-3 w-3" />Not passed</Badge>}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      <DataPagination {...lp.pager(res.data?.total ?? 0)} noun="results" />
    </Card>
  );
}
