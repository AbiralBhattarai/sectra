// Runs the cases in cases.json, which backend/tests/unit/test_timeline_timing.py also
// runs: both ports must give the same answers.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ease, placementAt } from "./keyframes";
import { lookParams } from "./looks";
import * as ops from "./ops";
import { duration, itemDuration, offsetOf, relayout, sourceAt } from "./timing";
import type { Ease, Keyframe, Look, Placement, Timeline, TransitionKind, VideoItem } from "./types";

const CASES = JSON.parse(readFileSync(new URL("./cases.json", import.meta.url), "utf-8"));
const ASSET = { video_id: "00000000-0000-0000-0000-000000000001" };

function video(fields: Partial<VideoItem> & { id?: string }): VideoItem {
  const [t] = ops.insertVideo(ops.emptyTimeline(), ASSET, fields.source_in ?? 0, fields.source_out ?? 1);
  return { ...(t.tracks[0].items[0] as VideoItem), ...fields };
}

function withMain(items: VideoItem[]): Timeline {
  const t = ops.emptyTimeline();
  t.tracks[0].items = items;
  return relayout(t);
}

describe("pieces", () => {
  for (const c of CASES.pieces) {
    it(c.name, () => {
      const item = video(c.item);
      expect(itemDuration(item)).toBeCloseTo(c.duration, 9);
      for (const [offset, source] of c.source_at) expect(sourceAt(item, offset)).toBeCloseTo(source, 9);
      for (const [source, offset] of c.offset_of) expect(offsetOf(item, source)).toBeCloseTo(offset, 9);
    });
  }
});

describe("relayout", () => {
  for (const c of CASES.relayout) {
    it(c.name, () => {
      const t = withMain(c.items.map((i: Partial<VideoItem>) => video(i)));
      expect(t.tracks[0].items.map((i) => i.start)).toEqual(c.starts);
      expect(duration(t)).toBeCloseTo(c.duration, 9);
    });
  }
});

describe("ease", () => {
  for (const [kind, p, expected] of CASES.ease as [Ease, number, number][]) {
    it(`${kind} at ${p}`, () => expect(ease(kind, p)).toBeCloseTo(expected, 9));
  }
});

describe("keyframes", () => {
  for (const c of CASES.keyframes) {
    it(c.name, () => {
      for (const [at, expected] of c.at as [number, Partial<Placement>][]) {
        const got = placementAt(c.base as Placement, c.keyframes as Keyframe[], at);
        for (const [field, value] of Object.entries(expected))
          expect(got[field as keyof Placement]).toBeCloseTo(value as number, 9);
      }
    });
  }
});

describe("looks", () => {
  for (const c of CASES.looks) {
    it(c.look.preset, () => {
      const got = lookParams(c.look as Look);
      expect(got.brightness).toBeCloseTo(c.params.brightness, 9);
      expect(got.contrast).toBeCloseTo(c.params.contrast, 9);
      expect(got.saturation).toBeCloseTo(c.params.saturation, 9);
      expect(got.kelvin).toBe(c.params.kelvin);
    });
  }
});

function apply(t: Timeline, [name, ...args]: [string, ...unknown[]]): Timeline {
  switch (name) {
    case "split":
      return ops.split(t, args[0] as string, args[1] as number)[0];
    case "trim":
      return ops.trim(t, args[0] as string, args[1] as number | null, args[2] as number | null);
    case "transition":
      return ops.setTransition(t, args[0] as string, {
        kind: args[1] as TransitionKind,
        duration: args[2] as number,
      });
    case "delete":
      return ops.deleteItem(t, args[0] as string);
    case "move":
      return ops.move(t, args[0] as string, { index: args[1] as number });
    case "insert":
      return ops.insertVideo(t, ASSET, args[0] as number, args[1] as number, { at: args[2] as number | null })[0];
  }
  throw new Error(`unknown op ${name}`);
}

describe("ops", () => {
  for (const c of CASES.ops) {
    it(c.name, () => {
      let t = withMain(c.items.map((i: Partial<VideoItem>) => video(i)));
      for (const op of c.ops) t = apply(t, op);
      const got = t.tracks[0].items.map((i) => {
        const v = i as VideoItem;
        return [v.source_in, v.source_out, v.start, v.speed.map((s) => [s.at, s.rate])];
      });
      expect(got).toEqual(c.main);
    });
  }
});

describe("snap", () => {
  for (const [t, beats, expected] of CASES.snap as [number, number[], number][]) {
    it(`${t} → ${expected}`, () => expect(ops.snap(t, beats)).toBe(expected));
  }
});

describe("ops never change their input", () => {
  it("split, trim, delete and update return new timelines", () => {
    const [t, a] = ops.insertVideo(ops.emptyTimeline(), ASSET, 0, 4);
    const before = JSON.stringify(t);
    ops.split(t, a, 1);
    ops.trim(t, a, 1, 2);
    ops.deleteItem(t, a);
    ops.update(t, a, { volume: 0.5 });
    expect(JSON.stringify(t)).toBe(before);
  });

  it("refuses edits that make no sense", () => {
    const [t, a] = ops.insertVideo(ops.emptyTimeline(), ASSET, 0, 4);
    expect(() => ops.split(t, a, 9)).toThrow(ops.OpError);
    expect(() => ops.setTransition(t, a, { kind: "fade", duration: 1 })).toThrow(ops.OpError);
    expect(() => ops.setSpeed(t, a, [{ at: 0, rate: 9 }])).toThrow(ops.OpError);
    expect(() => ops.update(t, a, { id: "x" } as Partial<VideoItem>)).toThrow(ops.OpError);
  });
});
