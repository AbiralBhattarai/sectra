/** Editor-only conveniences built from the mirrored ops (no backend twin needed: the
 * result is an ordinary timeline that the server validates on save). */

import { captionWords } from "./captions";
import { addAudio, addTrack, find, insertVideo, isFree, newTrack, OpError, update, withMainStarts } from "./ops";
import { itemDuration, itemEnd, relayout } from "./timing";
import { newId, TRACK_ITEMS, type AssetRef, type AudioItem, type Item, type SpeedStep, type Timeline, type Track, type VideoItem, type Word } from "./types";

/** A copy of the item right after it (main track: the next clip; others: same track). */
export function duplicate(timeline: Timeline, id: string): Timeline {
  const copy: Timeline = structuredClone(timeline);
  const { track, index, item } = find(copy, id);
  const clone: Item = { ...structuredClone(item), id: newId() };
  if (track === 0) (clone as VideoItem).transition_in = null;
  else clone.start = itemEnd(item);
  copy.tracks[track].items.splice(index + 1, 0, clone);
  return relayout(copy);
}

/** Swap a video item's footage, keeping its place, length (as far as the new footage
 * allows), speed and everything else. */
export function replaceFootage(
  timeline: Timeline,
  id: string,
  asset: VideoItem["asset"],
  sourceIn: number,
  available: number,
  words: VideoItem["words"] = [],
): Timeline {
  const copy: Timeline = structuredClone(timeline);
  const { track, index, item } = find(copy, id);
  if (item.type !== "video") throw new OpError("Only video clips can be replaced");
  const span = Math.min(item.source_out - item.source_in, available);
  if (!(span > 0)) throw new OpError("The new footage is too short");
  const next: VideoItem = {
    ...item,
    asset,
    source_in: sourceIn,
    source_out: sourceIn + span,
    speed: item.speed.filter((s) => s.at < span),
    words: words.filter((w) => w.start >= sourceIn && w.end <= sourceIn + span),
    framing: { ...item.framing, tracking: null },
  };
  copy.tracks[track].items[index] = next;
  return relayout(copy);
}

/** Speed ramps as steps over a span of `length` source seconds (shapes, not presets of
 * any other app): slow in the middle, fast in the middle, slow at the end, …. */
export const RAMPS: Record<string, { label: string; shape: [number, number][] }> = {
  hero: { label: "Hero", shape: [[0, 1.5], [0.3, 0.5], [0.7, 1.5]] },
  rush: { label: "Rush", shape: [[0, 0.75], [0.35, 2.5], [0.65, 0.75]] },
  landing: { label: "Landing", shape: [[0, 2], [0.6, 0.5]] },
  takeoff: { label: "Take-off", shape: [[0, 0.5], [0.4, 2]] },
  pulse: { label: "Pulse", shape: [[0, 1], [0.2, 2], [0.4, 1], [0.6, 2], [0.8, 1]] },
};

export function rampSteps(name: string, length: number): SpeedStep[] {
  return RAMPS[name].shape.map(([at, rate]) => ({ at: Math.round(at * length * 1000) / 1000, rate }));
}

/** Move an item onto another layer of the same kind of item ("new": a new layer on top),
 * starting at `start` (default: where it is). Video clips move between the main track
 * and video layers; a clip lifted off the main track keeps covering the whole frame. A
 * layer left empty is removed. */
export function moveToLayer(timeline: Timeline, id: string, target: string, start?: number): Timeline {
  const copy: Timeline = structuredClone(timeline);
  const { track, index, item } = find(copy, id);
  const from = copy.tracks[track];
  const at = round3(Math.max(start ?? item.start, 0));
  let dest: Track | undefined;
  if (target === "new") {
    dest = newTrack(from.kind === "main" ? "overlay" : from.kind);
    copy.tracks.push(dest);
  } else {
    dest = copy.tracks.find((x) => x.id === target);
    if (!dest || TRACK_ITEMS[dest.kind] !== TRACK_ITEMS[from.kind]) throw new OpError("That layer holds a different kind of item");
    if (dest === from) return timeline;
  }
  const length = itemDuration(item);
  if (!isFree(dest, [at, at + length], item.id)) throw new OpError("That layer already has something there");
  from.items.splice(index, 1);
  if (from.kind !== "main" && !from.items.length) copy.tracks.splice(copy.tracks.indexOf(from), 1);
  if (item.type === "video") {
    item.transition_in = null;
    item.gap = 0;
  }
  if (dest.kind === "main") {
    dest.items.push(item);
    const starts = new Map(dest.items.map((i) => [i.id, i.id === id ? at : i.start]));
    return withMainStarts(copy, starts);
  }
  item.start = at;
  dest.items.push(item);
  return relayout(copy);
}

/** Mute or hide a whole layer. */
export function setTrackFlags(timeline: Timeline, trackId: string, flags: Partial<Pick<Track, "muted" | "hidden">>): Timeline {
  const copy: Timeline = structuredClone(timeline);
  const track = copy.tracks.find((x) => x.id === trackId);
  if (!track) throw new OpError(`No track ${trackId}`);
  Object.assign(track, flags);
  return copy;
}

/** A video clip's sound as its own audio item on an audio layer, starting where the clip
 * starts; the clip itself goes silent. Returns the new item's id too. */
