import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, ErrorBox, Field, Input } from "@/components/ui";
import { post } from "@/services/api-client";
import AuthShell from "@/features/authentication/AuthShell";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);

  return (
    <AuthShell title="Reset your password" footer={<Link className="font-medium text-accent-700 hover:underline" to="/login">Back to sign in</Link>}>
      {sent ? (
        <p className="text-sm text-slate-600">If an active account exists for <b>{email}</b>, a reset link is on its way. It expires in 2 hours.</p>
      ) : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          if (!email.includes("@")) return setError(new Error("Enter a valid e-mail"));
          setBusy(true);
          setError(null);
          try {
            await post("/auth/forgot-password", { email });
            setSent(true);
          } catch (err) {
            setError(err);
          } finally {
            setBusy(false);
          }
        }}>
          <ErrorBox error={error} />
          <Field label="Work e-mail"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
          <Button type="submit" className="w-full" loading={busy}>Send reset link</Button>
        </form>
      )}
    </AuthShell>
  );
}
