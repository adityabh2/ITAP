/** Friendly recurrence editor for assessment schedules (maps to backend services/scheduler.py rule format). */
import { Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Button, Dialog, Field, Input, Select } from "@/components/ui";
import { getOrgTimezone } from "@/utils";
import { Chips, WEEKDAYS, WEEKDAYS_LONG, toggle, todayIso } from "@/components/shared/assessment";

export type Rule = {
  once_at?: string; window_minutes?: number; interval_days?: number; interval_weeks?: number; weekdays?: number[];
  month_days?: number[]; nth_weekdays?: { n: number; weekday: number }[]; times?: string[]; start_date?: string;
  end_date?: string | null; excluded_dates?: string[];
  /** Once: local date-time when employees can see the session (<= once_at). Absent = immediately. */
  publish_at?: string | null;
  /** Recurring: publish each session this many minutes before it opens. Absent = as soon as it is generated. */
  publish_lead_minutes?: number | null;
};

export function describePublication(frequency: string, r: Rule): string {
  if (frequency === "once") return r.publish_at ? `published ${r.publish_at.replace("T", " ")}` : "published immediately";
  if (r.publish_lead_minutes != null) return `published ${fmtWindow(r.publish_lead_minutes) === "—" ? "at opening" : `${fmtWindow(r.publish_lead_minutes)} before opening`}`;
  return "published when generated";
}

const NTH = [{ v: 1, l: "First" }, { v: 2, l: "Second" }, { v: 3, l: "Third" }, { v: 4, l: "Fourth" }, { v: -1, l: "Last" }];
const nthLabel = (n: number) => NTH.find((x) => x.v === n)?.l ?? String(n);
const ordinal = (n: number) => (n === -1 ? "last day" : `${n}${["th", "st", "nd", "rd"][(n % 100 > 10 && n % 100 < 14) || n % 10 > 3 ? 0 : n % 10]}`);

export function timezones(): string[] {
  try {
    const f = (Intl as any).supportedValuesOf;
    if (typeof f === "function") return f("timeZone");
  } catch { /* old browser */ }
  return [getOrgTimezone(), "UTC"];
}

