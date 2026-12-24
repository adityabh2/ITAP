/** Turns an element a few degrees towards the pointer (CSS variables --rx and --ry, read by styles/depth.css). Nothing happens on touch
 *  screens or when the person asked their system for less motion. */
import { useEffect, useRef } from "react";

export const lessMotion = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Degrees for a pointer at (x, y) inside a box, each between -max and max. */
export function tiltAt(x: number, y: number, width: number, height: number, max: number): { rx: number; ry: number } {
  if (!width || !height) return { rx: 0, ry: 0 };
  const clamp = (v: number) => Math.max(-1, Math.min(1, v));
  return { rx: -clamp((y / height) * 2 - 1) * max + 0, ry: clamp((x / width) * 2 - 1) * max + 0 };
}

/** `area`: "self" follows the pointer over the element, "window" follows it anywhere on the page. */
export function useTilt<T extends HTMLElement>(max = 7, area: "self" | "window" = "self") {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || lessMotion() || !window.matchMedia?.("(hover: hover) and (pointer: fine)").matches) return;
    let frame = 0;
    const set = (rx: number, ry: number) => { el.style.setProperty("--rx", `${rx.toFixed(2)}deg`); el.style.setProperty("--ry", `${ry.toFixed(2)}deg`); el.style.setProperty("--px", (ry / max).toFixed(3)); };
    const move = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const b = area === "self" ? el.getBoundingClientRect() : { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
        const { rx, ry } = tiltAt(e.clientX - b.left, e.clientY - b.top, b.width, b.height, max);
        set(rx, ry);
      });
    };
    const rest = () => { cancelAnimationFrame(frame); set(0, 0); };
    const on: HTMLElement | Window = area === "self" ? el : window;
    on.addEventListener("pointermove", move as EventListener, { passive: true });
    on.addEventListener("pointerleave", rest);
    return () => { cancelAnimationFrame(frame); on.removeEventListener("pointermove", move as EventListener); on.removeEventListener("pointerleave", rest); };
  }, [max, area]);
  return ref;
}
