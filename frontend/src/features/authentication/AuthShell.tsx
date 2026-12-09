import type { ReactNode } from "react";
import { Award, ClipboardCheck, Sparkles, TrendingUp } from "lucide-react";
import { Logo, PRODUCT } from "@/components/shared/Logo";

const POINTS = [
  { icon: ClipboardCheck, text: "Server-timed examinations with a unique question paper for every employee." },
  { icon: Sparkles, text: "Learning modules assigned by your administrators, with progress saved as you go." },
  { icon: Award, text: "Results published by your organisation, with marks and percentages." },
  { icon: TrendingUp, text: "Weekly and monthly performance trends for every employee." },
];
const HEADLINE = ["Know", "where", "your", "team", "stands."];

/**
 * Two-column frame for sign-in, registration, first-password and account-activation screens: an animated light
 * panel with the product headline and what the portal does, and the form card on the right.
 * The panel shows no figures: nothing on it is live data, and its line is a decoration, not a chart.
 * All motion stops under prefers-reduced-motion (rule at the end of styles/index.css).
 */
export default function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="auth-left hidden flex-col justify-between gap-8 p-14 lg:flex">
        <div aria-hidden className="auth-orb auth-glow -left-16 -top-24 h-80 w-80" />
        <div aria-hidden className="auth-orb auth-glow auth-glow-b -bottom-16 -right-12 h-72 w-72" />
        <div aria-hidden className="auth-orb auth-orb-c auth-glow right-1/4 top-1/3 h-40 w-40" />
        {/* Decorative rising line that draws itself, with a travelling dot. */}
        <svg aria-hidden viewBox="0 0 600 220" preserveAspectRatio="none" className="pointer-events-none absolute inset-x-0 bottom-16 h-56 w-full">
          <defs>
            <linearGradient id="auth-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3157e0" stopOpacity="0.16" /><stop offset="1" stopColor="#3157e0" stopOpacity="0" /></linearGradient>
            <linearGradient id="auth-stroke" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#3157e0" stopOpacity="0" /><stop offset="0.25" stopColor="#7c98f0" /><stop offset="1" stopColor="#3157e0" /></linearGradient>
          </defs>
          <path className="auth-area" d="M0 190 C 90 180, 130 150, 200 150 S 300 120, 360 104 S 470 70, 520 50 S 580 30, 600 22 L600 220 L0 220 Z" fill="url(#auth-area)" />
          <path id="auth-path" className="auth-line" pathLength={1} d="M0 190 C 90 180, 130 150, 200 150 S 300 120, 360 104 S 470 70, 520 50 S 580 30, 600 22" fill="none" stroke="url(#auth-stroke)" strokeWidth="2.5" strokeLinecap="round" />
          <circle className="auth-dot" r="5" fill="#3157e0" stroke="#fff" strokeWidth="2">
            <animateMotion dur="7s" begin="1.6s" repeatCount="indefinite" keyPoints="0;1;1" keyTimes="0;0.6;1" calcMode="linear"><mpath href="#auth-path" /></animateMotion>
          </circle>
        </svg>
        <div className="relative"><Logo tone="light" animated /></div>
        <div className="relative max-w-lg">
          <p className="auth-word text-[11px] font-semibold uppercase tracking-[0.18em] text-accent-700">{PRODUCT.full}</p>
          <h2 className="serif auth-headline mt-3 text-slate-900" aria-label={HEADLINE.join(" ")}>
            {HEADLINE.map((w, i) => <span key={w} aria-hidden className="auth-word" style={{ animationDelay: `${0.12 + i * 0.09}s` }}>{w} </span>)}
          </h2>
          <p className="auth-word mt-4 max-w-md text-[15px] leading-relaxed text-slate-500" style={{ animationDelay: "0.6s" }}>{PRODUCT.tagline}</p>
          <ul className="mt-8 grid max-w-md gap-3 text-slate-700">
            {POINTS.map((p) => (
              <li key={p.text} className="auth-fc">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent-50 text-accent-600"><p.icon className="h-[18px] w-[18px]" /></span>
                {p.text}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-slate-500">© {new Date().getFullYear()} {PRODUCT.short} — {PRODUCT.full}</p>
      </div>
      <div className="auth-right flex items-center justify-center px-6 py-12">
        <div className="auth-card">
          <div className="mb-6 lg:hidden"><Logo tone="light" animated /></div>
          <h1 className="auth-rise text-slate-900">{title}</h1>
          {subtitle && <p className="auth-rise mt-1 text-sm text-slate-500" style={{ animationDelay: "0.28s" }}>{subtitle}</p>}
          <div className="auth-fields mt-6">{children}</div>
          {footer && <div className="auth-rise mt-6 text-sm text-slate-500" style={{ animationDelay: "0.7s" }}>{footer}</div>}
        </div>
      </div>
    </div>
  );
}
