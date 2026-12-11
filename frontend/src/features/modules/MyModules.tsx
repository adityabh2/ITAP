/**
 * Employee "My Modules" page: modules an administrator assigned to me (progress, materials) and, read-only, the
 * modules my exams draw questions from. Employees never create or edit modules; questions are never shown here.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CalendarDays, Lock } from "lucide-react";
import { Card, PageHeader } from "@/components/ui";
import { get } from "@/services/api-client";
import { AddModuleButton, ModuleCard, type WorkModule } from "@/features/modules/components";
import { CreateModuleDialog } from "@/features/modules/CreateModuleDialog";
import MyLearning from "@/features/learning/MyLearning";
import { examApi, fmtExamDate } from "@/features/modules/api";

export default function MyModules() {
  const [creating, setCreating] = useState(false);
  return (
    <div>
      <PageHeader title="My Modules" description="Modules assigned to you, modules you added yourself, your progress and your next exam."
        actions={<AddModuleButton label="Add module" onClick={() => setCreating(true)} />} />
      {creating && <CreateModuleDialog onClose={() => setCreating(false)} invalidate={[["modules"]]} />}
      <NextExamCard />
      <MyLearning embedded />
      <ExamModules />
    </div>
  );
}

/** Read-only: the modules my module exams take questions from. Hidden when there are none. */
function ExamModules() {
  const q = useQuery({ queryKey: ["modules", "mine"], queryFn: () => get<WorkModule[]>("/modules?mine=true") });
  const list = (q.data ?? []).filter((m) => m.status === "active" || m.status === "paused");
  const waiting = (q.data ?? []).filter((m) => m.status === "pending");
  if (!list.length && !waiting.length) return null;
  return (
    <section className="mt-8" aria-labelledby="exam-modules">
      {waiting.length > 0 && (
        <div className="mb-8">
          <h2 className="font-display text-base font-semibold text-slate-900">Waiting for approval</h2>
          <p className="mb-3 mt-0.5 text-sm text-slate-500">Modules you added. An administrator approves a module before it is used; only a Super Administrator can delete one.</p>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {waiting.map((m) => <ModuleCard key={m.id} m={m} />)}
          </div>
        </div>
      )}
      {list.length > 0 && <>
      <h2 id="exam-modules" className="font-display text-base font-semibold text-slate-900">Modules you are examined on</h2>
      <p className="mb-3 mt-0.5 text-sm text-slate-500">Set by your administrators. Your module exams take questions from these.</p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {list.map((m) => <ModuleCard key={m.id} m={m} />)}
      </div>
      <p className="mt-4 flex items-center gap-2 text-xs text-slate-500"><Lock className="h-3.5 w-3.5" /> Questions and answers are never shown outside an exam.</p>
      </>}
    </section>
  );
}

/** My next fortnightly module exam and whether enough questions are ready for me (counts only). */
function NextExamCard() {
  const q = useQuery({ queryKey: ["module-exams", "mine"], queryFn: examApi.mine });
  const d = q.data;
  if (!d || !d.enabled || !d.sits_exam) return null;
  const next = d.next_exams[0];
  return (
    <Card className="mb-4 flex flex-wrap items-center gap-3 px-4 py-3">
      <CalendarDays className="h-5 w-5 text-accent-600" />
      <div className="min-w-0 flex-1 text-sm text-slate-700">
        <b>Next module exam: {fmtExamDate(next?.date)}</b>
        {next && <> at {new Date(next.opens_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</>}
        {" · "}{d.questions_per_exam} questions from your modules · {d.duration_minutes} min
      </div>
      <span className={d.status === "ok" ? "text-xs font-semibold text-emerald-700" : "text-xs font-semibold text-amber-700"}>
        {d.status === "ok" ? "Your questions are ready" : "Questions are being prepared for your modules"}
      </span>
    </Card>
  );
}
