import { ChevronRight } from "lucide-react";
import { createContext, useContext, useEffect, useRef, useState, type ComponentPropsWithoutRef, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/utils";
import { Skeleton } from "@/components/ui/skeleton";

export function Card({ className, children, hover, ...p }: ComponentPropsWithoutRef<"div"> & { hover?: boolean }) {
  // No scroll-linked reveal: it could leave a card blank mid-scroll. Cards rise in with the page instead.
  return <div className={cn("card animate-page-in", hover && "card-hover", className)} {...p}>{children}</div>;
}

/** Set by a Hub so pages rendered inside one show a compact header instead of a second big title. */
export const HubContext = createContext<{ inHub: boolean }>({ inHub: false });

/** Animated number: counts up when it first appears or when the value changes. */
export function CountUp({ value, decimals = 0, suffix = "" }: { value: number; decimals?: number; suffix?: string }) {
  // The real value is the starting point and the fallback: a hidden tab, a print or a paused animation frame
  // must never leave a statistic reading 0.
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const a = from.current;
    const b = value;
    const still = a === b || document.hidden || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (still) {
      setShown(b);
      from.current = b;
      return;
    }
    const start = performance.now();
    let raf = 0;
    const finish = () => { setShown(b); from.current = b; };
    const tick = (t: number) => {
      const k = Math.min(1, (t - start) / 500);
      if (k < 1) {
        setShown(a + (b - a) * (1 - Math.pow(1 - k, 3)));
        raf = requestAnimationFrame(tick);
      } else finish();
    };
    raf = requestAnimationFrame(tick);
    const guard = window.setTimeout(finish, 800); // animation frames stop in background tabs
    return () => { cancelAnimationFrame(raf); window.clearTimeout(guard); from.current = b; };
  }, [value]);
  return <>{shown.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}{suffix}</>;
}

