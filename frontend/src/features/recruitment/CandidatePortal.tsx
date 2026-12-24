/**
 * The external candidate's side. CandidateLogin takes the e-mail address and the one-time password or access code of an invitation; a
 * personal link carries both and still needs a click, so that a mail scanner opening it does not use it up. CandidateHome is the only page a
 * candidate has: one examination, what it needs, and the receipt afterwards. The server refuses everything else.
 */
import { useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Camera, CheckCircle2, Clock, Hourglass, LogOut, Maximize, PlayCircle, Wifi } from "lucide-react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Button, ConfirmButton, ErrorBox, Field, Input, Loading, PasswordInput } from "@/components/ui";
import { ApiError, auth, get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import AuthShell from "@/features/authentication/AuthShell";
import { Countdown } from "@/components/shared/Countdown";
import { Logo } from "@/components/shared/Logo";
import { fmtDateTime, pct } from "@/utils";
import { rememberCandidate } from "./candidateFlag";
import { linkParts } from "./model";

export function CandidateLogin() {
  const nav = useNavigate();
  const loc = useLocation();
  const { me, refresh } = useAuth();
  const [personal] = useState(() => linkParts(loc.hash));
  const [f, setF] = useState({ email: "", secret: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (me) return <Navigate to={me.roles.includes("candidate") ? "/candidate" : "/"} replace />;
  const enter = async (body: { username?: string; email?: string; password: string }) => {
    setBusy(true); setError(null);
    try {
      const r = await post<{ access_token: string }>("/auth/candidate-login", body);
      auth.set(r.access_token);
      rememberCandidate();
      await refresh();
      nav("/candidate", { replace: true });
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void enter({ email: f.email.trim(), password: f.secret.trim() }); };
  const code = error instanceof ApiError ? error.code : undefined;
  const footer = <>Work here? <Link className="font-medium text-accent-700 hover:underline" to="/login">Employee sign-in</Link></>;
  const lost = code && ["used", "expired"].includes(code) && <p className="text-sm text-slate-600">Reply to the invitation e-mail and ask for a new sign-in. Answers you already saved are kept.</p>;
  if (personal) {
    return (
      <AuthShell title="Your examination" subtitle="This link opens your examination once, in this browser. Open it on the computer you will use." footer={footer}>
        <div className="space-y-4"><ErrorBox error={error} />{lost}
          <Button size="lg" className="w-full" loading={busy} onClick={() => enter(personal)}>Open my examination</Button></div>
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Candidate examination" subtitle="Use the e-mail address your invitation was sent to, and the one-time password or access code in it." footer={footer}>
      <form className="space-y-4" onSubmit={submit}>
        <ErrorBox error={error} />{lost}
        <Field label="E-mail address"><Input type="text" inputMode="email" autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="One-time password or access code"><PasswordInput autoComplete="off" required value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} /></Field>
        <Button type="submit" size="lg" className="w-full" loading={busy} disabled={!f.email.trim() || !f.secret.trim()}>Open my examination</Button>
        <p className="text-xs text-slate-500">It works once, so sign in on the computer you will use. You stay signed in there until you finish.</p>
      </form>
    </AuthShell>
  );
}

type Exam = {
  job: string | null; assessment: string | null; instructions: string | null; instance_id: number | null; status: string; opens_at: string | null; closes_at: string | null; duration_minutes: number | null;
  mode: string | null; reference: string | null; submitted_at: string | null; result?: { percentage: number; score: number; max_score: number } | null;
};
type Home = { name: string; email: string; server_now: string; applications: Exam[] };

/** Opens within the next half minute, or should be open already: the page then asks every two seconds, so Start appears on time. */
const opening = (a: Exam) => a.status === "Not open yet" && !!a.opens_at && Date.parse(a.opens_at) - Date.now() < 31_000;

export default function CandidateHome() {
  const { me, logout } = useAuth();
  const q = useQuery({ queryKey: ["candidate-home"], queryFn: () => get<Home>("/candidate/home"), refetchInterval: (s) => (s.state.data?.applications.some(opening) ? 2_000 : 30_000) });
  const apps = q.data?.applications ?? [];
  const over = apps.length > 0 && apps.every((a) => a.status === "Completed" || a.status === "Closed");
  const out = <><LogOut className="h-4 w-4" aria-hidden /> Sign out</>;
  return (
    <div className="cand min-h-screen">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-5 py-5">
        <Logo tone="light" animated />
        {over || !apps.length ? <Button variant="ghost" size="sm" onClick={() => logout()}>{out}</Button>
          : <ConfirmButton variant="ghost" size="sm" title="Sign out before you have finished?" confirmLabel="Sign out" message="Your sign-in works once. To come back you would need a new one from the recruiter. You can close this page instead and stay signed in." onConfirm={() => logout()}>{out}</ConfirmButton>}
      </header>
      <main className="mx-auto max-w-3xl px-5 pb-16 pt-4">
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : q.data && (apps.length ? apps.map((a, i) => (
          <ExamSheet key={i} a={a} name={q.data!.name} now={q.data!.server_now} org={me?.organization?.name} />
        )) : <Sheet><h1>No examination is open for you</h1><p className="mt-2 text-slate-600">Ask the recruiter who invited you. This page shows only your own examination.</p></Sheet>)}
      </main>
    </div>
  );
}

const Sheet = ({ children }: { children: ReactNode }) => <article className="cand-sheet">{children}</article>;

function ExamSheet({ a, name, now, org }: { a: Exam; name: string; now: string; org?: string }) {
  if (a.status === "Completed") {
    return (
      <Sheet>
        <div role="status" className="py-6 text-center">
          <span className="cand-tick"><CheckCircle2 aria-hidden className="h-14 w-14" /></span>
          <h1 className="mt-5">Your examination has been submitted successfully.</h1>
          <p className="mt-3 text-slate-600">{a.job ?? "Job opening"}{org ? ` at ${org}` : ""}. The recruitment team will contact you by e-mail.</p>
          <dl className="mx-auto mt-7 grid max-w-md gap-px overflow-hidden rounded-xl border border-slate-200 bg-slate-200 text-sm sm:grid-cols-2">
            <div className="bg-white p-4"><dt className="text-slate-500">Submission reference</dt><dd className="mt-1 select-all font-semibold tabular-nums text-slate-900">{a.reference ?? "Not available"}</dd></div>
            <div className="bg-white p-4"><dt className="text-slate-500">Submitted</dt><dd className="mt-1 font-semibold text-slate-900">{a.submitted_at ? fmtDateTime(a.submitted_at) : "—"}</dd></div>
          </dl>
          {a.result && <p className="mt-5 text-slate-800">Your score: {a.result.score} of {a.result.max_score} ({pct(a.result.percentage)})</p>}
        </div>
      </Sheet>
    );
  }
  const running = a.status === "In progress", ready = running || a.status === "Ready to start", proctored = a.mode === "proctored";
  const facts: [ReactNode, string, ReactNode][] = [
    [<Clock key="d" />, "Duration", a.duration_minutes ? `${a.duration_minutes} minutes` : "Not set"],
    [<CalendarClock key="o" />, "Available from", fmtDateTime(a.opens_at)],
    [<Hourglass key="c" />, "Closes", fmtDateTime(a.closes_at)],
  ];
  return (
    <Sheet>
      <p className="text-sm text-slate-500">{org ?? "Recruitment"}</p>
      <h1 className="mt-1">{a.job ?? "Job opening"}</h1>
      <p className="mt-2 text-slate-600">{name}, this is your examination{a.assessment ? <>: <b className="font-medium text-slate-900">{a.assessment}</b></> : ""}.</p>
      {a.instance_id && (
        <dl className="mt-7 grid gap-4 sm:grid-cols-3">{facts.map(([icon, label, value]) => (
          <div key={label} className="flex items-start gap-3"><span aria-hidden className="cand-ico">{icon}</span><div><dt className="text-xs text-slate-500">{label}</dt><dd className="text-[15px] font-semibold text-slate-900">{value}</dd></div></div>))}</dl>
      )}
      {ready && <>
        {a.instructions && <p className="mt-7 whitespace-pre-line text-[15px] leading-relaxed text-slate-700">{a.instructions}</p>}
        <ul className="mt-7 space-y-3 text-[15px] text-slate-700">
          <li className="flex gap-3"><Clock aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" />The clock starts when the first question opens and does not pause.</li>
          <li className="flex gap-3"><Wifi aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" />Every answer is saved as you choose it. If your connection drops, open this page again in the same browser.</li>
          {proctored && <li className="flex gap-3"><Camera aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" />Your camera and microphone stay on. Next you check both, read the privacy notice and agree to it.</li>}
          {proctored && <li className="flex gap-3"><Maximize aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" />Stay in fullscreen. Leaving it, or opening another tab or program, is recorded for a reviewer.</li>}
        </ul>
      </>}
      <div className="mt-9">
        {ready && a.instance_id ? <Button size="lg" asChild><Link to={`/exam/${a.instance_id}`} state={{ go: true }}><PlayCircle className="h-5 w-5" aria-hidden /> {running ? "Continue" : proctored ? "Check my camera and start" : "Start"}</Link></Button>
          : a.status === "Not open yet" && a.opens_at ? <p className="text-lg font-medium text-slate-900"><Countdown to={a.opens_at} serverNow={now} prefix="Opens in" done="Opening…" /></p>
          : <p className="text-slate-600">{a.status === "Closed" ? "This examination has closed. Contact the recruiter if you think this is a mistake." : "Your examination has not been set up yet."}</p>}
      </div>
    </Sheet>
  );
}
