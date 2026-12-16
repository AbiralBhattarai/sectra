/** Edits to a timeline as pure functions: each returns a new timeline (the input is
 * never changed) with the main track laid out again. Mirrors
 * backend/sectra/domain/services/timeline_ops.py; the shared cases in cases.json run
 * against both. The server re-validates everything it is sent (timeline_rules.py). */

import { pieces, relayout, round, sourceAt, itemDuration, itemEnd } from "./timing";
import {
  FULL_FRAME,
  MAX_RATE,
  MIN_RATE,
  NEUTRAL_LOOK,
  TRACK_ITEMS,
  newId,
  type AspectRatio,
  type AssetRef,
  type AudioItem,
  type Item,
  type Keyframe,
  type SpeedStep,
  type StickerItem,
  type TextItem,
  type Timeline,
  type Track,
  type TrackKind,
  type Transition,
  type VideoItem,
  type Word,
} from "./types";

export class OpError extends Error {}

export function emptyTimeline(aspect: AspectRatio = "9:16"): Timeline {
  return {
    aspect,
    fps: 30,
    tracks: [newTrack("main")],
    captions: { style: "bold-highlight", y: null },
    character: null,
    beats: [],
  };
}

export function newTrack(kind: TrackKind): Track {
  return { id: newId(), kind, items: [], muted: false, hidden: false };
}

export function find(timeline: Timeline, id: string): { track: number; index: number; item: Item } {
  for (let t = 0; t < timeline.tracks.length; t++) {
    const index = timeline.tracks[t].items.findIndex((i) => i.id === id);
    if (index >= 0) return { track: t, index, item: timeline.tracks[t].items[index] };
  }
  throw new OpError(`No item ${id}`);
}

function edit(timeline: Timeline, change: (t: Timeline) => void): Timeline {
  const copy: Timeline = structuredClone(timeline);
  change(copy);
  return relayout(copy);
}

/** The track `trackId`, or the first track of `kind` (created on top if none). */
/** The track `trackId`; else the first track of `kind` free over `span` (a layer),
 * created on top if there is none. */
function trackFor(t: Timeline, trackId: string | null | undefined, kind: TrackKind, span?: [number, number]): Track {
  if (trackId) {
    const track = t.tracks.find((x) => x.id === trackId);
    if (!track) throw new OpError(`No track ${trackId}`);
    if (TRACK_ITEMS[track.kind] !== TRACK_ITEMS[kind])
      throw new OpError(`Track ${trackId} is a ${track.kind} track`);
    return track;
  }
  const existing = t.tracks.find((x) => x.kind === kind && (!span || isFree(x, span)));
  if (existing) return existing;
  const track = newTrack(kind);
  t.tracks.push(track);
  return track;
}

export function isFree(track: Track, [start, end]: [number, number], except?: string): boolean {
  return track.items.every((i) => i.id === except || itemEnd(i) <= start + 1e-6 || i.start >= end - 1e-6);
}

export function addTrack(timeline: Timeline, kind: TrackKind): [Timeline, string] {
  if (kind === "main") throw new OpError("A timeline has one main track");
  const track = newTrack(kind);
  return [edit(timeline, (t) => t.tracks.push(track)), track.id];
}

// --- video ----------------------------------------------------------------------------

export interface InsertOptions {
  trackId?: string | null;
  at?: number | null;
  words?: Word[];
  overlay?: boolean;
}

export function insertVideo(
  timeline: Timeline,
  asset: AssetRef,
  sourceIn: number,
  sourceOut: number,
  options: InsertOptions = {},
): [Timeline, string] {
  if (!(sourceOut > sourceIn)) throw new OpError("A video item must end after it starts");
  const item: VideoItem = {
    type: "video",
    id: newId(),
    asset,
    start: 0,
    source_in: sourceIn,
    source_out: sourceOut,
    speed: [{ at: 0, rate: 1 }],
    transition_in: null,
    framing: {
      crop: { x: 0.5, y: 0.5, scale: 1 },
      split_screen: false,
      tracking: null,
      zooms: [],
      facecam: null,
    },
    look: { ...NEUTRAL_LOOK },
    placement: { ...FULL_FRAME },
    keyframes: [],
    volume: 1,
    fade_in: 0,
    fade_out: 0,
    words: (options.words ?? []).filter((w) => sourceIn <= w.start && w.end <= sourceOut),
  };
  const next = edit(timeline, (t) => {
    if (!options.overlay) {
      const track = trackFor(t, options.trackId, "main");
      track.items.splice(boundary(track, options.at), 0, item);
      return;
    }
    item.start = Math.max(options.at ?? 0, 0);
    item.placement = { x: 0.75, y: 0.3, scale: 0.4, rotation: 0, opacity: 1 };
    trackFor(t, options.trackId, "overlay", [item.start, item.start + sourceOut - sourceIn]).items.push(item);
  });
  return [next, item.id];
}

