import { Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { Link, Navigate, NavLink, useParams } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/utils";
import { visibleTabs, type HubTab, type NavEntry } from "@/app/navigation";
import { Button, HubContext, Loading } from "@/components/ui";

/** Tab strip whose underline slides to the active tab (measured, so labels of any width line up). */
function HubTabs({ entry, tabs, current }: { entry: NavEntry; tabs: HubTab[]; current: string }) {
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
    // Web fonts change label widths once they load.
    document.fonts?.ready.then(measure).catch(() => undefined);
    return () => ro?.disconnect();
  }, [current, tabs.length, ready]);
  useEffect(() => {
    if (bar && !ready) { const r = requestAnimationFrame(() => setReady(true)); return () => cancelAnimationFrame(r); }
  }, [bar, ready]);

  return (
    <nav ref={navRef} className="relative mt-5 flex gap-6 overflow-x-auto border-b border-slate-200 [scrollbar-width:none]" aria-label={`${entry.label} sections`}>
      {tabs.map((t) => (
        <NavLink key={t.key} to={`${entry.to}/${t.key}`}
          className={({ isActive }) => cn(
            "group relative flex shrink-0 items-center gap-2 pb-3 pt-1 text-sm font-medium transition-colors duration-150 focus-visible:outline-offset-2",
            isActive ? "text-slate-900" : "text-slate-500 hover:text-slate-800",
          )}>
          {({ isActive }) => (
            <>
              <t.icon aria-hidden className={cn("h-4 w-4 transition-colors duration-150", isActive ? "text-accent-600" : "text-slate-400 group-hover:text-slate-500")} />
              {t.label}
            </>
          )}
        </NavLink>
      ))}
      {bar && (
        <span aria-hidden className={cn("pointer-events-none absolute bottom-0 left-0 h-[2px] rounded-full bg-accent-600", ready && "slide-indicator")}
          style={{ transform: `translateX(${bar.left}px)`, width: bar.width }} />
      )}
    </nav>
  );
}

/** One sidebar entry, several related screens as tabs. */
export default function Hub({ entry }: { entry: NavEntry }) {
  const { can } = useAuth();
  const { tab } = useParams();
  const tabs = visibleTabs(entry, can);
  if (!tabs.length) return <Navigate to="/" replace />;
  const current = tabs.find((t) => t.key === tab);
  if (!current) return <Navigate to={`${entry.to}/${tabs[0].key}`} replace />;
  const Page = current.page;
  const action = entry.action && can(...entry.action.perms) ? entry.action : null;

  return (
    <div>
      <header className="mb-6">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1">
            <h1 className="font-display text-[22px] font-semibold tracking-tight text-slate-900">{entry.workspace ? current.label : entry.label}</h1>
            {entry.description && !entry.workspace && <p className="mt-1 max-w-3xl text-sm text-slate-500">{entry.description}</p>}
          </div>
          {action && <Button asChild><Link to={action.to}><Plus className="h-4 w-4" /> {action.label}</Link></Button>}
        </div>
        {tabs.length > 1 && !entry.workspace && <HubTabs entry={entry} tabs={tabs} current={current.key} />}
      </header>
      <HubContext.Provider value={{ inHub: true }}>
        <div key={current.key} className="animate-page-in">
          <Suspense fallback={<Loading />}><Page /></Suspense>
        </div>
      </HubContext.Provider>
    </div>
  );
}
