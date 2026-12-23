/**
 * How far a large examination is while the server makes it: accounts, papers, assignments, sign-in details and
 * e-mails. The figures are counts of what exists, so nothing is called finished before it is. Closing the page does
 * not stop the work.
 */
import { useEffect, useRef, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { Button, ErrorBox, Loading } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";

export type Campaign = {
  id: number; kind: "recruitment" | "internal"; name: string; status: "queued" | "running" | "done" | "failed"; total: number;
  accounts: number; assignments: number; papers: number; credentials: number; emails: Record<string, number>; error: string | null;
  job_id: number | null; assessment_id: number | null; instance_id: number | null; retrying: boolean; details_waiting: boolean;
};
const active = (c?: Campaign) => !!c && (c.status === "queued" || c.status === "running");

/** The lines to draw: internal examinations have no accounts to make and no sign-in details to give out. */
export function campaignLines(c: Campaign): [string, number][] {
  return c.kind === "recruitment"
    ? [["Candidates ready", c.accounts], ["Papers prepared", c.papers], ["Assignments made", c.assignments], ["Sign-in details issued", c.credentials]]
    : [["Papers prepared", c.papers], ["Assignments made", c.assignments]];
}

export function CampaignProgress({ id, onDone, children }: { id: number; onDone?: (c: Campaign) => void; children?: (c: Campaign) => ReactNode }) {
  const q = useQuery({ queryKey: ["campaign", id], queryFn: () => get<Campaign>(`/campaigns/${id}`),
    refetchInterval: (x) => {
      const c = x.state.data as Campaign | undefined;
      return !c || active(c) ? 2000 : c.emails.queued ? 10_000 : false;
    } });
  const retry = useAction(() => post(`/campaigns/${id}/retry`), { success: "Carrying on", invalidate: [["campaign", id]] });
  const told = useRef(false);
  const c = q.data;
  useEffect(() => { if (c?.status === "done" && !told.current) { told.current = true; onDone?.(c); } }, [c, onDone]);
  if (q.isLoading) return <Loading />;
  if (!c) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const mails = Object.entries(c.emails).filter(([, n]) => n > 0);
  return (
    <div className="space-y-3 text-sm" aria-live="polite">
      <p className="flex items-center gap-2 font-medium text-slate-900">
        {c.status === "done" ? <><CheckCircle2 className="h-4 w-4 text-emerald-600" /> “{c.name}” is ready for {c.total} {c.total === 1 ? "person" : "people"}</>
          : c.status === "failed" ? <><AlertTriangle className="h-4 w-4 text-red-600" /> “{c.name}” stopped before it was finished</>
          : <><Loader2 className="h-4 w-4 animate-spin text-accent-600 motion-reduce:animate-none" /> {c.status === "queued" && !c.papers ? "Waiting to start" : "Preparing"} “{c.name}”</>}
      </p>
      <ul className="space-y-2">
        {campaignLines(c).map(([label, n]) => (
          <li key={label}>
            <div className="mb-1 flex justify-between text-xs"><span className="text-slate-600">{label}</span><span className="figure text-slate-900">{n} of {c.total}</span></div>
            <div className="bar-track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={c.total} aria-valuenow={n}>
              <span className="bar-fill" style={{ width: `${c.total ? Math.min(100, (n / c.total) * 100) : 0}%` }} /></div>
          </li>
        ))}
      </ul>
      {mails.length > 0 && <p className="text-xs text-slate-600">E-mails: {mails.map(([k, n]) => `${n} ${k}`).join(" · ")}</p>}
      {active(c) && <p className="text-xs text-slate-500">{c.retrying ? "Something went wrong and it is being tried again. " : ""}You can leave this page: the work continues on the server.</p>}
      {c.status === "failed" && (
        <div className="rounded-control border border-red-200 bg-red-50 px-3 py-2 text-red-900">
          <p>{c.error ?? "The server could not finish it."}</p>
          {c.instance_id ? <Button className="mt-2" size="sm" loading={retry.isPending} onClick={() => retry.mutate(undefined)}>Carry on from here</Button>
            : <p className="mt-1 text-xs">Nothing was created or sent. Correct the cause and create it again.</p>}
        </div>
      )}
      {children?.(c)}
    </div>
  );
}
