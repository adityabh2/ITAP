/**
 * First-time admin experience: while the organisation still lacks departments, designations, employees, skills or
 * assessments, the dashboard shows this checklist (derived from GET /organization/setup-status) instead of empty
 * zero figures. Each item links to the quick setup page or the page that fixes it. Once most steps are done the list
 * starts collapsed to a single progress row that can be expanded.
 */
import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, ChevronDown, Circle, ListChecks } from "lucide-react";
import { Button, Card, CardHeader, ProgressBar } from "@/components/ui";
import { cn } from "@/utils";
import { checklistItems, type SetupStatus } from "@/features/setup/model";

export function SetupChecklist({ status }: { status: SetupStatus }) {
  const items = checklistItems(status);
  const done = items.filter((i) => i.done).length;
  const mostlyDone = done / items.length >= 0.6;
  const [open, setOpen] = useState(!mostlyDone);
  const listId = useId();
  const next = items.find((i) => !i.done);
  return (
    <Card>
      <CardHeader icon={<ListChecks />} title="Set up your organisation"
        description={open ? `${done} of ${items.length} done. Figures and trends appear here once people, skills and assessments exist.`
          : `${done} of ${items.length} done${next ? ` · next: ${next.label.toLowerCase()}` : ""}.`}
        actions={<>
          {mostlyDone && (
            <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls={listId}>
              {open ? "Hide steps" : "Show steps"}
              <ChevronDown className={cn("h-3.5 w-3.5 transition-transform duration-200", open && "rotate-180")} aria-hidden />
            </Button>
          )}
          <Button size="sm" asChild><Link to="/admin/setup">Open quick setup</Link></Button>
        </>} />
      <div className={cn("px-5", open ? "pt-4" : "py-3")}><ProgressBar value={Math.round((done / items.length) * 100)} /></div>
      {/* Height animates through the grid-rows 0fr -> 1fr trick; the list stays mounted for a smooth collapse. */}
      <div id={listId} className={cn("grid transition-[grid-template-rows] duration-300 ease-standard", open ? "grid-rows-[1fr]" : "grid-rows-[0fr]")}>
        <div className="overflow-hidden" {...(open ? {} : ({ inert: "", "aria-hidden": true } as Record<string, unknown>))}>
          <ul className="grid grid-cols-1 gap-x-6 p-3 md:grid-cols-2">
            {items.map((i) => (
              <li key={i.key}>
                <Link to={i.to} className="flex items-center gap-3 rounded-control px-2 py-2 transition-colors hover:bg-slate-50">
                  {i.done ? <CheckCircle2 className="h-5 w-5 shrink-0 text-success-ink" aria-label="Done" /> : <Circle className="h-5 w-5 shrink-0 text-slate-300" aria-label="To do" />}
                  <span className="min-w-0 flex-1">
                    <span className={i.done ? "block text-sm text-slate-500" : "block text-sm font-medium text-slate-900"}>{i.label}</span>
                    <span className="block truncate text-xs text-slate-500">{i.detail}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
}