export function fmtWindow(min?: number) {
  if (!min) return "—";
  if (min % 1440 === 0) return `${min / 1440} day(s)`;
  if (min % 60 === 0) return `${min / 60} h`;
  return min > 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`;
}

export function describeSchedule(frequency: string, r: Rule): string {
  const times = (r.times ?? []).join(", ") || "10:00";
  const win = `window ${fmtWindow(r.window_minutes)}`;
  let base: string;
  switch (frequency) {
    case "once":
      return `Once at ${r.once_at?.replace("T", " ") ?? "—"} · ${win} · ${describePublication(frequency, r)}`;
    case "daily":
      base = (r.interval_days ?? 1) > 1 ? `Every ${r.interval_days} days` : "Every day";
      break;
    case "custom":
      base = `Every ${r.interval_days ?? 1} day(s)${r.weekdays?.length ? ` on ${r.weekdays.map((d) => WEEKDAYS[d]).join(", ")}` : ""}`;
      break;
    case "weekly":
      base = `${(r.interval_weeks ?? 1) > 1 ? `Every ${r.interval_weeks} weeks` : "Weekly"} on ${(r.weekdays ?? []).map((d) => WEEKDAYS[d]).join(", ") || "—"}`;
      break;
    case "monthly": {
      const parts = [
        ...(r.month_days ?? []).map(ordinal),
        ...(r.nth_weekdays ?? []).map((x) => `${nthLabel(x.n).toLowerCase()} ${WEEKDAYS_LONG[x.weekday]}`),
      ];
      base = `Monthly on the ${parts.join(", ") || "—"}`;
      break;
    }
    default:
      base = frequency;
  }
  const range = `from ${r.start_date ?? "—"}${r.end_date ? ` to ${r.end_date}` : ""}`;
  const ex = r.excluded_dates?.length ? ` · ${r.excluded_dates.length} excluded date(s)` : "";
  return `${base} at ${times} · ${win} · ${range}${ex} · ${describePublication(frequency, r)}`;
}

type Form = {
  frequency: string; once_at: string; window_minutes: string; interval_days: string; interval_weeks: string; weekdays: number[];
  month_days: number[]; nth_weekdays: { n: number; weekday: number }[]; times: string[]; start_date: string; end_date: string;
  excluded_dates: string[]; timezone: string; publish_mode: "now" | "at"; publish_at: string; publish_lead: string;
};

function initForm(s: any | null, defaultTz: string): Form {
  const r: Rule = s?.rule ?? {};
  return {
    frequency: s?.frequency ?? "weekly", once_at: r.once_at ?? "", window_minutes: String(r.window_minutes ?? 60),
    interval_days: String(r.interval_days ?? 1), interval_weeks: String(r.interval_weeks ?? 1), weekdays: r.weekdays ?? [0],
    month_days: r.month_days ?? [], nth_weekdays: r.nth_weekdays ?? [], times: r.times?.length ? r.times : ["10:00"],
    start_date: r.start_date ?? todayIso(), end_date: r.end_date ?? "", excluded_dates: r.excluded_dates ?? [],
    timezone: s?.timezone ?? defaultTz,
    publish_mode: r.publish_at || r.publish_lead_minutes != null ? "at" : "now", publish_at: r.publish_at ?? "",
    publish_lead: r.publish_lead_minutes != null ? String(r.publish_lead_minutes) : "1440",
  };
}

function buildRule(f: Form): Rule {
  const window_minutes = Number(f.window_minutes);
  if (f.frequency === "once") return { once_at: f.once_at, window_minutes, ...(f.publish_mode === "at" && f.publish_at ? { publish_at: f.publish_at } : {}) };
  const r: Rule = {
    window_minutes, times: [...new Set(f.times)].sort(), start_date: f.start_date, end_date: f.end_date || null,
    excluded_dates: [...f.excluded_dates].sort(),
  };
  if (f.publish_mode === "at") r.publish_lead_minutes = Number(f.publish_lead);
  if (f.frequency === "daily") r.interval_days = Number(f.interval_days) || 1;
  if (f.frequency === "custom") {
    r.interval_days = Number(f.interval_days) || 1;
    if (f.weekdays.length) r.weekdays = [...f.weekdays].sort();
  }
  if (f.frequency === "weekly") {
    r.weekdays = [...f.weekdays].sort();
    r.interval_weeks = Number(f.interval_weeks) || 1;
  }
  if (f.frequency === "monthly") {
    r.month_days = [...f.month_days].sort((a, b) => (a === -1 ? 99 : a) - (b === -1 ? 99 : b));
    r.nth_weekdays = f.nth_weekdays;
  }
  return r;
}

function validateForm(f: Form): string | null {
  const wm = Number(f.window_minutes);
  if (!Number.isInteger(wm) || wm < 1 || wm > 60 * 24 * 31) return "Window length must be 1 minute to 31 days";
  if (!f.timezone.trim()) return "Time zone is required";
  if (f.frequency === "once") {
    if (!f.once_at) return "Choose the opening date and time";
    if (f.publish_mode === "at" && !f.publish_at) return "Choose the publication date and time";
    if (f.publish_mode === "at" && f.publish_at > f.once_at) return "Publication must be on or before the opening time";
    return null;
  }
  if (f.publish_mode === "at") {
    const lead = Number(f.publish_lead);
    if (!Number.isInteger(lead) || lead < 0 || lead > 60 * 24 * 60) return "Publish lead must be 0 minutes to 60 days";
  }
  if (!f.start_date) return "Start date is required";
  if (f.end_date && f.end_date < f.start_date) return "End date must be on or after the start date";
  if (!f.times.length || f.times.some((t) => !/^\d{2}:\d{2}$/.test(t))) return "Add at least one valid start time";
  if ((f.frequency === "daily" || f.frequency === "custom") && !(Number(f.interval_days) >= 1)) return "Interval must be at least 1 day";
  if (f.frequency === "weekly" && !f.weekdays.length) return "Choose at least one weekday";
  if (f.frequency === "weekly" && !(Number(f.interval_weeks) >= 1)) return "Interval must be at least 1 week";
  if (f.frequency === "monthly" && !f.month_days.length && !f.nth_weekdays.length) return "Choose month days or an nth weekday";
  return null;
}

export function ScheduleDialog({ open, onOpenChange, schedule, defaultTz, busy, onSave }: {
  open: boolean; onOpenChange: (o: boolean) => void; schedule: any | null; defaultTz: string; busy: boolean;
  onSave: (body: { frequency: string; rule: Rule; timezone: string }) => void;
}) {
  const [f, setF] = useState<Form>(() => initForm(schedule, defaultTz));
  const [err, setErr] = useState<string | null>(null);
  const [exDate, setExDate] = useState("");
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((p) => ({ ...p, [k]: v }));
  const recurring = f.frequency !== "once";
  const tzs = timezones();

  function submit() {
    const e = validateForm(f);
    setErr(e);
    if (!e) onSave({ frequency: f.frequency, rule: buildRule(f), timezone: f.timezone.trim() });
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={schedule ? "Edit schedule" : "New schedule"}
      description={schedule ? "Changes replace future, unstarted sessions only. Sessions already open or completed are kept." : "Sessions are generated from the published version, up to 3 weeks ahead."}
      footer={<>
        <span className="mr-auto self-center text-xs text-slate-500">{describeSchedule(f.frequency, buildRule(f))}</span>
        <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button loading={busy} onClick={submit}>Save schedule</Button>
      </>}>
      <div className="space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Field label="Repeats">
            <Select value={f.frequency} onChange={(e) => set("frequency", e.target.value)}>
              <option value="once">Once</option><option value="daily">Daily</option><option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option><option value="custom">Custom (every N days)</option>
            </Select>
          </Field>
          <Field label="Window length (minutes)" hint={`Each session stays open for ${fmtWindow(Number(f.window_minutes) || 0)}.`}>
            <Input type="number" min={1} value={f.window_minutes} onChange={(e) => set("window_minutes", e.target.value)} />
          </Field>
          <Field label="Time zone" hint="Times below are wall-clock times in this zone.">
            <Input aria-label="Time zone" list="tz-list" value={f.timezone} onChange={(e) => set("timezone", e.target.value)} />
            <datalist id="tz-list">{tzs.map((t) => <option key={t} value={t} />)}</datalist>
          </Field>
        </div>

        {!recurring && (
          <Field label="Opens at" hint={`Local time in ${f.timezone || "the chosen time zone"}.`}>
            <Input type="datetime-local" value={f.once_at} onChange={(e) => set("once_at", e.target.value)} />
          </Field>
        )}

        <div className="rounded-lg border border-slate-200 p-3">
          <div className="label">Publication</div>
          <p className="mb-2 text-xs text-slate-500">Employees cannot see a session, and are not notified about it, before it is published. Publication is always on or before opening.</p>
          <div className="flex flex-wrap items-end gap-4">
            <Select className="w-64" value={f.publish_mode} onChange={(e) => set("publish_mode", e.target.value as Form["publish_mode"])} aria-label="Publication">
              <option value="now">{recurring ? "As soon as each session is generated" : "Immediately"}</option>
              <option value="at">{recurring ? "A set time before each opening" : "At a chosen time"}</option>
            </Select>
            {f.publish_mode === "at" && !recurring && (
              <Field label="Publish at" hint={`Local time in ${f.timezone || "the chosen time zone"}.`}>
                <Input type="datetime-local" value={f.publish_at} onChange={(e) => set("publish_at", e.target.value)} />
              </Field>
            )}
            {f.publish_mode === "at" && recurring && (
              <Field label="Minutes before opening" hint={`= ${fmtWindow(Number(f.publish_lead) || 0)} before each session opens.`}>
                <Input className="w-32" type="number" min={0} value={f.publish_lead} onChange={(e) => set("publish_lead", e.target.value)} />
              </Field>
            )}
          </div>
        </div>

        {(f.frequency === "daily" || f.frequency === "custom") && (
          <Field label="Every N days">
            <Input className="w-32" type="number" min={1} value={f.interval_days} onChange={(e) => set("interval_days", e.target.value)} />
          </Field>
        )}

        {(f.frequency === "weekly" || f.frequency === "custom") && (
          <div className="space-y-3">
            <Field label={f.frequency === "custom" ? "Only on these weekdays (optional)" : "On weekdays"}>
              <Chips options={WEEKDAYS.map((l, i) => ({ value: i, label: l }))} value={f.weekdays}
                onToggle={(d) => set("weekdays", toggle(f.weekdays, d))} />
            </Field>
            {f.frequency === "weekly" && (
              <Field label="Every N weeks">
                <Input className="w-32" type="number" min={1} value={f.interval_weeks} onChange={(e) => set("interval_weeks", e.target.value)} />
              </Field>
            )}
          </div>
        )}

        {f.frequency === "monthly" && (
          <div className="space-y-3">
            <Field label="On days of the month" hint="“Last” always means the last day of each month.">
              <Chips options={[...Array.from({ length: 31 }, (_, i) => ({ value: i + 1, label: String(i + 1) })), { value: -1, label: "Last" }]}
                value={f.month_days} onToggle={(d) => set("month_days", toggle(f.month_days, d))} />
            </Field>
            <div>
              <div className="label">And / or on</div>
              <div className="space-y-2">
                {f.nth_weekdays.map((x, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <Select className="w-32" aria-label={`Occurrence in the month, rule ${i + 1}`} value={x.n} onChange={(e) => set("nth_weekdays", f.nth_weekdays.map((y, j) => j === i ? { ...y, n: Number(e.target.value) } : y))}>
                      {NTH.map((n) => <option key={n.v} value={n.v}>{n.l}</option>)}
                    </Select>
                    <Select className="w-40" aria-label={`Weekday, rule ${i + 1}`} value={x.weekday} onChange={(e) => set("nth_weekdays", f.nth_weekdays.map((y, j) => j === i ? { ...y, weekday: Number(e.target.value) } : y))}>
                      {WEEKDAYS_LONG.map((d, k) => <option key={d} value={k}>{d}</option>)}
                    </Select>
                    <span className="text-xs text-slate-500">of the month</span>
                    <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => set("nth_weekdays", f.nth_weekdays.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
                  </div>
                ))}
                <Button size="sm" variant="secondary" onClick={() => set("nth_weekdays", [...f.nth_weekdays, { n: 1, weekday: 0 }])}><Plus className="h-3.5 w-3.5" /> Add “first Monday”-style rule</Button>
              </div>
            </div>
          </div>
        )}

        {recurring && (
          <>
            <div>
              <div className="label">Window start times</div>
              <div className="flex flex-wrap items-center gap-2">
                {f.times.map((t, i) => (
                  <div key={i} className="flex items-center gap-1">
                    <Input type="time" className="w-32" aria-label={`Start time ${i + 1}`} value={t} onChange={(e) => set("times", f.times.map((x, j) => (j === i ? e.target.value : x)))} />
                    {f.times.length > 1 && <Button size="icon" variant="ghost" aria-label="Remove time" onClick={() => set("times", f.times.filter((_, j) => j !== i))}><X className="h-4 w-4" /></Button>}
                  </div>
                ))}
                <Button size="sm" variant="secondary" onClick={() => set("times", [...f.times, "18:00"])}><Plus className="h-3.5 w-3.5" /> Add window</Button>
              </div>
              <p className="mt-1 text-xs text-slate-500">Each start time creates a separate session on every matching date.</p>
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Start date"><Input type="date" value={f.start_date} onChange={(e) => set("start_date", e.target.value)} /></Field>
              <Field label="End date (optional)"><Input type="date" value={f.end_date} onChange={(e) => set("end_date", e.target.value)} /></Field>
            </div>
            <div>
              <div className="label">Excluded dates (holidays)</div>
              <div className="flex items-center gap-2">
                <Input type="date" className="w-44" aria-label="Date to exclude" value={exDate} onChange={(e) => setExDate(e.target.value)} />
                <Button size="sm" variant="secondary" disabled={!exDate} onClick={() => { if (!f.excluded_dates.includes(exDate)) set("excluded_dates", [...f.excluded_dates, exDate]); setExDate(""); }}>Exclude</Button>
              </div>
              {f.excluded_dates.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {[...f.excluded_dates].sort().map((d) => (
                    <span key={d} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                      {d}<button type="button" aria-label="Remove" onClick={() => set("excluded_dates", f.excluded_dates.filter((x) => x !== d))}><X className="h-3 w-3" /></button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
        {err && <p className="text-sm text-red-600">{err}</p>}
      </div>
    </Dialog>
  );
}
