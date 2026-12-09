/**
 * Human countdowns: "20 days", "3 hours", "45 minutes", and mm:ss only in the last 10 minutes.
 * Pass the server's `server_now` so the countdown follows the server clock, not the device clock.
 */
import { useEffect, useState } from "react";
import { fmtDateTime } from "@/utils";

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
export const CLOCK_BELOW_MS = 10 * MIN;

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** Remaining time in words; under 10 minutes as m:ss (or "30 seconds" with `seconds: "words"`). */
export function formatCountdown(ms: number, opts: { seconds?: "clock" | "words" } = {}): string {
  const t = Math.max(0, ms);
  if (t >= 2 * DAY) return plural(Math.floor(t / DAY), "day");
  if (t >= DAY) {
    const h = Math.floor((t % DAY) / HOUR);
    return h ? `1 day ${plural(h, "hour")}` : "1 day";
  }
  if (t >= 2 * HOUR) return plural(Math.floor(t / HOUR), "hour");
  if (t >= HOUR) {
    const m = Math.floor((t % HOUR) / MIN);
    return m ? `1 hour ${plural(m, "minute")}` : "1 hour";
  }
  if (t >= CLOCK_BELOW_MS) return plural(Math.floor(t / MIN), "minute");
  const total = Math.floor(t / 1000);
  if (opts.seconds === "words") return total >= 60 ? plural(Math.ceil(total / 60), "minute") : plural(total, "second");
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/** Milliseconds between the device clock and the server clock (server − device). */
export const serverOffset = (serverNow?: string | null) => (serverNow ? Date.parse(serverNow) - Date.now() : 0);

/** Ticking "now" on the server clock. */
export function useServerNow(serverNow?: string | null, everyMs = 1000) {
  const [offset] = useState(() => serverOffset(serverNow));
  const [now, setNow] = useState(() => Date.now() + offset);
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now() + offset), everyMs);
    return () => clearInterval(id);
  }, [offset, everyMs]);
  return now;
}

/**
 * <Countdown to={opens_at} serverNow={server_now} prefix="Opens in" done="Open now" />
 * The exact date and time stay available as the tooltip (and to screen readers).
 */
export function Countdown({ to, serverNow, prefix = "in", done = "now", className, onDone }: {
  to: string; serverNow?: string | null; prefix?: string; done?: string; className?: string;
  /** Called once when the countdown reaches zero while mounted (e.g. refetch the list so its state updates). */
  onDone?: () => void;
}) {
  const now = useServerNow(serverNow);
  const left = Date.parse(to) - now;
  const exact = fmtDateTime(to);
  const reached = left <= 0;
  const [startedBefore] = useState(() => !reached);
  useEffect(() => {
    if (reached && startedBefore) onDone?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reached]);
  return (
    <time dateTime={to} title={exact} className={className}>
      {left <= 0 ? done : <>{prefix} <span className="tabular-nums">{formatCountdown(left)}</span></>}
      <span className="sr-only"> ({exact})</span>
    </time>
  );
}
