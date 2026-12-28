/** What the examination and the people dashboards share: the list of waiting decisions and the meaning of the bars. */
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Card, CardHeader, EmptyState, SkeletonCard } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import type { Overview as Automation } from "@/features/assessment-automation/model";
import { get } from "@/services/api-client";
import { cn } from "@/utils";
import type { Series } from "./charts";
import { useOnboarding } from "./OnboardingPanel";
import { REVIEW_LABELS, type Overview } from "./parts";

export const OUTCOME: Series[] = [{ key: "completed", label: "Completed", tone: "good" }, { key: "open", label: "Not finished yet", tone: "open" }, { key: "missed", label: "Missed", tone: "look" }];
export const FLAGS: Series[] = [{ key: "reviewed", label: "Reviewed", tone: "good" }, { key: "waiting", label: "Waiting for review", tone: "look" }];

/** Everything waiting for a decision, in one list. Independent of the filters. */
export function ToDo({ o, loading, incidents = 0 }: { o?: Overview; loading: boolean; incidents?: number }) {
  const { can } = useAuth();
  const onb = useOnboarding(can("onboarding.manage") || can("onboarding.approve")).data;
  const auto = useQuery({ queryKey: ["assessment-automation", "overview"], queryFn: () => get<Automation>("/assessment-automation/overview"), enabled: can("assessments.manage"), refetchInterval: 60_000 }).data;
  if (loading) return <SkeletonCard lines={6} />;
  const st = onb?.counts.stages ?? {};
  const mine = [
    { key: "incidents", title: "Proctoring incidents to decide on", count: incidents, link: "/admin/security/incidents?status=pending", urgent: true },
    { key: "invite_failed", title: "Invitations that were not delivered", count: st.invite_failed ?? 0, link: "/admin/onboarding?group=failed", urgent: true },
    { key: "account_failed", title: "Accounts that could not be created", count: st.account_failed ?? 0, link: "/admin/onboarding?group=failed", urgent: true },
    { key: "short", title: "Prepared examinations that are not ready", count: (auto?.short ?? 0) + (auto?.failed ?? 0), link: "/admin/exams/automation?view=prepared", urgent: true },
    { key: "approval", title: "New employees waiting for approval", count: onb?.counts.approval ?? 0, link: "/admin/onboarding?group=approval", urgent: false },
    { key: "runs", title: "Prepared examinations waiting for approval", count: auto?.needs_approval ?? 0, link: "/admin/exams/automation?view=prepared", urgent: false },
    { key: "unread", title: "Resumes that could not be read", count: st.failed ?? 0, link: "/admin/onboarding?group=failed", urgent: false },
    { key: "missing", title: "New employees with missing details", count: onb?.incomplete ?? 0, link: "/admin/onboarding?missing=true", urgent: false },
    { key: "unmatched", title: "Resume skills not in the catalogue", count: onb?.unmatched_skills ?? 0, link: "/admin/onboarding?group=review", urgent: false },
  ].filter((x) => x.count > 0);
  const items = [
    ...mine,
    ...(o?.attention ?? []).map((a) => ({ key: a.key, title: a.title, count: a.count, link: a.link, urgent: a.severity === "high" })),
    ...Object.entries(o?.reviews ?? {}).filter(([, r]) => r.count > 0).map(([key, r]) => ({ key, title: REVIEW_LABELS[key] ?? key, count: r.count, link: r.link, urgent: false })),
  ].sort((a, b) => Number(b.urgent) - Number(a.urgent));
  return (
    <Card className="flex flex-col">
      <CardHeader title="Waiting for you" description="Open problems and decisions, most urgent first." />
      {!items.length ? <EmptyState icon={<CheckCircle2 />} title="Nothing is waiting" description="New reviews and problems appear here." /> : (
        <ul className="divide-y divide-slate-100">
          {items.slice(0, 9).map((i) => (
            <li key={i.key}><Link to={i.link} className="flex items-center gap-3 px-5 py-3 text-sm transition-colors hover:bg-slate-50">
              <AlertTriangle aria-hidden className={cn("h-4 w-4 shrink-0", i.urgent ? "text-red-600" : "text-amber-600")} />
              <span className="min-w-0 flex-1 text-slate-800">{i.title}{i.urgent && <span className="ml-1.5 text-xs font-semibold text-red-700">Urgent</span>}</span>
              <b className="tabular-nums text-slate-900">{i.count}</b>
            </Link></li>
          ))}
        </ul>
      )}
    </Card>
  );
}
