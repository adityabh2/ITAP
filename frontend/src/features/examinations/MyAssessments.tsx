import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowRight, CalendarClock, CalendarDays, Camera, CheckCircle2, ClipboardCheck, Clock, Play, PlayCircle, Repeat, RotateCcw, ShieldCheck, Target, Timer, XCircle,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid, StatusBadge, Tabs, TabsContent, TabsList, TabsTrigger,
} from "@/components/ui";
import { get } from "@/services/api-client";
import { cn, fmtDateTime, titleCase } from "@/utils";
import { Countdown } from "@/components/shared/Countdown";

type Item = {
  assignment_id: number; instance_id: number; name: string; description: string | null; kind: string; mode: "normal" | "proctored";
  opens_at: string; closes_at: string; duration_minutes: number; pass_percentage: number; navigation: string;
  attempts_allowed: number; attempts_used: number; phase: "upcoming" | "open" | "active" | "completed" | "missed" | "cancelled";
  in_progress_attempt?: { attempt_id: number; deadline_at: string; remaining_seconds: number } | null;
  attempts: { id: number; attempt_number: number; status: string; submit_reason: string | null; submitted_at: string | null; percentage: number | null; passed: boolean | null; result_visible: boolean }[];
};

/** Curated hues (see dashboard/KpiBoard): main, deep and soft tint. */
const HUE = {
  indigo: { d: "#2447c4", soft: "rgba(49,87,224,.12)" },
  emerald: { d: "#047857", soft: "rgba(16,185,129,.12)" },
  sky: { d: "#0369a1", soft: "rgba(14,165,233,.12)" },
  violet: { d: "#5b3fe0", soft: "rgba(124,92,240,.12)" },
  amber: { d: "#b45309", soft: "rgba(245,158,11,.14)" },
  rose: { d: "#be123c", soft: "rgba(244,63,94,.12)" },
  slate: { d: "#64748b", soft: "rgba(100,116,139,.12)" },
} as const;
const PHASE_HUE: Record<Item["phase"], { d: string; soft: string }> = {
  open: HUE.emerald, active: HUE.amber, upcoming: HUE.sky, completed: HUE.violet, missed: HUE.rose, cancelled: HUE.slate,
};
const PILL = "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold";

