/** What is known about a person's skills, kept apart by who says so. A claim, a requirement and a tested skill are different things. */
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Card, CardHeader, ErrorBox, SkeletonText } from "@/components/ui";
import { LEVELS as TOPIC_LEVELS } from "@/features/expertise/topics";
import { LEVELS } from "@/features/onboarding/model";
import { get } from "@/services/api-client";
import { cn, PROFICIENCY } from "@/utils";

/** Requirements and tests use the five-level framework; a resume and a self-declared topic use their own three words. */
const RESUME_LEVELS = ["", ...LEVELS];

type Item = { name: string; level?: number | null; verified_by_hr?: boolean; evidence?: string | null };
type Sources = { department: Item[]; designation: Item[]; resume: Item[]; declared: Item[]; assessed: Item[] };

/** The person's own skills before any examination has tested them: what the resume says, then what they added. */
export function useKnownSkills(enabled: boolean): Item[] {
  const q = useQuery({ queryKey: ["skill-sources", "/my/skill-sources"], queryFn: () => get<Sources>("/my/skill-sources"), enabled });
  const all = [...(q.data?.resume ?? []), ...(q.data?.declared ?? []).map((s) => ({ ...s, verified_by_hr: undefined }))];
  return all.filter((s, i) => all.findIndex((x) => x.name === s.name) === i);
}

export const SkillChips = ({ items, names }: { items: Item[]; names?: string[] }) => (
  <ul className="flex flex-wrap gap-1.5">{items.map((s) => (
    <li key={s.name} title={s.evidence ?? undefined} className={cn("inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs", s.verified_by_hr === false ? "border-dashed border-slate-300 text-slate-600" : "border-slate-200 bg-slate-50 text-slate-800")}>
      {s.verified_by_hr && <BadgeCheck className="h-3.5 w-3.5 text-emerald-600" aria-label="Checked by HR" />}{s.name}{names && s.level ? <span className="text-slate-500">{names[s.level]}</span> : null}{s.verified_by_hr === false && <span className="text-slate-500">not checked</span>}
    </li>))}</ul>
);

export function SkillSources({ userId, own }: { userId?: number; own?: boolean }) {
  const url = own ? "/my/skill-sources" : `/employees/${userId}/skill-sources`;
  const q = useQuery({ queryKey: ["skill-sources", url], queryFn: () => get<Sources>(url) });
  const row = (title: string, hint: ReactNode, items: Item[], empty: string, names: string[] = PROFICIENCY) => (
    <div className="grid gap-x-6 gap-y-2 px-5 py-3.5 sm:grid-cols-[13rem_1fr]">
      <div><div className="text-sm font-medium text-slate-900">{title}</div><div className="text-xs text-slate-500">{hint}</div></div>
      {items.length ? <SkillChips items={items} names={names} /> : <p className="self-center text-xs text-slate-500">{empty}</p>}
    </div>
  );
  return (
    <Card>
      <CardHeader title={own ? "Where your skills come from" : "Skills by source"} description="Only tested skills count as proven." />
      {q.isLoading ? <div className="p-5"><SkeletonText lines={5} /></div> : q.error || !q.data ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
        <div className="divide-y divide-slate-100">
          {row("Tested", "Results of examinations and reviews", q.data.assessed, "Nothing tested yet")}
          {row("Department needs", "For everyone in the department", q.data.department, "No skills set for the department")}
          {row("Designation needs", "For this job title", q.data.designation, "No skills set for the designation")}
          {row("From the resume", "HR checks what was found", q.data.resume, "No resume on file", RESUME_LEVELS)}
          {row(own ? "Added by you" : "Added by the employee", own ? <Link className="font-medium text-accent-700 hover:underline" to="/my/expertise">Edit my expertise</Link> : "What they say themselves", q.data.declared, "Nothing added yet", ["", ...TOPIC_LEVELS.map((l) => l.label)])}
        </div>
      )}
    </Card>
  );
}
