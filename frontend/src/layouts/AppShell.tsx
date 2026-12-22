import { useQuery } from "@tanstack/react-query";
import { Bell, ChevronRight, LogOut, User, Menu, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useTheme } from "@/hooks/useTheme";
import { cn, setOrgTimezone } from "@/utils";
import { entryVisible, MANAGE, MY, visibleTabs, WORKSPACE_LABELS, type NavEntry, type Workspace } from "@/app/navigation";
import CommandPalette from "@/components/shared/CommandPalette";
import { Logo } from "@/components/shared/Logo";
import ErrorBoundary from "@/components/shared/ErrorBoundary";
import { buildNav } from "./navModel";
import { Tooltip } from "@/components/ui";


/** Same key for every tab of a hub, so switching tabs animates only the tab content. */
function pageKey(path: string) {
  const hub = [...MANAGE, ...MY].find((e) => e.tabs && (path === e.to || path.startsWith(`${e.to}/`)));
  return hub ? hub.to : path;
}

function initials(name?: string) {
  return (name ?? "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}

function isActive(e: NavEntry, path: string) {
  return e.end ? path === e.to : path === e.to || path.startsWith(`${e.to}/`);
}

function NavItem({ e, can, compact, path, nested }: { e: NavEntry; can: (...p: string[]) => boolean; compact?: boolean; path: string; nested?: boolean }) {
  const tabs = e.tabs ? visibleTabs(e, can) : [];
  const to = tabs.length ? `${e.to}/${tabs[0].key}` : e.to;
  const active = isActive(e, path);
  return (
    <Tooltip content={e.label} side="right" disabled={!compact}>
      <NavLink to={active && tabs.length ? path : to} aria-label={compact ? e.label : undefined}
        end={!!e.end} data-active={active ? "true" : undefined} aria-current={active ? "page" : undefined}
        className={cn("relative flex h-9 items-center gap-3 overflow-hidden rounded-md text-[13.5px] font-medium transition-colors duration-150",
          nested ? "pl-[42px] pr-3" : "px-[15px]",
          active ? "text-white" : "text-slate-400 hover:bg-white/[.04] hover:text-slate-100")}>
        {!nested && <e.icon aria-hidden className={cn("h-[17px] w-[17px] shrink-0 transition-colors duration-150", active ? "text-accent-300" : "text-slate-500")} />}
        <span className={cn("truncate whitespace-nowrap transition-opacity duration-200", compact ? "opacity-0" : "opacity-100")}>{e.label}</span>
      </NavLink>
    </Tooltip>
  );
}

/** Sidebar navigation: one list, then the admin's own pages under a divider. The active highlight is one element
 * that slides to the current entry. */
function NavSection({ main, more, me, can, compact }: { main: NavEntry[]; more: NavEntry[]; me: NavEntry[]; can: (...p: string[]) => boolean; compact?: boolean }) {
  const loc = useLocation();
  const box = useRef<HTMLDivElement>(null);
  const [ind, setInd] = useState<{ top: number; height: number } | null>(null);
  const [ready, setReady] = useState(false);
  const sig = [...main, ...more, ...me].map((e) => e.to).join("|");

  useLayoutEffect(() => {
    const measure = () => {
      const el = box.current?.querySelector<HTMLElement>('[data-active="true"]');
      setInd((prev) => {
        if (!el || !box.current) return null;
        // Measured against the list itself: offsetTop would be relative to the tooltip wrapper around each link.
        const top = Math.round(el.getBoundingClientRect().top - box.current.getBoundingClientRect().top);
        const next = { top, height: el.offsetHeight };
        return prev && prev.top === next.top && prev.height === next.height ? prev : next;
      });
    };
    measure();
    const t = window.setTimeout(measure, 320);  // again once the collapse animation settles
    return () => window.clearTimeout(t);
  }, [loc.pathname, compact, sig]);
  useEffect(() => {
    if (ind && !ready) { const r = requestAnimationFrame(() => setReady(true)); return () => cancelAnimationFrame(r); }
  }, [ind, ready]);

  // An entry kept under another one shows while that part of the menu is in use, so the menu stays short.
  const shown = main.filter((e) => !e.under || !main.some((m) => m.to === e.under) || isActive(e, loc.pathname)
    || main.some((m) => (m.to === e.under || m.under === e.under) && isActive(m, loc.pathname)));
  if (!main.length && !more.length && !me.length) return null;
  return (
    <div ref={box} className="relative px-3">
      {ind && (
        <span aria-hidden className={cn("side-ind pointer-events-none absolute inset-x-3 top-0 rounded-md bg-white/[.08]", ready && "slide-indicator")}
          style={{ transform: `translateY(${ind.top}px)`, height: ind.height }}>
          <span className="absolute -left-3 bottom-1.5 top-1.5 w-[3px] rounded-r bg-accent-400" />
        </span>
      )}
      <div className="space-y-0.5">
        {shown.map((e) => <NavItem key={e.to} e={e} can={can} compact={compact} path={loc.pathname} nested={!compact && !!e.under && main.some((m) => m.to === e.under)} />)}
      </div>
      {more.length > 0 && (
        <div role="group" aria-label="More" className="mt-3 space-y-0.5 border-t border-white/[.07] pt-3">
          {more.map((e) => <NavItem key={e.to} e={e} can={can} compact={compact} path={loc.pathname} />)}
        </div>
      )}
      {me.length > 0 && (
        <div className="mt-3 border-t border-white/[.07] pt-3">
          {/* The administrator's own pages, listed directly (no "Me" group to open first). */}
          <div role="group" aria-label="Your own pages" className="space-y-0.5">
            {me.map((e) => <NavItem key={e.to} e={e.to === "/my" ? { ...e, label: "My Home" } : e} can={can} compact={compact} path={loc.pathname} />)}
          </div>
        </div>
      )}
    </div>
  );
}

function Crumbs() {
  const loc = useLocation();
  const all = [...MANAGE, ...MY];
  const entry = all.find((e) => isActive(e, loc.pathname));
  if (!entry) return null;
  const tab = entry.tabs?.find((t) => loc.pathname.startsWith(`${entry.to}/${t.key}`));
  const detail = !tab && loc.pathname !== entry.to;
  const sep = <ChevronRight aria-hidden className="h-3.5 w-3.5 shrink-0 text-slate-300" />;
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 md:block">
      <ol className="flex min-w-0 items-center gap-1.5 text-[13px]">
        <li className="min-w-0">
          <NavLink to={entry.to} aria-current={!tab && !detail ? "page" : undefined}
            className={cn("truncate font-medium transition-colors", tab || detail ? "text-slate-500 hover:text-slate-900" : "text-slate-900")}>{entry.label}</NavLink>
        </li>
        {tab && <li className="flex min-w-0 items-center gap-1.5">{sep}<span className="truncate font-medium text-slate-900" aria-current="page">{tab.label}</span></li>}
        {detail && <li className="flex min-w-0 items-center gap-1.5">{sep}<span className="truncate font-medium text-slate-900" aria-current="page">Details</span></li>}
      </ol>
    </nav>
  );
}

export type Switcher = { current: Workspace; options: { id: Workspace; to: string }[] };

function WorkspaceSwitcher({ s, compact }: { s: Switcher; compact?: boolean }) {
  return (
    <nav aria-label="Workspace" className={cn("mx-3 mb-3 flex gap-1 rounded-lg bg-white/[.05] p-1", compact && "flex-col")}>
      {s.options.map((o) => (
        <Tooltip key={o.id} content={WORKSPACE_LABELS[o.id]} side="right" disabled={!compact}>
          <Link to={o.to} aria-current={s.current === o.id ? "true" : undefined} aria-label={WORKSPACE_LABELS[o.id]}
            className={cn("flex-1 rounded-md px-2 py-1.5 text-center text-xs font-medium transition-colors duration-150",
              s.current === o.id ? "bg-white/[.12] text-white" : "text-slate-400 hover:text-slate-100")}>{compact ? WORKSPACE_LABELS[o.id][0] : WORKSPACE_LABELS[o.id]}</Link>
        </Tooltip>
      ))}
    </nav>
  );
}

export type NavGroup = { title?: string; items: NavEntry[] };

const iconBtn = "grid h-9 w-9 place-items-center rounded-md text-slate-500 transition-colors duration-150 hover:bg-slate-100 hover:text-slate-900";

/** Shared application chrome. The role layouts decide which navigation groups it shows. */
export default function AppShell({ groups, switcher, mySpace, children }: { groups: NavGroup[]; switcher?: Switcher; mySpace?: boolean; children?: ReactNode }) {
  const { me, logout, can } = useAuth();
  const { theme, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [compact, setCompact] = useState(() => localStorage.getItem("itap.sidebar") === "compact");
  const toggleCompact = () => setCompact((c) => { localStorage.setItem("itap.sidebar", c ? "full" : "compact"); return !c; });
  const nav = useNavigate();
  const loc = useLocation();
  // logout may become asynchronous (server-side session revocation); navigate once it settles.
  const signOut = () => { Promise.resolve(logout() as unknown).finally(() => nav("/login")); };
  const notif = useQuery({ queryKey: ["notifications", "count"], queryFn: () => get<{ unread: number }>("/notifications?limit=1"), refetchInterval: 60_000 });
  useEffect(() => setOrgTimezone(me?.organization?.timezone), [me]);
  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setOpen(false); scrollRef.current?.scrollTo({ top: 0 }); }, [loc.pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const more = groups.filter((g) => g.title).flatMap((g) => g.items).filter((e) => !e.hidden && entryVisible(e, can));
  const model = buildNav(groups.filter((g) => !g.title).flatMap((g) => g.items), MY, loc.pathname, (e) => entryVisible(e, can), !!mySpace);
  const unread = notif.data?.unread ?? 0;

  const renderSidebar = (compact: boolean) => (
    <aside className={cn("side flex h-full flex-col overflow-hidden border-r border-white/[.06] text-white transition-[width] duration-300 ease-standard",
      compact ? "w-[72px]" : "w-60")} style={{ background: "var(--sidebar-gradient)" }}>
      <div className="flex h-14 shrink-0 items-center border-b border-white/[.06] px-5"><Logo compact={compact} full /></div>
      {!compact && me?.organization?.name && (
        <div className="px-5 pb-3 pt-4 animate-fade">
          <div className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-slate-500">Organisation</div>
          <div className="mt-0.5 truncate text-sm font-medium text-slate-100">{me.organization.name}</div>
        </div>
      )}
      <nav className={cn("flex-1 overflow-y-auto overflow-x-hidden pb-4", (compact || !me?.organization?.name) && "pt-4")} aria-label="Main">
        {switcher && <WorkspaceSwitcher s={switcher} compact={compact} />}
        <NavSection main={model.main} more={more} me={model.me} can={can} compact={compact} />
      </nav>
      <div className="border-t border-white/[.06] p-3">
        {compact ? (
          <Tooltip content="Sign out" side="right">
            <button onClick={signOut} aria-label="Sign out"
              className="grid h-9 w-full place-items-center rounded-md text-slate-400 transition-colors hover:bg-white/[.06] hover:text-white"><LogOut className="h-4 w-4" /></button>
          </Tooltip>
        ) : (
          <div className="flex items-center gap-2.5 px-1 animate-fade">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-navy-700 text-[11px] font-semibold text-slate-100">{initials(me?.user.full_name)}</span>
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-[13px] font-medium text-slate-100">{me?.user.full_name}</div>
              <div className="truncate text-[11px] text-slate-500">{me?.designation ?? me?.user.email}</div>
            </div>
            <button onClick={signOut} title="Sign out" aria-label="Sign out"
              className="grid h-8 w-8 shrink-0 place-items-center rounded-md text-slate-500 transition-colors hover:bg-white/[.06] hover:text-white"><LogOut className="h-4 w-4" /></button>
          </div>
        )}
        <Tooltip content="Expand sidebar" side="right" disabled={!compact}>
          <button onClick={toggleCompact} className="mt-2 hidden w-full items-center justify-center gap-2 whitespace-nowrap rounded-md py-1.5 text-[11px] font-medium text-slate-500 transition-colors hover:bg-white/[.06] hover:text-slate-200 lg:flex"
            aria-label={compact ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!compact}>
            {compact ? <PanelLeftOpen className="h-4 w-4" /> : <><PanelLeftClose className="h-4 w-4" /> Collapse</>}
          </button>
        </Tooltip>
      </div>
    </aside>
  );

  return (
    <div className="flex h-screen overflow-hidden">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-accent-700 focus:shadow-card">Skip to content</a>
      <div className="hidden h-full shrink-0 lg:block">{renderSidebar(compact)}</div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu" id="mobile-nav">
          <div className="absolute inset-0 bg-navy-950/50 animate-fade" onClick={() => setOpen(false)} aria-hidden />
          <div className="relative h-full max-w-[85vw] animate-slide-in">{renderSidebar(false)}</div>
        </div>
      )}
      <div ref={scrollRef} className="flex min-w-0 flex-1 flex-col overflow-y-auto"
        onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 4)}>
        <header className="topbar sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-3 px-4 sm:px-6 lg:px-8" data-scrolled={scrolled}>
          <div className="flex min-w-0 items-center gap-3">
            <button className={cn(iconBtn, "lg:hidden")} onClick={() => setOpen((o) => !o)}
              aria-label={open ? "Close navigation menu" : "Open navigation menu"} aria-expanded={open} aria-controls="mobile-nav">
              {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <Crumbs />
          </div>
          <div className="flex items-center gap-1">
            <button onClick={() => setPalette(true)} aria-label="Search or jump to a page" aria-keyshortcuts="Control+K"
              className="mr-1.5 hidden h-9 w-64 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-400 shadow-sm transition-colors duration-150 hover:border-slate-300 hover:text-slate-600 md:flex">
              <Search className="h-4 w-4" aria-hidden /> <span>Search…</span>
              <kbd className="ml-auto rounded border border-slate-200 bg-slate-50 px-1.5 font-sans text-[10px] font-medium text-slate-500">Ctrl K</kbd>
            </button>
            <Tooltip content="Search" side="bottom">
              <button onClick={() => setPalette(true)} className={cn(iconBtn, "md:hidden")} aria-label="Search or jump to a page"><Search className="h-4 w-4" /></button>
            </Tooltip>
            <Tooltip content={theme === "dark" ? "Light theme" : "Dark theme"} side="bottom">
              <button onClick={toggle} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} className={iconBtn}>
                {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>
            </Tooltip>
            <Tooltip content="Notifications" side="bottom">
              <NavLink to="/notifications" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"} className={cn(iconBtn, "relative")}>
                <Bell className="h-4 w-4" />
                {!!unread && (
                  <span key={unread} className="absolute right-1 top-1 min-w-[16px] rounded-full bg-accent-600 px-1 text-center text-[9.5px] font-semibold leading-4 text-white ring-2 ring-[color:var(--bg)] animate-scale-in">
                    {unread > 99 ? "99+" : unread}
                  </span>
                )}
              </NavLink>
            </Tooltip>
            <span className="mx-1.5 hidden h-6 w-px bg-slate-200 sm:block" aria-hidden />
            <ProfileMenu name={me?.user.full_name} sub={me?.department ?? me?.organization?.name ?? ""} onSignOut={signOut} />
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className="flex-1 focus:outline-none">
          <div className="page-frame mx-auto w-full px-4 pb-10 pt-6 sm:px-6 lg:px-8">
            <div key={pageKey(loc.pathname)} className="animate-page-in">
              <ErrorBoundary resetKey={loc.pathname}>{children ?? <Outlet />}</ErrorBoundary>
            </div>
          </div>
        </main>
      </div>
      <CommandPalette open={palette} onOpenChange={setPalette} />
    </div>
  );
}