export function CardHeader({ title, description, actions, className, icon }: {
  title: ReactNode; description?: ReactNode; actions?: ReactNode; className?: string;
  /** Small icon tile in front of the title. */
  icon?: ReactNode;
}) {
  return (
    <div className={cn("flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 px-5 py-4", className)}>
      <div className="flex min-w-0 items-start gap-3">
        {icon && (
          <span aria-hidden className="mt-px grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-50 text-accent-600 [&_svg]:h-4 [&_svg]:w-4">{icon}</span>
        )}
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {description && <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{description}</p>}
        </div>
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export type Crumb = { label: ReactNode; to?: string };

/** Breadcrumb trail; the last item is the current page. */
export function Breadcrumbs({ items, className }: { items: Crumb[]; className?: string }) {
  if (!items.length) return null;
  return (
    <nav aria-label="Breadcrumb" className={cn("flex min-w-0 items-center gap-1 text-xs", className)}>
      <ol className="flex min-w-0 items-center gap-1">
        {items.map((c, i) => {
          const last = i === items.length - 1;
          return (
            <li key={i} className="flex min-w-0 items-center gap-1">
              {i > 0 && <ChevronRight aria-hidden className="h-3 w-3 shrink-0 text-slate-400" />}
              {c.to && !last ? (
                <Link to={c.to} className="truncate font-medium text-slate-500 transition-colors duration-fast hover:text-slate-900">{c.label}</Link>
              ) : (
                <span className={cn("truncate", last ? "font-medium text-slate-700" : "text-slate-500")} aria-current={last ? "page" : undefined}>{c.label}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function PageHeader({ title, description, actions, eyebrow, breadcrumbs }: {
  title: string; description?: ReactNode; actions?: ReactNode;
  /** Small uppercase label above the title. */
  eyebrow?: ReactNode;
  /** Trail shown above the title (ignored inside a hub, which has its own header). */
  breadcrumbs?: Crumb[];
}) {
  const { inHub } = useContext(HubContext);
  if (inHub) {
    if (!description && !actions) return null;
    return (
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        {description ? <p className="max-w-3xl text-sm text-slate-500">{description}</p> : <span />}
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    );
  }
  return (
    <div className="mb-6 animate-fade-in">
      {breadcrumbs && breadcrumbs.length > 0 && <Breadcrumbs items={breadcrumbs} className="mb-2" />}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          {eyebrow && <div className="eyebrow mb-1">{eyebrow}</div>}
          <h1 className="font-display text-[22px] font-semibold leading-tight tracking-tight text-slate-900">{title}</h1>
          {description && <p className="mt-1 max-w-3xl text-sm text-slate-500">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

/** A titled band of a page (dashboard sections): heading row with optional description and actions, then content. */
export function Section({ title, description, actions, eyebrow, children, className, id }: {
  title: ReactNode; description?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode; children: ReactNode; className?: string; id?: string;
}) {
  const hid = id ? `${id}-title` : undefined;
  return (
    <section className={cn("space-y-4", className)} aria-labelledby={hid} id={id}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          {eyebrow && <div className="eyebrow mb-0.5">{eyebrow}</div>}
          <h2 id={hid} className="font-display text-[15px] font-semibold tracking-tight text-slate-900">{title}</h2>
          {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

export function StatCard({ label, value, hint, tone = "default", icon, loading }: {
  label: string; value: ReactNode; hint?: ReactNode; tone?: "default" | "warn" | "bad" | "good"; icon?: ReactNode;
  /** Show a shimmering placeholder for the figure while data loads. */
  loading?: boolean;
}) {
  const toneCls = { default: "text-slate-900", warn: "text-amber-700", bad: "text-red-700", good: "text-emerald-700" }[tone];
  // Plain numbers (and "12%"-style strings) count up; anything else renders as given.
  let shown: ReactNode = value ?? "—";
  if (typeof value === "number") shown = <CountUp value={value} decimals={Number.isInteger(value) ? 0 : 1} />;
  else if (typeof value === "string" && /^-?\d+(\.\d+)?%$/.test(value)) {
    const n = parseFloat(value);
    shown = <CountUp value={n} decimals={Number.isInteger(n) ? 0 : 1} suffix="%" />;
  } else if (typeof value === "string" && /^\d{1,3}(,\d{2,3})*$/.test(value)) {
    shown = <CountUp value={Number(value.replace(/,/g, ""))} />;
  }
  // Colour: an explicit tone wins; otherwise the tile takes its hue from its position in the grid (see .stagger in
  // index.css), so a row of tiles reads indigo, emerald, sky, violet.
  const hue = { default: undefined, warn: ["#f59e0b", "rgba(245,158,11,.14)", "#b45309"], bad: ["#f43f5e", "rgba(244,63,94,.12)", "#be123c"],
    good: ["#10b981", "rgba(16,185,129,.12)", "#047857"] }[tone];
  const vars = (hue ? { "--stat-c": hue[0], "--stat-soft": hue[1], "--stat-d": hue[2] } : {}) as CSSProperties;
  return (
    <Card className="stat-tile group relative overflow-hidden px-4 py-4 transition duration-300 ease-standard hover:-translate-y-0.5 hover:shadow-raised" style={vars}
      aria-busy={loading || undefined}>
      <span aria-hidden className="absolute inset-x-0 top-0 h-[2px] origin-left animate-grow-x opacity-90" style={{ background: "var(--stat-c)" }} />
      <div className="flex items-center gap-3">
        {icon && (
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg transition-transform duration-300 group-hover:scale-105 [&_svg]:h-[19px] [&_svg]:w-[19px]"
            style={{ background: "var(--stat-soft)", color: "var(--stat-d)" }}>
            {icon}
          </span>
        )}
        <div className="min-w-0">
          <div className="truncate text-xs font-medium text-slate-500">{label}</div>
          {loading ? <Skeleton className="mt-1.5 h-6 w-20" /> : <div className={cn("figure text-2xl font-semibold leading-tight", toneCls)}>{shown}</div>}
        </div>
      </div>
      {hint && !loading && <div className="mt-1.5 text-xs text-slate-500">{hint}</div>}
    </Card>
  );
}
/** Grid whose children rise in one after another. */
export function StatGrid({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("stagger grid grid-cols-2 gap-3 md:grid-cols-4", className)}>{children}</div>;
}
