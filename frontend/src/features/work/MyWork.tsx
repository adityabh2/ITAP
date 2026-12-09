import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Badge, Card, CardHeader, EmptyState, ErrorBox, Input, Loading, PageHeader, ProgressBar, StatCard, StatGrid, StatusBadge,
  Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { get } from "@/services/api-client";
import { currentMonth, fmtDate } from "@/utils";
import { ACTIVE_WORK, DIFFICULTY, monthLabel, num, PriorityBadge, QualityValue } from "@/components/shared/performance";
import { AlarmClock, BadgeCheck, Ban, CheckCircle2, ClipboardList, Gauge, Hourglass, Star } from "lucide-react";

export default function MyWork() {
  const [month, setMonth] = useState(currentMonth());
  const work = useQuery({ queryKey: ["my-work", "items"], queryFn: () => get<any[]>("/work-items?mine=true") });
  const summary = useQuery({ queryKey: ["my-work", "summary", month], enabled: /^\d{4}-\d{2}$/.test(month), queryFn: () => get<any>(`/work-summary?month=${month}`) });
  const items = work.data ?? [];
  const active = items.filter((w) => ACTIVE_WORK.includes(w.status));
  const awaiting = items.filter((w) => w.status === "awaiting_verification");
  const done = items.filter((w) => ["verified", "completed", "cancelled"].includes(w.status));
  const s = summary.data;

  return (
    <div>
      <PageHeader title="My work" description="Tasks assigned to you. Update progress, add evidence and submit for verification — work counts as done once your manager verifies it." />

      <Card className="mb-4">
        <CardHeader title={`Monthly summary — ${monthLabel(month)}`} description="Completion, timeliness and quality are measured separately"
          actions={<Input type="month" className="w-44" value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Month" />} />
        <div className="p-4">
          {summary.isLoading ? <Loading /> : summary.error ? <ErrorBox error={summary.error} /> : s && (
            <StatGrid className="xl:grid-cols-4">
              <StatCard icon={<ClipboardList />} label="Assigned" value={s.total_assigned} />
              <StatCard icon={<CheckCircle2 />} label="Completed" value={s.completed} />
              <StatCard icon={<Hourglass />} label="Pending" value={s.pending} />
              <StatCard icon={<AlarmClock />} label="Overdue" value={s.overdue} tone={s.overdue ? "bad" : "default"} />
              <StatCard icon={<Ban />} label="Blocked" value={s.blocked} tone={s.blocked ? "bad" : "default"} />
              <StatCard icon={<BadgeCheck />} label="Verified" value={s.verified} tone="good" hint={`${s.on_time_verified} on time`} />
              <StatCard icon={<Star />} label="Avg quality" value={s.average_quality != null ? `${num(s.average_quality, 2)}/5` : "—"} />
              <StatCard icon={<Gauge />} label="Verified share" value={s.target_achievement_pct != null ? `${num(s.target_achievement_pct)}%` : "—"} />
            </StatGrid>
          )}
        </div>
      </Card>

      {work.isLoading ? <Loading /> : work.error ? <ErrorBox error={work.error} /> : !items.length ? (
        <Card><EmptyState icon={<ClipboardList />} title="No tasks assigned to you" description="When your manager assigns work, it will appear here." /></Card>
      ) : (
        <div className="space-y-4">
          <Section title="Active" description="Not started, in progress, blocked or on hold" items={active} empty="No active tasks." />
          <Section title="Awaiting verification" description="Submitted and waiting for your manager" items={awaiting} empty="Nothing awaiting verification." />
          <Section title="Done" description="Verified, completed or cancelled" items={done} empty="No finished tasks yet." />
        </div>
      )}
    </div>
  );
}

function Section({ title, description, items, empty }: { title: string; description: string; items: any[]; empty: string }) {
  return (
    <Card>
      <CardHeader title={<span className="inline-flex items-center gap-2">{title}<span className="figure rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">{items.length}</span></span>} description={description} />
      {!items.length ? <div className="px-5 py-4 text-sm text-slate-400">{empty}</div> : (
        <Table>
          <THead><Th>Task</Th><Th>Priority</Th><Th>Difficulty</Th><Th>Due</Th><Th>Status</Th><Th>Progress</Th><Th>Quality</Th></THead>
          <TBody>
            {items.map((w) => (
              <tr key={w.id}>
                <Td>
                  <Link to={`/my/work/${w.id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{w.title}</Link>
                  <div className="text-[11px] text-slate-500">{[w.project, w.work_category, w.skill].filter(Boolean).join(" · ") || "—"}</div>
                </Td>
                <Td><PriorityBadge priority={w.priority} /></Td>
                <Td className="text-xs">{DIFFICULTY[w.difficulty] ?? w.difficulty}</Td>
                <Td className="whitespace-nowrap">{fmtDate(w.due_date)}{w.overdue && <div><Badge tone="red">Overdue</Badge></div>}</Td>
                <Td><StatusBadge status={w.status} /></Td>
                <Td className="w-32"><div className="flex items-center gap-2"><ProgressBar value={w.progress ?? 0} tone={w.status === "blocked" ? "red" : "accent"} /><span className="figure w-9 text-right text-xs text-slate-500">{w.progress ?? 0}%</span></div></Td>
                <Td><QualityValue value={w.quality_rating} /></Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}
