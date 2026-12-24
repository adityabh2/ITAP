/** Shared helpers for the assessment admin pages. */
import { DataPagination } from "@/components/ui/pagination";
import { Search, X } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Badge, Input, Spinner, type Tone } from "@/components/ui";
import { cn, titleCase } from "@/utils";

export const QTYPES: { value: string; label: string }[] = [
  { value: "single", label: "Single choice" },
  { value: "true_false", label: "True / False" },
  { value: "multiple", label: "Multiple select" },
  { value: "scenario", label: "Scenario" },
  { value: "situation", label: "Situation" },
];
export const qtypeLabel = (t?: string | null) => QTYPES.find((x) => x.value === t)?.label ?? titleCase(t);

/** Stored question statuses and the names TALVO shows for them (the stored values are unchanged). */
export const QUESTION_STATUSES: { value: string; label: string }[] = [
  { value: "active", label: "Approved" },
  { value: "draft", label: "Pending review" },
  { value: "rejected", label: "Rejected" },
  { value: "blocked", label: "Deactivated" },
  { value: "archived", label: "Archived" },
  { value: "superseded", label: "Older version" },
];
export const questionStatusLabel = (s?: string | null) => {
  if (!s) return "—";
  const plain = s.replace(/_/g, " ");
  return QUESTION_STATUSES.find((x) => x.value === s)?.label ?? plain.charAt(0).toUpperCase() + plain.slice(1);
};

export const DIFFICULTIES = ["easy", "medium", "hard"] as const;
export const DIFF_TONE: Record<string, Tone> = { easy: "green", medium: "blue", hard: "amber" };

export const KINDS = ["daily", "weekly", "monthly", "technical", "department", "individual", "skill", "onboarding", "training", "custom", "one_time"];

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const WEEKDAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const SUBMIT_REASONS: Record<string, string> = {
  manual: "Submitted by candidate",
  time_expired: "Time expired",
  window_closed: "Window closed",
  violation: "Violation policy",
  admin: "Submitted by admin",
};

export const REVIEW_TYPES: Record<string, string> = {
  proctoring_flag: "Proctoring flag",
  auto_termination: "Auto-termination",
  ai_flag: "AI flag",
  question_dispute: "Question dispute",
  scoring: "Scoring",
};

export const PROCTOR_EVENTS = [
  "tab_switch", "window_blur", "visibility_hidden", "back_navigation", "fullscreen_exit", "page_reload", "page_close",
  "camera_lost", "microphone_lost", "camera_restored", "microphone_restored", "multiple_sessions", "copy_attempt",
  "paste_attempt", "cut_attempt", "right_click", "shortcut_blocked", "text_drag", "face_not_visible", "multiple_faces",
  "camera_obstructed", "face_visibility_changed", "prolonged_absence", "audio_event",
];

/**
 * The tab-switch rule in plain words. It writes the two real settings the server applies: the `tab_switch` steps of the
 * violation policy and `auto_submit` (without which a "submit" step is only a final warning plus human review).
 */
export type TabSwitchRule = "end_now" | "end_third" | "warn_only";
export function tabSwitchRuleOf(sec: { auto_submit?: boolean; policy?: Record<string, string[]> } | null | undefined): TabSwitchRule | "custom" {
  const steps = sec?.policy?.tab_switch ?? [];
  if (sec?.auto_submit && steps[0] === "submit") return "end_now";
  if (sec?.auto_submit && steps.join() === "warn,final_warn,submit") return "end_third";
  if (!sec?.auto_submit) return "warn_only";
  return "custom";
}
export function applyTabSwitchRule<T extends { auto_submit?: boolean; policy?: Record<string, string[]> }>(sec: T, rule: TabSwitchRule): T {
  const policy = { ...(sec.policy ?? {}) };
  if (rule === "end_now") policy.tab_switch = ["submit"];
  else policy.tab_switch = ["warn", "final_warn", "submit"];
  return { ...sec, policy, auto_submit: rule !== "warn_only" };
}

export function TabSwitchRuleField({ sec, onChange }: {
  sec: { auto_submit?: boolean; policy?: Record<string, string[]> } | null | undefined;
  onChange: (next: { auto_submit: boolean; policy: Record<string, string[]> }) => void;
}) {
  const current = tabSwitchRuleOf(sec);
  const opts: { value: TabSwitchRule; title: string; body: string }[] = [
    { value: "end_now", title: "End the exam immediately", body: "The first time the candidate leaves the exam tab, the attempt is submitted with the answers saved so far." },
    { value: "end_third", title: "Warn twice, then end it", body: "1st switch: warning. 2nd: final warning. 3rd: the attempt is submitted." },
    { value: "warn_only", title: "Warn and flag for review", body: "The exam is never ended automatically; switches are recorded and the attempt is flagged for a reviewer." },
  ];
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium text-slate-800">When the candidate switches tab</legend>
      <div role="radiogroup" aria-label="When the candidate switches tab" className="grid grid-cols-1 gap-2 md:grid-cols-3">
        {opts.map((o) => (
          <button key={o.value} type="button" role="radio" aria-checked={current === o.value}
            onClick={() => onChange(applyTabSwitchRule({ auto_submit: sec?.auto_submit, policy: sec?.policy ?? {} }, o.value) as { auto_submit: boolean; policy: Record<string, string[]> })}
            className={cn("rounded-lg border p-3 text-left text-xs transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent-500",
              current === o.value ? "border-accent-500 bg-accent-50" : "border-slate-200 bg-white hover:bg-slate-50")}>
            <span className="block text-sm font-medium text-slate-900">{o.title}</span>
            <span className="mt-0.5 block text-slate-600">{o.body}</span>
          </button>
        ))}
      </div>
      {current === "custom" && <p className="mt-2 text-xs text-slate-500">A custom tab-switch policy is set below; choosing an option here replaces it.</p>}
    </fieldset>
  );
}

