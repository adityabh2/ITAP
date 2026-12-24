/** A hired candidate becomes a draft under People & Onboarding. Somebody completes and approves it there; nothing happens by itself. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Dialog, Field, Input } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { useAction } from "@/hooks/useApi";
import { post } from "@/services/api-client";
import { RECRUITMENT_KEYS, type ApplicationDetail } from "./model";

export function HirePanel({ d, allowed }: { d: ApplicationDetail; allowed: boolean }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ email: "", employee_code: "", joining_date: "" });
  const go = useAction(() => post<{ onboarding_record_id: number }>(`/recruitment/applications/${d.id}/employee`, { email: f.email.trim() || null, employee_code: f.employee_code.trim() || null, joining_date: f.joining_date || null }),
    { success: "Added to People & Onboarding", invalidate: [...RECRUITMENT_KEYS, ["onboarding"]], onSuccess: () => setOpen(false) });
  if (d.stage !== "hired") return null;
  if (d.employee_record) return <p className="rounded-control border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">Hired and handed over. <Link className="font-medium underline underline-offset-2" to={`/admin/onboarding/${d.employee_record}`}>Open the onboarding record</Link></p>;
  if (!allowed) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-accent-200 bg-accent-50 px-4 py-3">
      <p className="text-sm text-slate-800">Hired. Until you make {d.candidate} an employee, they stay a candidate and count as one.</p>
      <Button size="sm" onClick={() => setOpen(true)}>Make an employee</Button>
      <Dialog open={open} onOpenChange={setOpen} title={`Make ${d.candidate} an employee`} description="This starts a draft under People & Onboarding. The recruitment record stays, and the candidate sign-in stops working."
        footer={<><Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button><Button loading={go.isPending} onClick={() => go.mutate(undefined)}>Start onboarding</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Work e-mail" hint="Can be added later."><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Employee code" hint="Can be added later."><Input value={f.employee_code} onChange={(e) => setF({ ...f, employee_code: e.target.value })} /></Field>
          <Field label="Joining date"><Input type="date" value={f.joining_date} onChange={(e) => setF({ ...f, joining_date: e.target.value })} /></Field>
        </div>
        <InlineError error={go.error} />
      </Dialog>
    </div>
  );
}
