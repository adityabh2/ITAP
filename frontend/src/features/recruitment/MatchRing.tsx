/** How much of what the job asks for was found in a resume: a ring that fills, coloured by how strong the match is. */
import type { CSSProperties } from "react";
import { matchBand } from "./model";

const WORDS = { strong: "strong match", partial: "partial match", low: "low match" };

export function MatchRing({ percent, reading, size = 56 }: { percent: number | null; reading?: boolean; size?: number }) {
  const band = matchBand(percent);
  const style = { width: size, height: size, fontSize: size * 0.235, "--p": percent ?? 0 } as CSSProperties;
  return (
    <span role="img" className="match-ring" data-band={band ?? "none"} data-reading={reading || undefined} style={style}
      aria-label={reading ? "Being read" : percent == null ? "No match worked out" : `${percent}% ${WORDS[band!]}`}>
      <svg viewBox="0 0 44 44" aria-hidden><circle cx="22" cy="22" r="18" pathLength="100" /><circle className="arc" cx="22" cy="22" r="18" pathLength="100" /></svg>
      <b aria-hidden>{reading ? "" : percent == null ? "–" : `${percent}%`}</b>
    </span>
  );
}
