/** Internal Employees | Recruitment: two buttons with a highlight that slides to the chosen one. Shown only to people who work in both. */
import { useNavigate } from "react-router-dom";
import { WORKSPACES, type Workspace } from "@/app/menu";
import { Tooltip } from "@/components/ui";
import { cn } from "@/utils";

export default function WorkspaceSwitch({ current, available, homeOf, compact }: { current: Workspace | null; available: readonly Workspace[]; homeOf: (w: Workspace) => string; compact?: boolean }) {
  const nav = useNavigate();
  if (available.length < 2) return null;
  const at = Math.max(0, available.indexOf(current as Workspace));
  return (
    <div role="group" aria-label="Workspace" className="ws" data-compact={compact || undefined}>
      <span aria-hidden className="ws-thumb" style={{ transform: compact ? `translateY(${at * 100}%)` : `translateX(${at * 100}%)` }} />
      {available.map((w) => {
        const { icon: Icon, label, hint } = WORKSPACES[w];
        const on = w === current;
        return (
          <Tooltip key={w} content={`${label}: ${hint.toLowerCase()}`} side={compact ? "right" : "bottom"}>
            <button type="button" aria-pressed={on} aria-label={label} onClick={() => { if (!on) nav(homeOf(w)); }} className={cn("ws-btn", on && "ws-on")}>
              {compact && <Icon aria-hidden className="h-4 w-4 shrink-0" />}{!compact && <span className="truncate">{w === "internal" ? "Internal" : "Recruitment"}</span>}
            </button>
          </Tooltip>
        );
      })}
    </div>
  );
}
