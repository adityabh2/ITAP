import { Children, cloneElement, forwardRef, isValidElement, useEffect, useId, useState, type ComponentPropsWithoutRef, type ReactElement, type ReactNode } from "react";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "@/utils";

export const Input = forwardRef<HTMLInputElement, ComponentPropsWithoutRef<"input">>(({ className, ...p }, ref) => (
  <input ref={ref} className={cn("input", className)} {...p} />
));
Input.displayName = "Input";

/** A password box with a button that shows what was typed. */
export const PasswordInput = forwardRef<HTMLInputElement, Omit<ComponentPropsWithoutRef<"input">, "type">>(({ className, ...p }, ref) => {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <Input ref={ref} type={show ? "text" : "password"} className={cn("pr-10", className)} {...p} />
      <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}
        className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-control text-slate-400 transition-colors hover:text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
        {show ? <EyeOff aria-hidden className="h-4 w-4" /> : <Eye aria-hidden className="h-4 w-4" />}
      </button>
    </div>
  );
});
PasswordInput.displayName = "PasswordInput";

export const Textarea = forwardRef<HTMLTextAreaElement, ComponentPropsWithoutRef<"textarea">>(({ className, ...p }, ref) => (
  <textarea ref={ref} className={cn("input min-h-[80px]", className)} {...p} />
));
Textarea.displayName = "Textarea";

export const Select = forwardRef<HTMLSelectElement, ComponentPropsWithoutRef<"select">>(({ className, ...p }, ref) => (
  <select ref={ref} className={cn("input pr-8", className)} {...p} />
));
Select.displayName = "Select";

const CONTROLS = new Set<unknown>(["input", "select", "textarea"]);

/**
 * Label + control + hint/error. When the child is a single form control (input/select/textarea, or Input/Select/
 * Textarea) the label is associated with it (htmlFor/id) and the hint or error is linked with aria-describedby;
 * an error also sets aria-invalid. Other children (pickers, groups) get a labelled group instead.
 */
export function Field({ label, error, hint, children, className }: { label: string; error?: string; hint?: string; children: ReactNode; className?: string }) {
  const auto = useId();
  const only = Children.count(children) === 1 && isValidElement(children) ? (children as ReactElement<any>) : null;
  const isControl = !!only && CONTROLS.has(only.type) || (!!only && [Input, PasswordInput, Select, Textarea].includes(only.type as any));
  const id: string = (isControl && only!.props.id) || `f${auto}`;
  const noteId = `${id}-note`;
  const note = error ? <p id={noteId} className="mt-1 text-xs text-red-600" role="alert">{error}</p>
    : hint ? <p id={noteId} className="mt-1 text-xs text-slate-500">{hint}</p> : null;
  if (isControl) {
    const describedBy = [only!.props["aria-describedby"], note ? noteId : null].filter(Boolean).join(" ") || undefined;
    return (
      <div className={className}>
        <label className="label" htmlFor={id}>{label}</label>
        {cloneElement(only!, { id, "aria-describedby": describedBy, ...(error ? { "aria-invalid": true } : {}) })}
        {note}
      </div>
    );
  }
  return (
    <div className={className} role="group" aria-labelledby={`${id}-label`} aria-describedby={note ? noteId : undefined}>
      <span id={`${id}-label`} className="label">{label}</span>
      {children}
      {note}
    </div>
  );
}

/**
 * Checkbox with its label. The input is named explicitly (id/htmlFor plus aria-labelledby on the label text), so
 * assistive technology announces the label and never the raw value ("on").
 */
export function Checkbox({ label, checked, onChange, disabled, id, className }: {
  label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; id?: string; className?: string;
}) {
  const auto = useId();
  const inputId = id ?? `c${auto}`;
  const labelId = `${inputId}-label`;
  return (
    <label htmlFor={inputId} className={cn("inline-flex cursor-pointer items-start gap-2 text-sm text-slate-700", disabled && "cursor-not-allowed opacity-disabled", className)}>
      <input id={inputId} type="checkbox" aria-labelledby={labelId} className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 accent-accent-500"
        checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span id={labelId}>{label}</span>
    </label>
  );
}

/** Optional fields, folded away until asked for. `open` forces it open (e.g. a field inside has an error or a value). */
export function MoreOptions({ children, label = "More options", open }: { children: ReactNode; label?: string; open?: boolean }) {
  // `open` only ever opens the section (a value or an error inside); it never closes it under the user's cursor.
  const [shown, setOwn] = useState(!!open);
  useEffect(() => { if (open) setOwn(true); }, [open]);
  const id = useId();
  return (
    <div className="mt-1">
      <button type="button" onClick={() => setOwn((o) => !o)} aria-expanded={shown} aria-controls={id}
        className="inline-flex items-center gap-1.5 rounded-control py-1 text-[13px] font-medium text-accent-700 transition-colors hover:text-accent-900">
        <span aria-hidden className={cn("inline-block transition-transform duration-200", shown && "rotate-90")}>›</span>
        {shown ? `Hide ${label.toLowerCase()}` : label}
      </button>
      {shown && <div id={id} className="mt-3 space-y-4 animate-fade">{children}</div>}
    </div>
  );
}
