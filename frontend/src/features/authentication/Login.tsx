import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button, ErrorBox, Field, Input, PasswordInput } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { forgetCandidate } from "@/features/recruitment/candidateFlag";
import AuthShell from "@/features/authentication/AuthShell";
import { returnPath } from "./returnPath";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your work e-mail or employee code"),
  password: z.string().min(1, "Enter your password"),
});

export default function Login() {
  const { me, login, signOutReason } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [error, setError] = useState<unknown>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  useEffect(forgetCandidate, []);
  if (me) return <Navigate to={returnPath(loc.state?.from)} replace />;

  return (
    <AuthShell title="Welcome back" subtitle="Sign in to continue to your workspace."
      footer={<div className="grid grid-cols-2 gap-3 border-t border-slate-200 pt-5">
        <Link className="rounded-control border border-slate-200 px-3 py-2.5 text-center text-[13px] font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50" to="/register">Request access</Link>
        <Link className="rounded-control border border-slate-200 px-3 py-2.5 text-center text-[13px] font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50" to="/candidate/login">Candidate sign-in</Link></div>}>
      <form className="space-y-4" onSubmit={handleSubmit(async (v) => {
        setError(null);
        try {
          await login(v.email, v.password);
          nav(returnPath(loc.state?.from), { replace: true });
        } catch (e) {
          setError(e);
        }
      })}>
        {signOutReason === "idle" && !error && (
          <div role="status" className="rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700 animate-fade-in">
            Signed out after inactivity. Please sign in again.
          </div>
        )}
        <ErrorBox error={error} />
        <Field label="Work e-mail or employee code" error={formState.errors.email?.message}>
          <Input autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus {...register("email")} />
        </Field>
        <Field label="Password" error={formState.errors.password?.message}>
          <PasswordInput autoComplete="current-password" {...register("password")} />
        </Field>
        <div className="-mt-1 text-right"><Link to="/forgot-password" className="text-[13px] font-medium text-accent-700 hover:underline">Forgot password?</Link></div>
        <Button type="submit" size="lg" className="w-full" loading={formState.isSubmitting}>Sign in</Button>
      </form>
    </AuthShell>
  );
}