function ProfileMenu({ name, sub, onSignOut }: { name?: string; sub: string; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const items = () => Array.from(ref.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); btn.current?.focus(); } };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  const onMenuKey = (e: ReactKeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    const list = items(), i = list.indexOf(document.activeElement as HTMLElement);
    const next = e.key === "Home" ? 0 : e.key === "End" ? list.length - 1 : (i + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length;
    list[next]?.focus();
  };
  return (
    <div ref={ref} className="relative">
      <button ref={btn} type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label={`Account menu for ${name ?? "you"}`}
        onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); requestAnimationFrame(() => items()[0]?.focus()); } }}
        className="flex h-9 items-center gap-2 rounded-md px-1.5 transition-colors duration-150 hover:bg-slate-100">
        <span className="grid h-7 w-7 place-items-center rounded-full bg-accent-600 text-[11px] font-semibold text-white">{initials(name)}</span>
        <span className="hidden text-left leading-tight sm:block">
          <span className="block text-[13px] font-medium text-slate-900">{name?.split(" ")[0]}</span>
          <span className="block max-w-[140px] truncate text-[11px] text-slate-500">{sub}</span>
        </span>
      </button>
      {open && (
        <div role="menu" aria-label="Account" onKeyDown={onMenuKey}
          className="absolute right-0 z-30 mt-2 w-56 origin-top-right overflow-hidden rounded-lg border border-slate-200 bg-white py-1 shadow-raised animate-scale-in">
          <div className="border-b border-slate-100 px-3 py-2.5 text-xs text-slate-500"><div className="truncate text-[13px] font-medium text-slate-900">{name}</div>{sub}</div>
          <NavLink role="menuitem" to="/my/profile" onClick={() => setOpen(false)} className="flex items-center gap-2 px-3 py-2 text-sm text-slate-700 transition-colors hover:bg-slate-50 focus-visible:bg-slate-50"><User className="h-4 w-4 text-slate-400" /> Profile</NavLink>
          <button role="menuitem" type="button" onClick={() => { setOpen(false); onSignOut(); }} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-slate-700 transition-colors hover:bg-slate-50 focus-visible:bg-slate-50"><LogOut className="h-4 w-4 text-slate-400" /> Sign out</button>
        </div>
      )}
    </div>
  );
}
