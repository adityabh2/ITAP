/**
 * Lightweight tooltip: shows on hover and keyboard focus, positioned with `position: fixed` in a portal so it is never
 * clipped by a scrolling parent (the collapsed sidebar). The trigger keeps its own accessible name (aria-label); the
 * tooltip is a visual aid and is hidden from assistive technology to avoid double announcements.
 */
import { cloneElement, useCallback, useEffect, useRef, useState, type ReactElement, type ReactNode } from "react";
import { createPortal } from "react-dom";

type Side = "right" | "top" | "bottom";

export function Tooltip({ content, side = "top", children, disabled }: {
  content: ReactNode; side?: Side; children: ReactElement; disabled?: boolean;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const timer = useRef<number>();
  const show = useCallback((el: Element) => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      const r = el.getBoundingClientRect();
      if (side === "right") setPos({ x: r.right + 10, y: r.top + r.height / 2 });
      else if (side === "bottom") setPos({ x: r.left + r.width / 2, y: r.bottom + 8 });
      else setPos({ x: r.left + r.width / 2, y: r.top - 8 });
    }, 80);
  }, [side]);
  const hide = useCallback(() => { window.clearTimeout(timer.current); setPos(null); }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (!pos) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") hide(); };
    window.addEventListener("keydown", esc);
    window.addEventListener("scroll", hide, true);
    return () => { window.removeEventListener("keydown", esc); window.removeEventListener("scroll", hide, true); };
  }, [pos, hide]);
  if (disabled) return children;
  const p = children.props as Record<string, any>;
  const trigger = cloneElement(children, {
    onMouseEnter: (e: any) => { p.onMouseEnter?.(e); show(e.currentTarget); },
    onMouseLeave: (e: any) => { p.onMouseLeave?.(e); hide(); },
    onFocus: (e: any) => {
      p.onFocus?.(e);
      let visible = true;
      try { visible = (e.currentTarget as Element).matches(":focus-visible"); } catch { /* selector unsupported: show on any focus */ }
      if (visible) show(e.currentTarget);
    },
    onBlur: (e: any) => { p.onBlur?.(e); hide(); },
    onClick: (e: any) => { p.onClick?.(e); hide(); },
  });
  const transform = side === "right" ? "translateY(-50%)" : side === "bottom" ? "translateX(-50%)" : "translate(-50%, -100%)";
  return (
    <>
      {trigger}
      {pos && typeof document !== "undefined" && createPortal(
        <div className="ui-tooltip" aria-hidden style={{ left: pos.x, top: pos.y, transform }}>{content}</div>, document.body,
      )}
    </>
  );
}
