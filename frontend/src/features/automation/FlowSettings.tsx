/** What TALVO does by itself, in the order it happens: a resume arrives, a person is approved, an examination runs, results follow. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, CardHeader, Checkbox, ErrorBox, Loading, Select } from "@/components/ui";
import { useAction } from "@/hooks/useApi";
import { get, put } from "@/services/api-client";
import type { Notices, Overview } from "@/features/assessment-automation/model";
import type { ReactNode } from "react";

type Rules = { ai_resumes: boolean; second_person: boolean; create_accounts: boolean; match_by: string[]; employee_resume: boolean; auto_approve_enrollment: boolean; ai_configured: boolean; can_send_email: boolean };
const MATCH = [["email", "E-mail"], ["employee_code", "Employee code"], ["file_name", "Resume file name"]] as const;

function Row({ title, hint, children }: { title: string; hint: ReactNode; children: ReactNode }) {
  return <li className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2 px-5 py-3"><div className="min-w-0 max-w-xl"><div className="text-sm font-medium text-slate-900">{title}</div><div className="mt-0.5 text-xs text-slate-500">{hint}</div></div><div className="shrink-0">{children}</div></li>;
}

export function FlowSettings() {
  const onb = useQuery({ queryKey: ["onboarding", "rules"], queryFn: () => get<Rules>("/onboarding/rules") });
  const exam = useQuery({ queryKey: ["assessment-automation", "overview"], queryFn: () => get<Overview>("/assessment-automation/overview") });
  const setOnb = useAction((b: Partial<Rules>) => put("/onboarding/rules", b), { success: "Saved", invalidate: [["onboarding", "rules"]] });
  const setExam = useAction((b: Partial<Notices>) => put("/assessment-automation/notices", b), { success: "Saved", invalidate: [["assessment-automation"]] });
  if (onb.isLoading || exam.isLoading) return <Loading />;
  if (onb.error || exam.error || !onb.data || !exam.data) return <ErrorBox error={onb.error ?? exam.error} />;
  const r = onb.data, n = exam.data.notices, off = setOnb.isPending || setExam.isPending;
  const sw = (label: string, checked: boolean, on: (v: boolean) => void, disabled = off) => <Checkbox label={<><span className="sr-only">{label}: </span>{checked ? "On" : "Off"}</>} checked={checked} disabled={disabled} onChange={on} />;
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader title="New employees" description="From a resume to the first sign-in." />
        <ul className="divide-y divide-slate-100">
          <Row title="Read resumes" hint="Always on. Resumes are read on your own server.">{<span className="text-sm text-slate-500">Always on</span>}</Row>
          <Row title="Also use the AI service to read resumes" hint={r.ai_configured ? "The text of each resume is sent to the AI service you configured. Leave it off if your privacy rules do not allow that." : "Needs an AI key first. Without it, resumes are read by TALVO itself."}>
            {sw("Use the AI service for resumes", r.ai_resumes, (v) => setOnb.mutate({ ai_resumes: v }), off || (!r.ai_configured && !r.ai_resumes))}</Row>
          <Row title="A second person must approve" hint="Whoever sent a record for approval cannot approve it themselves.">{sw("A second person must approve", r.second_person, (v) => setOnb.mutate({ second_person: v }))}</Row>
          <Row title="Let matching enrollments in without waiting" hint="Only when code and e-mail are in HR's records, the e-mail was confirmed, and nothing new was asked for. When off, HR approves everybody.">{sw("Let matching enrollments in without waiting", r.auto_approve_enrollment, (v) => setOnb.mutate({ auto_approve_enrollment: v }))}</Row>
          <Row title="Offer to read a resume during enrollment" hint="Only suggests skills. The file is not kept.">{sw("Offer to read a resume during enrollment", r.employee_resume, (v) => setOnb.mutate({ employee_resume: v }))}</Row>
          <Row title="Create the account after approval" hint="And send the sign-in details. When off, someone presses “Create the account now” on each record.">{sw("Create the account after approval", r.create_accounts, (v) => setOnb.mutate({ create_accounts: v }))}</Row>
          <Row title="Match an imported list to resumes by" hint="A name alone is never enough.">
            <div className="flex flex-col gap-1.5">{MATCH.map(([k, label]) => <Checkbox key={k} label={label} checked={r.match_by.includes(k)} disabled={off || (r.match_by.length === 1 && r.match_by[0] === k)}
              onChange={(v) => setOnb.mutate({ match_by: v ? [...r.match_by, k] : r.match_by.filter((x) => x !== k) })} />)}</div></Row>
        </ul>
      </Card>
      <Card>
        <CardHeader title="Examinations" description="From preparing to results." />
        <ul className="divide-y divide-slate-100">
          <Row title="Prepare examinations" hint={exam.data.active ? `${exam.data.active} of ${exam.data.rules} ${exam.data.rules === 1 ? "rule is" : "rules are"} on. Each rule says whether it needs approval.` : "No rule is on, so nothing is prepared."}><Link className="text-sm font-medium text-accent-700 hover:underline" to="/admin/exams/automation?view=rules">Rules</Link></Row>
          <Row title="Add new employees to open examinations" hint="When off, someone who joins later is not added to an examination that is already published.">{sw("Add new employees to open examinations", n.joiners_into_open, (v) => setExam.mutate({ joiners_into_open: v }))}</Row>
          <Row title="Tell people when an examination opens" hint="In TALVO and by e-mail, once.">{sw("Tell people when an examination opens", n.notify_open, (v) => setExam.mutate({ notify_open: v }))}</Row>
          <Row title="Remind people before it closes" hint="Only those who have not started.">
            <Select aria-label="Remind people before it closes" className="w-40" value={n.closing_soon_hours} disabled={off} onChange={(e) => setExam.mutate({ closing_soon_hours: Number(e.target.value) })}>
              {[...new Set([0, 2, 6, 12, 24, 48, n.closing_soon_hours])].sort((a, b) => a - b).map((h) => <option key={h} value={h}>{h ? `${h} hours before` : "Off"}</option>)}</Select></Row>
          <Row title="Publish results" hint="Each examination has its own setting: at once, when it closes, or when someone releases them."><Link className="text-sm font-medium text-accent-700 hover:underline" to="/admin/system/defaults">Defaults</Link></Row>
        </ul>
      </Card>
    </div>
  );
}