export default function MyAssessments() {
  const q = useQuery({ queryKey: ["my-assessments"], queryFn: () => get<{ server_now: string; items: Item[] }>("/my/assessments"), refetchInterval: 30_000 });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const items = q.data!.items;
  // Soonest first, so the next thing to do is at the top.
  const by = (p: Item["phase"][]) => items.filter((i) => p.includes(i.phase))
    .sort((a, b) => (p.includes("upcoming") || p.includes("open") ? 1 : -1) * (Date.parse(a.opens_at) - Date.parse(b.opens_at)));
  // The server decides the phase: ask again the moment a countdown ends (slightly late so the server has moved on).
  const refetchSoon = () => { setTimeout(() => q.refetch(), 1200); };
  const live = by(["active", "open"]);
  const serverNow = q.data!.server_now;

  const row = (i: Item) => {
    const last = i.attempts[i.attempts.length - 1];
    const h = PHASE_HUE[i.phase];
    const scored = last?.result_visible && last.percentage != null;
    return (
      <div key={i.assignment_id} className="group flex flex-wrap items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-slate-50/70">
        <div className="flex min-w-0 items-start gap-3.5">
          <span aria-hidden className="mt-0.5 grid h-10 w-10 shrink-0 place-items-center rounded-lg transition-transform duration-300 group-hover:scale-105 [&>svg]:h-[18px] [&>svg]:w-[18px]"
            style={{ background: h.soft, color: h.d }}>
            {i.mode === "proctored" ? <ShieldCheck /> : <ClipboardCheck />}
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-slate-900">{i.name}</span>
              <Badge tone={i.mode === "proctored" ? "navy" : "teal"}>{i.mode === "proctored" ? "Proctored" : "Normal"}</Badge>
              <Badge>{titleCase(i.kind)}</Badge>
            </div>
            <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1"><CalendarDays className="h-3.5 w-3.5" />{fmtDateTime(i.opens_at)} – {fmtDateTime(i.closes_at)}</span>
              <span className="inline-flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{i.duration_minutes} min</span>
              <span className="inline-flex items-center gap-1"><Repeat className="h-3.5 w-3.5" />Attempts <span className="figure">{i.attempts_used}/{i.attempts_allowed}</span></span>
              <span className="inline-flex items-center gap-1"><Target className="h-3.5 w-3.5" />Pass mark <span className="figure">{i.pass_percentage}%</span></span>
              {i.mode === "proctored" && <span className="inline-flex items-center gap-1"><Camera className="h-3.5 w-3.5" />Camera & microphone required</span>}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2.5 sm:justify-end">
          {i.phase === "upcoming" && (
            <span className={cn(PILL, "bg-sky-50 text-sky-700")}>
              <Timer className="h-3.5 w-3.5" /><Countdown to={i.opens_at} serverNow={serverNow} prefix="Opens in" done="Opening…" onDone={refetchSoon} />
            </span>
          )}
          {i.phase === "active" && i.in_progress_attempt ? (
            <span className={cn(PILL, "bg-amber-50 text-amber-700")}>
              <Timer className="h-3.5 w-3.5" /><Countdown to={i.in_progress_attempt.deadline_at} serverNow={serverNow} prefix="Your time ends in" done="Time is up" onDone={refetchSoon} />
            </span>
          ) : (i.phase === "open" || i.phase === "active") && (
            <span className={cn(PILL, "bg-emerald-50 text-emerald-700")}>
              <Timer className="h-3.5 w-3.5" /><Countdown to={i.closes_at} serverNow={serverNow} prefix="Closes in" done="Closed" onDone={refetchSoon} />
            </span>
          )}
          {scored && (
            <span className={cn(PILL, "figure", last.passed ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
              {last.passed ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
              {last.percentage!.toFixed(1)}% · {last.passed ? "Passed" : "Not passed"}
            </span>
          )}
          {last && !last.result_visible && i.phase === "completed" && <StatusBadge status={last.status === "submitted" ? "submitted" : "pending"} label={last.status === "submitted" ? "Evaluation pending" : "Awaiting release"} />}
          {i.phase === "missed" && <StatusBadge status="missed" />}
          {i.phase === "cancelled" && <StatusBadge status="cancelled" />}
          {i.phase === "active" && <Button asChild size="sm" variant="accent"><Link to={`/exam/${i.instance_id}`}><RotateCcw className="h-3.5 w-3.5" /> Resume examination</Link></Button>}
          {i.phase === "open" && <Button asChild size="sm"><Link to={`/exam/${i.instance_id}`}><Play className="h-3.5 w-3.5" /> {i.attempts_used ? "Start retake" : "Start"}</Link></Button>}
          {last && i.phase !== "active" && <Button asChild size="sm" variant="secondary"><Link to={`/my/results/${last.id}`}>Details <ArrowRight className="h-3.5 w-3.5" /></Link></Button>}
        </div>
      </div>
    );
  };

  const list = (xs: Item[], empty: string, description?: string) => xs.length
    ? <Card className="divide-y divide-slate-100 overflow-hidden">{xs.map(row)}</Card>
    : <Card><EmptyState icon={<ClipboardCheck />} title={empty} description={description} /></Card>;
  const upcoming = by(["upcoming"]), completed = by(["completed"]), missed = by(["missed"]);

  return (
    <>
      <PageHeader title="My Exams" description="Exams assigned to you. Times are shown in your organization's time zone; the server clock decides when each one opens and closes." />
      <StatGrid className="mb-6">
        <StatCard icon={<PlayCircle />} label="Available now" value={live.length} tone={live.length ? "good" : "default"} />
        <StatCard icon={<CalendarClock />} label="Upcoming" value={upcoming.length} />
        <StatCard icon={<CheckCircle2 />} label="Completed" value={completed.length} />
        <StatCard icon={<AlertTriangle />} label="Missed" value={missed.length} tone={missed.length ? "bad" : "default"} />
      </StatGrid>
      {live.length > 0 && (
        <Card className="mb-6 overflow-hidden border-accent-100">
          <CardHeader title={<span className="inline-flex items-center gap-2"><span aria-hidden className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60 motion-reduce:hidden" /><span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" /></span>Available now</span>}
            description="Once started, the clock runs until your deadline even if you close the page." />
          <div className="divide-y divide-slate-100">{live.map(row)}</div>
        </Card>
      )}
      <Tabs defaultValue="upcoming">
        <TabsList>
          <TabsTrigger value="upcoming">Upcoming ({upcoming.length})</TabsTrigger>
          <TabsTrigger value="weekly">Weekly</TabsTrigger>
          <TabsTrigger value="monthly">Monthly</TabsTrigger>
          <TabsTrigger value="completed">Completed ({completed.length})</TabsTrigger>
          <TabsTrigger value="missed">Missed ({missed.length})</TabsTrigger>
        </TabsList>
        <TabsContent value="upcoming">{list(upcoming, "No upcoming assessments", "New exams appear here as soon as they are scheduled for you.")}</TabsContent>
        <TabsContent value="weekly">{list(items.filter((i) => i.kind === "weekly"), "No weekly assessments")}</TabsContent>
        <TabsContent value="monthly">{list(items.filter((i) => i.kind === "monthly"), "No monthly assessments")}</TabsContent>
        <TabsContent value="completed">{list(completed, "No completed assessments yet")}</TabsContent>
        <TabsContent value="missed">{list(by(["missed", "cancelled"]), "Nothing missed")}</TabsContent>
      </Tabs>
    </>
  );
}
