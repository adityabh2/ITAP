import { cn } from "@/utils";

/** Curated tints (see dashboard/KpiBoard); a person keeps the same hue wherever they appear. */
const TINTS: [string, string][] = [
  ["rgba(49,87,224,.14)", "#3157e0"], ["rgba(16,185,129,.14)", "#059669"], ["rgba(14,165,233,.14)", "#0284c7"],
  ["rgba(124,92,240,.14)", "#5b3fe0"], ["rgba(245,158,11,.16)", "#d97706"], ["rgba(244,63,94,.13)", "#e11d48"],
];

const initials = (name?: string | null) =>
  (name ?? "").trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("") || "?";

/** Initials chip shown beside a person's name. Decorative: the name itself is always rendered next to it. */
export function PersonAvatar({ name, seed, size = "md", className }: { name?: string | null; seed?: number | string; size?: "sm" | "md" | "lg"; className?: string }) {
  const key = String(seed ?? name ?? "");
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  return (
    <span aria-hidden className={cn("inline-grid shrink-0 place-items-center rounded-full font-semibold ring-1 ring-inset ring-black/5",
      size === "sm" ? "h-7 w-7 text-[11px]" : size === "lg" ? "h-14 w-14 text-lg" : "h-8 w-8 text-xs", className)}
      style={{ background: TINTS[h % TINTS.length][0], color: TINTS[h % TINTS.length][1] }}>
      {initials(name)}
    </span>
  );
}