/** Index of the gap between main-track items closest to project time `at`. */
function boundary(main: Track, at: number | null | undefined): number {
  if (at == null) return main.items.length;
  const edges = [0, ...main.items.map(itemEnd)];
  let best = 0;
  edges.forEach((edge, k) => {
    if (Math.abs(edge - at) < Math.abs(edges[best] - at)) best = k;
  });
  return best;
}

/** Change the footage a video item plays (source time). */
export function trim(
  timeline: Timeline,
  id: string,
  sourceIn?: number | null,
  sourceOut?: number | null,
): Timeline {
  return edit(timeline, (t) => {
    const { track, index, item } = find(t, id);
    if (item.type !== "video") throw new OpError("Only video items are trimmed; retime the others");
    const newIn = sourceIn ?? item.source_in;
    const newOut = sourceOut ?? item.source_out;
    if (!(newOut > newIn) || newIn < 0) throw new OpError("A video item must end after it starts");
    // Speed steps are relative to source_in: keep them on the same footage.
    const shift = newIn - item.source_in;
    const span = newOut - newIn;
    const steps = item.speed
      .filter((s) => s.at - shift < span)
      .map((s) => ({ at: Math.max(s.at - shift, 0), rate: s.rate }));
    t.tracks[track].items[index] = {
      ...item,
      source_in: newIn,
      source_out: newOut,
      speed: dedupeSteps(steps),
    };
  });
}

/** Steps pushed before 0 collapse onto 0; the last of them wins. */
function dedupeSteps(steps: SpeedStep[]): SpeedStep[] {
  const result: SpeedStep[] = [];
  for (const step of steps) {
    if (result.length && step.at <= result[result.length - 1].at) result[result.length - 1] = step;
    else result.push(step);
  }
  if (!result.length || result[0].at !== 0)
    result.unshift({ at: 0, rate: result.length ? result[0].rate : 1 });
  return result;
}

/** Cut an item in two at project time `at`; returns the new right-hand item's id. */
export function split(timeline: Timeline, id: string, at: number): [Timeline, string] {
  const rightId = newId();
  const next = edit(timeline, (t) => {
    const { track, index, item } = find(t, id);
    const offset = at - item.start;
    if (!(offset > 0 && offset < itemDuration(item))) throw new OpError("Split inside the item");
    const items = t.tracks[track].items;
    let left: Item;
    let right: Item;
    if (item.type === "video") {
      const cut = round(sourceAt(item, offset));
      const [leftSteps, rightSteps] = splitSteps(item, cut);
      left = {
        ...structuredClone(item),
        source_out: cut,
        speed: leftSteps,
        words: item.words.filter((w) => w.end <= cut),
        keyframes: item.keyframes.filter((k) => k.at <= offset),
      };
      right = {
        ...structuredClone(item),
        id: rightId,
        source_in: cut,
        speed: rightSteps,
        transition_in: null,
        words: item.words.filter((w) => w.start >= cut),
        keyframes: item.keyframes
          .filter((k) => k.at >= offset)
          .map((k) => ({ ...k, at: k.at - offset })),
      };
      if (t.tracks[track].kind !== "main") right.start = round(at);
    } else {
      left = { ...structuredClone(item), duration: round(offset) };
      right = {
        ...structuredClone(item),
        id: rightId,
        start: round(at),
        duration: item.duration - offset,
      };
    }
    items.splice(index, 1, left, right);
  });
  return [next, rightId];
}

function splitSteps(item: VideoItem, cut: number): [SpeedStep[], SpeedStep[]] {
  const left: SpeedStep[] = [];
  const right: SpeedStep[] = [];
  for (const piece of pieces(item)) {
    if (piece.source_start < cut) left.push({ at: piece.source_start - item.source_in, rate: piece.rate });
    if (piece.source_end > cut) right.push({ at: Math.max(piece.source_start - cut, 0), rate: piece.rate });
  }
  return [left, right];
}

/** Constant speed: one step at 0. A ramp: several steps (source seconds into the item). */
export function setSpeed(timeline: Timeline, id: string, steps: SpeedStep[]): Timeline {
  if (!steps.length || steps[0].at !== 0) throw new OpError("Speed steps must start at 0");
  for (let i = 0; i < steps.length; i++) {
    if (steps[i].rate < MIN_RATE || steps[i].rate > MAX_RATE)
      throw new OpError(`Speed must be between ${MIN_RATE}× and ${MAX_RATE}×`);
    if (i && steps[i].at <= steps[i - 1].at) throw new OpError("Speed steps must be in order");
  }
  return update(timeline, id, { speed: steps.map((s) => ({ ...s })) });
}

