import type { ReactNode } from "react";
import { Logo, PRODUCT } from "@/components/shared/Logo";
import { ExamScene } from "./ExamScene";

const HEADLINE = ["Prove skills.", "Hire right.", "Grow teams."];

/**
 * Frame of every page before the application: sign-in, access request, first password, activation and the candidate
 * sign-in. The form is on the right (alone on a phone); the panel shows the product line and a small examination.
 * All motion stops under prefers-reduced-motion (rule at the end of styles/premium.css).
 */
export default function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <div className="auth-left hidden flex-col justify-between gap-10 px-14 py-12 lg:flex">
        <div className="relative"><Logo tone="dark" animated /></div>
        <div className="relative space-y-12">
          <div>
            <h2 className="auth-headline font-display font-bold tracking-tight text-white">{HEADLINE.map((l) => <span key={l} className="auth-line"><span>{l}</span></span>)}</h2>
            <p className="auth-rise mt-4 max-w-md text-[15px] leading-relaxed text-indigo-100/75" style={{ animationDelay: "0.4s" }}>Examinations, learning and hiring for your organisation, in one place.</p>
          </div>
          <ExamScene />
        </div>
        <p className="relative pt-4 text-xs text-indigo-100/60">© {new Date().getFullYear()} {PRODUCT.short}, {PRODUCT.full}</p>
      </div>
      <main className="auth-right flex items-center justify-center px-6 py-12">
        <div className="auth-card">
          <div className="mb-10 lg:hidden"><Logo tone="light" animated /></div>
          <h1 className="auth-rise text-slate-900">{title}</h1>
          {subtitle && <p className="auth-rise mt-2 text-sm leading-relaxed text-slate-500">{subtitle}</p>}
          <div className="auth-fields mt-7">{children}</div>
          {footer && <div className="auth-rise mt-7 text-sm text-slate-500" style={{ animationDelay: "0.4s" }}>{footer}</div>}
        </div>
      </main>
    </div>
  );
}
