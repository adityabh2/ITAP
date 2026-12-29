/** One application as a card. "Move" turns the card over: the allowed next steps are on its back, and choosing one turns it back. */
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { ArrowLeft, ArrowRightLeft } from "lucide-react";
import { Badge, Button } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { useAction } from "@/hooks/useApi";
import { useTilt } from "@/hooks/useTilt";
import { post } from "@/services/api-client";
import { fmtDate } from "@/utils";
import { AccessBadge } from "./Credentials";
import { AccessTimes } from "./Invitations";
import { stepStyle } from "./StageSteps";
import { PIPELINE, RECRUITMENT_KEYS, STAGE_LABELS, initials, stageTone, stepOf, type Application } from "./model";

/** Rejected, withdrawn and closed: the last column. */
const LEAVES = PIPELINE.length - 1;
/** The side facing away can be neither reached with the keyboard nor read aloud. */
const away = (hidden: boolean) => (hidden ? ({ inert: "", "aria-hidden": true } as Record<string, unknown>) : {});

export function CandidateCard({ a, index, manage, onOpen }: { a: Application; index: number; manage: boolean; onOpen: () => void }) {
  const card = useTilt<HTMLLIElement>(5);
  const [turned, setTurned] = useState(false);
  const [moved, setMoved] = useState(false);
  const back = useRef<HTMLDivElement>(null), moveButton = useRef<HTMLButtonElement>(null), touched = useRef(false);
  const move = useAction((to: string) => post(`/recruitment/applications/${a.id}/stage`, { stage: to }), {
    success: `${a.candidate} moved`, invalidate: RECRUITMENT_KEYS, onSuccess: () => { setMoved(true); setTurned(false); } });
  const turn = (to: boolean) => { touched.current = true; if (to) { move.reset(); setMoved(false); } setTurned(to); };
  // The keyboard follows the side that faces the reader, but only after this card was turned.
  useEffect(() => {
    if (!touched.current) return;
    (turned ? back.current?.querySelector<HTMLElement>("[data-choice]") : moveButton.current)?.focus({ preventScroll: true });
  }, [turned]);
  const step = stepOf(a.stage), left = step === LEAVES;
  const inOrder = [...a.next_stages].sort((x, y) => stepOf(x) - stepOf(y));
  const onward = inOrder.filter((s) => stepOf(s) !== LEAVES), leaving = inOrder.filter((s) => stepOf(s) === LEAVES);
  const movable = manage && a.next_stages.length > 0;
  return (
    <li ref={card} className="person" data-glide={a.id} style={{ ...stepStyle(step), "--n": Math.min(index, 11) } as CSSProperties}>
      <div className="person-turn" data-turned={turned || undefined}>
        <div className="person-side" data-left={left || undefined} {...away(turned)}>
          <button type="button" className="person-open" onClick={onOpen}>
            <span aria-hidden className="person-face">{initials(a.candidate)}</span>
            <span className="min-w-0">
              <span className="person-name">{a.candidate}</span>
              <span className="block truncate text-xs text-slate-500">{a.email}</span>
            </span>
          </button>
          <p className="mt-3 truncate text-sm text-slate-700" title={a.job}>{a.job}</p>
          <div className="mt-3 flex items-center justify-between gap-2">
            <span data-moved={moved || undefined} className="person-stage"><Badge tone={stageTone(a.stage)}>{STAGE_LABELS[a.stage] ?? a.stage}</Badge></span>
            <span className="text-xs text-slate-500">Applied {fmtDate(a.applied_at)}</span>
          </div>
          <span aria-hidden className="person-way">{PIPELINE.slice(0, -1).map((p, i) => <i key={p.label} data-on={(!left && i <= step) || undefined} style={stepStyle(i)} />)}</span>
          <div className="mt-auto flex items-end justify-between gap-2 pt-4">
            <div className="min-w-0">{a.access_status ? <><span className="mr-1.5 text-xs text-slate-500">Sign-in</span><AccessBadge status={a.access_status} /><AccessTimes a={a} /></>
              : <span className="text-xs text-slate-500">No assessment</span>}</div>
            {movable && <Button ref={moveButton} size="sm" variant="secondary" aria-label={`Move ${a.candidate}`} onClick={() => turn(true)}><ArrowRightLeft aria-hidden className="h-3.5 w-3.5" /> Move</Button>}
          </div>
        </div>
        {movable && (
          <div ref={back} className="person-side person-back" role="group" aria-label={`Move ${a.candidate} to`} {...away(!turned)}
            onKeyDown={(e) => { if (e.key === "Escape" && !move.isPending) { e.stopPropagation(); turn(false); } }}>
            <div className="flex items-center justify-between gap-2">
              <p className="min-w-0 truncate text-sm font-semibold text-slate-900">Move {a.candidate} to</p>
              <Button size="sm" variant="ghost" disabled={move.isPending} onClick={() => turn(false)}><ArrowLeft aria-hidden className="h-3.5 w-3.5" /> Back</Button>
            </div>
            {[onward, leaving].map((group, i) => group.length > 0 && <div key={i} className={i ? "mt-auto flex flex-wrap gap-2 pt-3" : "mt-3 flex flex-wrap gap-2"}>
              {group.map((s) => (
                <button key={s} type="button" data-choice className="person-choice" data-left={i === 1 || undefined} style={stepStyle(stepOf(s))}
                  disabled={move.isPending} aria-busy={(move.isPending && move.variables === s) || undefined} onClick={() => move.mutate(s)}>{STAGE_LABELS[s] ?? s}</button>
              ))}
            </div>)}
            <InlineError error={move.error} />
          </div>
        )}
      </div>
    </li>
  );
}
