import { useLayoutEffect, useRef } from "react";
import { lessMotion } from "./useTilt";

/** Children marked data-glide="key" move to their new place instead of jumping when the list changes. */
export function useGlide<T extends HTMLElement>(change: unknown) {
  const ref = useRef<T>(null);
  const seen = useRef(new Map<string, { x: number; y: number }>());
  useLayoutEffect(() => {
    const next = new Map<string, { x: number; y: number }>();
    for (const el of Array.from(ref.current?.querySelectorAll<HTMLElement>("[data-glide]") ?? [])) {
      const at = { x: el.offsetLeft, y: el.offsetTop }, was = seen.current.get(el.dataset.glide!);
      next.set(el.dataset.glide!, at);
      if (was && (was.x !== at.x || was.y !== at.y) && !lessMotion() && !document.hidden)
        el.animate?.([{ transform: `translate(${was.x - at.x}px, ${was.y - at.y}px)` }, { transform: "none" }], { duration: 420, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
    }
    seen.current = next;
  }, [change]);
  return ref;
}
