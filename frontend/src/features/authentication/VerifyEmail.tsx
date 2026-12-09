import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ErrorBox, Loading } from "@/components/ui";
import { post } from "@/services/api-client";
import AuthShell from "@/features/authentication/AuthShell";

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const sent = useRef(false);

  useEffect(() => {
    const token = params.get("token");
    if (!token || sent.current) return;
    sent.current = true; // single-use token: never submit twice (StrictMode double effects)
    post<{ status: string }>("/auth/verify-email", { token }).then((r) => setStatus(r.status), setError);
  }, [params]);

  return (
    <AuthShell title="E-mail verification" footer={<Link className="font-medium text-accent-700 hover:underline" to="/login">Back to sign in</Link>}>
      {!params.get("token") ? <ErrorBox error="This link is incomplete." />
        : error ? <ErrorBox error={error} />
          : !status ? <Loading label="Verifying…" />
            : <p className="text-sm text-slate-600">
              {status === "active" ? "Your e-mail is verified and your account is active. You can sign in."
                : "Your e-mail is verified. Your registration is now waiting for approval — you'll receive an e-mail once it's approved."}
            </p>}
    </AuthShell>
  );
}
