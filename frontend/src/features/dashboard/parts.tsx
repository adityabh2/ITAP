/** Sections of the action dashboards. Data: GET /dashboard/overview. Every row links to the page that resolves it. */
import { AlertTriangle, ArrowRight, CheckCircle2, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Card, CardHeader, EmptyState, TBody, Td, Th, THead, Table, type Tone } from "@/components/ui";
import { Countdown } from "@/components/shared/Countdown";
import { cn, fmtDateTime } from "@/utils";

export type Overview = {
  scope: "organization" | "team"; generated_at: string; employees: number;
  attention: { key: string; severity: "high" | "medium" | "low"; title: string; detail: string | null; count: number; link: string }[];
  sessions: { running: Session[]; upcoming: Session[] } | null;
  allocation_shortages: any[] | null;
  automation: { failing_jobs: any[]; failures_24h: number } | null;
  email: { failed: number; queued_over_15min: number; link: string } | null;
  reviews: Record<string, { count: number; link: string }>;
  people_attention: { user_id: number; name: string; department: string | null; designation: string | null; link: string; reasons: { code: string; text: string }[] }[];
  people_attention_total: number;
  improving: { user_id: number; name: string; department: string | null; link: string; previous_pct: number; recent_pct: number; change: number }[];
  skill_gaps: { skill: string; skill_id: number; employees: number; average_gap: number; link: string }[];
  departments_with_gaps: { department_id: number | null; department: string; employees: number; employees_with_gaps: number; gaps: number; top_skills: { skill: string; employees: number }[]; link: string }[];
};
export type Session = {
  instance_id: number; assessment: string; kind: string; mode: string; opens_at: string; closes_at: string; publish_at: string | null;
  is_published: boolean; paper_mode: string; assigned: number; completed: number; in_progress: number; missing_papers: number; link: string;
};

const SEV: Record<string, { tone: Tone; label: string }> = { high: { tone: "red", label: "Urgent" }, medium: { tone: "amber", label: "Soon" }, low: { tone: "slate", label: "When you can" } };

export const REVIEW_LABELS: Record<string, string> = {
  exam_reviews: "Exam results to review", monthly_reviews: "Monthly reviews to write", ratings_to_approve: "Ratings to approve",
  plans_to_approve: "Development plans to approve", questions_to_approve: "Draft questions to review", modules_to_approve: "Learning modules to approve",
  evaluation_backlog: "Attempts waiting for evaluation",
};

function More({ to, children = "Open" }: { to: string; children?: ReactNode }) {
  return <Link to={to} className="inline-flex items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">{children}<ArrowRight className="h-3 w-3" aria-hidden /></Link>;
}

