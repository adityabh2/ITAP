/**
 * JS access to the design tokens defined in src/styles/index.css (see docs/DESIGN_SYSTEM.md).
 * Use these wherever a colour has to be passed as a prop (Recharts, inline SVG) instead of a raw hex value: the
 * CSS variable follows light/dark mode on its own.
 */
export const cssVar = (name: string) => `var(--${name})`;

/** Chart colours. Series use c1..c4 in this fixed order; anything past four folds into `other`. */
export const CHART_TOKENS = {
  c1: cssVar("c1"), c2: cssVar("c2"), c3: cssVar("c3"), c4: cssVar("c4"), other: cssVar("c-other"),
  good: cssVar("good"), warn: cssVar("warn"), bad: cssVar("bad"),
  grid: cssVar("grid"), axis: cssVar("mut"), surface: cssVar("card-solid"), ink: cssVar("ink"), line: cssVar("line"),
  cursor: cssVar("hov"),
} as const;

export const SERIES = [CHART_TOKENS.c1, CHART_TOKENS.c2, CHART_TOKENS.c3, CHART_TOKENS.c4] as const;

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Spread onto a Recharts series (`<Line {...chartMotion()} />`) so JS-driven chart animation respects reduced motion. */
export const chartMotion = () => ({ isAnimationActive: !prefersReducedMotion() });
