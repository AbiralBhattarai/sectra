import { describe, expect, it } from "vitest";
import { insertVideo, setTransition } from "../model/ops";
import { emptyTimeline } from "../model/ops";
import { duplicate, rampSteps, replaceFootage } from "../model/uiOps";
import { kelvinToRgb } from "./compositor";
import { contains, sceneAt } from "./scene";

const landscape = () => ({ width: 1920, height: 1080 });

function twoClips() {
  let t = emptyTimeline("9:16");
  [t] = insertVideo(t, { video_id: "v" }, 10, 14);
  [t] = insertVideo(t, { video_id: "v" }, 20, 24);
  return t;
}

describe("sceneAt", () => {
  it("frames a landscape source as the centre 9:16 window over the whole frame", () => {
    const t = twoClips();
    const [layer] = sceneAt(t, 1, landscape);
    expect(layer.itemId).toBe(t.tracks[0].items[0].id);
    expect([layer.cx, layer.cy, layer.width, layer.height]).toEqual([540, 960, 1080, 1920]);
    // cropWindow(1920, 1080, 9/16, centre) = x 656.25, width 607.5.
    expect(layer.quads[0].uv[0]).toBeCloseTo(656.25 / 1920);
    expect(layer.quads[0].uv[2]).toBeCloseTo((656.25 + 607.5) / 1920);
    expect(layer.source).toBeCloseTo(11);
  });

  it("shows both clips during a transition, the incoming one fading in", () => {
    let t = twoClips();
    t = setTransition(t, t.tracks[0].items[1].id, { kind: "fade", duration: 1 });
    // The second clip now starts at 3 (overlapping the first by 1 s).
    const layers = sceneAt(t, 3.25, landscape);
    expect(layers).toHaveLength(2);
    expect(layers[1].opacity).toBeCloseTo(0.25);
    expect(layers[0].opacity).toBe(1);
  });

  it("wipes reveal the incoming clip with a mask", () => {
    let t = twoClips();
    t = setTransition(t, t.tracks[0].items[1].id, { kind: "wipeleft", duration: 1 });
    const layers = sceneAt(t, 3.5, landscape);
    expect(layers[1].mask).toEqual({ kind: "wipe-left", progress: 0.5 });
  });

  it("split screen stacks the two halves", () => {
    const t = twoClips();
    t.tracks[0].items[0] = { ...t.tracks[0].items[0], framing: { ...(t.tracks[0].items[0] as never as { framing: object }).framing, split_screen: true } } as never;
    const [layer] = sceneAt(t, 1, landscape);
    expect(layer.quads.map((q) => q.dst)).toEqual([
      [0, 0, 1, 0.5],
      [0, 0.5, 1, 1],
    ]);
    expect(layer.quads[1].uv[0] - layer.quads[0].uv[0]).toBeCloseTo(0.5);
  });

  it("hit-tests rotated panes", () => {
    const pane = { cx: 100, cy: 100, width: 100, height: 20, rotation: 90 };
    expect(contains(pane, 100, 140)).toBe(true);
    expect(contains(pane, 140, 100)).toBe(false);
  });
});

describe("editor ops", () => {
  it("duplicates a main clip right after it", () => {
    const t = twoClips();
    const next = duplicate(t, t.tracks[0].items[0].id);
    expect(next.tracks[0].items).toHaveLength(3);
    expect(next.tracks[0].items[1].start).toBe(4);
    expect(next.tracks[0].items[2].start).toBe(8);
  });

  it("replaces footage keeping the length", () => {
    const t = twoClips();
    const next = replaceFootage(t, t.tracks[0].items[0].id, { asset_id: "a" }, 2, 10);
    const item = next.tracks[0].items[0];
    expect(item.type === "video" && [item.source_in, item.source_out]).toEqual([2, 6]);
  });

  it("ramps start at 0 and scale to the span", () => {
    expect(rampSteps("landing", 10)).toEqual([
      { at: 0, rate: 2 },
      { at: 6, rate: 0.5 },
    ]);
  });
});

describe("colour temperature", () => {
  it("matches ffmpeg's kelvin2rgb", () => {
    const [r, g, b] = kelvinToRgb(3500);
    expect(r).toBe(1);
    expect(g).toBeCloseTo(0.39008157876901960784 * Math.log(35) - 0.63184144378862745098, 6);
    expect(b).toBeCloseTo(0.54320678911019607843 * Math.log(25) - 1.19625408914, 6);
  });
});
