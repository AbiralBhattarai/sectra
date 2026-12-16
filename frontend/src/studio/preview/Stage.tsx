/** The stage: the framed preview on near-black, drawn by the WebGL compositor, with text,
 * captions and the narrator as DOM on top (the render burns them in last too). Click a
 * layer to select it, drag to move it, drag a corner to scale it; with the Frame tool
 * open, dragging the main clip pans its crop. */

import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { characterUrl, fetchFootage, getMediaJson, waitForJob } from "../../api/client";
import { Icon } from "../icons";
import { pageAt, paginate, captionWords } from "../model/captions";
import { blinkStarts, characterBox, characterState } from "../model/character";
import { clamp, panCrop, setCropAt } from "../model/framing";
import { placementAt } from "../model/keyframes";
import { narrationTime } from "../model/narrator";
import { setKeyframe, update } from "../model/ops";
import { textAt } from "../model/text";
import { duration, itemEnd } from "../model/timing";
import { EMOTIONS, OUTPUT_SIZES, type Item, type MouthCue, type Placement, type TextItem, type Timeline, type VideoItem, type Word } from "../model/types";
import { rewritePage } from "../model/uiOps";
import { findItem, liveEdit, useStudio } from "../store";
import { Compositor } from "./compositor";
import { MediaPool } from "./media";
import { contains, corners, sceneAt, type Layer } from "./scene";

/** The pool is shared with the timeline (missing-footage markers) through this ref. */
export const preview: { pool: MediaPool | null } = { pool: null };

