/**
 * Timeline: a vertical run of events joined by a thin rail, each with a round marker, a title, a line of detail and
 * the time on the right. Used for recent activity and recent work. Entries slide in one after another (CSS only, off
 * when the person asks for reduced motion).
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/utils";

export type TimelineTone = "indigo" | "teal" | "amber" | "red" | "violet" | "slate";
export type TimelineItem = {
  id: string | number; title: ReactNode; detail?: ReactNode; time?: ReactNode; icon?: ReactNode; tone?: TimelineTone;
  to?: string | null; trailing?: ReactNode;
};

export function Timeline({ items, className, label }: { items: TimelineItem[]; className?: string; label?: string }) {
  return (
    <ol className={cn("timeline", className)} aria-label={label}>
      {items.map((it) => {
        const body = (
          <>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium text-slate-800">{it.title}</span>
              {it.detail != null && <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11.5px] text-slate-500">{it.detail}</span>}
            </span>
            {it.time != null && <span className="figure shrink-0 pt-0.5 text-[11px] text-slate-400">{it.time}</span>}
          </>
        );
        return (
          <li key={it.id} className="timeline-item">
            <span aria-hidden className="timeline-node" data-tone={it.tone ?? "indigo"}>{it.icon}</span>
            {it.to ? <Link to={it.to} className="timeline-body">{body}</Link> : <div className="timeline-body">{body}</div>}
            {it.trailing}
          </li>
        );
      })}
    </ol>
  );
}

/** A small bordered fact, such as "12 people" or "updated 10:42". */
export function MetaChip({ icon, children, className }: { icon?: ReactNode; children: ReactNode; className?: string }) {
  return <span className={cn("meta-chip", className)}>{icon}{children}</span>;
}
