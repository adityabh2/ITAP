/**
 * Exam Creation Home: the first thing an exam manager sees on the Examinations page. A plain workbench (steps and
 * Create exam), then full-width rows: quick start, the templates, and work in hand (drafts beside recent exams, each
 * as a timeline). It is a working page, so it does not look like the dashboard.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Copy, FilePen, History, Layers, LibraryBig, PenSquare, Plus, Sparkles, Wand2 } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, Skeleton } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { ModeBadge } from "@/components/shared/assessment";
import { LifecycleBadge } from "@/features/assessments/lifecycle";
import { cn, fmtDateTime } from "@/utils";
import { useTemplateList } from "./api";
import { STEPS } from "./steps";
import { TemplateGrid, TemplateIcon } from "./Templates";
import { MetaChip, Timeline, type TimelineTone } from "@/components/shared/Timeline";
import { readLocalDraft, clearLocalDraft } from "./draft";

function QuickCard({ icon, title, hint, onClick, to, accent }: { icon: ReactNode; title: string; hint: string; onClick?: () => void; to?: string; accent: string }) {
  const body = (
    <>
      <span className={cn("grid h-10 w-10 shrink-0 place-items-center rounded-xl [&>svg]:h-5 [&>svg]:w-5", accent)}>{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-slate-900">{title}</span>
        <span className="block truncate text-xs text-slate-500">{hint}</span>
      </span>
      <ArrowRight className="h-4 w-4 shrink-0 text-slate-300 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-accent-600" />
    </>
  );
  const cls = "group flex items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:border-accent-200 hover:shadow-raised";
  return to ? <Link to={to} className={cls}>{body}</Link> : <button type="button" onClick={onClick} className={cls}>{body}</button>;
}

export default function ExamHome({ onShowAll }: { onShowAll: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const local = readLocalDraft();
  const all = useTemplateList();
  const recentTemplates = (all.data ?? []).filter((t) => t.last_used_at).sort((a, b) => (b.last_used_at ?? "").localeCompare(a.last_used_at ?? "")).slice(0, 3);
  const drafts = useQuery({ queryKey: ["assessments", "home-drafts"], queryFn: () => get<{ items: any[]; total: number }>("/assessments?internal=true&status=draft&page=1&page_size=5&sort=-updated") });
  const recent = useQuery({ queryKey: ["assessments", "home-recent"], queryFn: () => get<{ items: any[]; total: number }>("/assessments?internal=true&page=1&page_size=6&sort=-updated") });

  async function duplicate(a: any) {
    try {
      const copy = await post<any>(`/assessments/${a.id}/duplicate`);
      toast.success(`Copy of “${a.name}” created as a draft`);
      qc.invalidateQueries({ queryKey: ["assessments"] });
      nav(`/admin/assessments/${copy.id}`);
    } catch (e) { toast.error((e as Error).message); }
  }
  const scrollToRecent = () => document.getElementById("recent-exams")?.scrollIntoView({ behavior: "smooth", block: "start" });

  const draftCount = (drafts.data?.total ?? 0) + (local ? 1 : 0);
  const tone = (a: any): TimelineTone => (a.lifecycle === "draft" ? "amber" : a.lifecycle === "archived" ? "slate" : "indigo");

  return (
    <div className="space-y-6">
      {/* Workbench: what this page is for, the steps, and the one main action. */}
      <section className="workbench animate-page-in px-5 py-5 sm:px-7 sm:py-6">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <MetaChip icon={<Wand2 />}>Exam Studio</MetaChip>
              {recent.data && <MetaChip icon={<Layers />}>{recent.data.total} {recent.data.total === 1 ? "exam" : "exams"}</MetaChip>}
              {drafts.data && <MetaChip icon={<FilePen />}>{draftCount} {draftCount === 1 ? "draft" : "drafts"}</MetaChip>}
            </div>
            <h2 className="mt-3 font-display text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">Create your next examination</h2>
            <ol className="stepper mt-3">
              {["Pick a template", "Choose people", "Review questions", "Publish"].map((step, i) => <li key={step}><b>{i + 1}</b>{step}</li>)}
            </ol>
          </div>
          <div className="flex shrink-0 flex-col gap-2 sm:flex-row">
            <Button size="lg" onClick={() => nav("/admin/assess/create")}><Plus className="h-5 w-5" /> Create exam</Button>
            <Button size="lg" variant="secondary" onClick={() => nav("/admin/assess/templates")}><LibraryBig className="h-5 w-5" /> Template library</Button>
          </div>
        </div>
      </section>

      <div className="space-y-6">
        {/* Ways to start, across the full width. */}
        <div className="rise-in space-y-6">
          <section>
            <h2 className="mb-3 font-display text-base font-semibold text-slate-900">Quick start</h2>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {local ? (
                <QuickCard icon={<FilePen />} accent="bg-amber-50 text-amber-700" title="Continue draft"
                  hint={`${local.name || "Untitled exam"} · step ${local.step + 1} of ${STEPS.length}`} to="/admin/assess/create?resume=1" />
              ) : drafts.data?.items?.[0] ? (
                <QuickCard icon={<FilePen />} accent="bg-amber-50 text-amber-700" title="Continue draft" hint={drafts.data.items[0].name}
                  to={`/admin/assessments/${drafts.data.items[0].id}`} />
              ) : (
                <QuickCard icon={<FilePen />} accent="bg-slate-100 text-slate-400" title="Continue draft" hint="No drafts in progress" onClick={() => nav("/admin/assess/create")} />
              )}
              <QuickCard icon={<History />} accent="bg-indigo-50 text-indigo-700" title="Recently used template"
                hint={recentTemplates[0] ? recentTemplates[0].name : "Templates you use appear here"}
                onClick={() => nav(`/admin/assess/create${recentTemplates[0] ? `?template=${recentTemplates[0].key}` : ""}`)} />
              <QuickCard icon={<Copy />} accent="bg-violet-50 text-violet-700" title="Duplicate previous exam" hint="Copy an exam's rules and questions" onClick={scrollToRecent} />
              <QuickCard icon={<PenSquare />} accent="bg-teal-50 text-teal-700" title="Create from scratch" hint="Sensible defaults, shape everything" to="/admin/assess/create?template=custom" />
            </div>
            {recentTemplates.length > 1 && (
              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span>Recently used:</span>
                {recentTemplates.map((t) => (
                  <Link key={t.key} to={`/admin/assess/create?template=${t.key}`} className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-1 font-medium text-slate-700 ring-1 ring-slate-200 hover:ring-accent-300">
                    <TemplateIcon t={t} size="sm" />{t.name}
                  </Link>
                ))}
              </div>
            )}
          </section>

          <section>
            <div className="mb-3 flex items-end justify-between gap-3">
              <div>
                <h2 className="font-display text-base font-semibold text-slate-900">Start from a template</h2>
                <p className="text-sm text-slate-500">Every setting is filled in for you. Pick one, choose who sits it, and publish.</p>
              </div>
              <Link to="/admin/assess/templates" className="hidden items-center gap-1 text-sm font-medium text-accent-700 hover:underline sm:inline-flex">All templates <ArrowRight className="h-4 w-4" /></Link>
            </div>
            <TemplateGrid />
          </section>
        </div>

        {/* Work already in hand: drafts beside recent exams. */}
        <aside id="recent-exams" className="grid scroll-mt-24 grid-cols-1 items-start gap-5 lg:grid-cols-5">
          <div className="card lg:col-span-2">
            <div className="flex items-center justify-between px-5 pt-4">
              <h3 className="font-display text-base font-semibold text-slate-900">Drafts</h3>
              <Link to="/admin/exams/assessments?tab=list&status=draft" className="text-xs font-medium text-accent-700 hover:underline">All drafts</Link>
            </div>
          {local && (
            <div className="mx-4 mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-amber-200 bg-amber-50/60 p-3">
              <FilePen className="h-4 w-4 text-amber-600" />
              <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium text-slate-900">{local.name || "Untitled exam"}</div><div className="text-xs text-slate-500">Unfinished in the builder · saved {fmtDateTime(local.savedAt)}</div></div>
              <Button size="sm" variant="ghost" onClick={() => { clearLocalDraft(); nav(0); }}>Discard</Button>
              <Button size="sm" onClick={() => nav("/admin/assess/create?resume=1")}>Resume</Button>
            </div>
          )}
            {drafts.isLoading ? <div className="p-5"><Skeleton className="h-24" /></div> : !drafts.data?.items.length ? (
              !local && <p className="px-5 py-6 text-center text-sm text-slate-400">No drafts. Exams you save without publishing appear here.</p>
            ) : (
              <Timeline label="Drafts" items={drafts.data.items.map((a) => ({
                id: a.id, title: a.name, to: `/admin/assessments/${a.id}`, tone: "amber" as const, icon: <FilePen />,
                detail: <>Updated {fmtDateTime(a.updated_at)}</>,
              }))} />
            )}
            <div className="h-2" />
          </div>

          <div className="card lg:col-span-3">
            <div className="flex items-center justify-between px-5 pt-4">
              <h3 className="font-display text-base font-semibold text-slate-900">Recent exams</h3>
              <button type="button" onClick={onShowAll} className="text-xs font-medium text-accent-700 hover:underline">All exams</button>
            </div>
            {recent.isLoading ? <div className="p-5"><Skeleton className="h-40" /></div> : !recent.data?.items.length ? (
              <p className="px-5 py-6 text-center text-sm text-slate-400">No exams yet. Pick a template to create the first one.</p>
            ) : (
              <Timeline label="Recent exams" items={recent.data.items.map((a) => ({
                id: a.id, title: a.name, to: `/admin/assessments/${a.id}`, tone: tone(a), icon: <Layers />,
                detail: <>
                  <LifecycleBadge state={a.lifecycle} /> {a.mode === "proctored" && <ModeBadge mode="proctored" />}
                  {a.settings?.template?.name && <Badge tone="slate">{a.settings.template.name}</Badge>}
                  <span>{fmtDateTime(a.updated_at)}</span>
                </>,
                trailing: <Button size="sm" variant="ghost" className="mt-1.5" onClick={() => duplicate(a)} aria-label={`Duplicate ${a.name}`}><Copy className="h-4 w-4" /></Button>,
              }))} />
            )}
            <div className="h-2" />
          </div>
        </aside>
      </div>
      <p className="flex items-center justify-center gap-1.5 text-xs text-slate-400">
        <Sparkles className="h-3.5 w-3.5" /> Need fixed question lists, adaptive plans or own-module papers? Use the <Link to="/admin/assess/new" className="font-medium text-accent-700 hover:underline">advanced studio</Link>.
      </p>
    </div>
  );
}
