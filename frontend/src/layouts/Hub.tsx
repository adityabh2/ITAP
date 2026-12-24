import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Plus } from "lucide-react";
import { Link, Navigate, NavLink, useParams } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/utils";
import { layoutKindFor, visibleTabs, type NavEntry } from "@/app/navigation";
import { PAGE_INFO, locate, menuFor, pagesOf, type MenuItem } from "@/app/menu";
import { Button, HubContext, Loading } from "@/components/ui";

/** Tabs for the pages related to a menu entry. The underline slides to the active one (measured, so any label fits). */
function RelatedTabs({ item, pages, current }: { item: MenuItem; pages: string[]; current: string }) {
  const navRef = useRef<HTMLElement>(null);
  const [bar, setBar] = useState<{ left: number; width: number } | null>(null);
  const [ready, setReady] = useState(false);
  useLayoutEffect(() => {
    const nav = navRef.current;
    const measure = () => {
      const el = nav?.querySelector<HTMLElement>('a[aria-current="page"]');
      if (!el) return setBar(null);
      setBar((p) => (p && p.left === el.offsetLeft && p.width === el.offsetWidth ? p : { left: el.offsetLeft, width: el.offsetWidth }));
      // Keep the active tab in view on narrow screens.
      const nl = nav!.scrollLeft, nw = nav!.clientWidth;
      if (el.offsetLeft < nl || el.offsetLeft + el.offsetWidth > nl + nw) nav!.scrollTo?.({ left: el.offsetLeft - 16, behavior: ready ? "smooth" : "auto" });
    };
    measure();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (nav && ro) ro.observe(nav);
    document.fonts?.ready.then(measure).catch(() => undefined);  // web fonts change label widths once they load
    return () => ro?.disconnect();
  }, [current, pages.length, ready]);
  useEffect(() => {
    if (bar && !ready) { const r = requestAnimationFrame(() => setReady(true)); return () => cancelAnimationFrame(r); }
  }, [bar, ready]);

  return (
    <nav ref={navRef} className="relative mt-4 flex gap-6 overflow-x-auto border-b border-slate-200 [scrollbar-width:none]" aria-label={`${item.label} sections`}>
      {pages.map((to) => (
        <NavLink key={to} to={to} end aria-current={to === current ? "page" : undefined}
          className={cn("shrink-0 pb-2.5 pt-1 text-sm font-medium transition-colors duration-150 focus-visible:outline-offset-2",
            to === current ? "text-slate-900" : "text-slate-500 hover:text-slate-800")}>
          {to === item.path ? item.tab ?? item.label : PAGE_INFO[to].label}
        </NavLink>
      ))}
      {bar && (
        <span aria-hidden className={cn("pointer-events-none absolute bottom-0 left-0 h-[2px] rounded-full bg-accent-600", ready && "slide-indicator")}
          style={{ transform: `translateX(${bar.left}px)`, width: bar.width }} />
      )}
    </nav>
  );
}

/** The one header every page has: its name in the menu, one line about it, its actions and its related pages.
 *  The page's own `PageHeader` puts its buttons in the header's slot, so nothing is said or offered twice. */
export function PageFrame({ path, children }: { path: string; children: ReactNode }) {
  const { can, participates } = useAuth();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const place = useMemo(() => locate(path, menuFor(can, layoutKindFor(can) !== "employee", participates)), [path, can, participates]);
  const context = useMemo(() => ({ inHub: true, slot }), [slot]);
  if (!place) return <>{children}</>;
  const { item } = place;
  const pages = pagesOf(item, can);
  const action = item.action && path === item.path && can(...item.action.perms) ? item.action : null;
  return (
    <div>
      <header className="mb-5">
        <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
          <div className="min-w-0">
            <h1>{item.label}</h1>
            <p className="mt-1 max-w-3xl text-sm text-slate-500">{item.description}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div ref={setSlot} className="flex flex-wrap items-center gap-2 empty:hidden" />
            {action && <Button asChild><Link to={action.to}><Plus className="h-4 w-4" /> {action.label}</Link></Button>}
          </div>
        </div>
        {pages.length > 1 && <RelatedTabs item={item} pages={pages} current={path} />}
      </header>
      <HubContext.Provider value={context}>
        <div key={path} className="animate-page-in">{children}</div>
      </HubContext.Provider>
    </div>
  );
}

/** Several related pages under one address prefix. Opening the prefix alone leads to the first page allowed. */
export default function Hub({ entry }: { entry: NavEntry }) {
  const { can } = useAuth();
  const { tab } = useParams();
  const tabs = visibleTabs(entry, can);
  if (!tabs.length) return <Navigate to="/" replace />;
  const current = tabs.find((t) => t.key === tab);
  if (!current) return <Navigate to={`${entry.to}/${tabs[0].key}`} replace />;
  const Page = current.page;
  return <PageFrame path={`${entry.to}/${current.key}`}><Suspense fallback={<Loading />}><Page /></Suspense></PageFrame>;
}
