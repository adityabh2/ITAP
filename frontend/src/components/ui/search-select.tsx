import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Check, ChevronsUpDown, X } from "lucide-react";
import { cn } from "@/utils";

export type SearchOption = { value: number; label: string; hint?: string; disabled?: boolean };

/**
 * A select with a search box, for long lists of people, departments or designations (never a raw id field).
 * Keyboard: type to filter, arrow keys to move, Enter to pick, Escape to close. Announced as a combobox with a
 * listbox popup. Give it a visible label via `id` + <label htmlFor> or an `aria-label`.
 */
export function SearchSelect({ options, value, onChange, placeholder = "Select…", emptyLabel = "None", allowEmpty = true, disabled, id, className, ...aria }: {
  options: SearchOption[]; value: number | null | undefined; onChange: (v: number | null) => void; placeholder?: string;
  /** Label of the "no value" choice; shown when `allowEmpty`. */
  emptyLabel?: string; allowEmpty?: boolean; disabled?: boolean; id?: string; className?: string;
  "aria-label"?: string; "aria-labelledby"?: string; "aria-describedby"?: string; "aria-invalid"?: boolean;
}) {
  const auto = useId();
  const inputId = id ?? `ss${auto}`;
  const listId = `${inputId}-list`;
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const [active, setActive] = useState(0);
  const wrap = useRef<HTMLDivElement>(null);
  const selected = options.find((o) => o.value === value) ?? null;
  const shown = useMemo(() => {
    const t = term.trim().toLowerCase();
    const list = t ? options.filter((o) => o.label.toLowerCase().includes(t) || (o.hint ?? "").toLowerCase().includes(t)) : options;
    return list.slice(0, 100);
  }, [options, term]);
  const choices: (SearchOption | null)[] = allowEmpty && !term ? [null, ...shown] : shown;

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  useEffect(() => { setActive(0); }, [term, open]);

  const pick = (o: SearchOption | null) => {
    if (o?.disabled) return;
    onChange(o ? o.value : null);
    setOpen(false);
    setTerm("");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, choices.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter" && open) { e.preventDefault(); if (choices[active] !== undefined) pick(choices[active]); }
    else if (e.key === "Escape") { setOpen(false); setTerm(""); }
  };

  return (
    <div ref={wrap} className={cn("relative", className)}>
      <input
        id={inputId} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={open && choices.length ? `${listId}-${active}` : undefined}
        {...aria} disabled={disabled}
        className="input pr-14"
        placeholder={selected ? selected.label : placeholder}
        value={open ? term : selected?.label ?? ""}
        onChange={(e) => { setTerm(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onKeyDown={onKey}
        autoComplete="off"
      />
      <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400"><ChevronsUpDown className="h-4 w-4" aria-hidden /></span>
      {allowEmpty && selected && !disabled && (
        <button type="button" aria-label="Clear selection" onClick={() => pick(null)}
          className="absolute right-8 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:text-slate-700">
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
      {open && !disabled && (
        <ul id={listId} role="listbox" className="absolute z-50 mt-1 max-h-64 w-full overflow-auto rounded-control border border-slate-200 bg-white py-1 text-sm shadow-overlay">
          {!choices.length && <li className="px-3 py-2 text-slate-500">No matches</li>}
          {choices.map((o, i) => (
            <li key={o ? o.value : "none"} id={`${listId}-${i}`} role="option" aria-selected={o ? o.value === value : value == null}
              aria-disabled={o?.disabled || undefined}
              onMouseDown={(e) => e.preventDefault()} onClick={() => pick(o)} onMouseEnter={() => setActive(i)}
              className={cn("flex cursor-pointer items-center justify-between gap-2 px-3 py-1.5",
                i === active && "bg-accent-50", o?.disabled && "cursor-not-allowed opacity-disabled")}>
              <span className="min-w-0">
                <span className={cn("block truncate", !o && "text-slate-500")}>{o ? o.label : emptyLabel}</span>
                {o?.hint && <span className="block truncate text-xs text-slate-500">{o.hint}</span>}
              </span>
              {(o ? o.value === value : value == null) && <Check className="h-3.5 w-3.5 shrink-0 text-accent-600" aria-hidden />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Label + SearchSelect + hint / error, wired like `Field` does for native controls. */
export function SearchField({ label, hint, error, className, ...props }: Parameters<typeof SearchSelect>[0] & { label: string; hint?: string; error?: string }) {
  const auto = useId();
  const id = props.id ?? `sf${auto}`;
  const noteId = `${id}-note`;
  return (
    <div className={className}>
      <label className="label" htmlFor={id}>{label}</label>
      <SearchSelect {...props} id={id} aria-describedby={hint || error ? noteId : undefined} aria-invalid={error ? true : undefined} />
      {error ? <p id={noteId} className="mt-1 text-xs text-red-600" role="alert">{error}</p> : hint ? <p id={noteId} className="mt-1 text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}