export function Stage() {
  const timeline = useStudio((s) => s.timeline)!;
  const canvas = useRef<HTMLCanvasElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const slot = useRef<HTMLDivElement>(null);
  const [slotSize, setSlotSize] = useState<[number, number]>([0, 0]);
  const [error, setError] = useState<string | null>(null);
  const [, setTick] = useState(0);
  const layersRef = useRef<Layer[]>([]);
  const [W, H] = OUTPUT_SIZES[timeline.aspect];

  useEffect(() => {
    const element = slot.current!;
    const observer = new ResizeObserver(() => setSlotSize([element.clientWidth, element.clientHeight]));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  // The largest frame of the output's shape that fits the stage.
  const fit = Math.min(slotSize[0] / W, slotSize[1] / H);
  const frameSize = { width: Math.floor(W * fit), height: Math.floor(H * fit) };

  const words = useMemo(() => captionWords(timeline), [timeline]);
  const speaking = useMemo(() => speechTest(words), [words]);

  useEffect(() => {
    let compositor: Compositor;
    try {
      compositor = new Compositor(canvas.current!);
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    const pool = new MediaPool(host.current!, () => setTick((n) => n + 1));
    preview.pool = pool;
    let last = performance.now();
    let stalledFor = 0;
    let raf = 0;
    const loop = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.25);
      last = now;
      const state = useStudio.getState();
      const tl = state.timeline;
      if (tl) {
        let t = state.playhead;
        if (state.playing) {
          const clock = pool.clockTime(tl, t);
          if (clock === "stalled") {
            stalledFor += dt;
            if (stalledFor > 1.5) t += dt;
          } else {
            stalledFor = 0;
            t = clock != null && Math.abs(clock - t) < 1 ? Math.max(clock, t) : t + dt;
          }
          const end = duration(tl);
          if (t >= end) {
            t = end;
            useStudio.setState({ playing: false });
          }
          if (t !== state.playhead) useStudio.setState({ playhead: t });
        }
        pool.update(tl, t, useStudio.getState().playing, speakingRef.current);
        const [w, h] = OUTPUT_SIZES[tl.aspect];
        const layers = sceneAt(tl, t, (id) => pool.size(id));
        layersRef.current = layers;
        compositor.draw(layers, w, h, (id) => pool.drawable(id));
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      pool.dispose();
      compositor.dispose();
      preview.pool = null;
    };
  }, []);

  const speakingRef = useRef(speaking);
  speakingRef.current = speaking;

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    const box = frame.current!.getBoundingClientRect();
    const toOut = (e: { clientX: number; clientY: number }) => [((e.clientX - box.left) / box.width) * W, ((e.clientY - box.top) / box.height) * H];
    const [x, y] = toOut(event);
    const state = useStudio.getState();
    const tl = state.timeline!;
    // Top-most layer under the pointer; the main track only when nothing else is.
    const layers = layersRef.current;
    const mainIds = new Set(tl.tracks[0].items.map((i) => i.id));
    let hit = [...layers].reverse().find((l) => !mainIds.has(l.itemId) && contains(l, x, y));
    hit ??= [...layers].reverse().find((l) => mainIds.has(l.itemId) && contains(l, x, y));
    if (!hit) {
      state.select(null);
      return;
    }
    state.select(hit.itemId);
    const found = findItem(tl, hit.itemId);
    if (!found) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const item = found.item;
    const offset = state.playhead - item.start;
    const drag = liveEdit();
    const startX = x;
    const startY = y;
    if (found.track === 0 && item.type === "video" && (state.tool === "frame" || item.placement.scale === 1)) {
      // The main clip: pan its crop (always with the Frame tool, else when full-frame).
      if (state.tool !== "frame") {
        drag.cancel();
        return;
      }
      const video = item as VideoItem;
      const size = preview.pool?.size(item.id);
      if (!size) {
        drag.cancel();
        return;
      }
      const source = hit.source ?? video.source_in;
      const move = (e: PointerEvent) => {
        const [px, py] = toOut(e);
        const frameW = box.width;
        const frameH = box.height;
        const crop = panCrop(
          cropOf(video, source),
          ((px - startX) / W) * frameW,
          ((py - startY) / H) * frameH,
          frameW,
          frameH,
          size.width,
          size.height,
          W / H,
        );
        drag.update((t) => update<VideoItem>(t, item.id, { framing: setCropAt(video.framing, source, crop) }));
      };
      track(event.currentTarget, move, () => drag.commit());
      return;
    }
    const base = placementAt(item.type === "audio" ? FULL : item.placement, item.type === "audio" ? [] : item.keyframes, offset);
    const corner = cornerAt(hit, x, y, box.width / W);
    const move = (e: PointerEvent) => {
      const [px, py] = toOut(e);
      let next: Placement;
      if (corner) {
        const d0 = Math.hypot(startX - hit!.cx, startY - hit!.cy);
        const d1 = Math.hypot(px - hit!.cx, py - hit!.cy);
        next = { ...base, scale: clamp((base.scale * d1) / Math.max(d0, 1), 0.05, 4) };
      } else {
        next = { ...base, x: clamp(base.x + (px - startX) / W, -0.5, 1.5), y: clamp(base.y + (py - startY) / H, -0.5, 1.5) };
      }
      drag.update((t) => place(t, item, offset, next));
    };
    track(event.currentTarget, move, () => drag.commit());
  };

  const selected = useStudio((s) => s.selected);
  const selectedLayer = layersRef.current.find((l) => l.itemId === selected && !isMain(timeline, l.itemId));

  return (
    <div className="studio-stage">
      <div ref={slot} className="frame-slot">
        <div
          ref={frame}
          className="frame"
          style={frameSize}
          onPointerDown={onPointerDown}
        >
          <canvas ref={canvas} className="frame-canvas" />
          {/* Text is laid out at the export's own pixel size and scaled down, so lines
              break exactly where libass breaks them at any window size. */}
          <div className="overlay-layer" style={{ width: W, height: H, transform: `scale(${fit || 0})`, ["--screen-px" as string]: fit ? 1 / fit : 1 }}>
            <CharacterOverlay timeline={timeline} />
            <TextOverlay timeline={timeline} frame={frame} />
            <CaptionOverlay timeline={timeline} words={words} frame={frame} />
          </div>
          {selectedLayer && <SelectionFrame layer={selectedLayer} W={W} H={H} />}
          <FrameNotice timeline={timeline} />
          {error && <p className="frame-error">{error}</p>}
        </div>
      </div>
      <div ref={host} className="media-host" aria-hidden="true" />
    </div>
  );
}

const FULL: Placement = { x: 0.5, y: 0.5, scale: 1, rotation: 0, opacity: 1 };

const isMain = (t: Timeline, id: string) => t.tracks[0].items.some((i) => i.id === id);

function cropOf(item: VideoItem, source: number) {
  const tracking = item.framing.tracking;
  if (!tracking?.enabled || item.framing.facecam) return item.framing.crop;
  let shot = tracking.shots[0];
  for (const s of tracking.shots) if (s.start <= source) shot = s;
  return shot ? { x: shot.x, y: shot.y, scale: item.framing.crop.scale } : item.framing.crop;
}

/** Placement at the playhead: a keyframe there when the item is keyframed, else its base. */
export function place(t: Timeline, item: Item, offset: number, placement: Placement): Timeline {
  if (item.type === "audio") return t;
  if (item.keyframes.length) {
    const at = Math.round(Math.max(offset, 0) * 1000) / 1000;
    const existing = item.keyframes.find((k) => Math.abs(k.at - at) < 1e-3);
    return setKeyframe(t, item.id, { at, placement, ease: existing?.ease ?? "ease-in-out" });
  }
  return update(t, item.id, { placement } as Partial<Item>);
}

function track(target: Element, move: (e: PointerEvent) => void, done: () => void) {
  const up = () => {
    target.removeEventListener("pointermove", move as EventListener);
    target.removeEventListener("pointerup", up);
    target.removeEventListener("pointercancel", up);
    done();
  };
  target.addEventListener("pointermove", move as EventListener);
  target.addEventListener("pointerup", up);
  target.addEventListener("pointercancel", up);
}

/** Whether output point (x, y) is on one of the layer's corner handles. */
function cornerAt(layer: Layer, x: number, y: number, pxPerOut: number): boolean {
  const reach = 14 / pxPerOut;
  return corners(layer).some(([cx, cy]) => Math.hypot(cx - x, cy - y) < reach);
}

function SelectionFrame({ layer, W, H }: { layer: Layer; W: number; H: number }) {
  const points = corners(layer);
  return (
    <svg className="selection" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
      <polygon points={points.map((p) => p.join(",")).join(" ")} vectorEffect="non-scaling-stroke" />
      {points.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={Math.min(W, H) * 0.014} vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  );
}

function TextOverlay({ timeline, frame }: { timeline: Timeline; frame: React.RefObject<HTMLDivElement | null> }) {
  const playhead = useStudio((s) => s.playhead);
  const selected = useStudio((s) => s.selected);
  const texts: TextItem[] = [];
  for (const track of timeline.tracks)
    if (!track.hidden) for (const item of track.items) if (item.type === "text" && item.start <= playhead && playhead < itemEnd(item)) texts.push(item);

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>, item: TextItem) => {
    event.stopPropagation();
    const state = useStudio.getState();
    state.select(item.id);
    const box = frame.current!.getBoundingClientRect();
    const offset = state.playhead - item.start;
    const base = placementAt(item.placement, item.keyframes, offset);
    const sx = event.clientX;
    const sy = event.clientY;
    const drag = liveEdit();
    event.currentTarget.setPointerCapture(event.pointerId);
    track(
      event.currentTarget,
      (e) =>
        drag.update((t) =>
          place(t, item, offset, {
            ...base,
            x: clamp(base.x + (e.clientX - sx) / box.width, 0, 1),
            y: clamp(base.y + (e.clientY - sy) / box.height, 0, 1),
          }),
        ),
      () => drag.commit(),
    );
  };

  return (
    <>
      {texts.map((item) => {
        const state = textAt(item, playhead - item.start);
        if (!state) return null;
        return (
          <div
            key={item.id}
            className={`text-item text-${item.style}${item.id === selected ? " selected" : ""}`}
            style={{
              left: `${state.x * 100}%`,
              top: `${state.y * 100}%`,
              opacity: state.opacity,
              transform: `translate(-50%, -50%) rotate(${state.rotation}deg) scale(${state.scale})`,
            }}
            onPointerDown={(e) => onPointerDown(e, item)}
            onDoubleClick={() => useStudio.getState().setTool("edit-text")}
          >
            {item.text.slice(0, state.letters)}
            <span className="ghost">{item.text.slice(state.letters)}</span>
          </div>
        );
      })}
    </>
  );
}

/** The caption on screen: a preview only (captions are burned in when you export). Drag it
 * to place it; double-click to retype it. */
function CaptionOverlay({ timeline, words, frame }: { timeline: Timeline; words: Word[]; frame: React.RefObject<HTMLDivElement | null> }) {
  const playhead = useStudio((s) => s.playhead);
  const [editing, setEditing] = useState<{ start: number; text: string } | null>(null);
  const { style, y } = timeline.captions;
  const x = timeline.captions.x ?? 0.5;
  const pages = useMemo(() => paginate(words, style), [words, style]);
  const live = pageAt(pages, playhead);
  const page = editing ? (pages.find((p) => Math.abs(p.start - editing.start) < 1e-3) ?? live) : live;
  if (!page) return null;
  const active = page.words.reduce((last, word, index) => (playhead >= word.start ? index : last), -1);

  const onPointerDown = (event: ReactPointerEvent<HTMLElement>) => {
    if (editing || event.button !== 0) return;
    event.stopPropagation();
    const state = useStudio.getState();
    state.setPlaying(false);
    const box = frame.current!.getBoundingClientRect();
    const block = event.currentTarget.getBoundingClientRect();
    const x0 = (block.left + block.width / 2 - box.left) / box.width;
    const y0 = (block.bottom - box.top) / box.height;
    // The whole block stays in the frame (the export places it the same way).
    const half = Math.min(block.width / box.width / 2, 0.5);
    const sx = event.clientX;
    const sy = event.clientY;
    const drag = liveEdit();
    event.currentTarget.setPointerCapture(event.pointerId);
    track(
      event.currentTarget,
      (e) =>
        drag.update((t) => ({
          ...t,
          captions: {
            ...t.captions,
            x: round3(clamp(x0 + (e.clientX - sx) / box.width, half, 1 - half)),
            y: round3(clamp(y0 + (e.clientY - sy) / box.height, 0.1, 1)),
          },
        })),
      () => drag.commit(),
    );
  };

  const commit = (text: string) => {
    setEditing(null);
    const before = page.words.map((w) => w.text).join(" ");
    if (text.trim() === before) return;
    useStudio.getState().edit((t) => rewritePage(t, page.words, text));
  };

  const placed = y != null;
  return (
    <div className={`caption-layer caption-${style}${placed ? " placed" : ""}`}>
      {editing ? (
        <textarea
          className="caption-text caption-edit"
          style={placed ? { left: `${x * 100}%`, bottom: `${(1 - y) * 100}%` } : undefined}
          value={editing.text}
          autoFocus
          rows={1}
          aria-label="Caption text"
          onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => setEditing({ ...editing, text: e.target.value })}
          onBlur={(e) => commit(e.currentTarget.value)}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              e.currentTarget.blur();
            } else if (e.key === "Escape") setEditing(null);
          }}
        />
      ) : (
        <span
          className="caption-text"
          style={placed ? { left: `${x * 100}%`, bottom: `${(1 - y) * 100}%` } : undefined}
          title="Drag to move · double-click to edit"
          onPointerDown={onPointerDown}
          onDoubleClick={(e) => {
            e.stopPropagation();
            useStudio.getState().setPlaying(false);
            setEditing({ start: page.start, text: page.words.map((w) => w.text).join(" ") });
          }}
        >
          {page.words.map((word, index) => (
            <span key={index} className={index === active ? "active" : undefined}>
              {word.text}{" "}
            </span>
          ))}
        </span>
      )}
    </div>
  );
}

