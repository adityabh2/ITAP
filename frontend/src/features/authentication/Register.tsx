/**
 * Request access: an employee gives their employee code and work e-mail; HR approves it under People & Onboarding and
 * the sign-in details arrive by e-mail. No password is chosen here, because nobody is let in by this form.
 */
import { useQuery } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { get, post } from "@/services/api-client";
import AuthShell from "@/features/authentication/AuthShell";

type Opts = { allow_self_registration: boolean; require_registration_code: boolean; require_employee_id: boolean; departments: { id: number; name: string }[] };
const BLANK = { employee_code: "", email: "", full_name: "", department_id: "", registration_code: "" };
type Form = typeof BLANK;

export function accessProblems(f: Form, o: Pick<Opts, "require_registration_code" | "require_employee_id">): Partial<Form> {
  const p: Partial<Form> = {};
  if (o.require_employee_id && !f.employee_code.trim()) p.employee_code = "Enter your employee code";
  if (!/^\S+@\S+\.\S+$/.test(f.email.trim())) p.email = "Enter your work e-mail";
  if (f.full_name.trim().length < 2) p.full_name = "Enter your full name";
  if (o.require_registration_code && !f.registration_code.trim()) p.registration_code = "Enter the organisation code";
  return p;
}

const back = <Link className="font-medium text-accent-700 hover:underline" to="/login">Back to sign in</Link>;

export default function Register() {
  const opts = useQuery({ queryKey: ["registration-options"], queryFn: () => get<Opts>("/auth/registration-options") });
  const [f, setF] = useState(BLANK);
  const [problems, setProblems] = useState<Partial<Form>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const o = opts.data;

  if (opts.isLoading) return <AuthShell title="Request access"><Loading /></AuthShell>;
  if (!o) return <AuthShell title="Request access" footer={back}><ErrorBox error={opts.error} onRetry={() => opts.refetch()} /></AuthShell>;
  if (!o.allow_self_registration) {
    return <AuthShell title="Access is by invitation" subtitle="HR adds employees here directly. Ask your HR team for an invitation e-mail." footer={back}><span /></AuthShell>;
  }
  if (sent) {
    return (
      <AuthShell title="Request sent" footer={back}>
        <div role="status" className="flex gap-3 text-sm leading-relaxed text-slate-600">
          <MailCheck aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-accent-600" />
          <p>HR will check it against your employee record. Once it is approved, your username and a temporary password go to <span className="font-medium text-slate-900">{f.email.trim()}</span>.</p>
        </div>
      </AuthShell>
    );
  }
  const field = (k: keyof Form) => ({ value: f[k], onChange: (e: { target: { value: string } }) => { setF({ ...f, [k]: e.target.value }); setProblems({ ...problems, [k]: undefined }); } });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const p = accessProblems(f, o);
    setProblems(p); setError(null);
    if (Object.keys(p).length) return;
    setBusy(true);
    try {
      await post("/auth/access-request", {
        full_name: f.full_name.trim(), email: f.email.trim(), employee_code: f.employee_code.trim() || null,
        department_id: f.department_id ? Number(f.department_id) : null, registration_code: f.registration_code.trim() || null,
      });
      setSent(true);
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Request access" subtitle="For employees who cannot sign in yet. HR approves your request, then your sign-in details arrive by e-mail."
      footer={<>Already have your details? <Link className="font-medium text-accent-700 hover:underline" to="/login">Sign in</Link></>}>
      <form className="space-y-4" noValidate onSubmit={submit}>
        <ErrorBox error={error} />
        <Field label={`Employee code${o.require_employee_id ? "" : " (if you know it)"}`} error={problems.employee_code}><Input autoFocus autoCapitalize="characters" spellCheck={false} {...field("employee_code")} /></Field>
        <Field label="Work e-mail" error={problems.email}><Input type="email" autoComplete="email" {...field("email")} /></Field>
        <Field label="Full name" error={problems.full_name}><Input autoComplete="name" {...field("full_name")} /></Field>
        <Field label="Department (optional)">
          <Select {...field("department_id")}><option value="">Not sure</option>{o.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select>
        </Field>
        {o.require_registration_code && <Field label="Organisation code" hint="Your HR team has it." error={problems.registration_code}><Input {...field("registration_code")} /></Field>}
        <Button type="submit" size="lg" className="w-full" loading={busy}>Send request</Button>
      </form>
    </AuthShell>
  );
}
