/** Reviewer dashboard (spec §22): everything waiting for the signed-in reviewer, limited to their scope. */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Select } from "@/components/ui";
import { post } from "@/services/api-client";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, StatCard, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get } from "@/services/api-client";
import { fmtDateTime, titleCase } from "@/utils";
import { monthLabel, num, RatingBadge } from "@/components/shared/performance";
import { reviewableIncidents } from "./incidents";

function Section({ title, description, count, children, empty }: { title: string; description: string; count: number; children: ReactNode; empty: string }) {
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2">{title} <Badge tone={count ? "amber" : "slate"}>{count}</Badge></span>} description={description} />
      {count ? children : <EmptyState title={empty} />}
    </Card>
  );
}

export default function ReviewerDashboard() {
  const q = useQuery({ queryKey: ["dashboard-reviewer"], queryFn: () => get<any>("/dashboard/reviewer"), refetchInterval: 60_000 });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  // Only real incidents wait for a decision; recoveries and logged-only events stay in the attempt timeline.
  // The count is taken from the same filtered list so the tile, the badge and the table always agree.
  const incidents = reviewableIncidents<any>(d.proctoring_incidents);
  const c = { ...d.counts, proctoring_incidents: incidents.length };
  const total = Object.values(c as Record<string, number>).reduce((a, b) => a + b, 0);
  return (
    <div>
      <PageHeader title="Review desk" description="Result reviews, answer-key disputes, question approvals, proctoring incidents and monthly reviews assigned to you or in your scope."
        actions={<Link to="/admin/security/incidents?stage=under_review" className="inline-flex items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">Flagged-activity centre →</Link>} />
      {d.can_assign && <Workload />}
      {total === 0 && (
        <Card className="mb-5">
          <EmptyState title="Nothing assigned to you yet" description="Review cases appear here when they are assigned to you or raised in your scope. This page refreshes every minute." />
        </Card>
      )}
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <StatCard label="Result reviews" value={c.result_reviews} tone={c.result_reviews ? "warn" : "default"} />
        <StatCard label="Answer-key disputes" value={c.answer_key_disputes} tone={c.answer_key_disputes ? "warn" : "default"} />
        <StatCard label="Questions to approve" value={c.question_reviews} />
        <StatCard label="Proctoring incidents" value={c.proctoring_incidents} tone={c.proctoring_incidents ? "warn" : "default"} />
        <StatCard label="Reviews to write" value={c.awaiting_review} />
        <StatCard label="Ratings to approve" value={c.awaiting_approval} tone={c.awaiting_approval ? "warn" : "default"} />
        <StatCard label="Plans to approve" value={c.plans_awaiting_approval} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Section title="Pending result reviews" description="Flagged or auto-terminated attempts and scoring checks" count={c.result_reviews} empty="Nothing to review">
          <Table>
            <THead><Th>Item</Th><Th>Employee</Th><Th>Priority</Th><Th>Raised</Th><Th>Reviewer</Th></THead>
            <TBody>
              {d.result_reviews.map((x: any) => (
                <tr key={x.id}>
                  <Td>
                    {x.attempt_id ? <Link to={`/admin/attempts/${x.attempt_id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{titleCase(x.item_type)}</Link> : titleCase(x.item_type)}
                    <div className="text-[11px] text-slate-500">{x.summary}</div>
                  </Td>
                  <Td>{x.employee ?? "—"}{x.assigned_to_me && <Badge tone="blue" className="ml-1">Assigned to you</Badge>}</Td>
                  <Td><Badge tone={x.priority === "high" ? "red" : "slate"}>{titleCase(x.priority)}</Badge></Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDateTime(x.created_at)}</Td>
                  <Td><AssignReviewer item={x} canAssign={!!d.can_assign} /></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        </Section>

        <Section title="Answer-key disputes" description="Employees reporting a wrong or unclear question" count={c.answer_key_disputes} empty="No open disputes">
          <Table>
            <THead><Th>Question</Th><Th>Raised by</Th><Th>Raised</Th></THead>
            <TBody>
              {d.answer_key_disputes.map((x: any) => (
                <tr key={x.id}>
                  <Td>
                    <span className="font-medium text-slate-900">{x.question ?? `Question #${x.question_id ?? "—"}`}</span>
                    <div className="text-[11px] text-slate-500">{x.summary}</div>
                  </Td>
                  <Td>{x.raised_by ?? "—"}</Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDateTime(x.created_at)}</Td>
                </tr>
              ))}
            </TBody>
          </Table>
        </Section>

        <Section title="Questions awaiting approval" description="Draft questions and questions with open employee flags" count={c.question_reviews} empty="No questions waiting">
          <Table>
            <THead><Th>Question</Th><Th>Why</Th><Th>Difficulty</Th><Th>Created</Th></THead>
            <TBody>
              {d.question_reviews.map((x: any) => (
                <tr key={x.question_id}>
                  <Td><span className="text-slate-900">{x.title}</span>{x.source && <div className="text-[11px] text-slate-500">Source: {titleCase(x.source)}</div>}</Td>
                  <Td>
                    {x.reason === "draft" ? <Badge tone="blue">Draft</Badge> : <Badge tone="amber">Flagged</Badge>}
                    {x.open_flags > 0 && <span className="ml-1 text-xs text-slate-500">{x.open_flags} flag(s)</span>}
                  </Td>
                  <Td className="text-xs">{titleCase(x.difficulty)}</Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDateTime(x.created_at)}</Td>
                </tr>
              ))}
            </TBody>
          </Table>
          <div className="border-t border-slate-100 px-5 py-2 text-xs"><Link to="/admin/questions" className="text-accent-700 hover:underline">Open the question bank →</Link></div>
        </Section>

        <Section title="Proctoring incidents" description="Possible violations awaiting a reviewer decision. Recoveries and logged-only events are in each attempt’s timeline. AI signals are indicators, not proof." count={c.proctoring_incidents} empty="No pending incidents">
          <Table>
            <THead><Th>Employee</Th><Th>Assessment</Th><Th>Event</Th><Th>At</Th></THead>
            <TBody>
              {incidents.map((x: any) => (
                <tr key={x.id}>
                  <Td><Link to={`/admin/attempts/${x.attempt_id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{x.employee ?? "—"}</Link></Td>
                  <Td>{x.assessment ?? "—"}</Td>
                  <Td>
                    {titleCase(x.event_type)}
                    <div className="text-[11px] text-slate-500">{titleCase(x.source)} · {titleCase(x.action_taken)}{x.ai_confidence != null ? ` · confidence ${num(x.ai_confidence * 100, 0)}%` : ""}</div>
                  </Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDateTime(x.at)}</Td>
                </tr>
              ))}
            </TBody>
          </Table>
        </Section>

        <Section title="Monthly reviews awaiting you" description="Manager reviews to write and ratings to approve" count={c.awaiting_review + c.awaiting_approval} empty="No monthly reviews waiting">
          <Table>
            <THead><Th>Employee</Th><Th>Month</Th><Th>Stage</Th><Th>Calculated</Th></THead>
            <TBody>
              {[...d.awaiting_approval, ...d.awaiting_review].map((x: any) => (
                <tr key={x.review_id}>
                  <Td><Link to={`/admin/performance/reviews/${x.review_id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{x.employee}</Link></Td>
                  <Td>{monthLabel(x.period_month)}</Td>
                  <Td>{x.status === "pending_approval" ? <Badge tone="amber">Approve rating</Badge> : <Badge tone="blue">Write review</Badge>}</Td>
                  <Td>{x.calculated_rating ? <RatingBadge rating={x.calculated_rating} /> : <span className="text-slate-400">N/A</span>}</Td>
                </tr>
              ))}
            </TBody>
          </Table>
        </Section>

        <Section title="Development plans awaiting approval" description="Recommended after approved monthly reviews" count={c.plans_awaiting_approval} empty="No plans waiting">
          <ul className="divide-y divide-slate-100">
            {d.plans_awaiting_approval.map((p: any) => (
              <li key={p.id} className="flex justify-between px-5 py-2.5 text-sm">
                <span><span className="font-medium text-slate-900">{p.employee}</span> · {p.title}</span>
                <Link to="/admin/development?status=recommended" className="text-accent-700 hover:underline">Review →</Link>
              </li>
            ))}
          </ul>
        </Section>
      </div>

      <Card className="mt-5">
        <CardHeader title="Recent review history" description="Your latest result-review decisions and monthly rating actions" />
        {!d.history.length ? <EmptyState title="No review activity yet" /> : (
          <ul className="divide-y divide-slate-100">
            {d.history.map((h: any, i: number) => (
              <li key={i} className="flex flex-wrap items-start justify-between gap-2 px-5 py-2.5 text-sm">
                <div>
                  <Badge tone={h.kind === "monthly_review" ? "blue" : "teal"}>{h.kind === "monthly_review" ? "Monthly review" : "Result review"}</Badge>{" "}
                  {h.link ? <Link to={h.link} className="text-slate-900 hover:text-accent-700 hover:underline">{h.title}</Link> : <span>{h.title}</span>}
                  {h.detail && <div className="mt-0.5 text-xs text-slate-500">{h.detail}</div>}
                </div>
                <span className="text-xs text-slate-400">{fmtDateTime(h.at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

/** Organisation-wide reviewers can hand a case to someone (POST /review-queue/{id}/assign); others see the assignee. */
function AssignReviewer({ item, canAssign }: { item: any; canAssign: boolean }) {
  const qc = useQueryClient();
  const people = useQuery({ queryKey: ["employee-options"], enabled: canAssign, staleTime: 60_000,
    queryFn: () => get<{ id: number; full_name: string; email: string }[]>("/employees/options") });
  const [busy, setBusy] = useState(false);
  if (!canAssign) return <span className="text-xs text-slate-500">{item.assigned_to_name ?? (item.assigned_to_me ? "You" : "Unassigned")}</span>;
  return (
    <Select className="h-8 w-44 py-1 text-xs" aria-label={`Assign review of ${item.employee ?? "attempt"}`} disabled={busy}
      value={item.assigned_to ?? ""} onChange={async (e) => {
        setBusy(true);
        try {
          await post(`/review-queue/${item.id}/assign`, { user_id: e.target.value ? Number(e.target.value) : null });
          toast.success(e.target.value ? "Reviewer assigned" : "Assignment removed");
          qc.invalidateQueries({ queryKey: ["dashboard-reviewer"] });
        } catch (err) { toast.error((err as Error).message); } finally { setBusy(false); }
      }}>
      <option value="">Unassigned</option>
      {item.assigned_to && !(people.data ?? []).some((p) => p.id === item.assigned_to) && <option value={item.assigned_to}>{item.assigned_to_name ?? `User #${item.assigned_to}`}</option>}
      {(people.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
    </Select>
  );
}

/** Cases per reviewer (GET /review-queue/workload, organization-wide reviewers only). */
function Workload() {
  const w = useQuery({ queryKey: ["review-workload"], queryFn: () => get<any[]>("/review-queue/workload") });
  if (w.isLoading) return null;
  if (w.error) return <div className="mb-5"><ErrorBox error={w.error} onRetry={() => w.refetch()} /></div>;
  if (!w.data?.length) return null;
  return (
    <Card className="mb-5">
      <CardHeader title="Reviewer workload" description="Open, completed and overdue cases per reviewer. Assign cases from the result reviews list below." />
      <Table>
        <THead><Th>Reviewer</Th><Th className="text-right">Pending</Th><Th className="text-right">Overdue</Th><Th className="text-right">Completed</Th></THead>
        <TBody>
          {w.data.map((r) => (
            <tr key={r.reviewer_id ?? "unassigned"}>
              <Td className="font-medium text-slate-800">{r.unassigned ? "Unassigned" : r.reviewer}</Td>
              <Td className="text-right tabular-nums">{r.pending}</Td>
              <Td className={r.overdue ? "text-right font-semibold tabular-nums text-red-700" : "text-right tabular-nums"}>{r.overdue}</Td>
              <Td className="text-right tabular-nums">{r.completed}</Td>
            </tr>
          ))}
        </TBody>
      </Table>
    </Card>
  );
}
