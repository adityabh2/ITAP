/**
 * Exam Creation Home: the first thing an exam manager sees. A welcome band with Create Exam, the template cards
 * straight below, quick-start shortcuts (continue draft, recently used, duplicate, from scratch) and recent work.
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
import { TemplateGrid, TemplateIcon } from "./Templates";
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
  const drafts = useQuery({ queryKey: ["assessments", "home-drafts"], queryFn: () => get<{ items: any[]; total: number }>("/assessments?status=draft&page=1&page_size=5&sort=-updated") });
  const recent = useQuery({ queryKey: ["assessments", "home-recent"], queryFn: () => get<{ items: any[]; total: number }>("/assessments?page=1&page_size=6&sort=-updated") });

  async function duplicate(a: any) {
    try {
      const copy = await post<any>(`/assessments/${a.id}/duplicate`);
      toast.success(`Copy of “${a.name}” created as a draft`);
      qc.invalidateQueries({ queryKey: ["assessments"] });
      nav(`/admin/assessments/${copy.id}`);
    } catch (e) { toast.error((e as Error).message); }
  }
  const scrollToRecent = () => document.getElementById("recent-exams")?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <div className="space-y-8">
      {/* Welcome */}
      <section className="relative overflow-hidden rounded-3xl bg-navy-900 px-6 py-8 text-white shadow-raised sm:px-10 sm:py-10 animate-page-in">
        <div aria-hidden className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent-500/30 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-32 right-40 h-72 w-72 rounded-full bg-violet-500/25 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-[0.07] [background-image:radial-gradient(white_1px,transparent_1px)] [background-size:18px_18px]" />
        <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-xl">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-indigo-100 ring-1 ring-white/15"><Wand2 className="h-3.5 w-3.5" /> Exam Studio</span>
            <h1 className="mt-3 font-display text-2xl font-semibold tracking-tight sm:text-3xl">Create Your Next Assessment</h1>
            <p className="mt-2 text-sm text-indigo-100/80 sm:text-base">Build, schedule and manage employee assessments in just a few simple steps.</p>
            <ol className="mt-4 flex flex-wrap items-center gap-2 text-xs text-indigo-100/70">
              {["Pick a template", "Choose people", "Review questions", "Publish"].map((s, i) => (
                <li key={s} className="flex items-center gap-2"><span className="grid h-5 w-5 place-items-center rounded-full bg-white/10 text-[10px] font-semibold text-white">{i + 1}</span>{s}{i < 3 && <span className="text-white/20">—</span>}</li>
              ))}
            </ol>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row lg:flex-col xl:flex-row">
            <Button size="lg" className="bg-white !text-navy-900 shadow-lg hover:bg-indigo-50" onClick={() => nav("/admin/assess/create")}>
              <Plus className="h-5 w-5" /> Create Exam
            </Button>
            <Button size="lg" variant="ghost" className="!text-white ring-1 ring-white/25 hover:bg-white/10" onClick={() => nav("/admin/assess/templates")}>
              <LibraryBig className="h-5 w-5" /> Browse All Templates
            </Button>
          </div>
        </div>
      </section>

      {/* Templates first */}
      <section>
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <h2 className="font-display text-lg font-semibold text-slate-900">Start from a template</h2>
            <p className="text-sm text-slate-500">Every setting is filled in for you. Pick one, choose who sits it, and publish.</p>
          </div>
          <Link to="/admin/assess/templates" className="hidden items-center gap-1 text-sm font-medium text-accent-700 hover:underline sm:inline-flex">Template library <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <TemplateGrid />
      </section>

      {/* Quick start */}
      <section>
        <h2 className="mb-3 font-display text-lg font-semibold text-slate-900">Quick start</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {local ? (
            <QuickCard icon={<FilePen />} accent="bg-amber-50 text-amber-700" title="Continue draft"
              hint={`${local.name || "Untitled exam"} · step ${local.step + 1} of 3`} to="/admin/assess/create?resume=1" />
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

      {/* Recent work */}
      <section id="recent-exams" className="grid scroll-mt-24 grid-cols-1 gap-4 lg:grid-cols-5">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-card lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-display text-base font-semibold text-slate-900">Drafts</h3>
            <Link to="/admin/exams/assessments?tab=list&status=draft" className="text-xs font-medium text-accent-700 hover:underline">All drafts</Link>
          </div>
          {local && (
            <div className="mb-2 flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50/60 p-3">
              <FilePen className="h-4 w-4 text-amber-600" />
              <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium text-slate-900">{local.name || "Untitled exam"}</div><div className="text-xs text-slate-500">Unfinished in the builder · saved {fmtDateTime(local.savedAt)}</div></div>
              <Button size="sm" variant="ghost" onClick={() => { clearLocalDraft(); nav(0); }}>Discard</Button>
              <Button size="sm" onClick={() => nav("/admin/assess/create?resume=1")}>Resume</Button>
            </div>
          )}
          {drafts.isLoading ? <Skeleton className="h-32" /> : !drafts.data?.items.length && !local ? (
            <p className="py-6 text-center text-sm text-slate-400">No drafts. Exams you save without publishing appear here.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {drafts.data?.items.map((a) => (
                <li key={a.id} className="flex items-center gap-3 py-2.5">
                  <div className="min-w-0 flex-1"><Link to={`/admin/assessments/${a.id}`} className="block truncate text-sm font-medium text-slate-900 hover:text-accent-700">{a.name}</Link><div className="text-xs text-slate-400">Updated {fmtDateTime(a.updated_at)}</div></div>
                  <Button size="sm" variant="secondary" asChild><Link to={`/admin/assessments/${a.id}`}>Open</Link></Button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-card lg:col-span-3">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="font-display text-base font-semibold text-slate-900">Recent exams</h3>
            <button type="button" onClick={onShowAll} className="text-xs font-medium text-accent-700 hover:underline">All exams</button>
          </div>
          {recent.isLoading ? <Skeleton className="h-40" /> : !recent.data?.items.length ? (
            <p className="py-6 text-center text-sm text-slate-400">No exams yet. Pick a template above to create the first one.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {recent.data.items.map((a) => (
                <li key={a.id} className="flex items-center gap-3 py-2.5">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-500"><Layers className="h-4 w-4" /></span>
                  <div className="min-w-0 flex-1">
                    <Link to={`/admin/assessments/${a.id}`} className="block truncate text-sm font-medium text-slate-900 hover:text-accent-700">{a.name}</Link>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
                      <LifecycleBadge state={a.lifecycle} /> {a.mode === "proctored" && <ModeBadge mode="proctored" />}
                      {a.settings?.template?.name && <Badge tone="slate">{a.settings.template.name}</Badge>}
                      <span>{fmtDateTime(a.updated_at)}</span>
                    </div>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => duplicate(a)} aria-label={`Duplicate ${a.name}`}><Copy className="h-4 w-4" /><span className="hidden sm:inline">Duplicate</span></Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
      <p className="flex items-center justify-center gap-1.5 text-xs text-slate-400">
        <Sparkles className="h-3.5 w-3.5" /> Need fixed question lists, adaptive plans or own-module papers? Use the <Link to="/admin/assess/new" className="font-medium text-accent-700 hover:underline">advanced studio</Link>.
      </p>
    </div>
  );
}
