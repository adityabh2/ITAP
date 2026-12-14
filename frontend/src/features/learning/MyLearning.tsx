/**
 * Employee "My learning": modules assigned to me (through my department, designation or personally) with progress,
 * materials, related assessments and recommended next modules. Questions and answers are never shown here.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, BookOpenCheck, CalendarClock, Check, CheckCircle2, Download, ExternalLink, Gauge, GraduationCap, Hourglass, Lightbulb } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { toast } from "sonner";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorBox, Loading, PageHeader, ProgressBar,
  StatCard, StatGrid, StatusBadge,
} from "@/components/ui";
import { useAction } from "@/hooks/useApi";
import { fmtDate, fmtDateTime } from "@/utils";
import { fmtBytes, modulesApi } from "@/features/modules/api";
import { learningApi, MY_LEARNING_KEY, type LearningItem } from "@/features/learning/api";
import { percentLabel } from "@/features/learning/reader";
import type { Material } from "@/features/modules/api";

type Filter = "pending" | "completed" | "all";

/** `embedded` drops the page header (used inside the My learning tabs). */
export default function MyLearning({ embedded = false }: { embedded?: boolean }) {
  const q = useQuery({ queryKey: MY_LEARNING_KEY, queryFn: learningApi.mine });
  const [filter, setFilter] = useState<Filter>("pending");
  const items = (q.data?.items ?? []).filter((i) => filter === "all" || (filter === "completed") === (i.progress.status === "completed"));
  return (
    <div>
      {!embedded && <PageHeader title="My learning" description="Modules assigned to you, your progress, the material to study and what to learn next." />}
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <>
          <StatGrid className="mb-5">
            <StatCard icon={<BookOpen />} label="Assigned modules" value={q.data!.summary.assigned} />
            <StatCard icon={<CheckCircle2 />} label="Completed" value={q.data!.summary.completed} tone="good" />
            <StatCard icon={<Hourglass />} label="Pending" value={q.data!.summary.pending} tone={q.data!.summary.overdue ? "warn" : "default"}
              hint={q.data!.summary.overdue ? `${q.data!.summary.overdue} overdue` : undefined} />
            <StatCard icon={<Gauge />} label="Overall progress" value={`${q.data!.summary.progress_pct}%`} />
          </StatGrid>
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
            <div className="space-y-4 xl:col-span-2">
              <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100/70 p-1" role="tablist" aria-label="Filter modules">
                {(["pending", "completed", "all"] as Filter[]).map((f) => (
                  <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}
                    className={`rounded-md px-3 py-1.5 text-sm font-medium transition-all duration-200 ${filter === f ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"}`}>
                    {f === "pending" ? `Pending (${q.data!.summary.pending})` : f === "completed" ? `Completed (${q.data!.summary.completed})` : "All"}
                  </button>
                ))}
              </div>
              {!items.length ? (
                <Card><EmptyState icon={<GraduationCap />}
                  title={q.data!.items.length ? (filter === "completed" ? "Nothing completed yet" : "All caught up") : "No learning assigned yet"}
                  description={q.data!.items.length ? undefined : "Modules your manager assigns to you, your department or your designation appear here."} /></Card>
              ) : items.map((i) => <LearningCard key={i.module.id} item={i} />)}
            </div>
            <Recommended data={q.data!.recommended} />
          </div>
        </>
      )}
    </div>
  );
}

