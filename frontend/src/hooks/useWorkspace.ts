/** Which side of the product the person was last in. Only a convenience: what they may open is decided by permissions. */
import { useEffect } from "react";
import { inWorkspace, workspacesOf, type MenuGroup, type Place, type Workspace } from "@/app/menu";

const KEY = "talvo.workspace";

export function lastWorkspace(): Workspace | null {
  try { const v = localStorage.getItem(KEY); return v === "internal" || v === "recruitment" ? v : null; } catch { return null; }
}
const remember = (w: Workspace) => { try { localStorage.setItem(KEY, w); } catch { /* storage unavailable: not remembered */ } };

/** The page decides the workspace; on shared pages (administration, own pages) the last one stays. */
export function useWorkspace(groups: MenuGroup[], place: Place | null) {
  const available = workspacesOf(groups);
  const last = lastWorkspace();
  const current = place?.group?.workspace ?? (last && available.includes(last) ? last : available[0]) ?? null;
  useEffect(() => { if (current) remember(current); }, [current]);
  return { current, available, shown: inWorkspace(groups, current) };
}