const round3 = (v: number) => Math.round(v * 1000) / 1000;

const MOUTHS = ["A", "B", "C", "D", "E", "F", "G", "H", "X"];
const lipsync = new Map<string, Promise<MouthCue[]>>();

function CharacterOverlay({ timeline }: { timeline: Timeline }) {
  const playhead = useStudio((s) => s.playhead);
  const track = timeline.character;
  const videoId = (timeline.tracks[0].items[0] as VideoItem | undefined)?.asset.video_id ?? null;
  const [cues, setCues] = useState<MouthCue[]>([]);
  useEffect(() => {
    if (!track || !videoId) return;
    let cancelled = false;
    if (!lipsync.has(videoId))
      lipsync.set(
        videoId,
        getMediaJson<{ cues: MouthCue[] }>(videoId, "lipsync.json")
          .then((r) => r.cues)
          .catch(() => []),
      );
    void lipsync.get(videoId)!.then((c) => !cancelled && setCues(c));
    return () => {
      cancelled = true;
    };
  }, [videoId, track != null]); // eslint-disable-line react-hooks/exhaustive-deps
  const blinks = useMemo(() => blinkStarts(duration(timeline) * 4 + 60), [timeline]);
  if (!track || !track.enabled) return null;
  const [W, H] = OUTPUT_SIZES[timeline.aspect];
  const [x, y, width, height] = characterBox(timeline.aspect, track);
  const state = characterState(cues, track.moods, blinks, narrationTime(timeline, playhead));
  const layer = (path: string) => characterUrl(track.name, path);
  return (
    <div
      className="character"
      style={{ left: `${(x / W) * 100}%`, top: `${(y / H) * 100}%`, width: `${(width / W) * 100}%`, height: `${(height / H) * 100}%` }}
    >
      <div className="character-body" style={{ transform: `translateY(${state.bob * 100}%)` }}>
        {EMOTIONS.map((e) => (
          <img key={e} src={layer(`base/${e}.svg`)} alt="" draggable={false} style={{ visibility: e === state.expression ? "visible" : "hidden" }} />
        ))}
        {MOUTHS.map((m) => (
          <img key={m} src={layer(`mouth/${m}.svg`)} alt="" draggable={false} style={{ visibility: m === state.mouth ? "visible" : "hidden" }} />
        ))}
        <img src={layer("blink.svg")} alt="" draggable={false} style={{ visibility: state.blink ? "visible" : "hidden" }} />
      </div>
    </div>
  );
}

