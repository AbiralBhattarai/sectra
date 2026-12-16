/** Keyframed placement. Mirrors backend/sectra/domain/services/keyframes.py; the
 * renderer writes the same curves as ffmpeg expressions. */

import type { Ease, Keyframe, Placement } from "./types";

const FIELDS = ["x", "y", "scale", "rotation", "opacity"] as const;

/** Progress 0..1 through a keyframe gap, eased. */
export function ease(kind: Ease, progress: number): number {
  const p = Math.min(Math.max(progress, 0), 1);
  switch (kind) {
    case "linear":
      return p;
    case "ease-in":
      return p * p;
    case "ease-out":
      return 1 - (1 - p) * (1 - p);
    case "ease-in-out":
      return p * p * (3 - 2 * p);
    default:
      return 0; // hold
  }
}

/** The placement `offset` seconds into an item: `base` without keyframes, the first
 * keyframe's before it, the last one's after it, interpolated between. */
export function placementAt(base: Placement, keyframes: Keyframe[], offset: number): Placement {
  if (!keyframes.length) return base;
  const frames = [...keyframes].sort((a, b) => a.at - b.at);
  if (offset <= frames[0].at) return frames[0].placement;
  const last = frames[frames.length - 1];
  if (offset >= last.at) return last.placement;
  for (let i = 0; i + 1 < frames.length; i++) {
    const a = frames[i];
    const b = frames[i + 1];
    if (a.at <= offset && offset < b.at) {
      const p = ease(a.ease, (offset - a.at) / (b.at - a.at));
      const value = {} as Placement;
      for (const f of FIELDS) value[f] = a.placement[f] + (b.placement[f] - a.placement[f]) * p;
      return value;
    }
  }
  return last.placement;
}
