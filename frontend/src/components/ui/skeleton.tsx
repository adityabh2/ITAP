/**
 * Skeleton loaders. A shimmering placeholder in the shape of what is loading (text, stat tile, card, table rows, chart),
 * so the layout does not jump when data arrives. The shimmer switches off under prefers-reduced-motion.
 */
import type { CSSProperties } from "react";
import { cn } from "@/utils";

export function Skeleton({ className, style }: { className?: string; style?: CSSProperties }) {
  return <div aria-hidden className={cn("skeleton h-4", className)} style={style} />;
}

const WIDTHS = ["w-11/12", "w-4/5", "w-2/3", "w-3/4", "w-1/2"];

export function SkeletonText({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn("space-y-2.5", className)} aria-hidden>
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} className={cn("h-3", WIDTHS[i % WIDTHS.length])} />)}
    </div>
  );
}

/** Placeholder for a chart area: faint bars of varying height on a baseline. */
export function SkeletonChart({ height = 220, className }: { height?: number; className?: string }) {
  const bars = [46, 70, 38, 82, 58, 90, 64, 52, 76, 44];
  return (
    <div className={cn("flex items-end gap-2 px-2", className)} style={{ height }} aria-hidden>
      {bars.map((h, i) => <Skeleton key={i} className="flex-1 rounded-b-none rounded-t-md" style={{ height: `${h}%`, animationDelay: `${i * 60}ms` }} />)}
    </div>
  );
}

/** Placeholder for a Card: header line plus body. */
export function SkeletonCard({ className, lines = 3, chart }: { className?: string; lines?: number; chart?: boolean }) {
  return (
    <div className={cn("card overflow-hidden", className)} role="status" aria-busy="true" aria-label="Loading">
      <div className="border-b border-slate-100 px-5 py-4">
        <Skeleton className="h-3.5 w-40" />
        <Skeleton className="mt-2 h-3 w-64 max-w-full" />
      </div>
      <div className="p-5">{chart ? <SkeletonChart height={180} /> : <SkeletonText lines={lines} />}</div>
    </div>
  );
}

/** Placeholder rows for a table body (render inside <tbody>). */
export function SkeletonRows({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
  return (
    <>
      {Array.from({ length: rows }, (_, r) => (
        <tr key={r} aria-hidden>
          {Array.from({ length: cols }, (_, c) => (
            <td key={c} className="td"><Skeleton className={cn("h-3", c === 0 ? "w-3/4" : "w-1/2")} style={{ animationDelay: `${r * 80}ms` }} /></td>
          ))}
        </tr>
      ))}
    </>
  );
}
