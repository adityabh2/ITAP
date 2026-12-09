/** The builder's "Questions needed" box, driven by POST /assessment-templates/precheck: one plain sentence, what is
 * missing, and one-click fixes that each resolve the shortfall on their own. */
import { AlertTriangle, CheckCircle2, CircleDashed, Info, ListChecks, Minus, Repeat, Sparkles, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui";
import type { FixKind, Precheck } from "./api";

const FIX_ICON: Record<FixKind, ReactNode> = {
  generate: <Sparkles className="h-3.5 w-3.5" />, allow_repeats: <Repeat className="h-3.5 w-3.5" />, shared_paper: <Users className="h-3.5 w-3.5" />,
  lower: <Minus className="h-3.5 w-3.5" />, choose: <ListChecks className="h-3.5 w-3.5" />,
};

export function ShortfallPanel({ check, loading, onFix, repeats = false }: {
  check: Precheck | undefined; loading: boolean; onFix: (kind: FixKind, value: number | null) => void; repeats?: boolean;
}) {
  if (!check) {
    return loading ? <p className="mb-4 flex items-center gap-1.5 text-xs text-slate-400"><CircleDashed className="h-3.5 w-3.5 animate-spin" /> Checking every person can get a full paper…</p> : null;
  }
  if (check.ok) {
    return (
      <div className="mb-4 space-y-1.5">
        <p className="flex items-center gap-1.5 text-sm font-medium text-teal-700"><CheckCircle2 className="h-4 w-4" />
          Enough questions: every one of the {check.people_count || "chosen"} {check.people_count === 1 ? "person" : "people"} gets a full paper{repeats ? " (questions they had before may repeat)" : " of new questions"}.</p>
        {check.advice.map((a) => <p key={a} className="flex items-start gap-1.5 text-xs text-slate-500"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{a}.</p>)}
      </div>
    );
  }
  return (
    <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950 animate-fade-in" role="alert">
      <div className="flex gap-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
        <div className="min-w-0 flex-1">
          <p><b>{check.message.split(":")[0]}:</b>{check.message.slice(check.message.indexOf(":") + 1)}</p>
          {check.rows.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {Array.from(new Map(check.rows.map((r) => [r.label, r])).values()).slice(0, 8).map((r) => (
                <span key={r.label} className="rounded-full bg-white/80 px-2 py-0.5 text-xs text-amber-900 ring-1 ring-amber-200">{r.label}: <b>{r.missing}</b> short</span>
              ))}
            </div>
          )}
          {check.advice.map((a) => <p key={a} className="mt-1 text-xs text-amber-800">{a}.</p>)}
          <div className="mt-3 flex flex-wrap gap-1.5">
            {check.fixes.map((f, i) => (
              <Button key={f.kind} size="sm" variant={i === 0 ? "primary" : "secondary"} onClick={() => onFix(f.kind, f.value)}>{FIX_ICON[f.kind]} {f.label}</Button>
            ))}
          </div>
          <p className="mt-2 text-xs text-amber-800">You can still save a draft; publishing and scheduling wait until this is fixed.</p>
        </div>
      </div>
    </div>
  );
}