function LearningCard({ item }: { item: LearningItem }) {
  const m = item.module;
  const p = item.progress;
  const complete = useAction(() => learningApi.updateProgress(m.id, { status: "completed" }), {
    success: "Marked as complete. Your manager can now verify it.", invalidate: [MY_LEARNING_KEY],
  });
  const start = useAction(() => learningApi.updateProgress(m.id, { status: "in_progress" }), { success: "Started", invalidate: [MY_LEARNING_KEY] });
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: MY_LEARNING_KEY });
  const viewed = new Set(p.viewed_material_ids ?? []);
  const total = p.materials_count ?? item.materials.length;
  const opened = p.materials_viewed ?? viewed.size;
  // The server records file downloads itself; links are recorded here when clicked (the new tab opens regardless).
  const openLink = (x: Material) => { learningApi.openMaterial(m.id, x.id).then(refresh, () => { /* tracking only; never block the link */ }); };
  const downloadFile = (x: Material) => modulesApi.downloadMaterial(x).then(refresh, (e) => toast.error(e.message));
  return (
    <Card hover className="group p-5 transition duration-300 hover:-translate-y-0.5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span aria-hidden className={`grid h-10 w-10 shrink-0 place-items-center rounded-lg transition-transform duration-300 group-hover:scale-105 ${
            p.status === "completed" ? "bg-emerald-50 text-emerald-700" : item.overdue ? "bg-red-50 text-red-700" : "bg-accent-50 text-accent-700"}`}>
            {p.status === "completed" ? <CheckCircle2 className="h-[18px] w-[18px]" /> : <BookOpen className="h-[18px] w-[18px]" />}
          </span>
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-slate-900">{m.name}</h3>
            <div className="mt-0.5 text-xs text-slate-500">
              Assigned via {item.assigned_via.map((v) => `${v.type === "user" ? "you" : v.name ?? v.type}`).join(", ")}
              {m.skills.length > 0 && <> · {m.skills.map((s) => s.name).join(", ")}</>}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {item.due_date && <Badge tone={item.overdue ? "red" : "slate"}><CalendarClock className="mr-1 h-3 w-3" />Due {fmtDate(item.due_date)}</Badge>}
          <StatusBadge status={p.status} />
          {p.passed && <Badge tone="green">Passed</Badge>}
          {p.verified_at && <Badge tone="green">Verified</Badge>}
        </div>
      </div>
      <div className="mt-3 flex items-center gap-3"><ProgressBar value={p.percent} /><span className="shrink-0 text-xs font-semibold text-slate-700">{percentLabel(p)}</span></div>
      <p className="mt-1 text-xs text-slate-500">
        Progress counts what you read in the app{p.status !== "completed" && p.percent >= 100 && " · you can now mark the module complete"}
        {p.last_accessed_at && <> · last opened {fmtDateTime(p.last_accessed_at)}</>}
      </p>
      {p.assessment && !p.passed && <p className="mt-1 text-xs text-amber-700">Last assessment: {p.assessment.percent}% — not passed yet.</p>}
      {p.note && <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">{p.note}</p>}
      {m.description && <p className="mt-3 text-sm text-slate-600">{m.description}</p>}
      {m.objectives && <div className="mt-3"><div className="label">Objectives</div><p className="whitespace-pre-line text-sm text-slate-700">{m.objectives}</p></div>}
      <div className="mt-3">
        <div className="label">Topics</div>
        <ul className="space-y-0.5 text-sm">
          {m.topic_tree.map((t) => <li key={t.name}><span className="text-slate-800">{t.name}</span>{t.subtopics.length > 0 && <span className="text-slate-500"> — {t.subtopics.join(", ")}</span>}</li>)}
        </ul>
      </div>
      <div className="mt-4">
        <div className="label">Materials{total > 0 && <span className="ml-1 font-normal normal-case text-slate-400">({opened}/{total} opened)</span>}</div>
        {!item.materials.length ? <p className="text-sm text-slate-400">No material attached.</p> : (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
            {item.materials.map((x) => (
              <li key={x.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 truncate text-slate-800">
                  {x.title}<span className="ml-2 text-xs text-slate-500">{x.kind === "url" ? "Link" : fmtBytes(x.size_bytes)}</span>
                  {viewed.has(x.id) && (
                    <span className="ml-2 inline-flex items-center gap-0.5 text-xs font-medium text-emerald-700">
                      <Check className="h-3 w-3" aria-hidden />Opened
                    </span>
                  )}
                </span>
                {x.kind === "file"
                  ? <Button size="sm" variant="ghost" onClick={() => downloadFile(x)} aria-label={`Download ${x.title}`}><Download className="h-3.5 w-3.5" /> Download</Button>
                  : <Button size="sm" variant="ghost" asChild>
                    <a href={x.url ?? undefined} target="_blank" rel="noopener noreferrer" onClick={() => openLink(x)} onAuxClick={(e) => e.button === 1 && openLink(x)} aria-label={`Open ${x.title} in a new tab`}>
                      <ExternalLink className="h-3.5 w-3.5" /> Open
                    </a>
                  </Button>}
              </li>
            ))}
          </ul>
        )}
      </div>
      {item.related_assessments.length > 0 && (
        <div className="mt-4">
          <div className="label">Related assessments</div>
          <ul className="space-y-1 text-sm">
            {item.related_assessments.map((a) => (
              <li key={a.instance_id} className="flex flex-wrap items-center gap-2">
                <span className="text-slate-800">{a.name}</span>
                <span className="text-xs text-slate-500">{fmtDateTime(a.opens_at)} – {fmtDateTime(a.closes_at)}</span>
                <StatusBadge status={a.status} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
        <Button size="sm" variant={p.status === "completed" ? "secondary" : "primary"} asChild>
          <Link to={`/my/learning/${m.id}`}><BookOpenCheck className="h-3.5 w-3.5" /> {p.status === "not_started" ? "Start reading" : p.status === "completed" ? "Review" : "Continue reading"}</Link>
        </Button>
        {p.status === "not_started" && <Button size="sm" variant="ghost" loading={start.isPending} onClick={() => start.mutate(undefined)}>Mark started</Button>}
        {p.status !== "completed" && p.percent >= 100 && (
          <ConfirmButton size="sm" variant="primary" title="Mark as complete" confirmLabel="Mark complete"
            message="Mark this module as complete? Your manager may verify it or ask you to revisit it."
            onConfirm={() => complete.mutateAsync(undefined)}><CheckCircle2 className="h-3.5 w-3.5" /> Mark complete</ConfirmButton>
        )}
        {p.status === "completed" && <span className="text-xs text-slate-500">Completed {fmtDateTime(p.completed_at)}{p.verified_at ? ` · verified by ${p.verified_by_name}` : " · awaiting verification"}</span>}
      </div>
    </Card>
  );
}

function Recommended({ data }: { data: { module_id: number; name: string; skill: string; gap: number; assigned: boolean }[] }) {
  return (
    <Card className="self-start">
      <CardHeader title="Recommended next" description="Modules for your biggest skill gaps that you have not completed." />
      {!data.length ? <EmptyState icon={<Lightbulb />} title="No recommendations" description="You have no open skill gaps with a matching module." /> : (
        <ul className="divide-y divide-slate-100">
          {data.map((r) => (
            <li key={r.module_id} className="px-5 py-3 transition-colors hover:bg-slate-50/70">
              <div className="text-sm font-medium text-slate-900">{r.name}</div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span>{r.skill}</span><Badge tone={r.gap >= 2 ? "red" : "amber"}>Gap {r.gap}</Badge>
                {r.assigned ? <Badge tone="blue">Assigned to you</Badge> : <Badge>Ask your manager</Badge>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
