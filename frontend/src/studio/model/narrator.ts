/** The narrator's clock: narration source time at project time `t`, following the main
 * track's speed pieces (the backend's `timeline_planning.map_to_source`). */

import { pieces, round } from "./timing";
import type { Timeline } from "./types";

export function narrationTime(timeline: Timeline, t: number): number {
  let current: { out_start: number; out_end: number; source_start: number; rate: number } | null = null;
  for (const item of timeline.tracks[0].items) {
    if (item.type !== "video") continue;
    for (const piece of pieces(item)) {
      const span = {
        out_start: round(item.start + piece.out_start),
        out_end: round(item.start + piece.out_end),
        source_start: piece.source_start,
        rate: piece.rate,
      };
      if (current === null || span.out_start <= t) current = span;
    }
  }
  if (current === null) return t;
  return current.source_start + (Math.min(t, current.out_end) - current.out_start) * current.rate;
}
