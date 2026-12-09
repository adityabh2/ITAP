import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Card, DataPagination, EmptyState, ErrorBox, Input, Loading, PageHeader, Select } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { REVIEW_TYPES } from "@/components/shared/assessment";
import { ReviewItemsTable } from "@/features/evaluation/ReviewTable";

export default function ReviewQueue() {
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const status = lp.get("status", "open");
  const type = lp.get("item_type");
  const sort = lp.get("sort");
  const filters = { status, item_type: type, q: lp.get("q"), priority: lp.get("priority"), sort };
  const q = useQuery({
    queryKey: ["review-queue", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/review-queue${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData,
  });

  return (
    <div>
      <PageHeader title="Evaluation & AI Review"
        description="Items needing a human decision: proctoring flags, automatic terminations, AI flags, question disputes and scoring reviews. Open an item to review the full attempt evidence." />
      <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        AI flags are automated observations with a confidence score. They <b>require human review and are not proof of misconduct</b>; AI findings never trigger automatic penalties.
      </div>
      <Card>
        <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-5">
          <Input className="md:col-span-2" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Employee or summary" aria-label="Search review items" />
          <Select value={status} onChange={(e) => lp.set({ status: e.target.value === "open" ? "" : e.target.value })} aria-label="Status">
            <option value="open">Open</option><option value="escalated">Escalated</option><option value="resolved">Resolved</option><option value="all">All</option>
          </Select>
          <Select value={type} onChange={(e) => lp.set({ item_type: e.target.value })} aria-label="Type">
            <option value="">All types</option>
            {Object.entries(REVIEW_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value })} aria-label="Sort">
            <option value="">Priority, oldest first</option><option value="-created">Newest first</option><option value="created">Oldest first</option>
          </Select>
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items.length ? (
          <EmptyState title={status === "open" ? "Nothing waiting for review" : "No items"} description="Items are raised automatically by proctoring, AI analysis and employee disputes. Reviewers see only cases assigned to them." />
        ) : <ReviewItemsTable items={q.data.items} />}
        <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="items" />
      </Card>
    </div>
  );
}
