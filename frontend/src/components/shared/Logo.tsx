import { useId } from "react";

/** `full` adds the product's full name under the wordmark (sign-in screen, brand information). */
export const PRODUCT = { short: "ITAP", full: "Internal Test & Assessment Portal", tagline: "Assess Knowledge. Measure Skills. Track Performance." };

/**
 * ITAP mark: a rounded tile in the brand gradient holding three rising score bars; the tallest is ticked off.
 * Assessment (the tick) and performance over time (the bars) in one sign. `animated` draws it in once.
 */
export function LogoMark({ className = "h-8 w-8", animated }: { className?: string; animated?: boolean }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 40 40" className={`shrink-0 ${className} ${animated ? "logo-animated" : ""}`} aria-hidden>
      <defs>
        <linearGradient id={`lg${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#4f7bff" /><stop offset="0.55" stopColor="#3157e0" /><stop offset="1" stopColor="#6a4df0" />
        </linearGradient>
        <linearGradient id={`ls${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.35" /><stop offset="0.6" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="11" fill={`url(#lg${id})`} />
      <rect width="40" height="40" rx="11" fill={`url(#ls${id})`} />
      <rect className="logo-bar" x="8.5" y="23" width="5.5" height="9" rx="2" fill="#fff" fillOpacity="0.55" />
      <rect className="logo-bar" x="17.25" y="18" width="5.5" height="14" rx="2" fill="#fff" fillOpacity="0.8" />
      <rect className="logo-bar" x="26" y="15" width="5.5" height="17" rx="2" fill="#fff" />
      <path className="logo-tick" d="M22.6 8.6l3.2 3.2 6-6.3" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Logo({ compact, tone = "dark", full, animated }: { compact?: boolean; tone?: "dark" | "light"; full?: boolean; animated?: boolean }) {
  const ink = tone === "light" ? "text-slate-900" : "text-white";
  return (
    <div className="flex items-center gap-2.5" role="img" aria-label={`${PRODUCT.short} — ${PRODUCT.full}`}>
      <LogoMark animated={animated} />
      {!compact && (
        <span className="leading-none">
          <span className={`block text-[18px] font-extrabold tracking-[0.02em] ${ink}`}>
            IT<span className="logo-accent">AP</span>
          </span>
          {full && <span className={`mt-1 block text-[10.5px] font-medium tracking-wide ${tone === "light" ? "text-slate-500" : "text-slate-400"}`}>{PRODUCT.full}</span>}
        </span>
      )}
    </div>
  );
}
