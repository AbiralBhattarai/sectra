import { describe, expect, it } from "vitest";
import * as ops from "./ops";
import { duration } from "./timing";
import type { Timeline, VideoItem } from "./types";
import { moveToLayer } from "./uiOps";

const ASSET = { video_id: "00000000-0000-0000-0000-000000000001" };

function two(): [Timeline, string, string] {
  const [t1, a] = ops.insertVideo(ops.emptyTimeline(), ASSET, 0, 4);
  const [t2, b] = ops.insertVideo(t1, ASSET, 10, 13);
  return [t2, a, b];
}
const starts = (t: Timeline) => t.tracks[0].items.map((i) => i.start);

describe("free placement", () => {
  it("drops a main clip anywhere free, leaving black gaps, in time order", () => {
    let [t, a, b] = two();
    t = ops.placeMain(t, b, 6);
    expect(starts(t)).toEqual([0, 6]);
    expect((t.tracks[0].items[1] as VideoItem).gap).toBe(2);
    expect(duration(t)).toBe(9);
    t = ops.placeMain(t, a, 10);
    expect(t.tracks[0].items.map((i) => i.id)).toEqual([b, a]);
    expect(starts(t)).toEqual([6, 10]);
    expect(() => ops.placeMain(t, a, 7)).toThrow(/Another clip is there/);
    expect(starts(ops.closeGaps(t))).toEqual([0, 3]);
  });

  it("keeps the other clips in place when one is trimmed, cut or deleted", () => {
    let [t, a, b] = two();
    t = ops.placeMain(t, b, 6);
    const trimmed = ops.holdMain(t, ops.trim(t, a, 0, 2));
    expect(starts(trimmed)).toEqual([0, 6]);
    const gone = ops.holdMain(t, ops.deleteItem(t, a));
    expect(starts(gone)).toEqual([6]);
    const [cut] = ops.split(t, a, 2);
    expect(starts(ops.holdMain(t, cut))).toEqual([0, 2, 6]);
    // Longer than the space: the next clip is pushed, never overlapped.
    const long = ops.holdMain(t, ops.trim(t, a, 0, 8));
    expect(starts(long)).toEqual([0, 8]);
  });

  it("a transition joins a clip to the one before, closing its gap", () => {
    let [t, , b] = two();
    t = ops.placeMain(t, b, 6);
    t = ops.setTransition(t, b, { kind: "fade", duration: 0.5 });
    expect(starts(t)).toEqual([0, 3.5]);
  });

  it("moves video clips between the main track and video layers", () => {
    let [t, a, b] = two();
    t = moveToLayer(t, b, "new", 1);
    expect(t.tracks[0].items.map((i) => i.id)).toEqual([a]);
    const layer = t.tracks.find((x) => x.kind === "overlay")!;
    expect(layer.items.map((i) => [i.id, i.start])).toEqual([[b, 1]]);
    expect(() => moveToLayer(t, b, t.tracks[0].id, 2)).toThrow(/already has something/);
    t = moveToLayer(t, b, t.tracks[0].id, 5);
    expect(t.tracks[0].items.map((i) => [i.id, i.start])).toEqual([[a, 0], [b, 5]]);
    expect(t.tracks.some((x) => x.kind === "overlay")).toBe(false);
  });
});