export function extractAudio(timeline: Timeline, id: string): [Timeline, string] {
  const copy: Timeline = structuredClone(timeline);
  const { item } = find(copy, id);
  if (item.type !== "video") throw new OpError("Select a video clip to take its sound");
  if (item.speed.some((s) => s.rate !== 1)) throw new OpError("Set the clip back to normal speed to take its sound");
  if (item.volume === 0) throw new OpError("This clip is already silent");
  const length = itemDuration(item);
  const audio: AudioItem = {
    type: "audio",
    id: newId(),
    asset: { ...item.asset },
    start: item.start,
    duration: length,
    source_in: item.source_in,
    volume: item.volume,
    fade_in: item.fade_in,
    fade_out: item.fade_out,
    loop: false,
    duck: false,
  };
  item.volume = 0;
  let layer = copy.tracks.find((x) => x.kind === "audio" && isFree(x, [audio.start, audio.start + length]));
  if (!layer) {
    layer = newTrack("audio");
    copy.tracks.push(layer);
  }
  layer.items.push(audio);
  return [copy, audio.id];
}

/** Each shown caption word (project time) traced back to the clip and source word it
 * comes from. */
function sourcesOf(t: Timeline, shown: Word[]): { item: VideoItem; word: Word }[] {
  const found: { item: VideoItem; word: Word }[] = [];
  for (const word of shown) {
    for (const item of t.tracks[0].items as VideoItem[]) {
      if (!(item.start <= word.start + 1e-3 && word.start < itemEnd(item))) continue;
      const projected = captionWords({ ...t, tracks: [{ ...t.tracks[0], items: [item] }] });
      const index = projected.findIndex((w) => Math.abs(w.start - word.start) < 0.002 && w.text === word.text);
      if (index < 0) continue;
      const inSpan = item.words.filter((w) => !(w.start < item.source_in || w.end > item.source_out));
      found.push({ item, word: inSpan[index] });
      break;
    }
  }
  if (found.length !== shown.length) throw new OpError("These captions changed meanwhile; try again");
  return found;
}

/** Retype one caption page. Same number of words keeps every timing; otherwise the new
 * words share the page's time evenly (within one clip). */
export function rewritePage(timeline: Timeline, shown: Word[], text: string): Timeline {
  const tokens = text.split(/\s+/).filter(Boolean);
  if (!tokens.length) throw new OpError("Captions need at least one word; switch them off in Captions to hide them");
  const sources = sourcesOf(timeline, shown);
  const copy: Timeline = structuredClone(timeline);
  const items = new Map((copy.tracks[0].items as VideoItem[]).map((i) => [i.id, i]));
  if (tokens.length === sources.length) {
    sources.forEach(({ item, word }, i) => {
      const target = items.get(item.id)!;
      target.words = target.words.map((w) => (w.start === word.start && w.end === word.end && w.text === word.text ? { ...w, text: tokens[i] } : w));
    });
    return copy;
  }
  const ids = new Set(sources.map((s) => s.item.id));
  if (ids.size > 1) throw new OpError("This caption spans a cut: keep the same number of words, or edit it in Captions");
  const target = items.get(sources[0].item.id)!;
  const start = sources[0].word.start;
  const end = sources[sources.length - 1].word.end;
  const step = (end - start) / tokens.length;
  const replaced = new Set(sources.map((s) => s.word));
  const original = sources[0].item.words;
  const kept = original.filter((w) => !replaced.has(w));
  const fresh = tokens.map((text, i) => ({ text, start: round3(start + i * step), end: round3(start + (i + 1) * step) }));
  target.words = [...kept, ...fresh].sort((a, b) => a.start - b.start);
  return copy;
}

const round3 = (v: number) => Math.round(v * 1000) / 1000;

// --- drag and drop from the media drawer -----------------------------------------------

/** Something dragged out of the media drawer: footage (a video or still) or a sound. */
export interface MediaDrop {
  kind: "footage" | "sound";
  asset: AssetRef;
  sourceIn: number;
  sourceOut: number;
  words?: Word[];
  /** Sounds: loop, duck, volume… */
  audio?: Partial<AudioItem>;
}

/** Put dropped media at project time `at` on `target` (a track id, or "new" for a new layer).
 * Footage on the main track lands at `at` when that space is free, else in the nearest cut
 * (the clips after it move along). Footage anywhere else goes full frame on that video
 * layer if it is free there, else on a new one. Sounds go on the audio layer they were
 * dropped on when free, else the first free one. Returns the new item's id. */
export function dropMedia(timeline: Timeline, drop: MediaDrop, at: number, target: string): [Timeline, string] {
  const start = round3(Math.max(at, 0));
  const length = drop.sourceOut - drop.sourceIn;
  if (!(length > 0)) throw new OpError("Nothing to place");
  const span: [number, number] = [start, start + length];
  const track = timeline.tracks.find((x) => x.id === target);
  if (drop.kind === "sound") {
    const free = track?.kind === "audio" && isFree(track, span) ? track.id : null;
    return addAudio(timeline, drop.asset, start, length, { source_in: drop.sourceIn, ...drop.audio }, free);
  }
  if (track?.kind === "main") {
    const [next, id] = insertVideo(timeline, drop.asset, drop.sourceIn, drop.sourceOut, { at: start, words: drop.words });
    if (!isFree(track, span)) return [next, id];
    const starts = new Map(timeline.tracks[0].items.map((i) => [i.id, i.start]));
    starts.set(id, start);
    return [withMainStarts(next, starts), id];
  }
  let layer = track?.kind === "overlay" && isFree(track, span) ? track.id : null;
  let base = timeline;
  if (!layer) [base, layer] = addTrack(timeline, "overlay");
  const [next, id] = insertVideo(base, drop.asset, drop.sourceIn, drop.sourceOut, {
    overlay: true,
    at: start,
    words: drop.words,
    trackId: layer,
  });
  return [update<VideoItem>(next, id, { placement: { x: 0.5, y: 0.5, scale: 1, rotation: 0, opacity: 1 } }), id];
}
