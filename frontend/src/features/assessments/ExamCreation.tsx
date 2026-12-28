/** Where an examination begins: once, repeating, for candidates, or from a template. Employees and candidates never share a form. */
import { ArrowRight, Briefcase, Clock3, LayoutTemplate, Repeat, Users } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button, Card } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useTemplateList } from "@/features/assessments/studio/api";
import { TemplateIcon } from "@/features/assessments/studio/Templates";
import { clearLocalDraft, readLocalDraft } from "@/features/assessments/studio/draft";
import { cn, fmtDateTime } from "@/utils";

function Choice({ to, icon, title, text, steps }: { to: string; icon: ReactNode; title: string; text: string; steps: string[] }) {
  return (
    <Link to={to} className="big-choice">
      <span aria-hidden className="big-choice-art [&>svg]:h-6 [&>svg]:w-6">{icon}</span>
      <h2 className="mt-5 text-xl font-semibold text-slate-900">{title}</h2>
      <p className="mt-2 text-sm text-slate-600">{text}</p>
      <p className="mt-5 text-xs leading-relaxed text-slate-500">{steps.join(" → ")}</p>
      <span className="mt-6 inline-flex items-center gap-1.5 text-sm font-semibold text-accent-700">Start <ArrowRight aria-hidden className="go h-4 w-4" /></span>
    </Link>
  );
}

/** Ready-made settings, the most used first. One click opens Quick Create with them filled in. */
function StartFrom() {
  const list = useTemplateList().data ?? [];
  const best = list.filter((t) => !t.standard && t.key !== "custom").sort((a, b) => b.usage_count - a.usage_count).slice(0, 8);
  if (!best.length) return null;
  return (
    <section aria-labelledby="start-from">
      <div className="mb-3 flex items-baseline justify-between gap-3"><h2 id="start-from" className="text-base font-semibold text-slate-900">Start from a template</h2>
        <Link to="/admin/assess/templates" className="text-sm font-medium text-accent-700 hover:underline">All {list.length} templates</Link></div>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">{best.map((t) => (
        <li key={t.key}><Link to={`/admin/assess/quick?template=${encodeURIComponent(t.key)}`} className="template-start">
          <TemplateIcon t={t} size="sm" />
          <span className="min-w-0"><b className="block text-sm font-semibold text-slate-900">{t.name}</b><span className="text-xs text-slate-500">{t.questions} questions, {t.duration_minutes} min</span></span>
        </Link></li>))}</ul>
    </section>
  );
}

export default function ExamCreation() {
  const { can } = useAuth();
  const both = can("recruitment.manage");
  const saved = useMemo(() => readLocalDraft(), []);
  const [draft, setDraft] = useState(saved);
  return (
    <div className="space-y-5">
      {draft && (
        <Card className="flex flex-wrap items-center gap-3 px-5 py-4">
          <Clock3 aria-hidden className="h-5 w-5 text-slate-400" />
          <p className="min-w-0 flex-1 text-sm text-slate-700">You have an unfinished examination{draft.name ? <>: <b className="font-semibold text-slate-900">{draft.name}</b></> : ""}, saved {fmtDateTime(draft.savedAt)}.</p>
          <Button size="sm" variant="ghost" onClick={() => { clearLocalDraft(); setDraft(null); }}>Discard</Button>
          <Button size="sm" asChild><Link to="/admin/assess/create?resume=1">Continue it</Link></Button>
        </Card>
      )}
      <div className={cn("rise-in grid grid-cols-1 gap-5 lg:grid-cols-2", both && "2xl:grid-cols-3")}>
        <Choice to="/admin/assess/quick" icon={<Users />} title="Create Internal Examination" steps={["Audience", "Skills & questions", "Schedule", "Review"]}
          text="For employees, now or on a date. Proctoring and the rest are already set." />
        <Choice to="/admin/assess/quick?often=weekly" icon={<Repeat />} title="Create Recurring Test" steps={["Every week", "Every two weeks", "Every month"]}
          text="Set it once. TALVO prepares each date with new questions, and you approve it or let it publish by itself." />
        {both && <Choice to="/admin/recruitment/create" icon={<Briefcase />} title="Create Recruitment Assessment" steps={["Job", "Candidates", "Resume skills", "Questions", "Schedule", "Preview", "Publish"]}
          text="For candidates of a job. Questions follow the job's skills and, if you choose, skills found in their resumes." />}
      </div>
      <StartFrom />
      <p className="flex flex-wrap items-center gap-x-2 text-sm text-slate-500"><LayoutTemplate aria-hidden className="h-4 w-4" /> Need more control? <Link to="/admin/assess/create" className="font-medium text-accent-700 hover:underline">Full builder</Link> <Link to="/admin/assess/new" className="font-medium text-accent-700 hover:underline">Advanced Studio</Link></p>
    </div>
  );
}
