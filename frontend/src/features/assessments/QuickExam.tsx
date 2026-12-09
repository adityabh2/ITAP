/**
 * UpcomingSessions: the next scheduled sessions with one-click "Start now" and "Change date & time".
 * (Exam creation from templates lives in features/assessments/studio.)
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, PlayCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorBox, Loading } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { ModeBadge } from "@/components/shared/assessment";
import { fmtDateTime } from "@/utils";

// ---------------------------------------------------------------- upcoming sessions

type Session = { id: number; assessment_id: number; assessment_name: string; mode: string; opens_at: string; closes_at: string; assigned: number; status: string; open_now: boolean; is_published: boolean };

/** Next scheduled sessions with one-click Start now and a link to change the date & time. */
export function UpcomingSessions() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["upcoming-sessions"], refetchInterval: 60_000,
    queryFn: () => get<{ items: Session[] }>(`/instances${qs({ start: new Date().toISOString(), status: "scheduled", page: 1, page_size: 20 })}`),
  });
  const now = Date.now();
  const items = (q.data?.items ?? []).filter((s) => s.status === "scheduled" && new Date(s.opens_at).getTime() > now).slice(0, 5);
  const start = async (s: Session) => {
    try {
      await post(`/instances/${s.id}/start-now`);
      toast.success(`“${s.assessment_name}” is open now; ${s.assigned} ${s.assigned === 1 ? "person has" : "people have"} been notified`);
      for (const k of ["upcoming-sessions", "instances", "dashboard-kpis"]) qc.invalidateQueries({ queryKey: [k] });
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Card>
      <CardHeader icon={<CalendarClock />} title="Upcoming sessions" description="Start a scheduled exam early, or change its date and time."
        actions={<Link to="/admin/exams/calendar" className="text-xs font-semibold text-accent-700 hover:underline">Calendar</Link>} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !items.length ? (
        <EmptyState icon={<CalendarClock />} title="No upcoming sessions" description="Scheduled exams appear here until they open." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
              <div className="w-12 shrink-0 rounded-lg bg-slate-50 py-1 text-center leading-tight">
                <div className="text-[10px] font-semibold uppercase text-slate-500">{new Date(s.opens_at).toLocaleDateString(undefined, { month: "short" })}</div>
                <div className="figure text-base font-semibold text-slate-900">{new Date(s.opens_at).getDate()}</div>
              </div>
              <div className="min-w-0 flex-1">
                <Link to={`/admin/instances/${s.id}`} className="block truncate text-sm font-medium text-slate-900 hover:text-accent-700">{s.assessment_name}</Link>
                <div className="text-xs text-slate-500">Opens {fmtDateTime(s.opens_at)} · {s.assigned} {s.assigned === 1 ? "person" : "people"} {s.mode === "proctored" && <ModeBadge mode="proctored" />}</div>
              </div>
              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="secondary" asChild><Link to={`/admin/instances/${s.id}`}><CalendarClock className="h-3.5 w-3.5" /> Change date</Link></Button>
                <ConfirmButton size="sm" variant="primary" title={`Start “${s.assessment_name}” now?`} confirmLabel="Start now"
                  message="It opens immediately instead of at the scheduled time, stays open for the same length of time, and everyone assigned is notified now."
                  onConfirm={() => start(s)}><PlayCircle className="h-3.5 w-3.5" /> Start now</ConfirmButton>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