/** Empty project, or footage that isn't downloaded at the playhead. */
function FrameNotice({ timeline }: { timeline: Timeline }) {
  const playhead = useStudio((s) => s.playhead);
  const [fetching, setFetching] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  if (!timeline.tracks.some((t) => t.items.length)) {
    return (
      <div className="frame-notice">
        <p>This project is empty.</p>
        <button type="button" className="pill" onClick={() => useStudio.getState().setDrawer("add")}>
          <Icon name="plus" size={16} /> Add footage
        </button>
      </div>
    );
  }
  const problem = preview.pool?.problemAt(timeline, playhead);
  if (!problem) return null;
  const found = findItem(timeline, problem.itemId);
  const item = found?.item;
  const videoId = item?.type === "video" ? item.asset.video_id : null;
  const download = async () => {
    if (!item || item.type !== "video" || !videoId) return;
    setFetching("Queued…");
    setFailed(null);
    try {
      const job = await fetchFootage(videoId, Math.max(item.source_in - 20, 0), item.source_out + 20);
      await waitForJob(job.id, (p) => setFetching(`Downloading… ${Math.round(p * 100)}%`));
      preview.pool?.retry();
    } catch (e) {
      setFailed((e as Error).message);
    } finally {
      setFetching(null);
    }
  };
  return (
    <div className="frame-notice hatched" onPointerDown={(e) => e.stopPropagation()}>
      <Icon name="alert" size={22} />
      <p>{problem.missing && videoId ? "This stretch of the source isn't downloaded yet." : problem.error}</p>
      {problem.missing && videoId && (
        <button type="button" className="pill" disabled={fetching != null} onClick={download}>
          <Icon name="download" size={16} /> {fetching ?? "Download it"}
        </button>
      )}
      {failed && <p className="notice-error">{failed}</p>}
    </div>
  );
}

/** Whether someone is speaking at project time t (caption words, ±0.15 s). */
function speechTest(words: Word[]): (t: number) => boolean {
  return (t) => {
    let lo = 0;
    let hi = words.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const w = words[mid];
      if (t < w.start - 0.15) hi = mid - 1;
      else if (t > w.end + 0.15) lo = mid + 1;
      else return true;
    }
    return false;
  };
}
