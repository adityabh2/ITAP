import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { ArrowRight, BriefcaseBusiness, IdCard } from "lucide-react";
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

function Other({ to, icon, title, text }: { to: string; icon: ReactNode; title: string; text: string }) {
  return (
    <Link to={to} className="auth-other">
      <span aria-hidden className="text-slate-500 [&_svg]:h-[18px] [&_svg]:w-[18px]">{icon}</span>
      <span className="min-w-0 flex-1"><span className="block text-[13.5px] font-medium text-slate-900">{title}</span><span className="block text-xs text-slate-500">{text}</span></span>
      <ArrowRight aria-hidden className="h-4 w-4 text-slate-400" />
    </Link>
  );
}

export default function Login() {
  const { me, login, signOutReason } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [error, setError] = useState<unknown>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  useEffect(forgetCandidate, []);
  if (me) return <Navigate to={returnPath(loc.state?.from)} replace />;

  return (
    <AuthShell title="Welcome back" subtitle="Sign in with your work e-mail. A temporary password from HR works here too."
      footer={<nav aria-label="Other ways in" className="space-y-2.5 border-t border-slate-200 pt-6">
        <Other to="/enroll" icon={<IdCard />} title="Employee Enrollment" text="First time here? Use your employee code and work e-mail" />
        <Other to="/candidate/login" icon={<BriefcaseBusiness />} title="Candidate examination" text="Use the e-mail and sign-in from your invitation" />
      </nav>}>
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
        <Field label="Work e-mail or username" error={formState.errors.email?.message}>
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