export function setTransition(timeline: Timeline, id: string, transition: Transition | null): Timeline {
  const { track, index } = find(timeline, id);
  if (track !== 0 || index === 0) throw new OpError("Transitions go between clips on the main track");
  // A transition joins the clip to the one before it: no gap between them.
  return update(timeline, id, transition ? { transition_in: { ...transition }, gap: 0 } : { transition_in: null });
}

// --- other items ----------------------------------------------------------------------

export function addText(
  timeline: Timeline,
  text: string,
  start: number,
  length: number,
  fields: Partial<TextItem> = {},
  trackId?: string | null,
): [Timeline, string] {
  const item: TextItem = {
    type: "text",
    id: newId(),
    start,
    duration: length,
    text,
    style: "title",
    placement: { ...FULL_FRAME, y: 0.12 },
    animation_in: "none",
    animation_out: "none",
    keyframes: [],
    ...fields,
  };
  if (!item.text.trim()) throw new OpError("Text can't be empty");
  return add(timeline, item, trackId, "text");
}

export function addSticker(
  timeline: Timeline,
  asset: AssetRef,
  start: number,
  length: number,
  fields: Partial<StickerItem> = {},
  trackId?: string | null,
): [Timeline, string] {
  const item: StickerItem = {
    type: "sticker",
    id: newId(),
    asset,
    start,
    duration: length,
    placement: { ...FULL_FRAME, scale: 0.3 },
    keyframes: [],
    ...fields,
  };
  return add(timeline, item, trackId, "sticker");
}

export function addAudio(
  timeline: Timeline,
  asset: AssetRef,
  start: number,
  length: number,
  fields: Partial<AudioItem> = {},
  trackId?: string | null,
): [Timeline, string] {
  const item: AudioItem = {
    type: "audio",
    id: newId(),
    asset,
    start,
    duration: length,
    source_in: 0,
    volume: 1,
    fade_in: 0,
    fade_out: 0,
    loop: false,
    duck: false,
    ...fields,
  };
  return add(timeline, item, trackId, "audio");
}

function add(
  timeline: Timeline,
  item: Item,
  trackId: string | null | undefined,
  kind: TrackKind,
): [Timeline, string] {
  if (item.start < 0) throw new OpError("Items start at 0 or later");
  if (item.type !== "video" && !(item.duration > 0)) throw new OpError("Items need a length");
  const span: [number, number] = [item.start, itemEnd(item)];
  return [edit(timeline, (t) => trackFor(t, trackId, kind, span).items.push(item)), item.id];
}

export function deleteItem(timeline: Timeline, id: string): Timeline {
  return edit(timeline, (t) => {
    const { track, index } = find(t, id);
    t.tracks[track].items.splice(index, 1);
    const main = t.tracks[0].items as VideoItem[];
    if (track === 0 && index === 0 && main.length) main[0].transition_in = null;
  });
}

/** Main track: reorder to `index`. Other tracks: move to `start` and/or onto another
 * track of the same kind. */
export function move(
  timeline: Timeline,
  id: string,
  to: { start?: number; index?: number; trackId?: string },
): Timeline {
  return edit(timeline, (t) => {
    const { track, index, item } = find(t, id);
    if (track === 0) {
      if (to.index == null) throw new OpError("Main-track clips move by index");
      const items = t.tracks[0].items as VideoItem[];
      items.splice(index, 1);
      items.splice(Math.min(Math.max(to.index, 0), items.length), 0, item as VideoItem);
      if (items.length) items[0].transition_in = null;
      return;
    }
    if (to.trackId && to.trackId !== t.tracks[track].id) {
      const target = trackFor(t, to.trackId, t.tracks[track].kind);
      t.tracks[track].items.splice(index, 1);
      target.items.push(item);
    }
    if (to.start != null) item.start = round(Math.max(to.start, 0));
  });
}

/** Start/length of a text, sticker or audio item (video items are trimmed). */
export function retime(
  timeline: Timeline,
  id: string,
  to: { start?: number; duration?: number },
): Timeline {
  const { item } = find(timeline, id);
  const fields: Record<string, number> = {};
  if (to.start != null) fields.start = round(Math.max(to.start, 0));
  if (to.duration != null) {
    if (item.type === "video") throw new OpError("Trim a video item to change its length");
    if (!(to.duration > 0)) throw new OpError("Items need a length");
    fields.duration = round(to.duration);
  }
  return update(timeline, id, fields as Partial<Item>);
}

/** Set fields of one item. Nested values replace the whole value. */
export function update<T extends Item>(timeline: Timeline, id: string, fields: Partial<T>): Timeline {
  if ("id" in fields || "type" in fields) throw new OpError("Can't change id or type");
  return edit(timeline, (t) => {
    const { track, index, item } = find(t, id);
    t.tracks[track].items[index] = { ...item, ...structuredClone(fields) } as Item;
  });
}

