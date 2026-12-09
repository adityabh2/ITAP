import { useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Calculator, ClipboardList, Info, ListChecks, Star } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid, StatusBadge,
  Table, Tabs, TabsContent, TabsList, TabsTrigger, TBody, Td, Textarea, Th, THead,
} from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { cn, fmtDate, fmtDateTime, titleCase } from "@/utils";
import { COMPONENT_LABELS, monthLabel, num, RatingBadge, SkillMatrixTable } from "@/components/shared/performance";
import { ComparisonCard, DevelopmentAreasCard, SummaryCard } from "@/features/performance/ReviewInsights";
import { ApprovalActions, DisputeSection, ManagerReviewForm, ManagerReviewView, SelfReviewForm, SelfReviewView } from "@/features/performance/ReviewForms";

export default function ReviewDetail() {
  const { id } = useParams();
  const loc = useLocation();
  const isMyRoute = loc.pathname.startsWith("/my/");
  const q = useQuery({ queryKey: ["perf-review", id], queryFn: () => get<any>(`/performance/reviews/${id}`) });
  const [tab, setTab] = useState<string | null>(null);

  if (q.isLoading) return <Loading />;
  if (q.error) return <div><Back isMy={isMyRoute} /><ErrorBox error={q.error} /></div>;
  const r = q.data;
  const published = r.status === "published";
  const selfOnly = r.is_self && !r.can_review;
  const canSelfEdit = r.is_self && r.status === "pending_self" && r.cycle?.self_review_enabled;
  const canManagerEdit = r.can_review && !["approved", "published"].includes(r.status);
  const defaultTab = canSelfEdit ? "self" : canManagerEdit && r.status !== "pending_self" ? "manager" : "breakdown";
  const activeTab = tab ?? defaultTab;

  return (
    <div>
      <Back isMy={isMyRoute} cycleId={r.cycle_id} />
      <PageHeader
        title={selfOnly ? `My review — ${monthLabel(r.cycle?.period_month)}` : `${r.employee ?? "Employee"} — ${monthLabel(r.cycle?.period_month)}`}
        description={<span className="inline-flex flex-wrap items-center gap-2">
          {r.cycle?.name} <StatusBadge status={r.status} />
          {r.reviewer && <span>Reviewer: {r.reviewer}</span>}
          {r.cycle?.self_review_deadline && r.status === "pending_self" && <span>Self-review due {fmtDate(r.cycle.self_review_deadline)}</span>}
        </span>}
        actions={<ApprovalActions r={r} />}
      />

      <StatGrid className="mb-4 grid-cols-1 md:grid-cols-3">
        <StatCard icon={<ClipboardList />} label="Status" value={<span className="text-base">{titleCase(r.status)}</span>}
          hint={r.published_at ? `Published ${fmtDate(r.published_at)}` : r.approved_at ? `Approved ${fmtDate(r.approved_at)}` : undefined} />
        <StatCard icon={<Calculator />} label="Calculated score" value={r.calculated_score != null ? num(r.calculated_score, 2) : (selfOnly && !published ? <span className="text-base text-slate-400">Shown after publication</span> : "N/A")}
          hint={r.calculated_rating ? <RatingBadge rating={r.calculated_rating} label={r.calculated_rating_label} /> : undefined} />
        <StatCard icon={<Star />} label="Final rating"
          value={r.final_rating ? <span className="text-base"><RatingBadge rating={r.final_rating} label={r.final_rating_label} /></span> : <span className="text-base text-slate-400">{selfOnly ? "Not published yet" : "Not approved yet"}</span>}
          hint={r.final_score != null ? `Final score ${num(r.final_score, 2)}` : undefined} />
      </StatGrid>

      {r.is_self && published && <PublishedPanel r={r} />}
      {r.is_self && published && r.summary?.text && <div className="mb-4"><SummaryCard r={r} /></div>}

      <Tabs value={activeTab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="breakdown">Score breakdown</TabsTrigger>
          {(r.comparison || r.can_review || r.summary) && <TabsTrigger value="progress">Progress & summary</TabsTrigger>}
          {(r.cycle?.self_review_enabled || r.self_review) && <TabsTrigger value="self">Self-review</TabsTrigger>}
          {(r.can_review || r.manager_review) && <TabsTrigger value="manager">Manager review</TabsTrigger>}
          <TabsTrigger value="skills">Skills</TabsTrigger>
          <TabsTrigger value="discussion">Discussion{r.disputes?.some((d: any) => d.status === "open") ? " · dispute open" : ""}</TabsTrigger>
          <TabsTrigger value="criteria">Rating criteria</TabsTrigger>
        </TabsList>

        <TabsContent value="breakdown"><Breakdown r={r} /></TabsContent>
        <TabsContent value="progress">
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <div className="space-y-4">
              <ComparisonCard r={r} />
              <DevelopmentAreasCard r={r} />
            </div>
            <SummaryCard r={r} />
          </div>
        </TabsContent>
        <TabsContent value="self">
          {canSelfEdit ? <SelfReviewForm r={r} /> : <SelfReviewView r={r} />}
        </TabsContent>
        <TabsContent value="manager">
          {canManagerEdit ? <ManagerReviewForm r={r} /> : <ManagerReviewView r={r} />}
        </TabsContent>
        <TabsContent value="skills">
          <Card>
            <CardHeader title="Skill matrix" description="Required vs current level, self and manager ratings, and supporting evidence" />
            {!r.skills?.length ? <EmptyState icon={<ListChecks />} title="No skills on record" description="No required skills are configured for this role yet." /> : <SkillMatrixTable rows={r.skills} />}
          </Card>
        </TabsContent>
        <TabsContent value="discussion">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="space-y-4">
              <DisputeSection r={r} />
              <Comments r={r} />
            </div>
            <History r={r} />
          </div>
        </TabsContent>
        <TabsContent value="criteria"><Criteria criteria={r.criteria} /></TabsContent>
      </Tabs>
    </div>
  );
}

function Back({ isMy, cycleId }: { isMy: boolean; cycleId?: number }) {
  const to = isMy ? "/my/insights/performance" : cycleId ? `/admin/performance/cycles/${cycleId}` : "/admin/results/monthly";
  return <Link to={to} className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />{isMy ? "My performance" : "Back to cycle"}</Link>;
}

function PublishedPanel({ r }: { r: any }) {
  const ack = useAction(() => post(`/performance/reviews/${r.id}/acknowledge`), { success: "Review acknowledged", invalidate: [["perf-review", String(r.id)], ["my-performance"]] });
  const upheld = r.disputes?.find((d: any) => d.status === "upheld");
  return (
    <Card className="mb-4">
      <CardHeader title="Your published rating"
        actions={r.acknowledged_at ? <span className="text-xs text-slate-500">Acknowledged {fmtDateTime(r.acknowledged_at)}</span> : (
          <ConfirmButton variant="primary" title="Acknowledge review" confirmLabel="Acknowledge"
            message="Acknowledging confirms you have read the review. It does not mean you agree — you can still raise a dispute."
            onConfirm={() => ack.mutateAsync(undefined)}>Acknowledge</ConfirmButton>
        )} />
      <div className="grid grid-cols-1 gap-5 p-5 md:grid-cols-3">
        <div>
          <div className="text-xs font-medium text-slate-500">Final rating</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">{r.final_rating}<span className="text-base font-normal text-slate-500"> / 5</span></div>
          <div className="text-sm text-slate-700">{r.final_rating_label}</div>
          {upheld && (
            <div className="mt-2 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-xs text-sky-800">
              Revised after dispute: <span className="font-semibold">{upheld.revised_rating}</span> — the original rating above is preserved for the record.
            </div>
          )}
        </div>
        <div className="md:col-span-2 space-y-3">
          <div>
            <div className="text-xs font-medium text-slate-500">Manager feedback</div>
            <p className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">{r.manager_review?.feedback || "—"}</p>
          </div>
          {r.manager_review?.development_recommendations && (
            <div>
              <div className="text-xs font-medium text-slate-500">Development recommendations</div>
              <p className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">{r.manager_review.development_recommendations}</p>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

const DETAIL_LABELS: Record<string, string> = {
  rated_skills: "Rated skills", required_skills: "Required skills", skills_meeting_requirement: "Skills meeting requirement",
  assigned: "Work items in period", verified: "Verified", overdue: "Overdue", completion_pct: "Verified completion %",
  quality_pct: "Quality %", timeliness_pct: "On-time %", goals: "Goals due", unverified: "Not yet verified (self-reported progress used)",
  taken: "Assessments taken", missed: "Missed (counted as 0)", activities: "Development activities", completed: "Completed",
  skill_improvements: "Evidence-backed level improvements",
};

function Breakdown({ r }: { r: any }) {
  const rows: any[] = r.breakdown ?? [];
  const total = rows.reduce((s, x) => s + (x.applicable ? x.contribution ?? 0 : 0), 0);
  const label = (c: string) => COMPONENT_LABELS[c] ?? r.component_labels?.[c] ?? titleCase(c);
  const naCount = rows.filter((x) => !x.applicable).length;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="How the score is calculated"
          description={<>Each component is scored 0–100 from evidence. Components without evidence this month are excluded and the remaining weights re-normalised to 100%.{r.status === "approved" || r.status === "published" ? " Breakdown frozen at approval." : ""}</>} />
        <Table>
          <THead><Th>Component</Th><Th>System score</Th><Th>Manager score</Th><Th>Used score</Th><Th>Weight</Th><Th>Effective weight</Th><Th>Contribution</Th></THead>
          <TBody>
            {rows.map((x) => (
              <tr key={x.component} className={cn(!x.applicable && "bg-slate-50/70")}>
                <Td className="font-medium text-slate-900">{label(x.component)}</Td>
                {x.applicable ? <>
                  <Td className="tabular-nums">{num(x.system_score, 2)}</Td>
                  <Td className="tabular-nums">{x.manager_score != null ? <span className="font-medium text-amber-800">{num(x.manager_score, 2)}</span> : <span className="text-slate-400">—</span>}</Td>
                  <Td className="tabular-nums font-medium">{num(x.used_score, 2)}</Td>
                  <Td className="tabular-nums">{num(x.weight)}%</Td>
                  <Td className="tabular-nums">{num(x.effective_weight, 2)}%</Td>
                  <Td className="tabular-nums font-medium">{num(x.contribution, 2)}</Td>
                </> : <>
                  <Td colSpan={3}><Badge tone="slate">Not applicable — no evidence this month (excluded, not zero)</Badge></Td>
                  <Td className="tabular-nums text-slate-400 line-through">{num(x.weight)}%</Td>
                  <Td className="tabular-nums text-slate-400">0%</Td>
                  <Td className="text-slate-400">—</Td>
                </>}
              </tr>
            ))}
            <tr className="bg-slate-50">
              <Td colSpan={6} className="text-right font-semibold text-slate-700">Total score</Td>
              <Td className="tabular-nums font-semibold text-slate-900">{rows.some((x) => x.applicable) ? num(total, 2) : "N/A"}</Td>
            </tr>
          </TBody>
        </Table>
        {naCount > 0 && (
          <div className="flex gap-2 border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
            <Info className="h-3.5 w-3.5 shrink-0" />{naCount} component(s) had no evidence and were left out of the calculation instead of scoring zero.
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {rows.map((x) => {
          const comp = r.components?.[x.component] ?? {};
          const det = comp.details ?? {};
          const note = r.manager_review?.component_notes?.[x.component];
          return (
            <Card key={x.component} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="text-sm font-semibold text-slate-900">{label(x.component)}</div>
                {comp.applicable ? <Badge tone="teal">System {num(comp.score, 1)}</Badge> : <Badge>N/A</Badge>}
              </div>
              <dl className="mt-2 space-y-1 text-xs">
                {Object.entries(det).filter(([k]) => k !== "formula" && k !== "reason").map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3"><dt className="text-slate-500">{DETAIL_LABELS[k] ?? titleCase(k)}</dt><dd className="tabular-nums text-slate-800">{String(v)}</dd></div>
                ))}
              </dl>
              {det.reason && <p className="mt-2 text-xs text-slate-500">{det.reason} — excluded from the calculation, not counted as zero.</p>}
              {det.formula && <p className="mt-2 text-[11px] text-slate-400">Formula: {det.formula}</p>}
              {note && <p className="mt-2 rounded bg-amber-50 px-2 py-1 text-xs text-amber-800">Manager note: {note}</p>}
            </Card>
          );
        })}
      </div>
    </div>
  );
}

function Comments({ r }: { r: any }) {
  const [body, setBody] = useState("");
  const add = useAction((b: string) => post(`/performance/reviews/${r.id}/comments`, { body: b }), {
    success: "Comment added", invalidate: [["perf-review", String(r.id)]], onSuccess: () => setBody(""),
  });
  return (
    <Card>
      <CardHeader title="Comments" />
      {!r.comments?.length ? <div className="px-5 py-4 text-sm text-slate-400">No comments yet.</div> : (
        <ul className="divide-y divide-slate-100">
          {r.comments.map((c: any) => (
            <li key={c.id} className="px-5 py-3 text-sm">
              <div className="flex justify-between text-xs"><span className="font-medium text-slate-800">{c.author ?? "—"}</span><span className="text-slate-400">{fmtDateTime(c.at)}</span></div>
              <p className="mt-0.5 whitespace-pre-wrap text-slate-700">{c.body}</p>
            </li>
          ))}
        </ul>
      )}
      <div className="space-y-2 border-t border-slate-100 p-4">
        <Textarea aria-label="Comment" value={body} onChange={(e) => setBody(e.target.value)} placeholder="Add a comment…" maxLength={4000} />
        <div className="flex justify-end"><Button size="sm" disabled={!body.trim()} loading={add.isPending} onClick={() => add.mutate(body.trim())}>Post comment</Button></div>
      </div>
    </Card>
  );
}

function History({ r }: { r: any }) {
  const hide = r.is_self && !r.can_review && r.status !== "published";
  const items = hide ? [] : r.history ?? [];
  return (
    <Card>
      <CardHeader title="Rating history" description="Approvals, publication and dispute outcomes. Original ratings are never overwritten." />
      {!items.length ? <div className="px-5 py-4 text-sm text-slate-400">{hide ? "History is shown once the review is published." : "No rating events yet."}</div> : (
        <ol className="divide-y divide-slate-100">
          {items.map((h: any) => (
            <li key={h.id} className="px-5 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={h.event.startsWith("dispute") ? "amber" : h.event === "published" ? "green" : "blue"}>{titleCase(h.event)}</Badge>
                {h.rating && <RatingBadge rating={h.rating} />}
                {h.score != null && <span className="text-xs text-slate-500">score {num(h.score, 2)}</span>}
                <span className="ml-auto text-xs text-slate-400">{fmtDateTime(h.at)}</span>
              </div>
              <div className="mt-0.5 text-xs text-slate-500">{h.actor ?? "System"}</div>
              {h.note && <p className="mt-0.5 whitespace-pre-wrap text-slate-700">{h.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function Criteria({ criteria }: { criteria: any[] }) {
  if (!criteria?.length) return <Card><EmptyState icon={<Star />} title="No rating criteria configured" /></Card>;
  return (
    <Card>
      <CardHeader title="Rating levels" description="What each overall rating means" />
      <ul className="divide-y divide-slate-100">
        {criteria.map((c) => (
          <li key={c.level} className="flex gap-4 px-5 py-3">
            <div className="w-56 shrink-0"><RatingBadge rating={c.level} label={c.label} /></div>
            <p className="text-sm text-slate-700">{c.description}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}
