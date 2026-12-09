import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Button, Card, EmptyState, ErrorBox, Loading, PageHeader, TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { cn, fmtDateTime, fmtTime, getOrgTimezone, localInputToIso } from "@/utils";
import { ModeBadge, ServerClockNote, WEEKDAYS } from "@/components/shared/assessment";
import { LIFECYCLE, LifecycleBadge } from "@/features/assessments/lifecycle";

/** Derived lifecycle from the backend (draft/validation/scheduled/published/active/completed/cancelled/archived). */
type State = string;

function instState(i: any): State {
  return i.lifecycle ?? (i.status === "cancelled" ? "cancelled" : i.open_now ? "active" : "published");
}

const STATE_STYLE: Record<string, string> = {
  validation: "border-amber-300 bg-amber-50 text-amber-800",
  scheduled: "border-dashed border-slate-300 bg-white text-slate-700",
  published: "border-sky-200 bg-sky-50 text-sky-800",
  active: "border-emerald-300 bg-emerald-50 text-emerald-800",
  completed: "border-slate-200 bg-slate-50 text-slate-600",
  archived: "border-slate-200 bg-slate-50 text-slate-500",
  cancelled: "border-slate-200 bg-white text-slate-400 line-through",
};
const LEGEND = ["scheduled", "published", "active", "validation", "completed", "cancelled"];

