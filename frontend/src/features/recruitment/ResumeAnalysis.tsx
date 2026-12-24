/** What the resumes say taken together, for one job or all. Every figure is a count over what was read; nothing is estimated. */
import { useQuery } from "@tanstack/react-query";
import { ScanSearch } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { HorizontalBars } from "@/components/charts";
import { ChartCard } from "@/components/dashboard";
import { Button, Card, EmptyState, ErrorBox, Loading, PageHeader, Select } from "@/components/ui";
import { PeriodBars, StatusSplit } from "@/features/dashboard/charts";
import { get } from "@/services/api-client";
import type { Job } from "./model";

type Analysis = {
  resumes: number; counts: Record<string, number>; skills: { skill_id: number | null; skill: string; people: number; checked: number }[];
  match: { key: "strong" | "partial" | "low"; label: string; resumes: number }[]; gaps: { skill: string; missing: number; asked: number }[];
  experience: { label: string; resumes: number }[]; experience_unknown: number;
};
const TONES = { strong: "good", partial: "open", low: "look" } as const;

export default function ResumeAnalysis() {
  const [params, setParams] = useSearchParams();
  const job = params.get("job_id") ?? "";
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const q = useQuery({ queryKey: ["recruitment", "resume-analysis", job], queryFn: () => get<Analysis>(`/recruitment/resume-analysis${job ? `?job_id=${job}` : ""}`), placeholderData: (o) => o });
  const a = q.data;
  const list = (state: string) => `/admin/recruitment/resumes?state=${state}${job ? `&job_id=${job}` : ""}`;
  return (
    <div>
      <PageHeader title="Resume Analysis" />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Select className="w-full sm:w-72" aria-label="Job" value={job} onChange={(e) => setParams(e.target.value ? { job_id: e.target.value } : {}, { replace: true })}><option value="">Every job</option>{(jobs.data ?? []).map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}</Select>
        {a && <p className="text-sm text-slate-600">{a.resumes} {a.resumes === 1 ? "resume" : "resumes"} read{a.counts.review > 0 && <> · <Link className="font-medium text-accent-700 hover:underline" to={list("review")}>{a.counts.review} with skills to check</Link></>}{a.counts.details > 0 && <> · <Link className="font-medium text-accent-700 hover:underline" to={list("details")}>{a.counts.details} missing details</Link></>}</p>}
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !a!.resumes ? (
        <Card><EmptyState icon={<ScanSearch />} title="Nothing to analyse yet" description="Upload resumes and their skills, fit and gaps appear here." action={<Button asChild><Link to="/admin/recruitment/resumes?upload=1">Upload resumes</Link></Button>} /></Card>
      ) : (
        <div className="rise-in grid grid-cols-1 gap-5 xl:grid-cols-5">
          <ChartCard className="xl:col-span-3" title="Skills found" subtitle="How many people mention each skill" empty={!a!.skills.length} emptyText="No skills were found in these resumes." csv={{ name: "resume-skills", rows: a!.skills }}>
            <HorizontalBars items={a!.skills.slice(0, 12).map((s) => ({ label: s.skill, value: s.people, hint: s.checked ? `${s.checked} confirmed` : undefined }))} ranked={false} sort={false} />
          </ChartCard>
          <ChartCard className="xl:col-span-2" title="Fit with the job" subtitle="Share of the job's skills found in each resume" empty={!a!.match.some((m) => m.resumes)} emptyText="Add required skills to the job to compare resumes with it." csv={{ name: "resume-match", rows: a!.match }}>
            <StatusSplit parts={a!.match.map((m) => ({ label: m.label, value: m.resumes, tone: TONES[m.key] }))} label="Resumes by fit" />
          </ChartCard>
          <ChartCard className="xl:col-span-3" title="Required skills people lack" subtitle="Asked for by the job but not found in the resume. A resume can leave things out: ask, or test it." empty={!a!.gaps.length} emptyText="Every required skill was found in every resume." csv={{ name: "resume-gaps", rows: a!.gaps }}>
            <HorizontalBars items={a!.gaps.map((g) => ({ label: g.skill, value: g.missing, hint: `of ${g.asked}` }))} ranked={false} sort={false} hue="amber" />
          </ChartCard>
          <ChartCard className="xl:col-span-2" title="Experience" subtitle={a!.experience_unknown ? `Not stated in ${a!.experience_unknown}` : "Years worked out from the resume"} empty={!a!.experience.some((e) => e.resumes)} emptyText="No resume states its years of experience." csv={{ name: "resume-experience", rows: a!.experience }}>
            <PeriodBars data={a!.experience} series={[{ key: "resumes", label: "Resumes", tone: "good" }]} label="Resumes by years of experience" height={220} />
          </ChartCard>
        </div>
      )}
    </div>
  );
}