export function AttentionList({ items, empty = "Nothing needs your attention right now." }: { items: Overview["attention"]; empty?: string }) {
  return (
    <Card>
      <CardHeader title="Needs attention" description="Ordered by urgency. Each item opens the page that fixes it." />
      {!items.length ? (
        <div className="flex items-center gap-2 px-5 py-6 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> {empty}</div>
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((i) => (
            <li key={i.key}>
              <Link to={i.link} className="flex items-start gap-3 px-5 py-3 transition-colors hover:bg-slate-50 focus-visible:bg-slate-50">
                <AlertTriangle className={cn("mt-0.5 h-4 w-4 shrink-0", i.severity === "high" ? "text-red-600" : i.severity === "medium" ? "text-amber-600" : "text-slate-400")} aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-slate-900">{i.title}</span>
                  {i.detail && <span className="block truncate text-xs text-slate-500">{/^\d{4}-\d{2}-\d{2}T/.test(i.detail.replace(/^Opens /, "")) ? `Opens ${fmtDateTime(i.detail.replace(/^Opens /, ""))}` : i.detail}</span>}
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <span className="font-display text-base font-bold tabular-nums text-slate-900">{i.count}</span>
                  <Badge tone={SEV[i.severity].tone}>{SEV[i.severity].label}</Badge>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function SessionsCard({ sessions, title = "Running and upcoming assessments" }: { sessions: NonNullable<Overview["sessions"]>; title?: string }) {
  const rows = [...sessions.running.map((s) => ({ ...s, running: true })), ...sessions.upcoming.map((s) => ({ ...s, running: false }))];
  return (
    <Card>
      <CardHeader title={title} description="Open now, then the next 14 days." actions={<More to="/admin/exams/calendar">Calendar</More>} />
      {!rows.length ? <EmptyState title="No sessions running or in the next 14 days" description="Sessions appear once a published assessment has a schedule." /> : (
        <Table>
          <THead><Th>Assessment</Th><Th>Opens / closes</Th><Th>Visible</Th><Th className="text-right">Assigned</Th><Th className="text-right">Done</Th><Th>Papers</Th><Th><span className="sr-only">Open</span></Th></THead>
          <TBody>
            {rows.map((s) => (
              <tr key={s.instance_id}>
                <Td className="min-w-[12rem]">
                  <div className="font-medium text-slate-900">{s.assessment}</div>
                  <div className="text-xs text-slate-500">{s.mode === "proctored" ? "Proctored" : "Normal"}{s.paper_mode === "unique" ? " · unique papers" : ""}</div>
                </Td>
                <Td className="whitespace-nowrap text-xs">
                  {s.running ? <Badge tone="green">Open now</Badge> : <Countdown to={s.opens_at} prefix="Opens in" done="Opening" />}
                  <div className="mt-0.5 text-slate-500">{fmtDateTime(s.opens_at)} – {fmtDateTime(s.closes_at)}</div>
                </Td>
                <Td className="whitespace-nowrap text-xs">{s.is_published ? "Published" : <>From {fmtDateTime(s.publish_at)}</>}</Td>
                <Td className="text-right tabular-nums">{s.assigned}</Td>
                <Td className="whitespace-nowrap text-right tabular-nums">{s.completed}{s.in_progress ? <span className="text-xs text-slate-500"> +{s.in_progress} taking</span> : ""}</Td>
                <Td>{s.paper_mode !== "unique" ? <span className="text-xs text-slate-400">Shared</span> : s.missing_papers ? <Badge tone="red">{s.missing_papers} missing</Badge> : <Badge tone="green">Allocated</Badge>}</Td>
                <Td className="text-right"><More to={s.link} /></Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}

export function ReviewsCard({ reviews }: { reviews: Overview["reviews"] }) {
  const entries = Object.entries(reviews);
  if (!entries.length) return null;
  return (
    <Card>
      <CardHeader title="Pending reviews and approvals" description="Waiting for you or your team, within your scope." />
      <ul className="divide-y divide-slate-100">
        {entries.map(([k, r]) => (
          <li key={k}>
            <Link to={r.link} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm hover:bg-slate-50">
              <span className="text-slate-700">{REVIEW_LABELS[k] ?? k}</span>
              <span className={cn("font-display text-base font-bold tabular-nums", r.count ? "text-amber-700" : "text-slate-400")}>{r.count}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function PeopleAttentionCard({ items, total, title = "Employees needing attention" }: { items: Overview["people_attention"]; total: number; title?: string }) {
  return (
    <Card>
      <CardHeader title={title} description="Missed or failed assessments, falling scores, overdue learning or large skill gaps (last 30–45 days)." />
      {!items.length ? <EmptyState title="Nobody needs attention" description="No missed or failed assessments, overdue learning or large skill gaps in your scope." /> : (
        <>
          <ul className="divide-y divide-slate-100">
            {items.map((p) => (
              <li key={p.user_id} className="px-5 py-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <Link to={p.link} className="text-sm font-medium text-slate-900 hover:text-accent-700 hover:underline">{p.name}</Link>
                  <span className="text-xs text-slate-500">{[p.designation, p.department].filter(Boolean).join(" · ")}</span>
                </div>
                <ul className="mt-1 space-y-0.5">
                  {p.reasons.map((r) => <li key={r.code} className="text-xs text-slate-600">• {r.text}</li>)}
                </ul>
              </li>
            ))}
          </ul>
          {total > items.length && <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">Showing {items.length} of {total}.</p>}
        </>
      )}
    </Card>
  );
}

export function ImprovingCard({ items }: { items: Overview["improving"] }) {
  return (
    <Card>
      <CardHeader title="Who is improving" description="Average score in the last 45 days against the 90 days before." />
      {!items.length ? <EmptyState title="No clear improvement yet" description="Appears when someone's recent average is at least 5 points higher than before." /> : (
        <ul className="divide-y divide-slate-100">
          {items.map((p) => (
            <li key={p.user_id} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm">
              <span className="min-w-0">
                <Link to={p.link} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{p.name}</Link>
                {p.department && <span className="ml-2 text-xs text-slate-500">{p.department}</span>}
              </span>
              <span className="flex shrink-0 items-center gap-2 text-xs text-slate-500 tabular-nums">
                {Math.round(p.previous_pct)}% → {Math.round(p.recent_pct)}%
                <Badge tone="green"><TrendingUp className="mr-1 inline h-3 w-3" aria-hidden />+{p.change}</Badge>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function SkillGapsCard({ items, title = "Most important skill gaps" }: { items: Overview["skill_gaps"]; title?: string }) {
  return (
    <Card>
      <CardHeader title={title} description="Skills where most people are below the level their role requires." actions={<More to="/admin/learning/skills">Skills</More>} />
      {!items.length ? <EmptyState title="No skill gaps" description="Everyone meets their required levels, or no requirements are set." /> : (
        <Table>
          <THead><Th>Skill</Th><Th className="text-right">People below</Th><Th className="text-right">Average gap</Th></THead>
          <TBody>
            {items.map((g) => (
              <tr key={g.skill}><Td className="font-medium text-slate-800">{g.skill}</Td><Td className="text-right tabular-nums">{g.employees}</Td><Td className="text-right tabular-nums">{g.average_gap} level{g.average_gap === 1 ? "" : "s"}</Td></tr>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}

export function DepartmentGapsCard({ items }: { items: Overview["departments_with_gaps"] }) {
  return (
    <Card>
      <CardHeader title="Departments with skill gaps" description="Share of employees below a required level." actions={<More to="/admin/results/department-intelligence">Compare departments</More>} />
      {!items.length ? <EmptyState title="No department has skill gaps" /> : (
        <Table>
          <THead><Th>Department</Th><Th className="text-right">Below requirement</Th><Th>Main gaps</Th><Th><span className="sr-only">Open</span></Th></THead>
          <TBody>
            {items.map((d) => (
              <tr key={d.department_id ?? "none"}>
                <Td className="font-medium text-slate-800">{d.department}</Td>
                <Td className="whitespace-nowrap text-right tabular-nums">{d.employees_with_gaps} of {d.employees}</Td>
                <Td className="min-w-[12rem] text-xs text-slate-600">{d.top_skills.map((s) => `${s.skill} (${s.employees})`).join(", ")}</Td>
                <Td className="text-right"><More to={d.link} /></Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}
