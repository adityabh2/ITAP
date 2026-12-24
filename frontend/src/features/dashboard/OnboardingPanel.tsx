/** Onboarding on the dashboard: four figures, how far people have come, who was added last. Every number opens its list. */
import { useQuery } from "@tanstack/react-query";
import { Clock, Hourglass, MailCheck, MailWarning } from "lucide-react";
import { Link } from "react-router-dom";
import { ChartCard, KpiTile } from "@/components/dashboard";
import { Badge, Card, CardHeader, EmptyState, SkeletonText } from "@/components/ui";
import { stageTone, type OnboardingRecord, type Summary } from "@/features/onboarding/model";
import { get } from "@/services/api-client";
import { fmtDateTime } from "@/utils";
import { TONE } from "./charts";

const list = (group: string) => `/admin/onboarding?group=${group}`;
export const useOnboarding = (enabled: boolean) => useQuery({ queryKey: ["onboarding", "summary"], queryFn: () => get<Summary>("/onboarding/summary"), enabled, refetchInterval: 60_000 });

/** People who stopped before each step, and the list where they are. */
export function waitingBefore(s: Summary): (null | { count: number; label: string; to: string })[] {
  const c = s.counts;
  const w = (count: number, label: string, group: string) => (count > 0 ? { count, label, to: list(group) } : null);
  const st = s.counts.stages ?? {};
  return [null, w(c.review + c.processing + (st.failed ?? 0), "to review", "review"), w(c.approval, "waiting for approval", "approval"), w((st.approved ?? 0) + (st.account_failed ?? 0), "without an account", st.account_failed ? "failed" : "creating"),
    w((st.account_created ?? 0) + (st.invite_failed ?? 0), "not invited yet", st.invite_failed ? "failed" : "invited"), w(st.invited ?? 0, "not signed in yet", "invited"), w(st.active ?? 0, "still finishing", "invited")];
}

function Funnel({ s }: { s: Summary }) {
  const top = Math.max(1, s.funnel[0]?.people ?? 1);
  const waits = waitingBefore(s);
  return (
    <ol className="space-y-3">
      {s.funnel.map((f, i) => (
        <li key={f.step}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-xs"><span className="text-slate-700">{f.step}</span>
            <span className="text-right">{waits[i] && <Link className="mr-3 text-amber-700 hover:underline" to={waits[i]!.to}>{waits[i]!.count} {waits[i]!.label}</Link>}<b className="tabular-nums text-slate-900">{f.people}</b></span></div>
          <div className="h-2 rounded bg-slate-100" aria-hidden><div className="h-full rounded transition-[width] duration-700 motion-reduce:transition-none" style={{ width: `${(100 * f.people) / top}%`, background: TONE.good }} /></div>
        </li>
      ))}
    </ol>
  );
}

export function OnboardingPanel() {
  const q = useOnboarding(true);
  const last = useQuery({ queryKey: ["onboarding", "records", "last"], queryFn: () => get<{ items: OnboardingRecord[] }>("/onboarding/records?page_size=6"), refetchInterval: 60_000 });
  const s = q.data, c = s?.counts;
  if (c && !c.all) return null;  // nothing to show until the first person is added; the menu leads there
  return (
    <section aria-label="Onboarding" className="space-y-3">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <KpiTile loading={q.isLoading} tone={c?.approval ? "amber" : "indigo"} icon={<Clock />} label="Pending approvals" value={c?.approval ?? 0} href={list("approval")} />
        <KpiTile loading={q.isLoading} tone="indigo" icon={<Hourglass />} label="Onboarding in progress" value={s?.in_progress ?? 0} href="/admin/onboarding" hint={s?.incomplete ? `${s.incomplete} missing details` : undefined} />
        <KpiTile loading={q.isLoading} tone="indigo" icon={<MailCheck />} label="Invitations open" value={c?.stages?.invited ?? 0} href={list("invited")} hint="sent, not signed in yet" />
        <KpiTile loading={q.isLoading} tone={c?.stages?.invite_failed ? "amber" : "indigo"} icon={<MailWarning />} label="Invitation failures" value={c?.stages?.invite_failed ?? 0} href={list("failed")} />
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="From resume to first sign-in" subtitle="How many people have reached each step" loading={q.isLoading} empty={!c?.all} emptyText="Appears once you add the first new employee."
          csv={{ name: "onboarding", rows: s?.funnel ?? [] }}>{s && <Funnel s={s} />}</ChartCard>
        <Card>
          <CardHeader title="Last added" actions={<Link to="/admin/onboarding" className="text-xs font-semibold text-accent-700 hover:underline">All records</Link>} />
          {last.isLoading ? <div className="p-5"><SkeletonText lines={5} /></div> : !last.data?.items.length ? <EmptyState title="Nobody yet" /> : (
            <ul className="divide-y divide-slate-100">{last.data.items.map((r) => (
              <li key={r.id}><Link to={`/admin/onboarding/${r.id}`} className="flex items-center gap-3 px-5 py-2.5 text-sm transition-colors hover:bg-slate-50">
                <span className="min-w-0 flex-1"><span className="block truncate font-medium text-slate-900">{r.full_name ?? r.resume?.filename ?? "No name yet"}</span><span className="block text-xs text-slate-500">{fmtDateTime(r.created_at)}</span></span><Badge tone={stageTone(r.stage)}>{r.stage_label}</Badge></Link></li>))}</ul>
          )}
        </Card>
      </div>
    </section>
  );
}