/** Add a keyframe, replacing one at the same time. */
export function setKeyframe(timeline: Timeline, id: string, keyframe: Keyframe): Timeline {
  const { item } = find(timeline, id);
  if (item.type === "audio") throw new OpError("Audio has no placement to keyframe");
  const frames = [...item.keyframes.filter((k) => Math.abs(k.at - keyframe.at) > 1e-6), keyframe];
  frames.sort((a, b) => a.at - b.at);
  return update(timeline, id, { keyframes: frames });
}

export function removeKeyframe(timeline: Timeline, id: string, at: number): Timeline {
  const { item } = find(timeline, id);
  if (item.type === "audio") return timeline;
  return update(timeline, id, { keyframes: item.keyframes.filter((k) => Math.abs(k.at - at) > 1e-6) });
}

export function setAspect(timeline: Timeline, aspect: AspectRatio): Timeline {
  return edit(timeline, (t) => {
    t.aspect = aspect;
  });
}

/** `t` moved onto the nearest beat within `tolerance` seconds. */
export function snap(t: number, beats: number[], tolerance = 0.15): number {
  let nearest: number | null = null;
  for (const b of beats) if (nearest === null || Math.abs(b - t) < Math.abs(nearest - t)) nearest = b;
  return nearest !== null && Math.abs(nearest - t) <= tolerance ? nearest : t;
}

// --- free placement on the main track ----------------------------------------------------

/** Move a main-track clip to start at project time `start`. Every other clip stays where
 * it is; the space must be empty (stack it on a video layer instead). */
export function placeMain(timeline: Timeline, id: string, start: number): Timeline {
  const { track, item } = find(timeline, id);
  if (track !== 0) throw new OpError("Only main-track clips are placed this way");
  const at = round(Math.max(start, 0));
  const length = itemDuration(item);
  const others = timeline.tracks[0].items.filter((i) => i.id !== id);
  const blocked = others.find((o) => o.start < at + length - 1e-3 && itemEnd(o) > at + 1e-3);
  if (blocked) throw new OpError("Another clip is there: drop this one on a video layer to stack it");
  const spots = new Map(others.map((o) => [o.id, o.start]));
  spots.set(id, at);
  return withMainStarts(timeline, spots);
}

/** Main-track clips at the given starts (others keep theirs), in time order, gaps
 * recomputed. A clip that would overlap its predecessor is pushed right after it. */
export function withMainStarts(timeline: Timeline, starts: Map<string, number>): Timeline {
  const copy: Timeline = structuredClone(timeline);
  const wanted = (i: Item) => starts.get(i.id) ?? i.start;
  copy.tracks[0].items.sort((a, b) => wanted(a) - wanted(b));
  return fixStarts(copy, starts);
}

/** Set each main-track gap so the clips in `starts` begin there (as far as the clips
 * before them allow); the rest keep their own gap. A clip still joined to the one before
 * by a transition stays joined. */
function fixStarts(copy: Timeline, starts: Map<string, number>): Timeline {
  let cursor = 0;
  (copy.tracks[0].items as VideoItem[]).forEach((item, index) => {
    const length = itemDuration(item);
    const target = starts.get(item.id);
    const transition = index > 0 ? item.transition_in : null;
    const gap = item.gap ?? 0;
    if (target == null || (transition && !gap && Math.abs(target - (cursor - transition.duration)) < 0.01)) {
      const overlap = transition && !gap ? transition.duration : 0;
      cursor = Math.max(cursor - overlap, 0) + gap + length;
      return;
    }
    item.gap = round(Math.max(target - cursor, 0));
    item.transition_in = null;
    cursor += item.gap + length;
  });
  return relayout(copy);
}

/** Pack the main track back to back again (the magnet). */
export function closeGaps(timeline: Timeline): Timeline {
  return edit(timeline, (t) => {
    for (const item of t.tracks[0].items as VideoItem[]) item.gap = 0;
  });
}

/** After an edit, main-track clips that were there before (and whose gap the edit didn't
 * set) stay at their old start, as far as the clips before them allow: trimming, cutting,
 * deleting or speeding up a clip never slides the others along. */
export function holdMain(before: Timeline, after: Timeline): Timeline {
  const old = new Map((before.tracks[0].items as VideoItem[]).map((i) => [i.id, i]));
  const starts = new Map<string, number>();
  for (const item of after.tracks[0].items as VideoItem[]) {
    const was = old.get(item.id);
    // A clip joined by a transition moves with the clip before it.
    if (was && (was.gap ?? 0) === (item.gap ?? 0) && !item.transition_in) starts.set(item.id, was.start);
  }
  return starts.size ? fixStarts(structuredClone(after), starts) : after;
}
