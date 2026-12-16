/** What the frame shows at project time t: the pure part of the preview. Each layer is a
 * pane (its own rectangle in the output, rotated and faded as the renderer's overlay
 * expressions place it) holding one or more textured quads. The geometry follows
 * backend timeline_planning + timeline_command: crop window → zoom about its centre →
 * pane; split screen stacks two halves; streamer mode adds the facecam box. */

import { cropAt, cropWindow, facecamWindow, pipBox, trackingOn, zoomAt } from "../model/framing";
import { placementAt } from "../model/keyframes";
import { lookParams, type LookParams } from "../model/looks";
import { itemEnd, sourceAt } from "../model/timing";
import { OUTPUT_SIZES, type Framing, type Timeline, type TransitionKind, type VideoItem } from "../model/types";

export interface Quad {
  /** Where in the pane, as fractions [x0, y0, x1, y1]. */
  dst: [number, number, number, number];
  /** Which part of the texture, as fractions [u0, v0, u1, v1]. */
  uv: [number, number, number, number];
}

export type Mask = { kind: "wipe-left" | "wipe-right" | "dissolve"; progress: number } | null;

export interface Layer {
  itemId: string;
  /** Pane centre and size in output pixels. */
  cx: number;
  cy: number;
  width: number;
  height: number;
  /** Degrees, clockwise. */
  rotation: number;
  opacity: number;
  quads: Quad[];
  look: LookParams | null;
  mask: Mask;
  /** Source time to show (video items). */
  source: number | null;
}

/** Pixel size of an item's footage, once its media has loaded. */
export type SizeOf = (itemId: string) => { width: number; height: number } | null;

export function sceneAt(timeline: Timeline, t: number, sizeOf: SizeOf): Layer[] {
  const [W, H] = OUTPUT_SIZES[timeline.aspect];
  const layers: Layer[] = [];
  const main = timeline.tracks[0];
  if (!main.hidden) {
    const showing = main.items.filter((i) => i.start <= t && t < itemEnd(i)) as VideoItem[];
    const incoming = showing.length > 1 ? showing[showing.length - 1] : null;
    for (const item of showing) {
      const layer = videoLayer(timeline, item, t, sizeOf, true, W, H);
      if (!layer) continue;
      if (incoming?.transition_in && item !== incoming) {
        layers.push(...transition(layer, null, incoming.transition_in.kind, progressOf(incoming, t), W, H));
      } else if (incoming?.transition_in && item === incoming) {
        layers.push(...transition(null, layer, incoming.transition_in.kind, progressOf(incoming, t), W, H));
      } else layers.push(layer);
    }
  }
  for (const track of timeline.tracks.slice(1)) {
    if (track.hidden) continue;
    for (const item of track.items) {
      if (!(item.start <= t && t < itemEnd(item))) continue;
      if (item.type === "video") {
        const layer = videoLayer(timeline, item, t, sizeOf, false, W, H);
        if (layer) layers.push(layer);
      } else if (item.type === "sticker") {
        const size = sizeOf(item.id);
        if (!size) continue;
        const p = placementAt(item.placement, item.keyframes, t - item.start);
        const width = W * p.scale;
        layers.push({
          itemId: item.id,
          cx: p.x * W,
          cy: p.y * H,
          width,
          height: (width * size.height) / size.width,
          rotation: p.rotation,
          opacity: p.opacity,
          quads: [{ dst: [0, 0, 1, 1], uv: [0, 0, 1, 1] }],
          look: null,
          mask: null,
          source: null,
        });
      }
    }
  }
  return layers;
}

function progressOf(item: VideoItem, t: number): number {
  const d = item.transition_in?.duration ?? 0;
  return d > 0 ? Math.min(Math.max((t - item.start) / d, 0), 1) : 1;
}

/** Overlay (picture-in-picture) items keep crop, zooms and tracking only. */
function plain(framing: Framing): Framing {
  return { ...framing, split_screen: false, facecam: null };
}

