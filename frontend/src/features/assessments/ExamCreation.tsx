/** One question first: who is it for? Each answer opens its own flow, so employees and candidates never share a form. */
import { ArrowRight, Briefcase, Clock3, LayoutTemplate, Users } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button, Card } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { clearLocalDraft, readLocalDraft } from "@/features/assessments/studio/draft";
import { fmtDateTime } from "@/utils";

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

export default function ExamCreation() {
  const { can } = useAuth();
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
      <div className="rise-in grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Choice to="/admin/assess/quick" icon={<Users />} title="Create Internal Examination" steps={["Audience", "Skills & questions", "Schedule"]}
          text="For employees, once or repeating. Three short steps; proctoring and the rest are already set." />
        {can("recruitment.manage") && <Choice to="/admin/recruitment/create" icon={<Briefcase />} title="Create Recruitment Assessment" steps={["Job", "Candidates", "Resume skills", "Questions", "Schedule", "Preview", "Publish"]}
          text="For candidates of a job. Questions follow the job's skills and, if you choose, skills found in their resumes." />}
      </div>
      <p className="flex flex-wrap items-center gap-x-2 text-sm text-slate-500"><LayoutTemplate aria-hidden className="h-4 w-4" /> Need more control? <Link to="/admin/assess/create" className="font-medium text-accent-700 hover:underline">Full builder</Link> <Link to="/admin/assess/new" className="font-medium text-accent-700 hover:underline">Advanced Studio</Link> <Link to="/admin/assess/templates" className="font-medium text-accent-700 hover:underline">Browse templates</Link></p>
    </div>
  );
}
