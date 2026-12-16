/** The hidden media elements behind the preview: one per item near the playhead, kept on
 * the project clock. Paused, each is seeked to exactly the frame the clock implies;
 * playing, each runs at its speed piece's rate and is re-seeked only when it drifts.
 * While a main-track video plays, its element *is* the clock (`clockTime`), so a slow
 * network stalls the picture and the clock together instead of drifting apart. */

import { itemDuration, itemEnd, offsetOf, pieces, sourceAt } from "../model/timing";
import type { AudioItem, Item, StickerItem, Timeline, VideoItem } from "../model/types";
import { resolveFootage, type Footage, type FootageResult } from "./footage";

type Media = HTMLVideoElement | HTMLImageElement | HTMLAudioElement;
type Playable = VideoItem | AudioItem | StickerItem;

interface Entry {
  item: Playable;
  footage: Footage;
  element: Media;
  /** A seek asked for while another was still running. */
  wanted: number | null;
}

/** How far ahead (s) an item gets its element, and how far behind it keeps it. */
const AHEAD = 6;
const BEHIND = 3;
const DRIFT = 0.3;

export class MediaPool {
  private entries = new Map<string, Entry>();
  private resolving = new Set<string>();
  /** Items whose footage can't play (not downloaded, deleted), with why. */
  readonly problems = new Map<string, FootageResult & { ok: false }>();

  constructor(
    private host: HTMLElement,
    private onChange: () => void,
  ) {}

  /** Keep elements for the items around `t` and put them on the clock. */
  update(timeline: Timeline, t: number, playing: boolean, speaking: (t: number) => boolean) {
    const live = new Set<string>();
    timeline.tracks.forEach((track, index) => {
      for (const item of track.items) {
        if (item.type === "text") continue;
        if (t < item.start - AHEAD || t > itemEnd(item) + BEHIND) continue;
        live.add(item.id);
        const entry = this.entries.get(item.id);
        if (!entry) {
          this.load(item);
          continue;
        }
        entry.item = item;
        const muted = track.muted || (index > 0 && track.hidden);
        this.sync(entry, t, playing, muted, speaking);
      }
    });
    for (const [id, entry] of this.entries) {
      if (!live.has(id) || this.stale(entry)) this.drop(id);
    }
  }

  /** The element showing `itemId`, if it has a picture. */
  drawable(itemId: string): HTMLVideoElement | HTMLImageElement | null {
    const element = this.entries.get(itemId)?.element;
    return element instanceof HTMLVideoElement || element instanceof HTMLImageElement ? element : null;
  }

  size(itemId: string): { width: number; height: number } | null {
    const element = this.entries.get(itemId)?.element;
    if (element instanceof HTMLVideoElement && element.videoWidth)
      return { width: element.videoWidth, height: element.videoHeight };
    if (element instanceof HTMLImageElement && element.naturalWidth)
      return { width: element.naturalWidth, height: element.naturalHeight };
    return null;
  }

  /** Project time implied by the playing main-track video at `t`, or null when there
   * is none (a still, a gap) or it is waiting for data. */
  clockTime(timeline: Timeline, t: number): number | null | "stalled" {
    const showing = timeline.tracks[0].items.filter((i) => i.start <= t && t < itemEnd(i));
    const item = showing[showing.length - 1] as VideoItem | undefined;
    if (!item) return null;
    const entry = this.entries.get(item.id);
    const element = entry?.element;
    if (!(element instanceof HTMLVideoElement)) return null;
    if (element.paused || element.seeking || element.readyState < 3) return "stalled";
    const source = element.currentTime + entry!.footage.offset;
    // Past the item's footage (the file goes on): the wall clock carries it over the cut.
    if (source >= item.source_out - 0.02 || source < item.source_in - 0.5) return null;
    return item.start + offsetOf(item, source);
  }

  /** Whether an item near `t` has no playable footage. */
  problemAt(timeline: Timeline, t: number): { itemId: string; error: string; missing: boolean } | null {
    for (const track of timeline.tracks) {
      for (const item of track.items) {
        const problem = this.problems.get(item.id);
        if (problem && item.start <= t && t < itemEnd(item)) return { itemId: item.id, ...problem };
      }
    }
    return null;
  }

  /** Try items with missing footage again (after a download finished). */
  retry() {
    this.problems.clear();
    this.onChange();
  }

  dispose() {
    for (const id of [...this.entries.keys()]) this.drop(id);
  }

