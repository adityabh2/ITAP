/** The employee's badge: fills in while they enroll and turns towards the pointer. On the back is where the request stands. */
import { BadgeCheck, Hourglass } from "lucide-react";
import { useTilt } from "@/hooks/useTilt";
import { Logo } from "@/components/shared/Logo";

export function BadgeCard({ name, code, department, designation, skills, flipped, verified, active }: {
  name: string; code: string; department?: string; designation?: string; skills: string[]; flipped?: boolean; verified?: boolean; active?: boolean;
}) {
  const ref = useTilt<HTMLDivElement>(11, "window");
  const initials = name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("");
  return (
    <div className="badge3d" ref={ref} aria-hidden>
      <span className="badge3d-strap" />
      <div className="badge3d-body" data-flipped={flipped || undefined}>
        <div className="badge3d-face">
          <div className="flex items-center justify-between"><Logo tone="dark" />{verified && <span className="badge3d-pop text-emerald-300"><BadgeCheck className="h-5 w-5" /></span>}</div>
          <div className="badge3d-photo">{initials || <span className="badge3d-blank" />}</div>
          <p className="mt-4 truncate font-display text-lg font-semibold text-white">{name.trim() || "Your name"}</p>
          <p className="truncate text-sm text-indigo-100/80">{designation || "Designation"}</p>
          <p className="truncate text-xs text-indigo-100/60">{department || "Department"}</p>
          <div className="mt-4 flex h-12 flex-wrap content-start gap-1 overflow-hidden">{skills.slice(0, 6).map((s) => <span key={s} className="badge3d-chip">{s}</span>)}</div>
          <p className="mt-3 border-t border-white/15 pt-3 text-xs tabular-nums text-indigo-100/80">{code.trim() || "Employee code"}</p>
        </div>
        <div className="badge3d-face badge3d-back">
          {active ? <BadgeCheck className="h-12 w-12 text-emerald-300" /> : <Hourglass className="h-12 w-12 text-indigo-200" />}
          <p className="mt-4 font-display text-lg font-semibold text-white">{active ? "You are in" : "With HR"}</p>
          <p className="mt-1 text-sm text-indigo-100/75">{active ? "Your account is active." : "Under review"}</p>
        </div>
      </div>
      <span className="badge3d-shadow" />
    </div>
  );
}
