/** Monthly review: previous-month comparison, areas requiring development, recommended plan and the summary. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, CardHeader, EmptyState, Table, TBody, Td, Textarea, Th, THead } from "@/components/ui";
import { post, put } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { useAuth } from "@/contexts/AuthContext";
import { cn, fmtDateTime, PROFICIENCY, titleCase } from "@/utils";
import { COMPONENT_LABELS, monthLabel, num } from "@/components/shared/performance";
import { CheckCircle2 } from "lucide-react";

function Change({ change, pct }: { change?: number | null; pct?: number | null }) {
  if (change == null) return <span className="text-slate-400">—</span>;
  const tone = change > 0 ? "text-emerald-700" : change < 0 ? "text-red-700" : "text-slate-600";
  return (
    <span className={cn("tabular-nums font-medium", tone)}>
      {change > 0 ? "+" : ""}{num(change, 1)}
      {pct != null && <span className="ml-1 text-xs font-normal">({pct > 0 ? "+" : ""}{num(pct, 1)}%)</span>}
    </span>
  );
}

export function ComparisonCard({ r }: { r: any }) {
  const c = r.comparison;
  if (!c) return null;
  const label = (k: string) => COMPONENT_LABELS[k] ?? r.component_labels?.[k] ?? titleCase(k);
  return (
    <Card>
      <CardHeader title="Compared with previous month"
        description={c.previous_period
          ? <>Against {monthLabel(c.previous_period)}{!c.consecutive && " (most recent earlier review)"}. Improvement % = change ÷ previous score.</>
          : "No earlier review on record — the comparison starts next month."} />
      <Table>
        <THead><Th>Component</Th><Th className="text-right">Previous</Th><Th className="text-right">This month</Th><Th className="text-right">Change</Th></THead>
        <TBody>
          {c.components.map((x: any) => (
            <tr key={x.component}>
              <Td>{label(x.component)}</Td>
              <Td className="text-right tabular-nums">{x.previous == null ? <span className="text-slate-400">N/A</span> : num(x.previous, 1)}</Td>
              <Td className="text-right tabular-nums">{x.current == null ? <span className="text-slate-400">N/A</span> : num(x.current, 1)}</Td>
              <Td className="text-right"><Change change={x.change} pct={x.improvement_pct} /></Td>
            </tr>
          ))}
          <tr className="bg-slate-50">
            <Td className="font-semibold text-slate-800">Overall score</Td>
            <Td className="text-right tabular-nums font-semibold">{num(c.overall.previous, 2)}</Td>
            <Td className="text-right tabular-nums font-semibold">{num(c.overall.current, 2)}</Td>
            <Td className="text-right"><Change change={c.overall.change} pct={c.overall.improvement_pct} /></Td>
          </tr>
        </TBody>
      </Table>
    </Card>
  );
}

export function DevelopmentAreasCard({ r }: { r: any }) {
  const areas: any[] = r.development_areas ?? [];
  const plan = r.development_plan;
  if (r.is_self && !r.can_review && !areas.length && !plan) return null;
  return (
    <Card>
      <CardHeader title="Areas requiring development"
        description={`Required skills below their level, and weighted components scoring below ${num(r.development_target, 0)} (the “Meets Expectations” threshold).`}
        actions={plan && (
          <Link to={r.can_review ? `/admin/development?status=${plan.status === "recommended" ? "recommended" : ""}` : "/my/insights/development"}
            className="text-sm text-accent-700 hover:underline">
            {plan.status === "recommended" ? "Recommended plan awaiting approval →" : "Development plan →"}
          </Link>
        )} />
      {!areas.length ? <EmptyState icon={<CheckCircle2 />} title="Nothing below target" description="No required skill or weighted component is below target this month." /> : (
        <ul className="divide-y divide-slate-100">
          {areas.map((a, i) => (
            <li key={i} className="flex flex-wrap items-center justify-between gap-2 px-5 py-2.5 text-sm">
              <span className="flex items-center gap-2">
                <Badge tone={a.kind === "skill" ? "blue" : "amber"}>{a.kind === "skill" ? "Skill" : "Component"}</Badge>
                <span className="font-medium text-slate-900">{a.label}</span>
              </span>
              <span className="text-xs text-slate-500">
                {a.kind === "skill"
                  ? `${a.current_level ? PROFICIENCY[a.current_level] : "Unrated"} → ${PROFICIENCY[a.target_level]} (gap ${a.gap})`
                  : `Score ${num(a.score, 0)} · target ${num(a.target, 0)}`}
              </span>
            </li>
          ))}
        </ul>
      )}
      {r.can_review && !plan && ["approved", "published"].includes(r.status) === false && areas.length > 0 && (
        <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">A recommended development plan is drafted automatically when this review is approved.</p>
      )}
    </Card>
  );
}

export function SummaryCard({ r }: { r: any }) {
  const { can } = useAuth();
  const s = r.summary;
  const key = [["perf-review", String(r.id)]];
  const [text, setText] = useState(s?.draft ?? "");
  useEffect(() => setText(s?.text ?? s?.draft ?? ""), [s?.draft, s?.text]);
  const draft = useAction(() => post(`/performance/reviews/${r.id}/summary/draft`), { success: "Draft summary generated", invalidate: key });
  const save = useAction((b: { text: string; approve: boolean }) => put(`/performance/reviews/${r.id}/summary`, b), {
    success: (x: any) => (x.status === "approved" ? "Summary approved" : "Draft saved"), invalidate: key,
  });

  if (!r.can_review) {
    if (!s?.text) return null;
    return (
      <Card>
        <CardHeader title="Monthly summary" description="Written and approved by your manager" />
        <p className="whitespace-pre-wrap px-5 py-4 text-sm text-slate-800">{s.text}</p>
      </Card>
    );
  }
  const status = s?.status ?? "none";
  const locked = !!s?.locked;
  return (
    <Card>
      <CardHeader title="Monthly summary"
        description={<>A draft for you to edit and approve. The employee sees only the approved text, after publication. It never changes the rating.
          {status !== "none" && <> · {s.source === "ai" ? "Drafted with Claude" : s.source === "template" ? "Drafted from the evidence template" : "Written manually"}</>}</>}
        actions={<span className="flex items-center gap-2">
          {status === "approved" ? <Badge tone="green">Approved</Badge> : status === "draft" ? <Badge tone="amber">Draft — not visible to employee</Badge> : <Badge>No summary</Badge>}
          {!locked && <Button size="sm" variant="secondary" loading={draft.isPending} onClick={() => draft.mutate(undefined)}>
            {status === "none" ? "Generate draft" : "Regenerate"}
          </Button>}
        </span>} />
      <div className="space-y-2 p-5">
        {status === "none" && !text ? (
          <p className="text-sm text-slate-500">Generate a draft from this month's evidence{s?.ai_available ? " (Claude is configured)" : ""}, or write one yourself.</p>
        ) : null}
        <Textarea aria-label="Monthly summary" rows={9} value={text} disabled={locked} onChange={(e) => setText(e.target.value)} placeholder="Write the monthly summary…" />
        {s?.approved_at && <p className="text-xs text-slate-500">Approved by {s.approved_by ?? "—"} on {fmtDateTime(s.approved_at)}</p>}
        {!locked && (
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="secondary" disabled={!text.trim()} loading={save.isPending && !save.variables?.approve}
              onClick={() => save.mutate({ text, approve: false })}>Save draft</Button>
            {can("performance.approve") && (
              <Button size="sm" disabled={!text.trim()} loading={save.isPending && !!save.variables?.approve}
                onClick={() => save.mutate({ text, approve: true })}>Approve summary</Button>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
