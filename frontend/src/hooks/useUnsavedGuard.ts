import { useEffect } from "react";

/** Values that mean "nothing entered" compare equal, so opening and closing a form without typing is not a change. */
function norm(v: unknown): unknown {
  if (v === undefined || v === null || v === "") return null;
  if (Array.isArray(v)) {
    const items = v.map(norm);
    // A list of plain values is a set (ticked ids): order does not matter.
    return items.every((x) => typeof x !== "object" || x === null) ? [...items].sort() : items;
  }
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    return Object.fromEntries(Object.keys(o).sort().map((k) => [k, norm(o[k])]).filter(([, x]) => x !== null));
  }
  return v;
}

export function isDirty(initial: unknown, current: unknown) {
  return JSON.stringify(norm(initial)) !== JSON.stringify(norm(current));
}

/** While a form has unsaved edits, closing or reloading the tab asks the browser's "Leave site?" question.
 * Dialogs ask their own "Discard changes?" through `<Dialog dirty>`. */
export function useUnsavedGuard(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const onLeave = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", onLeave);
    return () => window.removeEventListener("beforeunload", onLeave);
  }, [dirty]);
}
