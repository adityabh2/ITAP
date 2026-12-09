import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowLeft, BadgeCheck, ClipboardCheck, Hourglass, Megaphone, RefreshCw, SearchX, UserCheck, Users } from "lucide-react";
import {
  Card, ConfirmButton, DataPagination, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, PageHeader, Select, StatCard, StatGrid, StatusBadge,
  Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useDepartments } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { fmtDate, titleCase } from "@/utils";
import { monthLabel, num, RatingBadge } from "@/components/shared/performance";

const STATUSES = ["pending_self", "pending_manager", "pending_approval", "approved", "published"];
const STATUS_ICON: Record<string, ReactNode> = {
  pending_self: <UserCheck />, pending_manager: <Users />, pending_approval: <Hourglass />, approved: <BadgeCheck />, published: <Megaphone />,
};

export default function CycleDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const status = lp.get("status");
  const deptId = lp.get("department_id");
  const sort = lp.get("sort", "employee");
  const depts = useDepartments();
  const cycles = useQuery({ queryKey: ["perf-cycles"], queryFn: () => get<any[]>("/performance/cycles") });
  const filters = { status, department_id: deptId, q: lp.get("q"), sort };
  const reviews = useQuery({
    queryKey: ["cycle-reviews", id, filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/performance/cycles/${id}/reviews${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData,
  });
  const cycle = cycles.data?.find((c) => String(c.id) === id);
  const inv = [["cycle-reviews", id], ["perf-cycles"], ["perf-dashboard"]];
  const regen = useAction(() => post<any>(`/performance/cycles/${id}/generate`), {
    success: (r: any) => (r.reviews_created ? `${r.reviews_created} new review(s) generated` : "No new employees in scope"), invalidate: inv,
  });
  const close = useAction(() => post(`/performance/cycles/${id}/close`), { success: "Cycle closed", invalidate: inv });

  const rows = reviews.data?.items ?? [];
  const counts: Record<string, number> = cycle?.status_counts ?? {};
  const filtered = !!(status || deptId || lp.get("q"));

  const canCycles = can("performance.cycles");
  const isClosed = cycle?.status === "closed";

  return (
    <div>
      <Link to="/admin/results/monthly" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />Monthly performance</Link>
      <PageHeader title={cycle?.name ?? `Cycle #${id}`}
        description={cycle ? <span className="inline-flex items-center gap-2">{monthLabel(cycle.period_month)} · {titleCase(cycle.scope)} <StatusBadge status={cycle.status} /></span> : undefined}
        actions={canCycles && !isClosed && <>
          <ConfirmButton size="md" title="Regenerate reviews"
            message="Creates reviews for any active in-scope employees who do not have one yet (e.g. new joiners). Existing reviews are not changed."
            onConfirm={() => regen.mutateAsync(undefined)}><RefreshCw className="h-4 w-4" />Regenerate</ConfirmButton>
          <ConfirmButton size="md" variant="danger" title="Close cycle" confirmLabel="Close cycle"
            message="Closing the cycle stops further regeneration. Reviews already in progress can still be completed."
            onConfirm={() => close.mutateAsync(undefined)}>Close cycle</ConfirmButton>
        </>} />

      {cycle && (
        <Card className="mb-4 p-5">
          <KeyValue items={[
            ["Period", `${fmtDate(cycle.start_date)} – ${fmtDate(cycle.end_date)}`],
            ["Self-review", cycle.self_review_enabled ? `Enabled · deadline ${fmtDate(cycle.self_review_deadline)}` : "Disabled"],
            ["Manager review deadline", fmtDate(cycle.manager_review_deadline)],
            ["Publication date", fmtDate(cycle.publication_date)],
          ]} />
        </Card>
      )}

      <StatGrid className="mb-4 md:grid-cols-5">
        {STATUSES.map((s) => <StatCard key={s} icon={STATUS_ICON[s]} label={titleCase(s)} value={counts[s] ?? 0} />)}
      </StatGrid>

      <Card>
        <div className="flex flex-wrap gap-3 border-b border-slate-100 p-4">
          <Field label="Search employee" className="w-64"><Input value={search} onChange={(e) => setSearch(e.target.value)} /></Field>
          <Field label="Status" className="w-56">
            <Select value={status} onChange={(e) => lp.set({ status: e.target.value })}>
              <option value="">Any</option>
              {STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
            </Select>
          </Field>
          <Field label="Department" className="w-56">
            <Select value={deptId} onChange={(e) => lp.set({ department_id: e.target.value })}>
              <option value="">Any</option>
              {depts.data?.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
          <Field label="Sort by" className="w-56">
            <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "employee" ? "" : e.target.value })}>
              <option value="employee">Employee (A–Z)</option><option value="-score">Highest score</option><option value="score">Lowest score</option>
              <option value="status">Status</option><option value="department">Department</option>
            </Select>
          </Field>
        </div>
        {reviews.isLoading ? <Loading /> : reviews.error ? <div className="p-4"><ErrorBox error={reviews.error} /></div> :
          !rows.length ? <EmptyState icon={filtered ? <SearchX /> : <ClipboardCheck />} title={filtered ? "No reviews match the filters" : "No reviews in this cycle"}
            description={filtered ? undefined : "Use Regenerate to create reviews for in-scope employees."} /> : (
            <Table>
              <THead><Th>Employee</Th><Th>Reviewer</Th><Th>Status</Th><Th>Calculated score</Th><Th>Calculated rating</Th><Th>Final rating</Th><Th /></THead>
              <TBody>
                {rows.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50/60">
                    <Td className="font-medium text-slate-900">{r.employee ?? "—"}</Td>
                    <Td>{r.reviewer ?? <span className="text-amber-700">No reviewer</span>}</Td>
                    <Td><StatusBadge status={r.status} /></Td>
                    <Td className="tabular-nums">{num(r.calculated_score)}</Td>
                    <Td><RatingBadge rating={r.calculated_rating} label={r.calculated_rating_label} /></Td>
                    <Td><RatingBadge rating={r.final_rating} label={r.final_rating_label} /></Td>
                    <Td className="text-right"><Link to={`/admin/performance/reviews/${r.id}`} className="text-xs font-medium text-accent-700 hover:underline">Open review</Link></Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          )}
        <DataPagination {...lp.pager(reviews.data?.total ?? 0)} noun="reviews" />
      </Card>
    </div>
  );
}
