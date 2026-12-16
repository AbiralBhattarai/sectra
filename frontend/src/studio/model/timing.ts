/** Project time ↔ source time for timeline items. Mirrors
 * backend/sectra/domain/services/timeline_timing.py (shared cases in cases.json).
 *
 * An item's speed steps cut its source span into constant-rate pieces; preview and
 * render both play exactly these pieces, so a ramp looks the same in both. */

import type { Item, Timeline, VideoItem } from "./types";

export const DECIMALS = 6;

export function round(value: number, decimals = DECIMALS): number {
  const f = 10 ** decimals;
  return Math.round(value * f) / f;
}

export interface Piece {
  source_start: number;
  source_end: number;
  rate: number;
  out_start: number;
  out_end: number;
}

type Footage = Pick<VideoItem, "source_in" | "source_out" | "speed">;

export function pieces(item: Footage): Piece[] {
  const result: Piece[] = [];
  let out = 0;
  const span = item.source_out - item.source_in;
  for (let index = 0; index < item.speed.length; index++) {
    const step = item.speed[index];
    if (step.at >= span) break;
    const next = index + 1 < item.speed.length ? item.speed[index + 1].at : span;
    const until = Math.min(next, span);
    const length = (until - step.at) / step.rate;
    result.push({
      source_start: item.source_in + step.at,
      source_end: item.source_in + until,
      rate: step.rate,
      out_start: out,
      out_end: out + length,
    });
    out += length;
  }
  return result;
}

export function itemDuration(item: Item): number {
  if (item.type === "video") {
    const parts = pieces(item);
    return round(parts[parts.length - 1].out_end);
  }
  return item.duration;
}

export function itemEnd(item: Item): number {
  return round(item.start + itemDuration(item));
}

/** Source time shown `offset` seconds after the item's start (clamped to it). */
export function sourceAt(item: Footage, offset: number): number {
  const parts = pieces(item);
  const t = Math.min(Math.max(offset, 0), parts[parts.length - 1].out_end);
  for (const piece of parts) {
    if (t <= piece.out_end) return piece.source_start + (t - piece.out_start) * piece.rate;
  }
  return item.source_out;
}

/** Seconds after the item's start at which source time `source` plays (clamped). */
export function offsetOf(item: Footage, source: number): number {
  const s = Math.min(Math.max(source, item.source_in), item.source_out);
  const parts = pieces(item);
  for (const piece of parts) {
    if (s <= piece.source_end) return piece.out_start + (s - piece.source_start) / piece.rate;
  }
  return round(parts[parts.length - 1].out_end);
}

/** Length of the video: where the main track ends, or (empty main track) where the
 * last item ends. */
/** Where the last picture ends (main track, video layers, stickers, texts); audio never
 * makes the video longer. Only audio: where that ends. */
export function duration(timeline: Timeline): number {
  let pictures = -1;
  let any = 0;
  for (const track of timeline.tracks)
    for (const i of track.items) {
      const end = itemEnd(i);
      any = Math.max(any, end);
      if (track.kind !== "audio") pictures = Math.max(pictures, end);
    }
  return pictures >= 0 ? pictures : any;
}

/** Main track one after another, each `gap` after the previous (transitions overlap
 * instead and need no gap); other tracks sorted by start.
 * Returns a new timeline; the input is not changed. */
export function relayout(timeline: Timeline): Timeline {
  const copy: Timeline = structuredClone(timeline);
  let cursor = 0;
  copy.tracks[0].items.forEach((item, index) => {
    const video = item as VideoItem;
    const gap = video.gap ?? 0;
    if (index === 0 || gap > 0) video.transition_in = null;
    const overlap = video.transition_in ? video.transition_in.duration : 0;
    video.start = round(Math.max(cursor - overlap, 0) + gap);
    cursor = itemEnd(video);
  });
  for (const track of copy.tracks.slice(1)) track.items.sort((a, b) => a.start - b.start);
  return copy;
}

/** The main-track item showing at project time `t` (the incoming one in a transition). */
export function activeVideo(timeline: Timeline, t: number): VideoItem | null {
  let showing: VideoItem | null = null;
  for (const item of timeline.tracks[0].items) {
    if (item.start <= t && t < itemEnd(item)) showing = item as VideoItem;
  }
  return showing;
}