  private load(item: Playable) {
    if (this.resolving.has(item.id) || this.problems.has(item.id)) return;
    this.resolving.add(item.id);
    const [start, end] = span(item);
    void resolveFootage(item.asset, start, end).then((result) => {
      this.resolving.delete(item.id);
      if (!result.ok) {
        this.problems.set(item.id, result);
        this.onChange();
        return;
      }
      if (this.entries.has(item.id)) return;
      const element = create(result.footage, item.type === "sticker");
      element.addEventListener("seeked", () => {
        const entry = this.entries.get(item.id);
        if (entry?.wanted != null && element instanceof HTMLMediaElement) {
          const wanted = entry.wanted;
          entry.wanted = null;
          if (Math.abs(element.currentTime - wanted) > 0.01) element.currentTime = wanted;
        }
        this.onChange();
      });
      element.addEventListener("loadeddata", () => this.onChange());
      element.addEventListener("load", () => this.onChange());
      element.addEventListener("error", () => {
        this.problems.set(item.id, { ok: false, missing: false, error: "The browser couldn't play this file" });
        this.drop(item.id);
        this.onChange();
      });
      this.host.appendChild(element);
      this.entries.set(item.id, { item, footage: result.footage, element, wanted: null });
      this.onChange();
    });
  }

  /** A trim can move an item onto footage another file (segment) holds. */
  private stale(entry: Entry): boolean {
    if (entry.item.type !== "video" || !entry.item.asset.video_id) return false;
    const [start, end] = span(entry.item);
    return start - entry.footage.offset < -0.05 || (entry.element as HTMLVideoElement).duration + entry.footage.offset < end - 0.25;
  }

  private drop(id: string) {
    const entry = this.entries.get(id);
    if (!entry) return;
    this.entries.delete(id);
    if (entry.element instanceof HTMLMediaElement) {
      entry.element.pause();
      entry.element.removeAttribute("src");
      entry.element.load();
    }
    entry.element.remove();
  }

  private sync(entry: Entry, t: number, playing: boolean, muted: boolean, speaking: (t: number) => boolean) {
    const { item, element, footage } = entry;
    if (!(element instanceof HTMLMediaElement)) return;
    const offset = t - item.start;
    const length = itemDuration(item);
    if (offset < 0 || offset >= length) {
      if (!element.paused) element.pause();
      // Pre-roll: sit on the first frame so the cut is instant.
      if (offset < 0 && offset > -2) this.seek(entry, firstFrame(item) - footage.offset);
      return;
    }
    let target: number;
    let rate = 1;
    if (item.type === "video") {
      target = sourceAt(item, offset) - footage.offset;
      rate = pieces(item).find((p) => offset < p.out_end)?.rate ?? 1;
    } else if (item.type === "audio") {
      target = item.source_in + offset;
      if (item.loop && element.duration > 0) target %= element.duration;
    } else return;
    element.volume = Math.min(Math.max(gain(item, offset, length, speaking(t)), 0), 1);
    element.muted = muted || element.volume === 0;
    if (playing) {
      if (element.playbackRate !== rate) element.playbackRate = rate;
      if (element.paused) {
        if (Math.abs(element.currentTime - target) > 0.05) element.currentTime = target;
        void element.play().catch(() => undefined);
      } else if (Math.abs(element.currentTime - target) > DRIFT * Math.max(rate, 1)) {
        element.currentTime = target;
      }
    } else {
      if (!element.paused) element.pause();
      this.seek(entry, target);
    }
  }

  private seek(entry: Entry, target: number) {
    const element = entry.element as HTMLMediaElement;
    if (Math.abs(element.currentTime - target) < 1 / 120 && !element.seeking) return;
    if (element.seeking) entry.wanted = target;
    else element.currentTime = Math.max(target, 0);
  }
}

function span(item: Playable): [number, number] {
  if (item.type === "video") return [item.source_in, item.source_out];
  if (item.type === "audio") return [item.source_in, item.source_in + item.duration];
  return [0, item.duration];
}

function firstFrame(item: Playable): number {
  return item.type === "video" || item.type === "audio" ? item.source_in : 0;
}

/** Volume with fades; ducked items drop while someone speaks (the render's sidechain). */
function gain(item: VideoItem | AudioItem, offset: number, length: number, speech: boolean): number {
  let g = item.volume;
  if (item.fade_in > 0 && offset < item.fade_in) g *= offset / item.fade_in;
  if (item.fade_out > 0 && offset > length - item.fade_out) g *= Math.max(0, (length - offset) / item.fade_out);
  if (item.type === "audio" && item.duck && speech) g *= 0.35;
  return g;
}

function create(footage: Footage, still: boolean): Media {
  if (footage.kind === "image" || still) {
    const image = new Image();
    image.decoding = "async";
    image.src = footage.src;
    return image;
  }
  const element = document.createElement(footage.kind === "audio" ? "audio" : "video");
  element.preload = "auto";
  element.crossOrigin = "anonymous";
  (element as HTMLVideoElement).playsInline = true;
  element.preservesPitch = true;
  element.src = footage.src;
  return element;
}

/** Items that play sound or pictures (not text). */
export const playable = (item: Item): item is Playable => item.type !== "text";