export function ModeBadge({ mode }: { mode?: string | null }) {
  return mode === "proctored" ? <Badge tone="navy">Proctored</Badge> : <Badge tone="slate">Normal</Badge>;
}

export function AiFlagNote({ className }: { className?: string }) {
  return (
    <span className={cn("text-[11px] font-medium text-amber-800", className)}>
      AI flag — requires human review, not proof of misconduct
    </span>
  );
}

/** Legacy name for the shared pagination bar. */
export function Pager(props: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  return <DataPagination {...props} />;
}

/**
 * Searchable multi-select for id lists (departments, designations, employees…).
 * Pass `loading` (the query's isLoading) so the list says "Loading…" instead of the empty text while options are
 * still being fetched, and `error` to show why nothing can be chosen.
 */
export function MultiPicker<T extends { id: number }>({ items, value, onChange, getLabel, getSub, placeholder = "Search…", emptyText = "Nothing to choose from", loading = false, error }: {
  items: T[] | undefined; value: number[]; onChange: (v: number[]) => void; getLabel: (t: T) => string; getSub?: (t: T) => ReactNode;
  placeholder?: string; emptyText?: string; loading?: boolean; error?: unknown;
}) {
  const [q, setQ] = useState("");
  const byId = useMemo(() => new Map((items ?? []).map((i) => [i.id, i])), [items]);
  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (items ?? []).filter((i) => !value.includes(i.id) && (!s || getLabel(i).toLowerCase().includes(s))).slice(0, 50);
  }, [items, q, value, getLabel]);
  // Nothing has arrived yet: never claim the list is empty while the request is still in flight.
  const pending = loading && (items ?? []).length === 0;
  const failed = !pending && !!error && (items ?? []).length === 0;
  return (
    <div>
      {value.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {value.map((id) => {
            const it = byId.get(id);
            return (
              <span key={id} className="inline-flex items-center gap-1 rounded bg-accent-50 px-2 py-0.5 text-xs text-accent-700 ring-1 ring-inset ring-accent-100">
                {it ? getLabel(it) : loading ? "…" : `#${id}`}
                <button type="button" aria-label={`Remove ${it ? getLabel(it) : `#${id}`}`} className="text-accent-700/70 hover:text-accent-700" onClick={() => onChange(value.filter((v) => v !== id))}>
                  <X className="h-3 w-3" />
                </button>
              </span>
            );
          })}
        </div>
      )}
      <div className="relative">
        <Search aria-hidden className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
        <Input className="pl-8" placeholder={placeholder} aria-label={placeholder.replace(/…$/, "")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="mt-1 max-h-56 overflow-y-auto rounded-md border border-slate-200" aria-busy={pending || undefined}>
        {pending ? (
          <div className="flex items-center gap-2 px-3 py-2 text-xs text-slate-500" role="status"><Spinner className="h-3.5 w-3.5" /> Loading…</div>
        ) : failed ? (
          <div className="px-3 py-2 text-xs text-red-700" role="alert">Could not load the list. {error instanceof Error ? error.message : ""}</div>
        ) : filtered.length === 0 ? (
          <div className="px-3 py-2 text-xs text-slate-400">{(items ?? []).length === 0 ? emptyText : "No matches"}</div>
        ) : filtered.map((i) => (
          <button type="button" key={i.id} onClick={() => { onChange([...value, i.id]); setQ(""); }}
            className="block w-full px-3 py-1.5 text-left text-sm hover:bg-slate-50">
            <span className="block truncate">{getLabel(i)}</span>
            {getSub && <span className="block truncate text-xs text-slate-500">{getSub(i)}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Small "pill" toggle group. */
export function Chips<V extends string | number>({ options, value, onToggle }: {
  options: { value: V; label: string }[]; value: V[]; onToggle: (v: V) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button type="button" key={String(o.value)} onClick={() => onToggle(o.value)} aria-pressed={on}
            className={cn("rounded-md border px-2.5 py-1 text-xs font-medium",
              on ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50")}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export const toggle = <V,>(arr: V[], v: V) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

/** Parse a list of comma-separated integers. */
export function parseIntList(s: string): number[] | null {
  const parts = s.split(/[,\s]+/).filter(Boolean);
  const nums = parts.map(Number);
  return nums.every((n) => Number.isInteger(n) && n >= 0) ? nums : null;
}

/** "Time stamps come from the server clock" note. */
export function ServerClockNote() {
  return <p className="text-xs text-slate-500">All times are shown in the organization time zone. The server clock is authoritative for windows, deadlines and submissions.</p>;
}

/** Date range helpers (YYYY-MM-DD local inputs → ISO in org TZ). */
export function todayIso(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
