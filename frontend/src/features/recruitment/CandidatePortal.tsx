/**
 * The external candidate's side. CandidateLogin takes the username and password issued for one examination;
 * CandidateAccess still opens the personal links sent before there were usernames. Both start a restricted session.
 * CandidateHome shows the job, the assessment and whether it is done. A score shows only when
 * the recruiter chose to release results. A candidate never sees other applicants, or any employee page: the server refuses everything except their own examination.
 */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, LogOut, PlayCircle } from "lucide-react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading } from "@/components/ui";
import { auth, get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import AuthShell from "@/features/authentication/AuthShell";
import { rememberCandidate } from "./candidateFlag";
import { Logo } from "@/components/shared/Logo";
import { fmtDateTime, pct } from "@/utils";

export function CandidateLogin() {
  const nav = useNavigate();
  const { me, refresh } = useAuth();
  const [f, setF] = useState({ username: "", password: "" });
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (me) return <Navigate to={me.roles.includes("candidate") ? "/candidate" : "/"} replace />;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const r = await post<{ access_token: string }>("/auth/candidate-login", { username: f.username.trim(), password: f.password.trim() });
      auth.set(r.access_token);
      rememberCandidate();
      await refresh();
      nav("/candidate", { replace: true });
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Your assessment" subtitle="Sign in with the username and password from your invitation."
      footer={<>Work here? <Link className="font-medium text-accent-700 hover:underline" to="/login">Employee sign-in</Link></>}>
      <form className="space-y-4" onSubmit={submit}>
        <ErrorBox error={error} />
        <Field label="Username"><Input autoComplete="username" autoCapitalize="characters" spellCheck={false} autoFocus required placeholder="TV-CND-XXXXXXXX"
          value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
        <Field label="Password"><Input type={show ? "text" : "password"} autoComplete="current-password" required
          value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show password</label>
        <Button type="submit" size="lg" className="w-full" loading={busy} disabled={!f.username.trim() || !f.password.trim()}>Sign in</Button>
        <p className="text-xs text-slate-500">If you received more than one invitation, use the newest. Lost your details? Ask the recruiter for new ones; an assessment you already started is kept.</p>
      </form>
    </AuthShell>
  );
}

export function CandidateAccess() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [error, setError] = useState<unknown>(null);
  const started = useRef(false);
  const token = params.get("token") ?? "";
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    (async () => {
      try {
        if (!token) throw new Error("This link is incomplete. Open the link from your invitation again.");
        const r = await post<{ access_token: string }>("/auth/candidate-access", { token });
        auth.set(r.access_token);
        rememberCandidate();
        await refresh();
        nav("/candidate", { replace: true });
      } catch (e) { setError(e); }
    })();
  }, [token, refresh, nav]);
  return (
    <AuthShell title="Your assessment" subtitle={error ? undefined : "Checking your link…"}>
      {error ? <ErrorBox error={error} /> : <Loading />}
    </AuthShell>
  );
}

type Home = {
  name: string; email: string; server_now: string;
  applications: { job: string | null; assessment: string | null; instance_id: number | null; status: string; opens_at: string | null; result?: { percentage: number; score: number; max_score: number } | null;
    closes_at: string | null; duration_minutes: number | null; mode: string | null }[];
};

export default function CandidateHome() {
  const { logout } = useAuth();
  const q = useQuery({ queryKey: ["candidate-home"], queryFn: () => get<Home>("/candidate/home"), refetchInterval: 30_000 });
  return (
    <div className="min-h-screen bg-surface">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-5 py-3">
        <Logo tone="light" />
        <Button variant="ghost" size="sm" onClick={() => logout()}><LogOut className="h-4 w-4" /> Sign out</Button>
      </header>
      <main className="mx-auto max-w-2xl space-y-4 px-4 py-8">
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : q.data && (
          <>
            <div>
              <p className="eyebrow">Recruitment assessment</p>
              <h1 className="mt-1 font-display text-2xl font-semibold tracking-tight text-slate-900">Hello, {q.data.name.split(" ")[0]}</h1>
              <p className="mt-1 text-sm text-slate-500">Signed in as {q.data.email}. This page shows only your own assessment.</p>
            </div>
            {q.data.applications.map((a, i) => {
              const ready = a.status === "Ready to start" || a.status === "In progress";
              const done = a.status === "Completed";
              return (
                <Card key={i} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-slate-500">Applied for</p>
                      <h2 className="font-display text-lg font-semibold text-slate-900">{a.job ?? "Job opening"}</h2>
                      {a.assessment && <p className="mt-0.5 text-sm text-slate-600">{a.assessment}</p>}
                    </div>
                    <Badge tone={done ? "green" : ready ? "blue" : "amber"}>{a.status}</Badge>
                  </div>
                  {a.instance_id && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <span className="meta-chip"><CalendarClock /> Opens {fmtDateTime(a.opens_at)}</span>
                      <span className="meta-chip">Closes {fmtDateTime(a.closes_at)}</span>
                      {a.duration_minutes && <span className="meta-chip">{a.duration_minutes} minutes</span>}
                      <span className="meta-chip">{a.mode === "proctored" ? "Proctored: camera and microphone needed" : "No camera needed"}</span>
                    </div>
                  )}
                  <div className="mt-4">
                    {done ? <p className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> Your assessment was received. The recruitment team will contact you.{a.result && ` Your score: ${a.result.score} of ${a.result.max_score} (${pct(a.result.percentage)}).`}</p>
                      : ready && a.instance_id ? <Button asChild><Link to={`/exam/${a.instance_id}`}><PlayCircle className="h-4 w-4" /> {a.status === "In progress" ? "Continue the assessment" : "Start the assessment"}</Link></Button>
                      : <p className="text-sm text-slate-500">{a.status === "Not open yet" ? "You can start when the assessment opens. Keep your sign-in details." : a.status === "Closed" ? "This assessment has closed." : "Your assessment has not been set up yet."}</p>}
                  </div>
                </Card>
              );
            })}
            <p className="text-xs text-slate-500">The timer is kept by the server and your answers are saved as you go. If your connection drops, sign in again to continue.</p>
          </>
        )}
      </main>
    </div>
  );
}
