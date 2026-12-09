import { useState, type FormEvent } from "react";
import { ShieldCheck } from "lucide-react";
import { Button, ErrorBox, Field, Input } from "@/components/ui";
import { auth, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import AuthShell from "@/features/authentication/AuthShell";
import { PASSWORD_HINT, passwordProblem, passwordStrength } from "./password";

const LEVELS = ["", "Weak", "Fair", "Good", "Strong"];

/**
 * Shown in place of the application while the account still has the password it was created with
 * (`me.user.must_change_password`). Choosing a new one signs out other sessions and opens the application.
 */
export default function FirstPassword() {
  const { me, refresh, logout } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const strength = passwordStrength(next);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const er: Record<string, string> = {};
    if (!current) er.current = "Enter the password you signed in with";
    const problem = passwordProblem(next, current);
    if (problem) er.next = problem;
    if (confirm !== next) er.confirm = "Passwords do not match";
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    setError(null);
    try {
      const r = await post<{ access_token: string }>("/auth/change-password", { current_password: current, new_password: next });
      auth.set(r.access_token);  // the old token is revoked server-side
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Choose your password"
      subtitle={<>You signed in as <b className="font-medium text-slate-700">{me?.user.email}</b> with the password this account was created with. Set your own to continue.</>}
      footer={<button type="button" onClick={logout} className="font-medium text-accent-700 hover:underline">Sign out instead</button>}>
      <form className="auth-form space-y-4" onSubmit={submit}>
        <ErrorBox error={error} />
        <Field label="Current password" error={errors.current}>
          <Input type="password" autoComplete="current-password" autoFocus value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label="New password" error={errors.next} hint={PASSWORD_HINT}>
          <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <div aria-hidden className="flex items-center gap-2">
          <div className="grid flex-1 grid-cols-4 gap-1">
            {[1, 2, 3, 4].map((i) => (
              <span key={i} className="h-1.5 rounded-full transition-colors duration-300"
                style={{ background: i <= strength ? (strength < 2 ? "var(--danger)" : strength < 4 ? "var(--accent-amber)" : "var(--success)") : "var(--line)" }} />
            ))}
          </div>
          <span className="w-12 text-right text-[11px] font-medium text-slate-500">{LEVELS[strength]}</span>
        </div>
        <Field label="Confirm new password" error={errors.confirm}>
          <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </Field>
        <Button type="submit" loading={busy} className="w-full"><ShieldCheck className="h-4 w-4" /> Save and continue</Button>
      </form>
    </AuthShell>
  );
}