/** YYYY-MM-DD of an instant in the org time zone. */
function orgDay(iso: string) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: getOrgTimezone(), year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(iso));
}
const pad = (n: number) => String(n).padStart(2, "0");
const dayKey = (y: number, m: number, d: number) => {
  const dt = new Date(Date.UTC(y, m, d));
  return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}`;
};

export default function Calendar() {
  const nav = useNavigate();
  const today = orgDay(new Date().toISOString());
  const [ym, setYm] = useState(() => ({ y: Number(today.slice(0, 4)), m: Number(today.slice(5, 7)) - 1 }));
  const [view, setView] = useState<"month" | "list">("month");
  const [openDay, setOpenDay] = useState<string | null>(null); // day cell expanded to show all its entries

  // Grid: Monday-first weeks covering the month.
  const grid = useMemo(() => {
    const first = new Date(Date.UTC(ym.y, ym.m, 1));
    const lead = (first.getUTCDay() + 6) % 7;
    const daysInMonth = new Date(Date.UTC(ym.y, ym.m + 1, 0)).getUTCDate();
    const cells = Math.ceil((lead + daysInMonth) / 7) * 7;
    return Array.from({ length: cells }, (_, i) => {
      const d = i - lead + 1;
      const key = dayKey(ym.y, ym.m, d);
      return { key, day: Number(key.slice(8)), inMonth: d >= 1 && d <= daysInMonth };
    });
  }, [ym]);

  const start = localInputToIso(`${grid[0].key}T00:00`);
  const end = localInputToIso(`${grid[grid.length - 1].key}T23:59`);
  const q = useQuery({ queryKey: ["instances", "calendar", start, end], queryFn: () => get<any[]>(`/instances${qs({ start, end })}`) });

  // Each session appears on its opening day, and also on its publication day when that is a different day.
  const byDay = useMemo(() => {
    const m = new Map<string, { i: any; kind: "open" | "publish" }[]>();
    const add = (k: string, e: { i: any; kind: "open" | "publish" }) => m.set(k, [...(m.get(k) ?? []), e]);
    for (const i of q.data ?? []) {
      add(orgDay(i.opens_at), { i, kind: "open" });
      if (i.publish_at && i.status !== "cancelled" && orgDay(i.publish_at) !== orgDay(i.opens_at)) add(orgDay(i.publish_at), { i, kind: "publish" });
    }
    return m;
  }, [q.data]);

  const monthLabel = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(ym.y, ym.m, 1)));
  const shift = (n: number) => setYm((p) => { const d = new Date(Date.UTC(p.y, p.m + n, 1)); return { y: d.getUTCFullYear(), m: d.getUTCMonth() }; });
  const inMonth = (q.data ?? []).filter((i) => orgDay(i.opens_at).slice(0, 7) === `${ym.y}-${pad(ym.m + 1)}`);

  return (
    <div>
      <PageHeader title="Assessment calendar" description={<>Sessions generated from schedules, in {getOrgTimezone()}. Click a session to manage it.</>}
        actions={<div className="inline-flex rounded-md bg-slate-100 p-0.5 text-xs font-medium" role="group" aria-label="Calendar view">
          {(["month", "list"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}
              className={cn("rounded-[5px] px-3 py-1 transition-all duration-200", view === v ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>
              {v === "month" ? "Month" : "List"}
            </button>
          ))}
        </div>} />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2">
            <Button size="icon" variant="secondary" aria-label="Previous month" onClick={() => shift(-1)}><ChevronLeft className="h-4 w-4" /></Button>
            <Button size="icon" variant="secondary" aria-label="Next month" onClick={() => shift(1)}><ChevronRight className="h-4 w-4" /></Button>
            <h2 className="ml-2 text-sm font-semibold text-slate-900">{monthLabel}</h2>
            <Button size="sm" variant="ghost" onClick={() => setYm({ y: Number(today.slice(0, 4)), m: Number(today.slice(5, 7)) - 1 })}>Today</Button>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            {LEGEND.map((s) => <LifecycleBadge key={s} state={s} />)}
            <span className="ml-2">P = Proctored · N = Normal · ↑ = publication (employees can see it from then)</span>
          </div>
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : view === "month" ? (
          <div className="overflow-x-auto">
            <div className="grid min-w-[760px] grid-cols-7">
              {WEEKDAYS.map((d) => <div key={d} className="border-b border-slate-100 px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{d}</div>)}
              {grid.map((c) => {
                const items = byDay.get(c.key) ?? [];
                const sessions = items.filter((x) => x.kind !== "publish").length;
                const expanded = openDay === c.key;
                return (
                  <div key={c.key} className={cn("min-h-[110px] border-b border-r border-slate-100 p-1.5 transition-colors", !c.inMonth && "bg-slate-50/60", c.key === today && "bg-accent-50/40")}>
                    <div className={cn("mb-1 text-xs tabular-nums", c.key === today ? "inline-flex h-5 w-5 items-center justify-center rounded-full bg-accent-600 font-semibold text-white" : c.inMonth ? "font-medium text-slate-700" : "text-slate-400")}>{c.day}</div>
                    <div className="space-y-1">
                      {(expanded ? items : items.slice(0, 4)).map(({ i, kind }) => {
                        const st = instState(i);
                        if (kind === "publish") return (
                          <button key={`p${i.id}`} onClick={() => nav(`/admin/instances/${i.id}`)} title={`${i.assessment_name} · publishes ${fmtDateTime(i.publish_at)} · opens ${fmtDateTime(i.opens_at)}`}
                            className="flex w-full items-center gap-1 truncate rounded-md border border-dashed border-accent-200 bg-white px-1.5 py-0.5 text-left text-[11px] text-accent-700 transition hover:-translate-y-px hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
                            <span className="shrink-0 font-bold">↑</span>
                            <span className="shrink-0 tabular-nums">{fmtTime(i.publish_at)}</span>
                            <span className="truncate">{i.assessment_name}</span>
                          </button>
                        );
                        return (
                          <button key={i.id} onClick={() => nav(`/admin/instances/${i.id}`)} title={`${i.assessment_name} · ${LIFECYCLE[st]?.label ?? st} · publishes ${fmtDateTime(i.publish_at)} · ${fmtDateTime(i.opens_at)} – ${fmtDateTime(i.closes_at)}`}
                            className={cn("flex w-full items-center gap-1 truncate rounded-md border px-1.5 py-0.5 text-left text-[11px] transition hover:-translate-y-px hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500", STATE_STYLE[st] ?? STATE_STYLE.published)}>
                            <span className={cn("shrink-0 rounded px-0.5 text-[9px] font-bold", i.mode === "proctored" ? "bg-navy-900 text-white" : "bg-white text-slate-500 ring-1 ring-slate-200")}>{i.mode === "proctored" ? "P" : "N"}</span>
                            <span className="shrink-0 tabular-nums">{fmtTime(i.opens_at)}</span>
                            <span className="truncate">{i.assessment_name}</span>
                          </button>
                        );
                      })}
                      {items.length > 4 && (
                        <button type="button" className="text-[11px] text-accent-700 hover:underline" aria-expanded={expanded}
                          aria-label={expanded ? `Show fewer entries for ${c.key}` : `Show all ${items.length} entries for ${c.key} (${sessions} sessions, ${items.length - sessions} publications)`}
                          onClick={() => setOpenDay(expanded ? null : c.key)}>
                          {expanded ? "Show less" : `+${items.length - 4} more`}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ) : !inMonth.length ? (
          <EmptyState icon={<CalendarDays />} title="No sessions this month" description="Publish an assessment and add a schedule to generate sessions." />
        ) : (
          <Table>
            <THead><Th>Publishes</Th><Th>Opens</Th><Th>Closes</Th><Th>Assessment</Th><Th>Mode</Th><Th>Version</Th><Th>State</Th><Th>Assigned</Th><Th>Completed</Th></THead>
            <TBody>
              {inMonth.map((i) => {
                const st = instState(i);
                return (
                  <tr key={i.id} className="cursor-pointer" onClick={() => nav(`/admin/instances/${i.id}`)}>
                    <Td className="whitespace-nowrap text-slate-600">{fmtDateTime(i.publish_at)}</Td>
                    <Td className="whitespace-nowrap">{fmtDateTime(i.opens_at)}</Td>
                    <Td className="whitespace-nowrap">{fmtDateTime(i.closes_at)}</Td>
                    <Td><Link to={`/admin/instances/${i.id}`} className="font-medium text-slate-900 hover:text-accent-700" onClick={(e) => e.stopPropagation()}>{i.assessment_name}</Link></Td>
                    <Td><ModeBadge mode={i.mode} /></Td>
                    <Td className="figure text-xs">v{i.version}</Td>
                    <Td><LifecycleBadge state={st} /></Td>
                    <Td className="tabular-nums">{i.assigned}</Td>
                    <Td className="tabular-nums">{i.status_counts?.completed ?? 0}</Td>
                  </tr>
                );
              })}
            </TBody>
          </Table>
        )}
        <div className="border-t border-slate-100 px-4 py-2.5"><ServerClockNote /></div>
      </Card>
    </div>
  );
}
