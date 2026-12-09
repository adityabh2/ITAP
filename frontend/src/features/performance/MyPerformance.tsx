import { chartMotion } from "@/styles/tokens";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Area, AreaChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { tooltipStyle } from "@/components/charts";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, StatusBadge, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get } from "@/services/api-client";
import { fmtDate, fmtDateTime, RATING_LABELS } from "@/utils";
import { CHART, monthLabel, RatingBadge } from "@/components/shared/performance";
import { Star } from "lucide-react";

const STATUS_TEXT: Record<string, string> = {
  pending_self: "Self-review due", pending_manager: "With manager", pending_approval: "Awaiting approval", approved: "Approved — not yet published", published: "Published",
};

export default function MyPerformance() {
  const gid = useId().replace(/:/g, "");
  const q = useQuery({ queryKey: ["my-performance"], queryFn: () => get<any[]>("/my/performance") });
  const rows = q.data ?? [];
  const trend = rows.filter((r) => r.final_rating).map((r) => ({ month: monthLabel(r.period_month), rating: r.final_rating, revised: r.revised_rating ?? undefined, key: r.period_month }))
    .sort((a, b) => a.key.localeCompare(b.key));

  return (
    <div>
      <PageHeader title="My performance" description="Your monthly reviews. Ratings become visible once they are approved and published; you can acknowledge or dispute each one." />
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !rows.length ? (
        <Card><EmptyState icon={<Star />} title="No reviews yet" description="When a monthly review cycle opens, your review will appear here." /></Card>
      ) : (
        <div className="space-y-4">
          {trend.length > 1 && (
            <Card>
              <CardHeader title="Published rating trend" description="Final rating per month, on a 1–5 scale" />
              <div className="h-56 p-3" role="img" aria-label="Published rating trend">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trend} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                    <defs>
                      <linearGradient id={`pr${gid}`} x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0" stopColor="#3157e0" stopOpacity={0.28} /><stop offset="1" stopColor="#3157e0" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} strokeDasharray="3 4" stroke={CHART.grid} />
                    <XAxis dataKey="month" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                    <YAxis domain={[1, 5]} ticks={[1, 2, 3, 4, 5]} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                    <Tooltip {...tooltipStyle} cursor={{ stroke: "#3157e0", strokeDasharray: "4 4", strokeOpacity: 0.5 }}
                      formatter={(v: any, n: any) => [`${v} — ${RATING_LABELS[v] ?? ""}`, n === "revised" ? "Revised after dispute" : "Final rating"]} />
                    <Area type="monotone" dataKey="rating" name="rating" stroke="#3157e0" strokeWidth={2.5} fill={`url(#pr${gid})`}
                      dot={{ r: 3, fill: "var(--card-solid)", stroke: "#3157e0", strokeWidth: 2 }} activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--card-solid)" }}
                      animationDuration={1200} {...chartMotion()} />
                    <Line type="monotone" dataKey="revised" name="revised" stroke="#f59e0b" strokeWidth={2} strokeDasharray="4 3" dot={{ r: 3, fill: "var(--card-solid)", stroke: "#f59e0b", strokeWidth: 2 }} connectNulls={false} {...chartMotion()} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}
          <Card>
            <Table>
              <THead><Th>Month</Th><Th>Cycle</Th><Th>Status</Th><Th>Final rating</Th><Th>Revised rating</Th><Th>Acknowledged</Th><Th /></THead>
              <TBody>
                {rows.map((r) => (
                  <tr key={r.review_id}>
                    <Td className="font-medium text-slate-900">{monthLabel(r.period_month)}</Td>
                    <Td>{r.cycle}</Td>
                    <Td>
                      <StatusBadge status={r.status} label={STATUS_TEXT[r.status]} />
                      {r.status === "pending_self" && r.self_review_deadline && <div className="text-[11px] text-slate-500">Due {fmtDate(r.self_review_deadline)}</div>}
                    </Td>
                    <Td>{r.final_rating ? <RatingBadge rating={r.final_rating} label={r.final_rating_label} /> : <span className="text-xs text-slate-400">Not published</span>}</Td>
                    <Td>{r.revised_rating ? <span><RatingBadge rating={r.revised_rating} /> <span className="text-[11px] text-slate-500">dispute upheld</span></span> : <span className="text-slate-400">—</span>}</Td>
                    <Td className="text-xs">{r.acknowledged_at ? fmtDateTime(r.acknowledged_at) : r.status === "published" ? <Badge tone="amber">Pending</Badge> : "—"}</Td>
                    <Td className="text-right">
                      <Link to={`/my/performance/${r.review_id}`} className="text-xs font-medium text-accent-700 hover:underline">
                        {r.status === "pending_self" ? "Write self-review" : "Open"}
                      </Link>
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </Card>
        </div>
      )}
    </div>
  );
}
