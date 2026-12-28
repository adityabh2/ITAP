/** The last look before an examination goes out: who, what, when and what people are told. Every part leads back to where it is changed. */
import { CalendarClock, ListChecks, Mail, Pencil, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui";
import { UpcomingDates } from "@/features/assessment-automation/UpcomingDates";
import { fmtDateTime } from "@/utils";
import { FREQUENCIES, whenOf, type Quick } from "./quick";
import { LEVELS, type Cfg, type Sec, type TabRule } from "./studio/api";

/** What happens when somebody leaves the examination window, as the template has it. */
const LEAVING: Record<TabRule, string> = { end_now: "Leaving the page ends the examination", end_third: "Two warnings, then the examination ends", warn_only: "Leaving the page is warned about and noted" };
function watched(s: Sec): string {
  const on = [s.require_camera && "camera", s.require_microphone && "microphone", s.require_fullscreen && "fullscreen"].filter(Boolean).join(", ");
  return `Proctored${on ? `: ${on}` : ""}. ${LEAVING[s.tab_switch]}`;
}
const openFor = (h: number) => (h % 24 ? `${h} hours` : h === 24 ? "1 day" : `${h / 24} days`);

export function QuickReview({ q, cfg, total, departments, skills, campaign, template, onEdit }: { q: Quick; cfg: Cfg; total: number | null; departments: string[]; skills: string[]; campaign?: string; template: string; onEdit: (step: number) => void }) {
  const repeat = q.often !== "once", n = q.own ? q.question_ids.length : cfg.questions;
  return (
    <div>
      <h2 className="text-xl font-semibold text-slate-900">Check it once more</h2>
      <p className="mt-1 text-sm text-slate-600">{repeat ? "Nothing is sent now. TALVO prepares each date three days ahead." : q.start === "now" ? "It opens as soon as you publish." : "People are told when you publish."}</p>
      <dl className="mt-6 divide-y divide-slate-100 border-y border-slate-100">
        <Part icon={<Users />} title="Who" step={0} onEdit={onEdit}>
          <b>{total} {total === 1 ? "person" : "people"}</b>{departments.length > 0 && <span>{departments.slice(0, 6).join(", ")}{departments.length > 6 ? ` and ${departments.length - 6} more departments` : ""}</span>}{campaign && <span>Campaign: {campaign}</span>}
        </Part>
        <Part icon={<ListChecks />} title="What" step={1} onEdit={onEdit}>
          <b>{q.name.trim()}</b>
          <span>{n} {n === 1 ? "question" : "questions"} in {cfg.duration_minutes} minutes{q.own ? "" : `, ${LEVELS.find((l) => l.key === cfg.level)?.label.toLowerCase()} level`}. Pass mark {cfg.pass_percentage}%</span>
          <span>{q.own ? "Your own questions, the same for everyone" : q.personal ? "Each person's own skills" : skills.join(", ")}</span>
          <span>{cfg.mode === "proctored" ? watched(cfg.security) : "Not proctored"}</span>
          <span>Settings from “{template}”</span>
        </Part>
        <Part icon={<CalendarClock />} title="When" step={2} onEdit={onEdit}>
          <b>{!repeat ? (q.start === "now" ? "Now" : fmtDateTime(`${q.date}T${q.time}`)) : FREQUENCIES.find((x) => x.key === q.often)!.label}</b>
          <span>Open for {openFor(q.window_hours)} each time{q.until && repeat ? `, until ${q.until}` : ""}</span>
          {repeat && <div className="pt-2"><UpcomingDates when={whenOf(q)} /></div>}
          {repeat && <span>{q.approval ? "You approve each one before anybody is told" : "Published by itself. If questions are missing it waits and tells you"}</span>}
        </Part>
        <Part icon={<Mail />} title="Messages">
          <span>A notice when it is published{repeat || q.start === "date" ? ", then reminders one day and one hour before it opens" : ""}. By e-mail too when a mail server is set up.</span>
        </Part>
      </dl>
    </div>
  );
}

function Part({ icon, title, step, onEdit, children }: { icon: ReactNode; title: string; step?: number; onEdit?: (step: number) => void; children: ReactNode }) {
  return (
    <div className="review-part">
      <dt><span aria-hidden className="review-icon">{icon}</span>{title}</dt>
      <dd>{children}</dd>
      {step !== undefined && onEdit && <Button size="sm" variant="ghost" onClick={() => onEdit(step)} aria-label={`Change: ${title}`}><Pencil className="h-3.5 w-3.5" aria-hidden /> Change</Button>}
    </div>
  );
}
