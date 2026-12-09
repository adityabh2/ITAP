import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { Inbox } from "lucide-react";
import { cn } from "@/utils";
import { SkeletonRows } from "@/components/ui/skeleton";

/**
 * Data table. Rows fade in one after another and highlight on hover (no zebra stripes).
 * `sticky` keeps the header visible while the table scrolls: give the table a max height through `className`
 * (e.g. "max-h-[480px]"), because the wrapper is the scroll container.
 */
export function Table({ children, className, sticky }: { children: ReactNode; className?: string; sticky?: boolean }) {
  return (
    <div className={cn("overflow-x-auto", sticky && "table-sticky overflow-y-auto", className)}>
      <table className="min-w-full divide-y divide-slate-100">{children}</table>
    </div>
  );
}
export const THead = ({ children }: { children: ReactNode }) => <thead className="bg-slate-50"><tr>{children}</tr></thead>;
export const Th = ({ children, className }: { children?: ReactNode; className?: string }) => <th scope="col" className={cn("th", className)}>{children}</th>;
export const TBody = ({ children }: { children: ReactNode }) => (
  <tbody className="rows-in divide-y divide-slate-100 [&>tr:hover]:bg-[var(--hov)] [&>tr]:transition-colors [&>tr]:duration-fast">{children}</tbody>
);
export const Td = ({ children, className, ...p }: ComponentPropsWithoutRef<"td">) => <td className={cn("td", className)} {...p}>{children}</td>;

/** A full-width "nothing here" row for a table body. */
export function TableEmpty({ colSpan, title = "Nothing to show", description, icon, action }: {
  colSpan: number; title?: string; description?: ReactNode; icon?: ReactNode; action?: ReactNode;
}) {
  return (
    <tr className="hover:!bg-transparent">
      <td colSpan={colSpan} className="px-6 py-12 text-center">
        <div className="mx-auto mb-3 grid h-10 w-10 place-items-center rounded-full bg-slate-100 text-slate-400 [&_svg]:h-[18px] [&_svg]:w-[18px]" aria-hidden>
          {icon ?? <Inbox />}
        </div>
        <div className="text-sm font-medium text-slate-800">{title}</div>
        {description && <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">{description}</p>}
        {action && <div className="mt-4">{action}</div>}
      </td>
    </tr>
  );
}

/** Shimmering placeholder rows for a table body while it loads. */
export function TableLoading({ rows = 5, cols }: { rows?: number; cols: number }) {
  return <SkeletonRows rows={rows} cols={cols} />;
}
