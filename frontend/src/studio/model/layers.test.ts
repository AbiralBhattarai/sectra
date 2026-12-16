import { describe, expect, it } from "vitest";
import { captionWords } from "./captions";
import * as ops from "./ops";
import type { AudioItem, Timeline, VideoItem } from "./types";
import { extractAudio, moveToLayer, rewritePage, setTrackFlags } from "./uiOps";

const ASSET = { video_id: "00000000-0000-0000-0000-000000000001" };
const WORDS = Array.from({ length: 10 }, (_, i) => ({ text: `w${i}`, start: i, end: i + 0.5 }));

function base(): Timeline {
  const [t] = ops.insertVideo(ops.emptyTimeline(), ASSET, 0, 10, { words: WORDS });
  return t;
}

const kinds = (t: Timeline, kind: string) => t.tracks.filter((x) => x.kind === kind).map((x) => x.items.map((i) => i.id));

describe("layers", () => {
  it("puts an overlapping overlay or sound on a new layer, and a free one on the first", () => {
    let t = base();
    let a: string, b: string, c: string;
    [t, a] = ops.insertVideo(t, ASSET, 0, 4, { overlay: true, at: 1 });
    [t, b] = ops.insertVideo(t, ASSET, 0, 3, { overlay: true, at: 2 });
    [t, c] = ops.insertVideo(t, ASSET, 0, 1, { overlay: true, at: 6 });
    expect(kinds(t, "overlay")).toEqual([[a, c], [b]]);
    let x: string, y: string;
    [t, x] = ops.addAudio(t, ASSET, 0, 5);
    [t, y] = ops.addAudio(t, ASSET, 1, 2);
    expect(kinds(t, "audio")).toEqual([[x], [y]]);
  });

  it("moves an item between layers, refuses a busy spot and drops an emptied layer", () => {
    let t = base();
    let a: string, b: string;
    [t, a] = ops.insertVideo(t, ASSET, 0, 4, { overlay: true, at: 0 });
    [t, b] = ops.insertVideo(t, ASSET, 0, 4, { overlay: true, at: 1 });
    const [first, second] = t.tracks.filter((x) => x.kind === "overlay");
    expect(() => moveToLayer(t, b, first.id)).toThrow(/already has something/);
    const lifted = moveToLayer(t, a, "new");
    expect(kinds(lifted, "overlay")).toEqual([[b], [a]]); // the first layer emptied and went away
    expect(lifted.tracks.some((x) => x.id === first.id)).toBe(false);
    expect(lifted.tracks.some((x) => x.id === second.id)).toBe(true);
    const withSound = ops.addAudio(t, ASSET, 0, 1)[0];
    const soundTrack = withSound.tracks.find((x) => x.kind === "audio")!;
    expect(() => moveToLayer(withSound, a, soundTrack.id)).toThrow(/different kind/);
  });

  it("mutes and hides a layer", () => {
    const t = base();
    const next = setTrackFlags(t, t.tracks[0].id, { muted: true });
    expect(next.tracks[0].muted).toBe(true);
    expect(t.tracks[0].muted).toBe(false);
  });

  it("extracts a clip's sound onto an audio layer and silences the clip", () => {
    let t = base();
    const id = t.tracks[0].items[0].id;
    const [next, audioId] = extractAudio(t, id);
    const clip = next.tracks[0].items[0] as VideoItem;
    const audio = next.tracks.find((x) => x.kind === "audio")!.items[0] as AudioItem;
    expect(clip.volume).toBe(0);
    expect(audio).toMatchObject({ id: audioId, asset: ASSET, start: 0, duration: 10, source_in: 0, volume: 1 });
    expect(() => extractAudio(next, id)).toThrow(/already silent/);
    t = ops.setSpeed(t, id, [{ at: 0, rate: 2 }]);
    expect(() => extractAudio(t, id)).toThrow(/normal speed/);
  });
});

describe("rewritePage", () => {
  it("keeps timings when the word count stays", () => {
    const t = base();
    const shown = captionWords(t).slice(0, 3);
    const next = rewritePage(t, shown, "one two three");
    const words = (next.tracks[0].items[0] as VideoItem).words;
    expect(words.slice(0, 4).map((w) => [w.text, w.start])).toEqual([
      ["one", 0],
      ["two", 1],
      ["three", 2],
      ["w3", 3],
    ]);
  });

  it("spreads a different number of words over the page", () => {
    const t = base();
    const shown = captionWords(t).slice(0, 2); // 0 → 1.5 s
    const next = rewritePage(t, shown, "a b c");
    const words = (next.tracks[0].items[0] as VideoItem).words;
    expect(words.slice(0, 4).map((w) => [w.text, w.start, w.end])).toEqual([
      ["a", 0, 0.5],
      ["b", 0.5, 1],
      ["c", 1, 1.5],
      ["w2", 2, 2.5],
    ]);
    expect(() => rewritePage(t, shown, "   ")).toThrow(/at least one word/);
  });
});
