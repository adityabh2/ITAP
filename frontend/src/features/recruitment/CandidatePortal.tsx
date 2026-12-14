/**
 * The external candidate's side. CandidateAccess opens a personal assessment link and starts a restricted session;
 * CandidateHome shows the job, the assessment and whether it is done. A candidate never sees scores here, other
 * applicants, or any employee page: the server refuses everything except their own examination.
 */
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, LogOut, PlayCircle } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ErrorBox, Loading } from "@/components/ui";
import { auth, get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import AuthShell from "@/features/authentication/AuthShell";
import { Logo } from "@/components/shared/Logo";
import { fmtDateTime } from "@/utils";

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
  applications: { job: string | null; assessment: string | null; instance_id: number | null; status: string; opens_at: string | null;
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
                    {done ? <p className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> Your assessment was received. The recruitment team will contact you.</p>
                      : ready && a.instance_id ? <Button asChild><Link to={`/exam/${a.instance_id}`}><PlayCircle className="h-4 w-4" /> {a.status === "In progress" ? "Continue the assessment" : "Start the assessment"}</Link></Button>
                      : <p className="text-sm text-slate-500">{a.status === "Not open yet" ? "You can start when the assessment opens. Keep this page or your link." : a.status === "Closed" ? "This assessment has closed." : "Your assessment has not been set up yet."}</p>}
                  </div>
                </Card>
              );
            })}
            <p className="text-xs text-slate-500">The timer is kept by the server and your answers are saved as you go. If your connection drops, open your link again to continue.</p>
          </>
        )}
      </main>
    </div>
  );
}
