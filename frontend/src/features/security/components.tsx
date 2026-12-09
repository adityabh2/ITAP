/** Small building blocks shared by the Security screens. IntegrityStatusBadge is exported for reuse elsewhere. */
import { useCallback, useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { Film, ImageOff, Info, ShieldAlert } from "lucide-react";
import {
  Button, Checkbox, Dialog, EmptyState, ErrorBox, Field, Input, Loading, SearchSelect, Select, Spinner,
} from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useEmployeeOptions } from "@/hooks/useApi";
import type { useListParams } from "@/hooks/useListParams";
import { cn, fmtDateTime } from "@/utils";
import { requestEvidenceLink, useAssessmentOptions } from "./api";
import {
  INCIDENT_STATUS_CLS, INCIDENT_STATUS_LABEL, deviceMeta, humanize, integrityMeta, riskBand, severityMeta,
} from "./helpers";
import type { IncidentStatus, TimelineItem } from "./types";

type LP = ReturnType<typeof useListParams>;

const chip = "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset";

export function IntegrityStatusBadge({ status, className }: { status: string | null | undefined; className?: string }) {
  const m = integrityMeta(status);
  return (
    <span className={cn(chip, m.cls, className)} title={m.description || undefined}>
      <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", m.dot)} />{m.label}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  const m = severityMeta(severity);
  return <span className={cn(chip, m.cls)}><span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", m.dot)} />{m.label}</span>;
}

export function IncidentStatusBadge({ status }: { status: string | null | undefined }) {
  const s = (status ?? "pending") as IncidentStatus;
  return <span className={cn(chip, INCIDENT_STATUS_CLS[s] ?? "bg-slate-100 text-slate-700 ring-slate-200")}>{INCIDENT_STATUS_LABEL[s] ?? humanize(s)}</span>;
}

export function DeviceChip({ label, state }: { label: string; state: string | null | undefined }) {
  const m = deviceMeta(state);
  return <span className={cn(chip, "font-medium", m.cls)} title={`${label}: ${m.label}`}><span className="text-slate-500">{label}</span>{m.label}</span>;
}

export function RiskBar({ score, threshold }: { score: number | null | undefined; threshold?: number }) {
  const v = Math.max(0, Math.min(100, Math.round(score ?? 0)));
  const band = riskBand(v, threshold);
  const color = { low: "#10b981", medium: "#f59e0b", high: "#f43f5e" }[band];
  return (
    <div className="flex min-w-[96px] items-center gap-2" title="Risk score routes attempts to review; it is not a verdict">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100" role="meter" aria-valuenow={v} aria-valuemin={0} aria-valuemax={100} aria-label="Risk score">
        <div className="h-full origin-left animate-grow-x rounded-full transition-[width] duration-500" style={{ width: `${Math.max(2, v)}%`, background: color }} />
      </div>
      <span className="figure w-7 text-right text-xs font-semibold text-slate-700">{v}</span>
    </div>
  );
}

/** "Signals, not proof" note shown on the dashboard, policy builder and review screens. */
export function SignalsNote({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <div className={cn("flex items-start gap-2.5 rounded-control border border-slate-200 bg-white px-4 py-3 text-xs leading-relaxed text-slate-600", className)}>
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-500" aria-hidden />
      <span>
        {children ?? <>Flags are signals for human review, not proof of misconduct. Browser and device monitoring cannot detect every method
          (for example a second device out of view), so a clean status is not a guarantee either. Decisions are made by a reviewer.</>}
      </span>
    </div>
  );
}

/** Card section with the house panel look and a staggered entrance. */
export function Panel({ title, subtitle, actions, className, children, i = 0, flush }: {
  title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; className?: string; children: ReactNode; i?: number; flush?: boolean;
}) {
  const style: CSSProperties = { animation: `rise .55s cubic-bezier(.16,1,.3,1) ${i * 0.06}s both` };
  return (
    <section className={cn("card overflow-hidden", !flush && "p-5", className)} style={style}>
      {(title || actions) && (
        <div className={cn("flex flex-wrap items-start justify-between gap-3", flush ? "border-b border-slate-100 px-5 py-4" : "mb-4")}>
          <div>
            {title && <h2 className="text-sm font-semibold text-slate-900">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/** Loading / error / empty wrapper for a query-backed block. */
export function QueryState({ q, empty, isEmpty, children }: {
  q: { isLoading: boolean; error: unknown; refetch: () => unknown }; empty: ReactNode; isEmpty: boolean; children: ReactNode;
}) {
  if (q.isLoading) return <Loading />;
  if (q.error) return <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div>;
  if (isEmpty) return <>{empty}</>;
  return <>{children}</>;
}

// ---------------------------------------------------------------- Filters (URL-backed)

export type FilterKey = "dates" | "department" | "employee" | "assessment" | "severity" | "status";

export function FilterBar({ lp, show, status, extra, defaults, onClear }: {
  lp: LP; show: FilterKey[];
  /** Options for the status select (value, label). */
  status?: { label: string; options: [string, string][]; key?: string };
  extra?: ReactNode;
  /** Values used when the URL has none (shown in the inputs). */
  defaults?: { start?: string; end?: string };
  onClear?: () => void;
}) {
  const { can } = useAuth();
  const depts = useDepartments();
  const emps = useEmployeeOptions();
  const asmts = useAssessmentOptions();
  // The assessment list needs assessments.manage / assessments.results; without them the filter is hidden.
  const canAsmt = can("assessments.manage", "assessments.results");
  const has = (k: FilterKey) => show.includes(k);
  const start = lp.get("start", defaults?.start ?? "");
  const end = lp.get("end", defaults?.end ?? "");
  const statusKey = status?.key ?? "status";
  const keys = ["start", "end", "department_id", "user_id", "assessment_id", "severity", statusKey];
  const active = keys.some((k) => lp.get(k));
  return (
    <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
      {has("dates") && <>
        <Field label="From"><Input type="date" value={start} max={end || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
        <Field label="To"><Input type="date" value={end} min={start || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
      </>}
      {has("department") && (
        <Field label="Department">
          <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
            <option value="">All departments</option>
            {(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
      )}
      {has("employee") && (
        <div>
          <label className="label" htmlFor="sec-filter-employee">Employee</label>
          <SearchSelect id="sec-filter-employee" emptyLabel="All employees" placeholder={emps.isLoading ? "Loading…" : "All employees"}
            options={(emps.data ?? []).map((e) => ({ value: e.id, label: e.full_name, hint: e.email }))}
            value={lp.get("user_id") ? Number(lp.get("user_id")) : null} onChange={(v) => lp.set({ user_id: v ?? "" })} />
        </div>
      )}
      {has("assessment") && canAsmt ? (
        <div>
          <label className="label" htmlFor="sec-filter-assessment">Assessment</label>
          <SearchSelect id="sec-filter-assessment" emptyLabel="All assessments" placeholder={asmts.isLoading ? "Loading…" : "All assessments"}
            options={(asmts.data ?? []).map((a) => ({ value: a.id, label: a.name, hint: a.mode === "proctored" ? "Proctored" : "Normal" }))}
            value={lp.get("assessment_id") ? Number(lp.get("assessment_id")) : null} onChange={(v) => lp.set({ assessment_id: v ?? "" })} />
        </div>
      ) : null}
      {has("severity") && (
        <Field label="Severity">
          <Select value={lp.get("severity")} onChange={(e) => lp.set({ severity: e.target.value })}>
            <option value="">Any severity</option>
            <option value="info">Info</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </Select>
        </Field>
      )}
      {has("status") && status && (
        <Field label={status.label}>
          <Select value={lp.get(statusKey)} onChange={(e) => lp.set({ [statusKey]: e.target.value })}>
            {status.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
        </Field>
      )}
      {extra}
      {active && (
        <div className="flex items-end">
          <Button size="sm" variant="ghost" onClick={() => { lp.set(Object.fromEntries(keys.map((k) => [k, ""]))); onClear?.(); }}>Clear filters</Button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- Timeline

const KIND_DOT: Record<string, string> = { event: "bg-amber-500", attempt: "bg-indigo-500", review: "bg-emerald-500", audit: "bg-slate-400" };

export function Timeline({ items }: { items: TimelineItem[] }) {
  if (!items.length) return <EmptyState title="No timeline entries" description="Nothing has been recorded for this attempt yet." />;
  return (
    <ol className="relative space-y-4 pl-5 before:absolute before:bottom-1 before:left-[5px] before:top-1 before:w-px before:bg-slate-200">
      {items.map((t, i) => (
        <li key={`${t.at}-${i}`} className="relative">
          <span aria-hidden className={cn("absolute -left-5 top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-white",
            t.kind === "event" && t.severity ? severityMeta(t.severity).dot : KIND_DOT[t.kind] ?? "bg-slate-400")} />
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-slate-900">{t.label || humanize(t.type)}</span>
            {t.kind === "event" && t.severity && <SeverityBadge severity={t.severity} />}
            {t.action_taken && !["none", "log", "logged"].includes(t.action_taken) && (
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">{humanize(t.action_taken)}</span>
            )}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            <span className="figure">{fmtDateTime(t.at, { timeStyle: "medium" })}</span> · {humanize(t.kind)}
          </div>
          <DetailLine detail={t.detail} />
        </li>
      ))}
    </ol>
  );
}

function DetailLine({ detail }: { detail: unknown }) {
  if (detail == null || detail === "") return null;
  if (typeof detail !== "object") return <p className="mt-0.5 text-xs text-slate-600">{String(detail)}</p>;
  const entries = Object.entries(detail as Record<string, unknown>).filter(([, v]) => v != null && v !== "");
  if (!entries.length) return null;
  return (
    <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-500">
      {entries.map(([k, v]) => <span key={k}><span className="text-slate-400">{humanize(k)}:</span> {typeof v === "object" ? JSON.stringify(v) : String(v)}</span>)}
    </div>
  );
}

// ---------------------------------------------------------------- Evidence (signed links only)

/**
 * Opens a piece of evidence. The bytes are only ever loaded from the short-lived signed URL the server issues (and
 * audits) on request; nothing is prefetched or cached.
 */
export function EvidenceViewerDialog({ item, onClose }: {
  item: { kind: "snapshot" | "recording"; id: number; captured_at?: string | null; title?: string } | null; onClose: () => void;
}) {
  const [s, setS] = useState<{ url?: string; expires?: string; error?: string; loading: boolean }>({ loading: true });
  const [failed, setFailed] = useState(false);
  const kind = item?.kind;
  const id = item?.id;
  const load = useCallback(async (alive: { v: boolean } = { v: true }) => {
    if (!kind || !id) return;
    setFailed(false);
    setS({ loading: true });
    try {
      const r = await requestEvidenceLink(kind, id);
      if (alive.v) setS({ url: r.url, expires: r.expires_at, loading: false });
    } catch (e) {
      if (alive.v) setS({ error: (e as Error).message, loading: false });
    }
  }, [kind, id]);
  // One link per opened item; closing the dialog drops it.
  useEffect(() => {
    const alive = { v: true };
    void load(alive);
    return () => { alive.v = false; };
  }, [load]);
  return (
    <Dialog open={!!item} onOpenChange={(o) => { if (!o) { setS({ loading: true }); onClose(); } }} wide
      title={item?.title ?? (item?.kind === "recording" ? "Recording" : "Snapshot")}
      description={item?.captured_at ? `Captured ${fmtDateTime(item.captured_at, { timeStyle: "medium" })}. Opening evidence is recorded in the audit log.` : "Opening evidence is recorded in the audit log."}>
      <div className="flex min-h-[240px] items-center justify-center overflow-hidden rounded-md bg-slate-900/95">
        {s.loading ? <Spinner className="h-6 w-6 text-slate-300" /> : s.error ? (
          <div className="px-6 text-center text-sm text-rose-200"><ShieldAlert className="mx-auto mb-2 h-5 w-5" />{s.error}</div>
        ) : failed ? (
          <div className="px-6 text-center text-sm text-slate-200">
            <ImageOff className="mx-auto mb-2 h-5 w-5" />The link expired or the file is no longer available.
            <div className="mt-3"><Button size="sm" variant="secondary" onClick={() => void load()}>Request a new link</Button></div>
          </div>
        ) : s.url ? (
          item?.kind === "recording"
            ? <video src={s.url} controls className="max-h-[70vh] w-full" onError={() => setFailed(true)} />
            : <img src={s.url} alt="Evidence snapshot" className="max-h-[70vh] w-auto object-contain" referrerPolicy="no-referrer" onError={() => setFailed(true)} />
        ) : null}
      </div>
      {s.expires && !failed && (
        <p className="mt-2 text-xs text-slate-500">This link is single-purpose and expires at {fmtDateTime(s.expires, { timeStyle: "medium" })}. Close and reopen to get a new one.</p>
      )}
    </Dialog>
  );
}

export function EvidenceKindIcon({ kind }: { kind: string }) {
  return kind === "recording" ? <Film className="h-3.5 w-3.5" aria-hidden /> : <span aria-hidden className="inline-block h-3 w-3.5 rounded-[3px] border-[1.5px] border-current" />;
}

/** Include-deleted toggle used by the evidence list. */
export function IncludeDeleted({ lp }: { lp: LP }) {
  return (
    <div className="flex items-end pb-2">
      <Checkbox label="Show deleted" checked={lp.get("include_deleted") === "true"} onChange={(v) => lp.set({ include_deleted: v ? "true" : "" })} />
    </div>
  );
}
