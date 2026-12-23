/**
 * The settings every template (and every exam made from one) carries. The essentials are always visible; scoring,
 * exam behaviour and security & proctoring sit under "More settings", closed by default.
 */
import {
  BookOpenCheck, Camera, ChevronDown, Copy, Gauge, Maximize, MessageSquareWarning, Mic, MousePointerClick, ScanFace,
  ShieldCheck, SlidersHorizontal, Timer,
} from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { cn } from "@/utils";
import { difficultyOf, levelMix, levelOfMix, LEVELS, mixCounts, proctoredSecurity, QTYPES, type Cfg, type Sec } from "./api";

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={cn("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500 focus-visible:ring-offset-2",
        checked ? "bg-accent-600" : "bg-slate-300", disabled && "cursor-not-allowed opacity-50")}>
      <span className={cn("inline-block h-4 w-4 rounded-full bg-white shadow transition-transform duration-200", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}

function Row({ icon, label, hint, children, disabled }: { icon?: ReactNode; label: string; hint?: string; children: ReactNode; disabled?: boolean }) {
  return (
    <div className={cn("flex items-center gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2.5", disabled && "opacity-60")}>
      {icon && <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-slate-100 text-slate-500 [&>svg]:h-4 [&>svg]:w-4">{icon}</span>}
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium text-slate-900">{label}</span>
        {hint && <span className="block text-xs text-slate-500">{hint}</span>}
      </span>
      {children}
    </div>
  );
}

/** Normal / proctored switch plus every security toggle. */
export function SecurityFields({ cfg, set }: { cfg: Cfg; set: (p: Partial<Cfg>) => void }) {
  const sec = cfg.security;
  const s = (p: Partial<Sec>) => set({ security: { ...sec, ...p } });
  const normal = cfg.mode === "normal";
  const before = useRef<Sec | null>(null);  // the browser rules to go back to when Proctored is chosen by mistake
  const choose = (mode: Cfg["mode"]) => {
    if (mode === cfg.mode) return;
    if (mode === "proctored") { before.current = sec; set({ mode, security: proctoredSecurity(sec) }); }
    else set({ mode, ...(before.current ? { security: before.current } : {}) });
  };
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Exam mode">
        {([["normal", "Normal", "No camera or microphone. Browser rules only.", <BookOpenCheck key="n" />],
          ["proctored", "Proctored", "Camera and microphone checked before and during the exam.", <ShieldCheck key="p" />]] as const).map(([v, l, h, icon]) => (
          <button key={v} type="button" role="radio" aria-checked={cfg.mode === v}
            onClick={() => choose(v)}
            className={cn("flex items-start gap-3 rounded-xl border p-3 text-left transition-all duration-200",
              cfg.mode === v ? "border-accent-500 bg-accent-50/70 ring-1 ring-accent-500" : "border-slate-200 hover:border-slate-300 hover:bg-slate-50")}>
            <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg [&>svg]:h-4 [&>svg]:w-4", cfg.mode === v ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-500")}>{icon}</span>
            <span><span className="block text-sm font-semibold text-slate-900">{l}</span><span className="block text-xs text-slate-500">{h}</span></span>
          </button>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        <Row icon={<Camera />} label="Camera required" hint="Checked before start, watched throughout" disabled={normal}>
          <Switch label="Camera required" checked={!normal && sec.require_camera} disabled={normal} onChange={(v) => s({ require_camera: v })} />
        </Row>
        <Row icon={<Mic />} label="Microphone required" hint="Checked before start, watched throughout" disabled={normal}>
          <Switch label="Microphone required" checked={!normal && sec.require_microphone} disabled={normal} onChange={(v) => s({ require_microphone: v })} />
        </Row>
        <Row icon={<ScanFace />} label="Snapshots on flags" hint="A camera picture is kept when something is flagged" disabled={normal}>
          <Switch label="Snapshots on flags" checked={!normal && sec.snapshots} disabled={normal} onChange={(v) => s({ snapshots: v })} />
        </Row>
        <Row icon={<Maximize />} label="Full screen" hint="Leaving full screen is recorded and warned">
          <Switch label="Full screen" checked={sec.require_fullscreen} onChange={(v) => s({ require_fullscreen: v })} />
        </Row>
        <Row icon={<Copy />} label="Block copy & paste" hint="Copy, cut and paste are blocked">
          <Switch label="Block copy and paste" checked={sec.block_copy_paste} onChange={(v) => s({ block_copy_paste: v })} />
        </Row>
        <Row icon={<MousePointerClick />} label="Block right-click" hint="The context menu is disabled">
          <Switch label="Block right-click" checked={sec.block_right_click} onChange={(v) => s({ block_right_click: v })} />
        </Row>
        <Row icon={<MessageSquareWarning />} label="Review before results" hint="A reviewer clears flags before scores show">
          <Switch label="Review flagged attempts before results" checked={sec.manual_review} onChange={(v) => s({ manual_review: v })} />
        </Row>
        <Row icon={<Timer />} label="Device recovery grace" hint="Seconds to reconnect a lost camera or mic" disabled={normal}>
          <Input type="number" min={0} max={600} className="w-20" disabled={normal} aria-label="Device recovery grace seconds"
            value={sec.grace_seconds} onChange={(e) => s({ grace_seconds: Math.max(0, Math.min(600, Number(e.target.value) || 0)) })} />
        </Row>
      </div>
      <Field label="When someone switches tab or window">
        <Select value={sec.tab_switch} onChange={(e) => s({ tab_switch: e.target.value as Sec["tab_switch"] })}>
          <option value="warn_only">Warn and flag for review (never ends the exam)</option>
          <option value="end_third">Warn twice, submit automatically on the third time</option>
          <option value="end_now">Submit automatically the first time</option>
        </Select>
      </Field>
      {!normal && !sec.require_camera && !sec.require_microphone && (
        <p className="text-xs font-medium text-amber-700">A proctored exam needs the camera, the microphone or both. Switch to Normal otherwise.</p>
      )}
    </div>
  );
}

/** Exam level: four named mixes. Moving a difficulty slider afterwards keeps the level and shows "Custom mix". */
export function LevelPicker({ cfg, set }: { cfg: Cfg; set: (p: Partial<Cfg>) => void }) {
  const custom = levelOfMix(cfg.mix_shares) !== cfg.level;
  return (
    <div>
      <div className="mb-1.5 flex items-center gap-2">
        <span className="label mb-0">Exam level</span>
        {custom && <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">Custom mix</span>}
      </div>
      <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-slate-100 p-1 sm:grid-cols-4" role="radiogroup" aria-label="Exam level">
        {LEVELS.map((l) => (
          <button key={l.key} type="button" role="radio" aria-checked={cfg.level === l.key}
            onClick={() => set({ level: l.key, mix_shares: levelMix(l.key) })}
            className={cn("rounded-lg px-3 py-2 text-left transition-all duration-200",
              cfg.level === l.key ? "bg-white shadow-raised ring-1 ring-accent-500" : "hover:bg-white/60")}>
            <span className={cn("block text-sm font-semibold", cfg.level === l.key ? "text-accent-700" : "text-slate-700")}>{l.label}</span>
            <span className="block text-[11px] text-slate-500">{l.hint}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** Difficulty mix as three linked sliders plus a stacked preview bar. */
export function DifficultyMix({ cfg, set, exact }: { cfg: Cfg; set: (p: Partial<Cfg>) => void; /** Papers never move away from this mix. */ exact?: boolean }) {
  const pct = { easy: Math.round(cfg.mix_shares.easy * 100), medium: Math.round(cfg.mix_shares.medium * 100), hard: Math.round(cfg.mix_shares.hard * 100) };
  const counts = mixCounts(cfg);
  const change = (k: "easy" | "medium" | "hard", v: number) => {
    const others = (["easy", "medium", "hard"] as const).filter((x) => x !== k);
    const rest = 100 - v;
    const curRest = pct[others[0]] + pct[others[1]];
    const a = curRest ? Math.round(rest * pct[others[0]] / curRest) : Math.round(rest / 2);
    const next = { [k]: v, [others[0]]: a, [others[1]]: rest - a } as Record<"easy" | "medium" | "hard", number>;
    set({ mix_shares: { easy: next.easy / 100, medium: next.medium / 100, hard: next.hard / 100 } });
  };
  const colors = { easy: "bg-teal-500", medium: "bg-accent-500", hard: "bg-violet-600" };
  return (
    <div className="space-y-3">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100" aria-hidden>
        {(["easy", "medium", "hard"] as const).map((k) => <div key={k} className={cn(colors[k], "transition-all duration-300")} style={{ width: `${pct[k]}%` }} />)}
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {(["easy", "medium", "hard"] as const).map((k) => (
          <label key={k} className="block">
            <span className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span className="flex items-center gap-1.5"><span className={cn("h-2 w-2 rounded-full", colors[k])} />{k[0].toUpperCase() + k.slice(1)}</span>
              <span className="tabular-nums text-slate-900">{pct[k]}% · {counts[k]} q</span>
            </span>
            <input type="range" min={0} max={100} step={5} value={pct[k]} onChange={(e) => change(k, Number(e.target.value))}
              className="mt-1.5 w-full accent-[var(--brand)]" aria-label={`${k} share`} />
          </label>
        ))}
      </div>
      <p className="text-xs text-slate-500">Overall: <b className="text-slate-700">{difficultyOf(cfg.mix_shares)}</b>.{exact ? " Every paper has exactly this mix." : " If a level runs short, the gap is filled from the same skill."}</p>
    </div>
  );
}

export function QuestionTypes({ cfg, set }: { cfg: Cfg; set: (p: Partial<Cfg>) => void }) {
  const any = cfg.qtypes.length === 0;
  const toggle = (k: (typeof QTYPES)[number]["key"]) =>
    set({ qtypes: cfg.qtypes.includes(k) ? cfg.qtypes.filter((x) => x !== k) : [...cfg.qtypes, k] });
  return (
    <div className="flex flex-wrap gap-1.5">
      <button type="button" aria-pressed={any} onClick={() => set({ qtypes: [] })}
        className={cn("rounded-full border px-3 py-1 text-xs font-medium transition-colors", any ? "border-accent-500 bg-accent-600 text-white" : "border-slate-200 text-slate-600 hover:bg-slate-50")}>Any type</button>
      {QTYPES.map((q) => {
        const on = cfg.qtypes.includes(q.key);
        return (
          <button key={q.key} type="button" aria-pressed={on} onClick={() => toggle(q.key)}
            className={cn("rounded-full border px-3 py-1 text-xs font-medium transition-colors", on ? "border-accent-500 bg-accent-50 text-accent-800" : "border-slate-200 text-slate-600 hover:bg-slate-50")}>{q.label}</button>
        );
      })}
    </div>
  );
}

export function Essentials({ cfg, set }: { cfg: Cfg; set: (p: Partial<Cfg>) => void }) {
  const num = (k: "questions" | "duration_minutes" | "pass_percentage", min: number, max: number) => (e: React.ChangeEvent<HTMLInputElement>) =>
    set({ [k]: Math.max(min, Math.min(max, Number(e.target.value) || min)) } as Partial<Cfg>);
  return (
    <div className="grid grid-cols-3 gap-3">
      <Field label="Questions"><Input type="number" min={1} max={100} value={cfg.questions} onChange={num("questions", 1, 100)} /></Field>
      <Field label="Duration (min)"><Input type="number" min={5} max={480} value={cfg.duration_minutes} onChange={num("duration_minutes", 5, 480)} /></Field>
      <Field label="Pass mark %"><Input type="number" min={1} max={100} value={cfg.pass_percentage} onChange={num("pass_percentage", 1, 100)} /></Field>
    </div>
  );
}

function Collapsible({ icon, title, hint, children, open, onToggle }: { icon: ReactNode; title: string; hint: string; children: ReactNode; open: boolean; onToggle: () => void }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <button type="button" aria-expanded={open} onClick={onToggle} className="flex w-full items-center gap-3 px-4 py-3 text-left">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-slate-100 text-slate-600 [&>svg]:h-4 [&>svg]:w-4">{icon}</span>
        <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-slate-900">{title}</span><span className="block text-xs text-slate-500">{hint}</span></span>
        <ChevronDown className={cn("h-4 w-4 text-slate-400 transition-transform duration-200", open && "rotate-180")} />
      </button>
      {open && <div className="animate-fade-in border-t border-slate-100 p-4">{children}</div>}
    </div>
  );
}

/** Scoring, behaviour and security: hidden by default ("More settings"). */
export function AdvancedSettings({ cfg, set, defaultOpen = false }: { cfg: Cfg; set: (p: Partial<Cfg>) => void; defaultOpen?: boolean }) {
  const [open, setOpen] = useState<Record<string, boolean>>({ scoring: defaultOpen, behaviour: false, security: false });
  const t = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));
  return (
    <div className="space-y-2">
      <Collapsible icon={<Gauge />} title="Scoring" hint={`Pass ${cfg.pass_percentage}% · ${cfg.negative_marking ? "negative marking" : "no negative marking"} · ${cfg.max_attempts} attempt${cfg.max_attempts > 1 ? "s" : ""}`} open={open.scoring} onToggle={() => t("scoring")}>
        <div className="space-y-2">
          <Row label="Negative marking" hint="Wrong answers lose the question's negative marks"><Switch label="Negative marking" checked={cfg.negative_marking} onChange={(v) => set({ negative_marking: v })} /></Row>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Multiple-answer questions">
              <Select value={cfg.multi_select} onChange={(e) => set({ multi_select: e.target.value as Cfg["multi_select"] })}>
                <option value="exact">Full marks only when every choice is right</option>
                <option value="partial">Partial marks for each right choice</option>
              </Select>
            </Field>
            <Field label="Attempts allowed"><Input type="number" min={1} max={10} value={cfg.max_attempts} onChange={(e) => set({ max_attempts: Math.max(1, Math.min(10, Number(e.target.value) || 1)) })} /></Field>
            <Field label="Results shown">
              <Select value={cfg.result_policy} onChange={(e) => set({ result_policy: e.target.value as Cfg["result_policy"] })}>
                <option value="immediate">Straight after submitting</option>
                <option value="after_close">After the exam closes</option>
                <option value="manual">When an admin releases them</option>
              </Select>
            </Field>
            <Row label="Show correct answers" hint="With the result"><Switch label="Show correct answers" checked={cfg.show_correct_answers} onChange={(v) => set({ show_correct_answers: v })} /></Row>
          </div>
        </div>
      </Collapsible>
      <Collapsible icon={<SlidersHorizontal />} title="Exam behaviour" hint={`${cfg.shuffle_questions ? "Shuffled" : "Fixed"} order · ${cfg.navigation === "free" ? "free navigation" : cfg.navigation === "sequential" ? "forward only" : "locked answers"} · ${cfg.unique_papers ? "different paper each" : "same paper"}`} open={open.behaviour} onToggle={() => t("behaviour")}>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <Row label="Randomise question order"><Switch label="Randomise question order" checked={cfg.shuffle_questions} onChange={(v) => set({ shuffle_questions: v })} /></Row>
          <Row label="Randomise answer options"><Switch label="Randomise answer options" checked={cfg.shuffle_options} onChange={(v) => set({ shuffle_options: v })} /></Row>
          <Row label="Never share a question between people" hint="Strict; needs a much larger pool. Off: people may share some, nobody gets one twice"><Switch label="Never share a question between people" checked={cfg.unique_papers} onChange={(v) => set({ unique_papers: v })} /></Row>
          <Field label="Navigation and answer review">
            <Select value={cfg.navigation} onChange={(e) => set({ navigation: e.target.value as Cfg["navigation"] })}>
              <option value="free">Move freely and review answers</option>
              <option value="sequential">Forward only, no going back</option>
              <option value="locked">Answers lock once given</option>
            </Select>
          </Field>
          <Field label="Instructions for employees" className="sm:col-span-2" hint="Shown on the briefing page before the exam starts">
            <Textarea rows={3} maxLength={4000} value={cfg.instructions} onChange={(e) => set({ instructions: e.target.value })} placeholder="e.g. Use your own work; calculators are allowed." />
          </Field>
        </div>
      </Collapsible>
      <Collapsible icon={<ShieldCheck />} title="Security & proctoring" hint={`${cfg.mode === "proctored" ? "Proctored (camera & mic)" : "Normal"} · tab switch: ${cfg.security.tab_switch === "warn_only" ? "warn" : cfg.security.tab_switch === "end_now" ? "submit" : "3 strikes"}`} open={open.security} onToggle={() => t("security")}>
        <SecurityFields cfg={cfg} set={set} />
      </Collapsible>
    </div>
  );
}
