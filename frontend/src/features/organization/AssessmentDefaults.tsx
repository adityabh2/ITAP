/** What new examinations and monthly reviews start with. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Button, Card, CardHeader, Checkbox, ErrorBox, Field, Input, Loading, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { get, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { RatingTab, WeightsTab } from "./Settings";

export default function AssessmentDefaults() {
  const { can } = useAuth();
  const exams = can("settings.manage");
  const [params, setParams] = useSearchParams();
  const first = exams ? "examinations" : "rating";
  const tab = params.get("tab") ?? first;
  return (
    <Tabs value={tab} onValueChange={(v) => setParams(v === first ? {} : { tab: v }, { replace: true })}>
      <TabsList>
        {exams && <TabsTrigger value="examinations">Examinations</TabsTrigger>}
        <TabsTrigger value="rating">Monthly ratings</TabsTrigger>
        <TabsTrigger value="weights">Rating weights</TabsTrigger>
      </TabsList>
      {exams && <TabsContent value="examinations"><ExaminationDefaults /></TabsContent>}
      <TabsContent value="rating"><RatingTab /></TabsContent>
      <TabsContent value="weights"><WeightsTab /></TabsContent>
    </Tabs>
  );
}

function ExaminationDefaults() {
  const q = useQuery({ queryKey: ["organization"], queryFn: () => get("/organization") });
  const [f, setF] = useState({ unique: true, days: "", reminders: "" });
  const [err, setErr] = useState<string | null>(null);
  const s = q.data?.settings;
  useEffect(() => {
    if (s) setF({ unique: s.unique_papers_default !== false, days: String(s.evidence_retention_days ?? ""), reminders: (s.exam_reminder_minutes ?? []).join(", ") });
  }, [s]);
  const save = useAction((b: unknown) => put("/organization/settings", b), { success: "Defaults saved", invalidate: [["organization"]] });
  const submit = () => {
    const days = Number(f.days);
    if (!Number.isInteger(days) || days < 1 || days > 3650) return setErr("Keep evidence for a whole number of days between 1 and 3650");
    const minutes = f.reminders.split(",").map((x) => x.trim()).filter(Boolean).map(Number);
    if (minutes.some((m) => !Number.isInteger(m) || m <= 0)) return setErr("Reminders must be whole minutes separated by commas");
    setErr(null);
    save.mutate({ unique_papers_default: f.unique, evidence_retention_days: days, exam_reminder_minutes: [...new Set(minutes)].sort((a, b) => b - a) });
  };
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  return (
    <Card>
      <CardHeader title="Examinations" description="Used for new examinations. Each examination can still be changed when it is created." />
      <div className="max-w-2xl space-y-5 p-5">
        <div>
          <Checkbox label="Never give the same question to two people in one examination" checked={f.unique} onChange={(v) => setF({ ...f, unique: v })} />
          <p className="mt-1 pl-6 text-xs text-slate-500">Publishing stops when the question bank has too few questions. The number of questions is never lowered on its own.</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Reminders before an examination (minutes)" hint="Separated by commas: 1440 is one day before"><Input value={f.reminders} onChange={(e) => setF({ ...f, reminders: e.target.value })} /></Field>
          <Field label="Keep proctoring evidence (days)" hint="Older evidence is deleted"><Input type="number" min={1} max={3650} value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></Field>
        </div>
        {err && <ErrorBox error={err} />}
        <div className="flex justify-end"><Button onClick={submit} loading={save.isPending}>Save defaults</Button></div>
      </div>
    </Card>
  );
}
