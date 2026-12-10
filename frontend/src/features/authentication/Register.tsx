import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { Button, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { get, post } from "@/services/api-client";
import AuthShell from "@/features/authentication/AuthShell";

const schema = z
  .object({
    full_name: z.string().trim().min(2, "Enter your full name"),
    email: z.string().includes("@", { message: "Enter a valid e-mail" }),
    employee_code: z.string().optional(),
    registration_code: z.string().optional(),
    department_id: z.string().optional(),
    requested_department_name: z.string().optional(),
    password: z.string().min(10, "At least 10 characters").regex(/[A-Z]/, "Include an uppercase letter").regex(/\d/, "Include a digit"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

type Opts = { allow_self_registration: boolean; require_registration_code: boolean; require_employee_id: boolean; departments: { id: number; name: string }[] };

export default function Register() {
  const opts = useQuery({ queryKey: ["registration-options"], queryFn: () => get<Opts>("/auth/registration-options") });
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);
  const { register, handleSubmit, formState, watch } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  if (opts.isLoading) return <AuthShell title="Create your account"><Loading /></AuthShell>;
  const o = opts.data;
  if (!o?.allow_self_registration) {
    return (
      <AuthShell title="Registration is by invitation" subtitle="Your organization adds employees directly. Ask your administrator for an invitation e-mail."
        footer={<Link className="font-medium text-accent-700 hover:underline" to="/login">Back to sign in</Link>}>
        <span />
      </AuthShell>
    );
  }
  if (done) {
    return (
      <AuthShell title={done === "pending_verification" ? "Check your e-mail" : done === "pending_approval" ? "Waiting for approval" : "You're in"} footer={<Link className="font-medium text-accent-700 hover:underline" to="/login">Back to sign in</Link>}>
        <p className="text-sm text-slate-600">
          {done === "pending_verification"
            ? "We sent you a verification link. After you confirm your e-mail, an administrator will review your registration."
            : done === "pending_approval"
              ? "Your registration was received. An administrator needs to approve it before you can sign in."
              : "Your account is active. You can sign in now."}
        </p>
      </AuthShell>
    );
  }
  const dept = watch("department_id");

  return (
    <AuthShell title="Create your account" subtitle="Registration may need approval before you can sign in."
      footer={<>Already registered? <Link className="font-medium text-accent-700 hover:underline" to="/login">Sign in</Link></>}>
      <form className="space-y-3.5" onSubmit={handleSubmit(async (v) => {
        setError(null);
        if (o.require_employee_id && !v.employee_code?.trim()) return setError(new Error("Employee ID is required"));
        try {
          const r = await post<{ status: string }>("/auth/register", {
            full_name: v.full_name, email: v.email, password: v.password,
            employee_code: v.employee_code?.trim() || null, registration_code: v.registration_code?.trim() || null,
            department_id: v.department_id && v.department_id !== "other" ? Number(v.department_id) : null,
            requested_department_name: v.department_id === "other" ? v.requested_department_name : null,
          });
          setDone(r.status);
        } catch (e) {
          setError(e);
        }
      })}>
        <ErrorBox error={error} />
        <Field label="Full name" error={formState.errors.full_name?.message}><Input autoFocus {...register("full_name")} /></Field>
        <Field label="Work e-mail" error={formState.errors.email?.message}><Input type="email" autoComplete="email" {...register("email")} /></Field>
        <Field label={`Employee ID${o.require_employee_id ? "" : " (optional)"}`}><Input {...register("employee_code")} /></Field>
        {o.require_registration_code && (
          <Field label="Organization registration code" hint="Provided by your administrator."><Input {...register("registration_code")} /></Field>
        )}
        <Field label="Department" hint="Your choice is a request; an approver confirms it.">
          <Select {...register("department_id")}>
            <option value="">Select…</option>
            {o.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            <option value="other">Other / not listed</option>
          </Select>
        </Field>
        {dept === "other" && <Field label="Requested department"><Input {...register("requested_department_name")} /></Field>}
        <Field label="Password" error={formState.errors.password?.message} hint="10+ characters with an uppercase letter and a digit.">
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </Field>
        <Field label="Confirm password" error={formState.errors.confirm?.message}><Input type="password" autoComplete="new-password" {...register("confirm")} /></Field>
        <Button type="submit" className="w-full" loading={formState.isSubmitting}>Register</Button>
      </form>
    </AuthShell>
  );
}