export function videoLayer(
  timeline: Timeline,
  item: VideoItem,
  t: number,
  sizeOf: SizeOf,
  isMain: boolean,
  W: number,
  H: number,
): Layer | null {
  const size = sizeOf(item.id);
  const offset = t - item.start;
  const source = sourceAt(item, offset);
  const p = placementAt(item.placement, item.keyframes, offset);
  const layer: Layer = {
    itemId: item.id,
    cx: p.x * W,
    cy: p.y * H,
    width: W * p.scale,
    height: H * p.scale,
    rotation: p.rotation,
    opacity: p.opacity,
    quads: [],
    look: neutral(item) ? null : lookParams(item.look),
    mask: null,
    source,
  };
  if (!size) return layer;
  const framing = isMain ? item.framing : plain(item.framing);
  const { width: sw, height: sh } = size;
  // The renderer frames every item at its start (crop_at(framing, source_in)) and then
  // jumps at shot starts, which is the crop at the current source time.
  const crop = cropAt(framing, source);
  const split = framing.split_screen && !trackingOn(framing) && framing.facecam == null;
  if (split) {
    const half = Math.floor(sw / 2);
    const aspect = W / (H / 2);
    const w = cropWindow(half, sh, aspect, crop);
    layer.quads.push(
      { dst: [0, 0, 1, 0.5], uv: [w.x / sw, w.y / sh, (w.x + w.width) / sw, (w.y + w.height) / sh] },
      {
        dst: [0, 0.5, 1, 1],
        uv: [(w.x + half) / sw, w.y / sh, (w.x + half + w.width) / sw, (w.y + w.height) / sh],
      },
    );
    return layer;
  }
  const w = cropWindow(sw, sh, W / H, crop);
  const z = zoomAt(framing, source);
  const zw = w.width / z;
  const zh = w.height / z;
  const zx = w.x + (w.width - zw) / 2;
  const zy = w.y + (w.height - zh) / 2;
  layer.quads.push({ dst: [0, 0, 1, 1], uv: [zx / sw, zy / sh, (zx + zw) / sw, (zy + zh) / sh] });
  if (isMain && framing.facecam) {
    const box = pipBox(timeline.aspect);
    const f = facecamWindow(sw, sh, timeline.aspect, framing.facecam);
    layer.quads.push({
      dst: [box.x / W, box.y / H, (box.x + box.width) / W, (box.y + box.height) / H],
      uv: [f.x / sw, f.y / sh, (f.x + f.width) / sw, (f.y + f.height) / sh],
    });
  }
  return layer;
}

function neutral(item: VideoItem): boolean {
  const l = lookParams(item.look);
  return l.brightness === 0 && l.contrast === 1 && l.saturation === 1 && l.kelvin === 6500;
}

/** The outgoing (`a`) or incoming (`b`) clip during a transition at progress p (0..1),
 * as ffmpeg's xfade draws it. */
function transition(
  a: Layer | null,
  b: Layer | null,
  kind: TransitionKind,
  p: number,
  W: number,
  H: number,
): Layer[] {
  const layer = (a ?? b)!;
  switch (kind) {
    case "fade":
    case "blur":
      return [b ? { ...layer, opacity: layer.opacity * p } : layer];
    case "dissolve":
      return [b ? { ...layer, mask: { kind: "dissolve", progress: p } } : layer];
    case "wipeleft":
      return [b ? { ...layer, mask: { kind: "wipe-left", progress: p } } : layer];
    case "wiperight":
      return [b ? { ...layer, mask: { kind: "wipe-right", progress: p } } : layer];
    case "slideup":
      return [{ ...layer, cy: layer.cy + (a ? -p : 1 - p) * H }];
    case "slidedown":
      return [{ ...layer, cy: layer.cy + (a ? p : p - 1) * H }];
    case "zoomin": {
      // First half: push into the outgoing clip; second half: cross-fade to the new one.
      const back = 1 - p;
      if (a) {
        const zf = Math.max(smoothstep(0.5, 1, back), 0.02);
        return [{ ...layer, quads: layer.quads.map((q) => shrinkUv(q, zf)) }];
      }
      return [{ ...layer, opacity: layer.opacity * (1 - smoothstep(0, 0.5, back)) }];
    }
  }
  void W;
  return [layer];
}

function shrinkUv(q: Quad, factor: number): Quad {
  const [u0, v0, u1, v1] = q.uv;
  const cu = (u0 + u1) / 2;
  const cv = (v0 + v1) / 2;
  const hu = ((u1 - u0) / 2) * factor;
  const hv = ((v1 - v0) / 2) * factor;
  return { ...q, uv: [cu - hu, cv - hv, cu + hu, cv + hv] };
}

function smoothstep(e0: number, e1: number, x: number): number {
  const t = Math.min(Math.max((x - e0) / (e1 - e0), 0), 1);
  return t * t * (3 - 2 * t);
}

/** Pane corners in output pixels (for hit tests and the selection frame). */
export function corners(layer: Pick<Layer, "cx" | "cy" | "width" | "height" | "rotation">): [number, number][] {
  const r = (layer.rotation * Math.PI) / 180;
  const c = Math.cos(r);
  const s = Math.sin(r);
  return [
    [-1, -1],
    [1, -1],
    [1, 1],
    [-1, 1],
  ].map(([sx, sy]) => {
    const x = (sx * layer.width) / 2;
    const y = (sy * layer.height) / 2;
    return [layer.cx + x * c - y * s, layer.cy + x * s + y * c];
  });
}

/** Whether output point (x, y) is inside the (rotated) pane. */
export function contains(layer: Pick<Layer, "cx" | "cy" | "width" | "height" | "rotation">, x: number, y: number) {
  const r = (-layer.rotation * Math.PI) / 180;
  const dx = x - layer.cx;
  const dy = y - layer.cy;
  const lx = dx * Math.cos(r) - dy * Math.sin(r);
  const ly = dx * Math.sin(r) + dy * Math.cos(r);
  return Math.abs(lx) <= layer.width / 2 && Math.abs(ly) <= layer.height / 2;
}
