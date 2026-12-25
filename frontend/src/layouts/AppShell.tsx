import { useQuery } from "@tanstack/react-query";
import { Bell, ChevronDown, ChevronRight, LogOut, User, Menu, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun, X } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useTheme } from "@/hooks/useTheme";
import { cn, setOrgTimezone } from "@/utils";
import { preloadPage } from "@/app/navigation";
import { PAGE_INFO, itemHref, locate, workspaceHome, type MenuGroup, type MenuItem, type Place, type Workspace } from "@/app/menu";
import { useWorkspace } from "@/hooks/useWorkspace";
import WorkspaceSwitch from "./WorkspaceSwitch";
import CommandPalette from "@/components/shared/CommandPalette";
import { Logo } from "@/components/shared/Logo";
import ErrorBoundary from "@/components/shared/ErrorBoundary";
import { Tooltip } from "@/components/ui";

type Can = (...p: string[]) => boolean;

function initials(name?: string) {
  return (name ?? "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}

const link = "side-link relative flex h-[34px] items-center gap-3 rounded-[10px] text-[13.5px] font-medium transition-colors duration-150";

/** Once the first page is up and the browser is idle, the code of the other menu pages is fetched one by one: they then open at once. */
function usePreloadedMenu(groups: MenuGroup[], can: Can) {
  const paths = groups.flatMap((g) => g.items.map((i) => itemHref(i, can))).join(" ");
  useEffect(() => {
    if ((navigator as { connection?: { saveData?: boolean } }).connection?.saveData || typeof requestIdleCallback === "undefined") return;
    let stop = false;
    const start = setTimeout(async () => {
      for (const path of paths.split(" ")) {
        await new Promise((r) => requestIdleCallback(r, { timeout: 2000 }));
        if (stop) return;
        await preloadPage(path);
      }
    }, 1500);
    return () => { stop = true; clearTimeout(start); };
  }, [paths]);
}

function NavItem({ item, can, active, nested }: { item: MenuItem; can: Can; active: boolean; nested?: boolean }) {
  return (
    <NavLink to={itemHref(item, can)} end aria-current={active ? "page" : undefined} data-active={active ? "true" : undefined}
      onPointerEnter={() => void preloadPage(itemHref(item, can))} onFocus={() => void preloadPage(itemHref(item, can))}
      className={cn(link, nested ? "h-8 pl-[42px] pr-3 text-[13px]" : "px-3", active ? "text-white" : "text-slate-400 hover:text-slate-100")}>
      {!nested && <item.icon aria-hidden className="h-[17px] w-[17px] shrink-0" />}
      <span className="truncate">{item.label}</span>
    </NavLink>
  );
}

/** Sections used now and then (administration, one's own pages) stay folded until opened or entered. The rest is always in view. */
const FOLDED = new Set(["settings", "me"]);

function SideNav({ groups, can, compact, place, idPrefix }: { groups: MenuGroup[]; can: Can; compact?: boolean; place: Place | null; idPrefix: string }) {
  const [open, setOpen] = useState<string[]>([]);
  const here = place?.group?.key;
  useEffect(() => { if (here && FOLDED.has(here)) setOpen((o) => (o.includes(here) ? o : [here])); }, [here, place?.item.path]);
  const folds = (g: MenuGroup) => !!g.label && FOLDED.has(g.key);

  if (compact) {
    return (
      <div className="space-y-1 px-3">
        {groups.flatMap((g) => (folds(g) ? [{ key: g.key, label: g.label, icon: g.icon, to: itemHref(g.items[0], can), active: here === g.key }]
          : g.items.map((i) => ({ key: i.path, label: i.label, icon: i.icon, to: itemHref(i, can), active: place?.item.path === i.path })))).map((x) => (
          <Tooltip key={x.key} content={x.label} side="right">
            <NavLink to={x.to} aria-label={x.label} aria-current={x.active ? "page" : undefined} data-active={x.active ? "true" : undefined}
              className={cn(link, "justify-center", x.active ? "text-white" : "text-slate-400 hover:text-slate-100")}><x.icon aria-hidden className="h-[18px] w-[18px]" /></NavLink>
          </Tooltip>
        ))}
      </div>
    );
  }
  return (
    <div className="px-3">
      {groups.map((g, n) => {
        const isHere = (i: MenuItem) => here === g.key && place?.item.path === i.path;
        const id = `${idPrefix}-${g.key}`;
        const items = g.items.map((i) => <NavItem key={i.path} item={i} can={can} active={isHere(i)} nested={folds(g)} />);
        if (!folds(g)) {
          return (
            <div key={g.key} role={g.label ? "group" : undefined} aria-labelledby={g.label ? id : undefined} className={cn("space-y-0.5", n > 0 && "mt-4")}>
              {g.label && <div id={id} className="side-head">{g.label}</div>}
              {items}
            </div>
          );
        }
        const shown = open.includes(g.key);
        return (
          <div key={g.key} className={cn(g.key === "settings" || !groups.some((x) => x.key === "settings") ? "mt-4 border-t border-white/[.07] pt-3" : "mt-1")}>
            <button type="button" aria-expanded={shown} aria-controls={id} onClick={() => setOpen((o) => (shown ? o.filter((k) => k !== g.key) : [...o, g.key]))}
              className={cn(link, "w-full px-3 text-left", here === g.key ? "text-slate-100" : "text-slate-400 hover:text-slate-100")}>
              <g.icon aria-hidden className="h-[17px] w-[17px] shrink-0" />
              <span className="min-w-0 flex-1 truncate">{g.label}</span>
              <ChevronDown aria-hidden className={cn("h-3.5 w-3.5 shrink-0 opacity-60 transition-transform duration-200", !shown && "-rotate-90")} />
            </button>
            <div id={id} hidden={!shown} role="group" aria-label={g.label} className="mt-0.5 space-y-0.5">{items}</div>
          </div>
        );
      })}
    </div>
  );
}

function Crumbs({ place, can }: { place: Place | null; can: Can }) {
  const path = useLocation().pathname;
  if (!place) return null;
  const { group, item, page } = place;
  const related = page && page !== item.path ? PAGE_INFO[page]?.label : null;
  const last = related ?? (page ? null : path.startsWith("/admin/assess/") ? "New examination" : "Details");
  const sep = <ChevronRight aria-hidden className="h-3.5 w-3.5 shrink-0 text-slate-300" />;
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 md:block">
      <ol className="flex min-w-0 items-center gap-1.5 text-[13px]">
        {group?.label && group.items.length > 1 && <li className="flex shrink-0 items-center gap-1.5 text-slate-500">{group.label}{sep}</li>}
        <li className="min-w-0 truncate">
          {last ? <NavLink to={itemHref(item, can)} className="font-medium text-slate-500 transition-colors hover:text-slate-900">{item.label}</NavLink>
            : <span aria-current="page" className="font-medium text-slate-900">{item.label}</span>}
        </li>
        {last && <li className="flex min-w-0 items-center gap-1.5">{sep}<span className="truncate font-medium text-slate-900" aria-current="page">{last}</span></li>}
      </ol>
    </nav>
  );
}

const iconBtn = "grid h-9 w-9 place-items-center rounded-md text-slate-500 transition-colors duration-150 hover:bg-slate-100 hover:text-slate-900";

/** Shared application chrome around the menu it is given. */
export default function AppShell({ groups, children }: { groups: MenuGroup[]; children?: ReactNode }) {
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

  const place = locate(loc.pathname, groups);
  usePreloadedMenu(groups, can);
  const ws = useWorkspace(groups, place);
  const homeOf = (w: Workspace) => workspaceHome(groups, w, can);
  const unread = notif.data?.unread ?? 0;

  const renderSidebar = (compact: boolean, idPrefix: string) => (
    <aside className={cn("side flex h-full flex-col overflow-hidden border-r border-white/[.06] text-white transition-[width] duration-300 ease-standard",
      compact ? "w-[72px]" : "w-64")} style={{ background: "var(--sidebar-gradient)" }}>
      <div className="flex h-14 shrink-0 items-center border-b border-white/[.06] px-5"><Logo compact={compact} full /></div>
      {ws.available.length > 1 && <div className={cn("shrink-0", compact ? "px-3 pt-3" : "px-4 pt-4")}><WorkspaceSwitch current={ws.current} available={ws.available} homeOf={homeOf} compact={compact} /></div>}
      <nav className={cn("flex-1 overflow-y-auto overflow-x-hidden pb-4 pt-4")} aria-label="Main">
        <div key={ws.current ?? "all"} className="ws-menu">
        <SideNav groups={ws.shown} can={can} compact={compact} place={place} idPrefix={idPrefix} /></div>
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
    <div className="flex h-screen overflow-hidden" data-workspace={ws.current ?? undefined}>
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-accent-700 focus:shadow-card">Skip to content</a>
      <div className="hidden h-full shrink-0 lg:block">{renderSidebar(compact, "menu")}</div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu" id="mobile-nav">
          <div className="absolute inset-0 bg-navy-950/50 animate-fade" onClick={() => setOpen(false)} aria-hidden />
          <div className="relative h-full max-w-[85vw] animate-slide-in">{renderSidebar(false, "menu-m")}</div>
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
            <Crumbs place={place} can={can} />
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
            <ProfileMenu name={me?.user.full_name} sub={me?.organization?.name ?? me?.department ?? ""} onSignOut={signOut} />
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className="flex-1 focus:outline-none">
          <div className="page-frame mx-auto w-full px-4 pb-10 pt-6 sm:px-6 lg:px-8">
            <div key={place ? place.item.path : loc.pathname} className="animate-page-in">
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
