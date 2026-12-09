import { useQuery } from "@tanstack/react-query";
import { Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, ProgressBar, StatusBadge } from "@/components/ui";
import { get } from "@/services/api-client";
import { fmtDate } from "@/utils";
import { ActivityRow, TrainingNote } from "@/features/development/components";
import { GraduationCap } from "lucide-react";

export default function MyDevelopment() {
  const q = useQuery({ queryKey: ["my-development"], queryFn: () => get<any[]>("/my/development") });
  const plans = q.data ?? [];
  return (
    <div>
      <PageHeader title="My development" description="Your development plans and activities. Tick off milestones, update progress and record what you learned." />
      <TrainingNote />
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !plans.length ? (
        <Card><EmptyState icon={<GraduationCap />} title="No development plans yet" description="Your manager creates development plans to help close skill gaps." /></Card>
      ) : (
        <div className="space-y-4">
          {plans.map((p) => (
            <Card key={p.id}>
              <CardHeader title={<span className="flex items-center gap-2">{p.title} <StatusBadge status={p.status} /></span>}
                description={[`${p.activities.length} activit${p.activities.length === 1 ? "y" : "ies"}`, `overall progress ${p.progress}%`,
                  p.target_date && `target ${fmtDate(p.target_date)}`, p.next_assessment_date && `next assessment ${fmtDate(p.next_assessment_date)}`,
                  p.source === "review_recommendation" && "from your monthly review"].filter(Boolean).join(" · ")} />
              <div className="px-5 pt-3"><ProgressBar value={p.progress} /></div>
              {!p.activities.length ? <EmptyState icon={<GraduationCap />} title="No activities in this plan yet" /> : (
                <div className="divide-y divide-slate-100">
                  {p.activities.map((a: any) => <ActivityRow key={a.id} a={a} invalidate={[["my-development"]]} />)}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
