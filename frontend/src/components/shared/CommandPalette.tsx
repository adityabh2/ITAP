import { CornerDownLeft, LogOut, Moon, Plus, Search, Sun, type LucideIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useTheme } from "@/hooks/useTheme";
import { cn } from "@/utils";
import { layoutKindFor } from "@/app/navigation";
import { PAGE_INFO, WORKSPACES, menuFor, pagesOf, workspacesOf } from "@/app/menu";

type Cmd = { id: string; label: string; group: string; icon: LucideIcon; hint?: string; run: () => void; keywords?: string };

/** Ctrl/⌘+K: jump to any screen or run a quick action. */
export default function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { can, participates, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); onOpenChange(!open); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  useEffect(() => { if (open) { setQ(""); setSel(0); input.current?.focus(); } }, [open]);

  const all = useMemo<Cmd[]>(() => {
    const go = (to: string) => () => { nav(to); onOpenChange(false); };
    const out: Cmd[] = [];
    const groups = menuFor(can, layoutKindFor(can) !== "employee", participates);
    const both = workspacesOf(groups).length > 1;
    for (const g of groups) {
      for (const item of g.items) {
        for (const page of pagesOf(item, can)) {
          const main = page === item.path;
          out.push({ id: page, label: main ? item.label : PAGE_INFO[page].label, hint: main ? undefined : item.label, group: g.label ? (g.workspace && both ? `${WORKSPACES[g.workspace].label}: ${g.label}` : g.label) : "Pages",
            icon: main ? item.icon : PAGE_INFO[page].icon, run: go(page), keywords: `${g.label} ${PAGE_INFO[page].label} ${PAGE_INFO[page].keywords ?? ""}` });
        }
      }
    }
    if (can("assessments.manage")) {
      // One standard way to create an examination; the advanced studio stays available as its own, clearly named action.
      out.unshift({ id: "advanced-studio", label: "Create with more options", group: "Actions", icon: Plus, run: go("/admin/assess/new"), keywords: "advanced studio fixed questions adaptive own module papers" });
      out.unshift({ id: "new-assessment", label: "Create Internal Examination", group: "Actions", icon: Plus, run: go("/admin/assess/quick"), keywords: "quick create new assessment exam test examination campaign" });
    }
    if (can("recruitment.manage")) out.unshift({ id: "new-recruitment", label: "Create Recruitment Assessment", group: "Actions", icon: Plus, run: go("/admin/recruitment/create"), keywords: "create candidate assessment test hiring" });
    out.push({ id: "theme", label: theme === "dark" ? "Switch to light theme" : "Switch to dark theme", group: "Actions", icon: theme === "dark" ? Sun : Moon, run: () => { toggle(); onOpenChange(false); }, keywords: "dark light mode" });
    out.push({ id: "logout", label: "Sign out", group: "Actions", icon: LogOut, run: () => { logout(); nav("/login"); onOpenChange(false); }, keywords: "logout exit" });
    return out;
  }, [can, participates, theme, toggle, logout, nav, onOpenChange]);

  const list = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return all;
    return all.filter((c) => {
      const hay = `${c.label} ${c.hint ?? ""} ${c.group} ${c.keywords ?? ""}`.toLowerCase();
      return words.every((w) => hay.includes(w));
    });
  }, [q, all]);

  if (!open) return null;
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(list.length - 1, s + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); list[sel]?.run(); }
    else if (e.key === "Escape") onOpenChange(false);
  };
  let lastGroup = "";

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-navy-950/50 px-4 pt-[12vh] backdrop-blur-sm animate-fade-in"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onOpenChange(false); }} role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="w-full max-w-xl overflow-hidden rounded-dialog bg-white shadow-overlay animate-rise">
        <div className="flex items-center gap-3 border-b border-slate-100 px-4">
          <Search className="h-4 w-4 text-slate-400" />
          <input ref={input} autoFocus value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} onKeyDown={onKeyDown}
            placeholder="Jump to a page or run an action…" className="h-14 flex-1 bg-transparent text-[15px] text-slate-900 outline-none placeholder:text-slate-400"
            aria-label="Search commands" />
          <kbd className="rounded border border-slate-200 px-1.5 text-[10px] font-semibold text-slate-500">ESC</kbd>
        </div>
        <ul className="max-h-[50vh] overflow-y-auto p-2">
          {list.length === 0 && <li className="px-3 py-8 text-center text-sm text-slate-500">Nothing matches “{q}”.</li>}
          {list.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            return (
              <li key={c.id}>
                {header && <div className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400">{header}</div>}
                <button onMouseEnter={() => setSel(i)} onClick={c.run}
                  className={cn("flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition-colors",
                    i === sel ? "bg-accent-50 text-accent-800" : "text-slate-700")}>
                  <c.icon className="h-4 w-4 shrink-0 opacity-80" />
                  <span className="font-medium">{c.label}</span>
                  {c.hint && <span className={cn("text-xs", "text-slate-400")}>{c.hint}</span>}
                  {i === sel && <CornerDownLeft className="ml-auto h-3.5 w-3.5 opacity-80" />}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
