/** Recruitment examinations: one row per assessment, with progress and whether the sign-in details were sent. */
import { useQuery } from "@tanstack/react-query";
import { ClipboardList, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorBox, Loading, PageHeader, TBody, Td, Th, THead, Table } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { CampaignProgress, type Campaign } from "@/components/shared/CampaignProgress";
import { fmtDateTime, pct } from "@/utils";
import { CollectCredentials } from "./Credentials";
import { ACCESS_LABELS, PROGRESS_LABELS, RECRUITMENT_KEYS as INV, accessTone, type RecruitmentExam } from "./model";

export default function RecruitmentExams() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const q = useQuery({ queryKey: ["recruitment", "assessments"], queryFn: () => get<RecruitmentExam[]>("/recruitment/assessments"), refetchInterval: 30_000 });
  const making = useQuery({ queryKey: ["campaigns", "recruitment"], enabled: manage, queryFn: () => get<Campaign[]>("/campaigns?kind=recruitment"), refetchInterval: 15_000 });
  const retry = useAction((id: number) => post<{ retried: number }>(`/instances/${id}/retry-emails`), {
    success: (r: { retried: number }) => (r.retried ? `Sending ${r.retried} again` : "No failed e-mails to send again"), invalidate: INV });
  return (
    <div>
      <PageHeader title="Assessments" description="Assessments sent to candidates. An assessment is created from its job opening, using the skills the job requires."
        actions={manage && <Button asChild><Link to="/admin/recruitment/jobs">Choose a job to assess</Link></Button>} />
      {making.data?.map((c) => (
        <Card key={c.id} className="mb-4 p-4"><CampaignProgress id={c.id} onDone={() => q.refetch()}>{(now) => <CollectCredentials campaign={now} />}</CampaignProgress></Card>))}
      <Card>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !q.data?.length ? (
          <EmptyState icon={<ClipboardList />} title="No recruitment assessments yet" description="Open a job with candidates and choose “Create assessment”." />
        ) : (
          <Table>
            <THead><Th>Assessment</Th><Th>Window</Th><Th>Candidates</Th><Th>Sign-in details</Th><Th>Average</Th><Th /></THead>
            <TBody>
              {q.data.map((x) => (
                <tr key={x.instance_id}>
                  <Td><div className="font-medium text-slate-900">{x.name}</div>
                    <Link to={`/admin/recruitment/jobs/${x.job_id}`} className="text-xs text-accent-700 hover:underline">{x.job}</Link></Td>
                  <Td className="text-xs"><Badge tone={x.state === "open" ? "green" : x.state === "upcoming" ? "blue" : "slate"}>{x.state === "open" ? "Open" : x.state === "upcoming" ? "Upcoming" : "Closed"}</Badge>
                    <div className="mt-1 whitespace-nowrap text-slate-500">{fmtDateTime(x.opens_at)} – {fmtDateTime(x.closes_at)}</div></Td>
                  <Td><div className="figure text-slate-900">{x.candidates}</div>
                    <div className="text-xs text-slate-500">{Object.entries(x.progress).map(([k, n]) => `${n} ${(PROGRESS_LABELS[k] ?? k).toLowerCase()}`).join(" · ")}</div></Td>
                  <Td><div className="flex flex-wrap gap-1">{Object.entries(x.access).map(([k, n]) => <Badge key={k} tone={accessTone(k)}>{n} {(ACCESS_LABELS[k] ?? k).toLowerCase()}</Badge>)}</div></Td>
                  <Td className="figure">{x.average == null ? "—" : pct(x.average)}</Td>
                  <Td className="text-right"><div className="flex justify-end gap-1.5">
                    {manage && !!x.access.failed && x.state !== "closed" && (
                      <Button size="sm" variant="secondary" loading={retry.isPending && retry.variables === x.instance_id} onClick={() => retry.mutate(x.instance_id)}>
                        <RefreshCw className="h-3.5 w-3.5" /> Retry failed e-mails</Button>)}
                    <Button size="sm" variant="ghost" asChild><Link to={`/admin/recruitment/jobs/${x.job_id}`}>View results</Link></Button>
                  </div></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <InlineError error={retry.error} />
    </div>
  );
}
