/**
 * Read a module in the app: topics on the left, the files' text section by section on the right. A section counts
 * as read when its end scrolls into view (an invisible marker after each section); opening the page alone counts
 * for nothing. Topics complete when all their sections are read; the module can be marked complete at 100%.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BookOpen, CheckCircle2, Circle, ExternalLink } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, ConfirmButton, EmptyState, ErrorBox, Loading, ProgressBar } from "@/components/ui";
import { useAction } from "@/hooks/useApi";
import { cn } from "@/utils";
import { learningApi, MY_LEARNING_KEY } from "@/features/learning/api";
import { nextUnreached, percentLabel, readerApi, serialQueue, type Reader } from "@/features/learning/reader";

export default function ModuleReader() {
  const mid = Number(useParams().id);
  const key = ["module-reader", mid];
  const qc = useQueryClient();
  const q = useQuery({ queryKey: key, queryFn: () => readerApi.get(mid) });
  const history = useQuery({ queryKey: ["module-history", mid], queryFn: () => readerApi.history(mid) });
  const sent = useRef(new Set<string>());
  const markers = useRef(new Map<string, HTMLDivElement>());
  const queue = useRef(serialQueue()).current;

  // One observer for every section's end marker; each section is reported once.
  useEffect(() => {
    if (!q.data) return;
    const obs = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const k = (e.target as HTMLElement).dataset.key!;
        if (sent.current.has(k)) continue;
        sent.current.add(k);
        const [m, i] = k.split(":").map(Number);
        // One report at a time, so the server never loses a section to a parallel write.
        queue(() => readerApi.reached(mid, m, i)).then((p) => {
          const before = qc.getQueryData<Reader>(key)?.progress.topics_done;
          qc.setQueryData<Reader>(key, (old) => old && {
            ...old, progress: { ...old.progress, ...p },
            materials: old.materials.map((x) => (x.id !== m ? x : { ...x, sections: x.sections.map((s) => (s.index === i ? { ...s, reached: true } : s)) })),
          });
          qc.invalidateQueries({ queryKey: MY_LEARNING_KEY });
          if (p.topics_done !== before) qc.invalidateQueries({ queryKey: key }); // topic list shows completion dates
        }).catch(() => sent.current.delete(k));
      }
    }, { threshold: 1 });
    // Sections the server already counts as read are not reported again.
    for (const x of q.data.materials) for (const s of x.sections) if (s.reached) sent.current.add(`${x.id}:${s.index}`);
    markers.current.forEach((el, k) => { if (!sent.current.has(k)) obs.observe(el); });
    return () => obs.disconnect();
  }, [q.data?.materials.length, mid]);

  const complete = useAction(() => learningApi.updateProgress(mid, { status: "completed" }), {
    success: "Marked complete. Your manager can now verify it.", invalidate: [key, MY_LEARNING_KEY],
  });
  const topicDone = useAction((t: string) => readerApi.completeTopic(mid, t), { success: "Topic complete", invalidate: [key] });

  if (q.isLoading) return <Card><Loading /></Card>;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data!;
  const p = r.progress;
  const next = nextUnreached(r.materials);
  const jump = (materialId: number, index: number) => document.getElementById(`s-${materialId}-${index}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <div className="space-y-4">
      <Link to="/my/learning" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> My modules</Link>
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold text-slate-900">{r.module.name}</h1>
            {r.module.description && <p className="mt-1 max-w-3xl text-sm text-slate-600">{r.module.description}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {next && <Button size="sm" variant="secondary" onClick={() => jump(next.material_id, next.index)}>Continue reading</Button>}
            {p.status !== "completed" && p.percent >= 100 && (
              <ConfirmButton size="sm" variant="primary" title="Mark module complete" confirmLabel="Mark complete"
                message="You have read everything in this module. Mark it complete? Your manager may verify it."
                onConfirm={() => complete.mutateAsync(undefined)}><CheckCircle2 className="h-3.5 w-3.5" /> Mark complete</ConfirmButton>
            )}
            {p.status === "completed" && <Badge tone="green">Completed</Badge>}
            {p.passed && <Badge tone="green">Passed</Badge>}
          </div>
        </div>
        <div className="mt-4 flex items-center gap-3"><ProgressBar value={p.percent} /><span className="shrink-0 text-xs font-medium text-slate-700">{percentLabel(p)}</span></div>
        {p.assessment && !p.passed && <p className="mt-2 text-xs text-amber-700">Last assessment: {p.assessment.percent}% — retake recommended.</p>}
        {!!r.module.objectives_list.length && (
          <ul className="mt-3 list-disc space-y-0.5 pl-5 text-sm text-slate-700">{r.module.objectives_list.map((o) => <li key={o}>{o}</li>)}</ul>
        )}
      </Card>

      {!r.materials.length ? (
        <Card><EmptyState icon={<BookOpen className="h-6 w-6" />} title="Nothing to read yet" description="The module's files are still being prepared, or it has only links." /></Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_1fr]">
          <Card className="h-fit p-3 lg:sticky lg:top-4">
            <div className="label px-1">Topics</div>
            {!r.topics.length && <p className="px-1 text-xs text-slate-500">This module is measured by files read.</p>}
            <ul className="space-y-0.5">
              {r.topics.map((t) => (
                <li key={t.name}>
                  <button type="button" disabled={!t.sections.length} onClick={() => t.sections[0] && jump(t.sections[0].material_id, t.sections[0].index)}
                    className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-slate-50 disabled:cursor-default">
                    {t.completed_at ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : <Circle className="h-4 w-4 shrink-0 text-slate-300" />}
                    <span className={cn("min-w-0 flex-1 truncate", t.completed_at ? "text-slate-500" : "text-slate-800")}>{t.name}</span>
                  </button>
                  {!t.completed_at && !t.sections.length && p.materials_total > 0 && p.materials_done === p.materials_total && (
                    <Button size="sm" variant="ghost" className="ml-6" loading={topicDone.isPending} onClick={() => topicDone.mutate(t.name)}>Mark topic complete</Button>
                  )}
                </li>
              ))}
            </ul>
            {r.links.length > 0 && <>
              <div className="label mt-3 px-1">Links</div>
              <ul className="space-y-1">
                {r.links.map((l) => (
                  <li key={l.id}><a href={l.url} target="_blank" rel="noopener noreferrer" onClick={() => learningApi.openMaterial(mid, l.id).catch(() => undefined)}
                    className="flex items-center gap-1.5 px-2 text-sm text-accent-700 hover:underline"><ExternalLink className="h-3.5 w-3.5" />{l.title}</a></li>
                ))}
              </ul>
            </>}
          </Card>
          <div className="space-y-4">
            {r.materials.map((m) => (
              <Card key={m.id} className="p-5">
                <h2 className="mb-3 text-[15px] font-semibold text-slate-900">{m.title}</h2>
                {m.sections.map((s) => {
                  const k = `${m.id}:${s.index}`;
                  return (
                    <section key={k} id={`s-${m.id}-${s.index}`} className="scroll-mt-4 border-t border-slate-100 py-3 first:border-t-0 first:pt-0">
                      <div className="mb-1 flex items-center gap-2">
                        {s.heading && <h3 className="text-sm font-semibold text-slate-800">{s.heading}</h3>}
                        {s.topic && s.topic !== "General" && <Badge tone="teal">{s.topic}</Badge>}
                        {s.reached && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-label="Read" />}
                      </div>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{s.text}</div>
                      <div data-key={k} ref={(el) => { if (el) markers.current.set(k, el); else markers.current.delete(k); }} className="h-px" aria-hidden />
                    </section>
                  );
                })}
              </Card>
            ))}
          </div>
        </div>
      )}

      {!!history.data?.length && (
        <Card className="p-5">
          <h2 className="mb-2 text-[15px] font-semibold text-slate-900">History</h2>
          <ul className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
            {history.data.map((h) => (
              <li key={h.month} className="rounded-lg border border-slate-200 px-3 py-2">
                <div className="text-xs text-slate-500">{h.month}</div>
                <div className="font-semibold tabular-nums">{h.learning_percent}% read</div>
                <div className="text-xs text-slate-500">{h.best_score == null ? "no assessment" : `best ${h.best_score}%`}{h.passed ? " · passed" : ""}</div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
