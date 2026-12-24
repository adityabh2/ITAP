/**
 * The band on top of every dashboard: the greeting and the main action on the left, one share as a solid ring with real depth on the
 * right, and up to two figures floating in front of it. It turns slightly towards the pointer. The ring stays close to face-on and its
 * value is written in the middle, so the depth never changes what it says.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { CountUp } from "@/components/ui";
import { useTilt } from "@/hooks/useTilt";

const LAYERS = [0, 1, 2, 3, 4, 5, 6, 7];
export type HeroFact = { label: string; value: number; to?: string };

export function Hero3D({ title, text, actions, ring, facts = [], inPage }: { title: string; text?: ReactNode; actions?: ReactNode; ring: { value: number | null | undefined; label: string }; facts?: HeroFact[]; /** The page already has its heading above. */ inPage?: boolean }) {
  const ref = useTilt<HTMLElement>(9);
  const v = ring.value == null ? null : Math.max(0, Math.min(100, ring.value));
  return (
    <header ref={ref} className="hero3d">
      <div className="hero3d-text">
        {inPage ? <h2>{title}</h2> : <h1>{title}</h1>}
        {text && <p className="mt-2 max-w-lg text-[15px] text-indigo-100/80">{text}</p>}
        {actions && <div className="hero3d-actions mt-6 flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="hero3d-stage">
        <div className="hero3d-world">
          <div className="hero3d-ring" role="img" aria-label={`${ring.label}: ${v == null ? "no data yet" : `${Math.round(v * 10) / 10}%`}`}>
            {LAYERS.map((i) => <svg key={i} viewBox="0 0 120 120" aria-hidden style={{ transform: `translateZ(${(i - 7) * 3.2}px)` }} data-front={i === 7 || undefined}>
              <circle cx="60" cy="60" r="47" pathLength={100} className="hero3d-track" />
              {!!v && <circle cx="60" cy="60" r="47" pathLength={100} className="hero3d-arc" style={{ strokeDasharray: `${v} 100` }} />}
            </svg>)}
            <span className="hero3d-value" aria-hidden><b>{v == null ? "–" : <CountUp value={v} decimals={Number.isInteger(v) ? 0 : 1} suffix="%" />}</b><span>{ring.label}</span></span>
          </div>
          {facts.slice(0, 2).map((f, i) => {
            const body = <><b><CountUp value={f.value} /></b><span>{f.label}</span></>;
            return <div key={f.label} className="hero3d-fact" data-side={i ? "low" : "high"}>{f.to ? <Link to={f.to}>{body}</Link> : <div>{body}</div>}</div>;
          })}
        </div>
      </div>
    </header>
  );
}
