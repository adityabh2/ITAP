import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, Boxes, CheckCheck, ClipboardCheck, ClipboardList, GraduationCap, SearchX, Settings2, Star, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import {
  Badge, Button, Card, DataPagination, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, type Tone,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, type Page } from "@/features/organization/listing";
import { cn, fmtDateTime, titleCase } from "@/utils";

const CATEGORY_TONE: Record<string, Tone> = { assessment: "blue", task: "teal", review: "amber", account: "slate", development: "green", system: "slate", module: "blue" };
/** Category icon chip; tints use classes that are remapped in dark mode. */
const CATEGORY_ICON: Record<string, [ReactNode, string]> = {
  assessment: [<ClipboardCheck key="a" />, "bg-sky-50 text-sky-700"], task: [<ClipboardList key="t" />, "bg-accent-50 text-accent-700"],
  review: [<Star key="r" />, "bg-amber-50 text-amber-700"], account: [<UserRound key="u" />, "bg-slate-100 text-slate-600"],
  development: [<GraduationCap key="d" />, "bg-emerald-50 text-emerald-700"], module: [<Boxes key="m" />, "bg-sky-50 text-sky-700"],
  system: [<Settings2 key="s" />, "bg-slate-100 text-slate-600"],
};
const CATEGORIES = ["assessment", "task", "review", "account", "development", "module", "system"];
const FILTER_KEYS = ["q", "category", "start", "end"];

export default function Notifications() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const unreadOnly = lp.get("unread") === "1";
  const params = {
    unread_only: unreadOnly, q: lp.get("q"), category: lp.get("category"), start: lp.get("start"), end: lp.get("end"),
    page: lp.page, page_size: lp.pageSize,
  };
  const q = useQuery({
    queryKey: ["notifications", "list", params],
    queryFn: () => get<Page<any> & { unread: number }>(`/notifications${qs(params)}`),
    placeholderData: keepPreviousData,
  });
  const readAll = useAction(() => post("/notifications/read-all"), { success: "All notifications marked as read", invalidate: [["notifications"]] });
  const items: any[] = q.data?.items ?? [];
  const filtered = hasFilters(lp, FILTER_KEYS);
  const clear = () => { setTerm(""); clearFilters(lp, FILTER_KEYS); };

  const open = async (n: any) => {
    if (!n.read_at) {
      try {
        await post(`/notifications/${n.id}/read`);
        qc.invalidateQueries({ queryKey: ["notifications"] });
      } catch {
        /* not critical */
      }
    }
    if (n.link) nav(n.link);
  };

  return (
    <div>
      <PageHeader title="Notifications" description={q.data ? `${q.data.unread} unread` : undefined}
        actions={<Button variant="secondary" disabled={!q.data?.unread} loading={readAll.isPending} onClick={() => readAll.mutate(undefined)}><CheckCheck className="h-4 w-4" /> Mark all as read</Button>} />
      <div className="mb-4 flex gap-1 border-b border-slate-200" role="tablist" aria-label="Notification view">
        {([[false, "All"], [true, "Unread"]] as const).map(([v, l]) => (
          <button key={l} type="button" role="tab" aria-selected={unreadOnly === v} onClick={() => lp.set({ unread: v ? "1" : "" })}
            className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors", unreadOnly === v ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800")}>
            {l}{v && !!q.data?.unread && <span className="figure ml-1.5 rounded-full bg-accent-50 px-1.5 py-0.5 text-[11px] font-semibold text-accent-700">{q.data.unread}</span>}
          </button>
        ))}
      </div>
      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Search" className="lg:col-span-2"><Input type="search" placeholder="Title or message" value={term} onChange={(e) => setTerm(e.target.value)} /></Field>
          <Field label="Category">
            <Select value={lp.get("category")} onChange={(e) => lp.set({ category: e.target.value })}>
              <option value="">All categories</option>
              {CATEGORIES.map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}
            </Select>
          </Field>
          <Field label="From"><Input type="date" value={lp.get("start")} max={lp.get("end") || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
          <Field label="To"><Input type="date" value={lp.get("end")} min={lp.get("start") || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
        </div>
        {filtered && (
          <div className="flex justify-end border-b border-slate-100 px-4 py-2">
            <Button size="sm" variant="ghost" onClick={clear}>Clear filters</Button>
          </div>
        )}
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !items.length ? (
          filtered ? (
            <EmptyState icon={<SearchX />} title="No results match these filters"
              action={<Button variant="secondary" size="sm" onClick={clear}>Clear filters</Button>} />
          ) : (
            <EmptyState icon={unreadOnly ? <BellOff /> : <Bell />} title={unreadOnly ? "No unread notifications" : "No notifications"} description="Task assignments, review updates and assessment reminders will appear here." />
          )
        ) : (
          <ul className={cn("divide-y divide-slate-100", q.isPlaceholderData && "opacity-60")}>
            {items.map((n) => (
              <li key={n.id}>
                <button type="button" onClick={() => open(n)} className={cn("flex w-full items-start gap-3.5 px-5 py-3.5 text-left transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent-500", !n.read_at && "bg-accent-50/40")}>
                  <span className={cn("relative mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg [&_svg]:h-4 [&_svg]:w-4", (CATEGORY_ICON[n.category] ?? CATEGORY_ICON.system)[1])}>
                    <span aria-hidden className="contents">{(CATEGORY_ICON[n.category] ?? CATEGORY_ICON.system)[0]}</span>
                    {!n.read_at && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-accent-500 ring-2 ring-white" />}
                    <span className="sr-only">{n.read_at ? "Read" : "Unread"}</span>
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={cn("text-sm", n.read_at ? "text-slate-700" : "font-medium text-slate-900")}>{n.title}</span>
                      <Badge tone={CATEGORY_TONE[n.category] ?? "slate"}>{titleCase(n.category)}</Badge>
                    </div>
                    {n.body && <p className="mt-0.5 text-sm text-slate-600">{n.body}</p>}
                    <div className="mt-0.5 text-xs text-slate-400">{fmtDateTime(n.at)}{n.link ? " · Open" : !n.read_at ? " · Mark as read" : ""}</div>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
        {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="notifications" />}
      </Card>
    </div>
  );
}
