import { describe, expect, it } from "vitest";
import * as ops from "./ops";
import type { Timeline, VideoItem } from "./types";
import { dropMedia, type MediaDrop } from "./uiOps";

const ASSET = { video_id: "00000000-0000-0000-0000-000000000001" };
const clip = (a: number, b: number): MediaDrop => ({ kind: "footage", asset: ASSET, sourceIn: a, sourceOut: b });

function film(): Timeline {
  const [t] = ops.insertVideo(ops.emptyTimeline(), ASSET, 0, 4); // main 0-4
  return t;
}

describe("dropping media on the timeline", () => {
  it("lands footage on the main track where it is dropped, leaving a gap", () => {
    const t = film();
    const [next, id] = dropMedia(t, clip(10, 12), 6, t.tracks[0].id);
    expect(next.tracks[0].items.map((i) => [i.id === id, i.start])).toEqual([[false, 0], [true, 6]]);
  });

  it("drops onto a busy main track into the nearest cut", () => {
    const t = film();
    const [next, id] = dropMedia(t, clip(10, 12), 3, t.tracks[0].id);
    expect(next.tracks[0].items[1].id).toBe(id);
    expect(next.tracks[0].items[1].start).toBe(4);
  });

  it("puts footage full frame on the layer it is dropped on, or a new one", () => {
    let t = film();
    let a: string, b: string;
    [t, a] = dropMedia(t, clip(0, 2), 1, "new");
    const layer = t.tracks.find((x) => x.kind === "overlay")!;
    expect(layer.items[0].id).toBe(a);
    expect((layer.items[0] as VideoItem).placement.scale).toBe(1);
    [t, b] = dropMedia(t, clip(0, 2), 1.5, layer.id); // busy there: a new layer
    expect(t.tracks.filter((x) => x.kind === "overlay").map((x) => x.items.map((i) => i.id))).toEqual([[a], [b]]);
  });

  it("puts sounds on the audio layer they are dropped on", () => {
    let t = film();
    const sound: MediaDrop = { kind: "sound", asset: { asset_id: "m1" }, sourceIn: 0, sourceOut: 3 };
    let first: string;
    [t, first] = dropMedia(t, sound, 0, t.tracks[0].id);
    const audio = t.tracks.find((x) => x.kind === "audio")!;
    expect(audio.items[0].id).toBe(first);
    const [next, second] = dropMedia(t, sound, 5, audio.id);
    expect(next.tracks.find((x) => x.id === audio.id)!.items.map((i) => [i.id, i.start])).toEqual([[first, 0], [second, 5]]);
  });
});
