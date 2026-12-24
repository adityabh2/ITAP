import { Inbox, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/utils";

/** Tone -> semantic token (success / warning / danger / info) or brand. Values: src/styles/index.css. */
const badgeTones = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  green: "bg-success-soft text-success-ink ring-success-line",
  amber: "bg-warning-soft text-warning-ink ring-warning-line",
  red: "bg-danger-soft text-danger-ink ring-danger-line",
  blue: "bg-info-soft text-info-ink ring-info-line",
  teal: "bg-accent-50 text-accent-700 ring-accent-100",
  navy: "brand-gradient text-white ring-transparent",
} as const;
export type Tone = keyof typeof badgeTones;

export function Badge({ tone = "slate", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return <span className={cn("inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset", badgeTones[tone], className)}>{children}</span>;
}

const STATUS_TONES: Record<string, Tone> = {
  active: "green", verified: "green", evaluated: "green", completed: "green", published: "green", approved: "green", passed: "green", resolved: "green", sent: "green", open: "blue",
  in_progress: "blue", scheduled: "blue", upcoming: "blue", submitted: "blue", awaiting_verification: "amber", pending: "amber",
  pending_self: "amber", pending_manager: "amber", pending_approval: "amber", pending_verification: "amber", invited: "amber", queued: "amber", planned: "slate",
  blocked: "red", missed: "red", failed: "red", rejected: "red", cancelled: "slate", inactive: "slate", archived: "slate", on_hold: "slate",
  not_started: "slate", escalated: "red", draft: "slate", superseded: "slate", under_review: "amber", adjusted: "amber", overdue: "red",
  reserved: "teal", replaced: "red", flagged: "amber",
};

export function StatusBadge({ status, label }: { status?: string | null; label?: string }) {
  if (!status) return <span className="text-slate-400">—</span>;
  return (
    <Badge tone={STATUS_TONES[status] ?? "slate"} className="gap-1.5 capitalize">
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />{label ?? status.replace(/_/g, " ")}
    </Badge>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 aria-hidden className={cn("h-4 w-4 animate-spin text-slate-400", className)} />;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="space-y-3 p-6 animate-fade" role="status" aria-busy="true" aria-label={label}>
      <div className="flex items-center gap-2 text-xs font-medium text-slate-500"><Spinner className="h-3.5 w-3.5" /> {label}</div>
      <div className="skeleton h-3.5 w-2/3" />
      <div className="skeleton h-3.5 w-1/2" style={{ animationDelay: "80ms" }} />
      <div className="skeleton h-24 w-full" style={{ animationDelay: "160ms" }} />
    </div>
  );
}

export function EmptyState({ title, description, action, icon }: { title: string; description?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center animate-fade-in">
      <div className="mb-3 grid h-11 w-11 place-items-center rounded-xl border border-slate-200 bg-white text-slate-500 shadow-sm [&_svg]:h-5 [&_svg]:w-5" aria-hidden>{icon ?? <Inbox className="h-5 w-5" />}</div>
      <div className="text-sm font-semibold text-slate-800">{title}</div>
      {description && <p className="mt-1 max-w-md text-sm text-slate-500">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink animate-fade-in">
      <span>{msg}</span>
      {onRetry && <button type="button" onClick={onRetry} className="rounded-md px-2 py-0.5 text-xs font-semibold text-danger-ink underline underline-offset-2">Try again</button>}
    </div>
  );
}
