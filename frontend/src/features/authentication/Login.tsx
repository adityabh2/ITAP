import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Eye, EyeOff } from "lucide-react";
import { Button, ErrorBox, Field, Input } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { forgetCandidate } from "@/features/recruitment/candidateFlag";
import AuthShell from "@/features/authentication/AuthShell";
import { returnPath } from "./returnPath";

const schema = z.object({
  email: z.string().min(3, "Enter your e-mail").includes("@", { message: "Enter a valid e-mail" }),
  password: z.string().min(1, "Enter your password"),
});

export default function Login() {
  const { me, login, signOutReason } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [error, setError] = useState<unknown>(null);
  const [show, setShow] = useState(false);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  useEffect(forgetCandidate, []);
  if (me) return <Navigate to={returnPath(loc.state?.from)} replace />;

  return (
    <AuthShell title="Welcome back" subtitle="Sign in with your work e-mail and password."
      footer={<>New here? <Link className="font-medium text-accent-700 hover:underline" to="/register">Create an account</Link> · <Link className="whitespace-nowrap font-medium text-accent-700 hover:underline" to="/candidate/login">Candidate sign-in</Link></>}>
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
        <Field label="E-mail" error={formState.errors.email?.message}>
          <Input type="email" autoComplete="username" autoFocus {...register("email")} />
        </Field>
        <Field label="Password" error={formState.errors.password?.message}>
          <div className="relative">
            <Input type={show ? "text" : "password"} autoComplete="current-password" className="pr-10" {...register("password")} />
            <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}
              className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-control text-slate-400 transition-colors hover:text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
              {show ? <EyeOff aria-hidden className="h-4 w-4" /> : <Eye aria-hidden className="h-4 w-4" />}
            </button>
          </div>
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={formState.isSubmitting}>Sign in</Button>
        <div className="text-center">
          <Link to="/forgot-password" className="text-[13px] font-medium text-accent-700 hover:underline">Forgot password?</Link>
        </div>
      </form>
    </AuthShell>
  );
}
