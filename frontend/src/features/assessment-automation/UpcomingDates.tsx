/** The next six dates of a repeating examination, from the same calculation the server uses to prepare them. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ErrorBox } from "@/components/ui";
import { post } from "@/services/api-client";
import { cn } from "@/utils";
import type { When } from "./model";

export type Occasion = { day: string; opens_at: string; skipped?: boolean; status?: string | null };

export function useUpcoming(w: When | null) {
  return useQuery({ queryKey: ["assessment-automation", "dates", w], enabled: !!w, placeholderData: keepPreviousData, staleTime: 60_000,
    queryFn: () => post<{ timezone: string; upcoming: Occasion[] }>("/assessment-automation/rules/preview", w) });
}

/** Written from the local date itself, so it never moves a day in another time zone. */
export function dayParts(day: string) {
  const d = new Date(`${day}T12:00:00Z`), f = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { ...o, timeZone: "UTC" }).format(d);
  return { weekday: f({ weekday: "short" }), date: f({ day: "numeric" }), month: f({ month: "short" }), full: f({ weekday: "long", day: "numeric", month: "long", year: "numeric" }) };
}

export function DateStrip({ items, onSkip, busy }: { items: Occasion[]; onSkip?: (o: Occasion) => void; busy?: boolean }) {
  return (
    <ol className="date-strip" aria-label="Next dates">{items.map((o, i) => {
      const p = dayParts(o.day), fixed = o.status === "approved" || o.status === "published";
      const body = <><span className="text-xs">{p.weekday}</span><b className="text-xl leading-6 tabular-nums">{p.date}</b><span className="text-xs">{p.month}</span></>;
      return (
        <li key={o.day} style={{ ["--i" as string]: i }}>
          {onSkip && !fixed ? <button type="button" disabled={busy} aria-pressed={!!o.skipped} onClick={() => onSkip(o)} aria-label={o.skipped ? `Take ${p.full} back in` : `Skip ${p.full}`} title={o.skipped ? "Skipped. Click to take it back in" : "Click to skip this date"} className={cn("date-tile", o.skipped && "date-off")}>{body}</button>
            : <span className={cn("date-tile", o.skipped && "date-off")} title={fixed ? "Already published" : undefined}><span className="sr-only">{p.full}</span><span aria-hidden className="contents">{body}</span></span>}
        </li>);
    })}</ol>
  );
}

export function UpcomingDates({ when }: { when: When | null }) {
  const q = useUpcoming(when);
  if (!when) return null;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data) return <div className="h-[86px]" aria-hidden />;
  return <div>{q.data.upcoming.length ? <DateStrip items={q.data.upcoming} /> : <p className="text-sm text-amber-700">No date falls between the first and the last day.</p>}
    <p className="mt-2 text-xs text-slate-500">Each opens at {when.time}, {q.data.timezone} time.{q.data.upcoming.length > 0 && q.data.upcoming.length < 6 ? " Then it ends." : ""}</p></div>;
}
