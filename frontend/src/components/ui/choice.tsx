import { useId, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/utils";

/**
 * A set of mutually exclusive card-style choices. Renders a radiogroup: give it a visible label id (`labelledBy`) or a
 * text `label`. Arrow keys move to and select the next enabled card, as with native radio buttons.
 */
export function ChoiceGroup({ label, labelledBy, className, children }: { label?: string; labelledBy?: string; className?: string; children: ReactNode }) {
  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    const radios = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="radio"]:not(:disabled)'));
    const at = radios.indexOf(document.activeElement as HTMLButtonElement);
    if (at < 0 || radios.length < 2) return;
    e.preventDefault();
    const next = radios[(at + step + radios.length) % radios.length];
    next.focus();
    next.click();
  }
  return (
    <div role="radiogroup" aria-label={labelledBy ? undefined : label} aria-labelledby={labelledBy} className={className} onKeyDown={onKeyDown}>
      {children}
    </div>
  );
}

/**
 * One choice inside a ChoiceGroup. Announced as a radio whose name is the title and whose description is the body
 * text ("Proctored, radio, checked, Camera and microphone required…").
 */
export function ChoiceCard({ selected, onClick, title, children, disabled, className }: {
  selected: boolean; onClick: () => void; title: string; children?: ReactNode; disabled?: boolean; className?: string;
}) {
  const id = useId();
  return (
    <button type="button" role="radio" aria-checked={selected} aria-labelledby={`${id}t`} aria-describedby={children ? `${id}d` : undefined}
      onClick={onClick} disabled={disabled}
      className={cn("rounded-control border p-3 text-left transition-colors duration-fast disabled:cursor-not-allowed disabled:opacity-disabled",
        selected ? "border-accent-600 bg-accent-50/60 ring-1 ring-accent-600" : "border-slate-200 bg-white hover:border-slate-300", className)}>
      <div id={`${id}t`} className="text-sm font-semibold text-slate-900">{title}</div>
      {children && <div id={`${id}d`} className="mt-1 text-xs text-slate-600">{children}</div>}
    </button>
  );
}
