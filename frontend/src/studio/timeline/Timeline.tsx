/** The timeline: the playhead stands still in the middle and the film moves under it.
 * Drag anywhere empty (or scroll) to scrub; ctrl/⌘ + wheel zooms. Click an item to
 * select it; drag it to move it (main-track clips reorder); drag the white handles of
 * the selected item to trim it. Edges snap to the playhead, beats and other edges. */

import { useEffect, useMemo, useRef, useState, type DragEvent as ReactDragEvent, type PointerEvent as ReactPointerEvent, type RefObject } from "react";
import { Icon } from "../icons";
import { captionWords, paginate } from "../model/captions";
import { currentMediaDrag, isMediaDrag } from "./mediaDrag";
import { find, move, placeMain, retime, trim, update, withMainStarts } from "../model/ops";
import { itemDuration, itemEnd, pieces, round, sourceAt } from "../model/timing";
import type { AudioItem, Item, Timeline as TimelineModel, Track, VideoItem } from "../model/types";
import { sourceDuration, useFootage } from "../preview/footage";
import { dropMedia, moveToLayer, setTrackFlags } from "../model/uiOps";
import { liveEdit, useStudio } from "../store";
import { gridTime, thumb, useThumbs } from "./thumbs";

const MAIN_HEIGHT = 56;
const LANE_HEIGHT = 30;
const SNAP_PX = 8;

export function Timeline() {
  const timeline = useStudio((s) => s.timeline)!;
  const playhead = useStudio((s) => s.playhead);
  const pps = useStudio((s) => s.pxPerSecond);
  const selected = useStudio((s) => s.selected);
  const viewport = useRef<HTMLDivElement>(null);
  const lanesRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const [, setTick] = useState(0);

  useEffect(() => {
    const element = viewport.current!;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const state = useStudio.getState();
      if (e.ctrlKey || e.metaKey) {
        state.setPxPerSecond(state.pxPerSecond * Math.exp(-e.deltaY * 0.0025));
      } else {
        const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        state.setPlaying(false);
        state.seek(state.playhead + delta / state.pxPerSecond);
      }
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      observer.disconnect();
      element.removeEventListener("wheel", onWheel);
    };
  }, []);

  const x = (t: number) => width / 2 + (t - playhead) * pps;
  const visible = (start: number, end: number) => x(end) > -50 && x(start) < width + 50;
  const end = timeline.tracks[0].items.length ? itemEnd(timeline.tracks[0].items[timeline.tracks[0].items.length - 1]) : 0;

  const edges = useMemo(() => {
    const result = [...timeline.beats];
    for (const track of timeline.tracks) for (const i of track.items) result.push(i.start, itemEnd(i));
    return result;
  }, [timeline]);
  const snapper = (except: string) => (t: number) => {
    const others = [playhead, ...edges];
    let best = t;
    let bestPx = SNAP_PX;
    for (const e of others) {
      const d = Math.abs(e - t) * pps;
      if (d < bestPx) {
        best = e;
        bestPx = d;
      }
    }
    void except;
    return best;
  };

  /** Drag on empty film: scrub. */
  const onBackground = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    const state = useStudio.getState();
    state.setPlaying(false);
    const startX = event.clientX;
    const startT = state.playhead;
    let moved = false;
    const target = event.currentTarget;
    target.setPointerCapture(event.pointerId);
    const onMove = (e: PointerEvent) => {
      if (Math.abs(e.clientX - startX) > 2) moved = true;
      state.seek(startT - (e.clientX - startX) / useStudio.getState().pxPerSecond);
    };
    const onUp = () => {
      target.removeEventListener("pointermove", onMove);
      target.removeEventListener("pointerup", onUp);
      if (!moved) state.select(null);
    };
    target.addEventListener("pointermove", onMove);
    target.addEventListener("pointerup", onUp);
  };

  /** Press on an item: select; drag to move it in time (anywhere free) or up and down
   * onto another layer. */
  const onItem = (event: ReactPointerEvent, track: Track, item: Item) => {
    event.stopPropagation();
    if (event.button !== 0) return;
    const state = useStudio.getState();
    state.setPlaying(false);
    state.select(item.id);
    const startX = event.clientX;
    const startY = event.clientY;
    const target = event.currentTarget as HTMLElement;
    target.setPointerCapture(event.pointerId);
    let moved = false;
    const original = useStudio.getState().timeline!;
    /** The layer under the pointer: another lane for this kind of item (video clips move
     * between the main track and video layers), or "new" below the last lane. */
    const layerAt = (clientX: number, clientY: number): string | null => {
      if (Math.abs(clientY - startY) < LANE_HEIGHT / 2) return null;
      const lanes = Array.from(lanesRef.current?.querySelectorAll<HTMLElement>("[data-track-id]") ?? []);
      const under = lanes.find((lane) => {
        const r = lane.getBoundingClientRect();
        return clientY >= r.top && clientY < r.bottom && clientX >= r.left && clientX < r.right;
      });
      const id = under?.dataset.trackId;
      if (id) return original.tracks.some((x) => x.id === id) ? id : "new";
      const bottom = Math.max(...lanes.map((lane) => lane.getBoundingClientRect().bottom));
      return clientY >= bottom ? "new" : null;
    };
    const drag = liveEdit();
    const snap = snapper(item.id);
    const length = itemDuration(item);
    const onMove = (e: PointerEvent) => {
      const dx = e.clientX - startX;
      if (Math.abs(dx) > 3 || Math.abs(e.clientY - startY) > 3) moved = true;
      if (!moved) return;
      let start = Math.max(item.start + dx / pps, 0);
      const snappedStart = snap(start);
      const snappedEnd = snap(start + length) - length;
      start = Math.max(Math.abs(snappedStart - start) <= Math.abs(snappedEnd - start) ? snappedStart : snappedEnd, 0);
      const layer = layerAt(e.clientX, e.clientY);
      drag.update((t) => {
        if (layer && layer !== track.id) return moveToLayer(t, item.id, layer, start);
        return track.kind === "main" ? placeMain(t, item.id, start) : move(t, item.id, { start });
      });
    };
    // On the window: moving to another lane re-creates the pill, which loses the capture.
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      drag.commit();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  /** Drag a trim handle of the selected item. */
  const onHandle = (event: ReactPointerEvent, item: Item, side: "in" | "out") => {
    event.stopPropagation();
    const target = event.currentTarget as HTMLElement;
    target.setPointerCapture(event.pointerId);
    useStudio.getState().setPlaying(false);
    const startX = event.clientX;
    const drag = liveEdit();
    const snap = snapper(item.id);
    const onMove = (e: PointerEvent) => {
      const dt = (e.clientX - startX) / pps;
      drag.update((t) => trimBy(t, item, side, dt, snap, () => setTick((n) => n + 1)));
    };
    const onUp = () => {
      target.removeEventListener("pointermove", onMove);
      target.removeEventListener("pointerup", onUp);
      drag.commit();
    };
    target.addEventListener("pointermove", onMove);
    target.addEventListener("pointerup", onUp);
  };

  /** Media dragged in from the drawer: where it would land, shown while hovering. */
  const [dropHint, setDropHint] = useState<{ target: string; start: number; length: number } | null>(null);
  const dropAt = (e: ReactDragEvent): { target: string; start: number } => {
    const rect = viewport.current!.getBoundingClientRect();
    const start = Math.max(snapper("")(playhead + (e.clientX - rect.left - width / 2) / pps), 0);
    const lanes = Array.from(lanesRef.current?.querySelectorAll<HTMLElement>("[data-track-id]") ?? []);
    const under = lanes.find((lane) => {
      const r = lane.getBoundingClientRect();
      return e.clientY >= r.top && e.clientY < r.bottom;
    });
    return { target: under?.dataset.trackId ?? "new", start };
  };
  const onDragOver = (e: ReactDragEvent) => {
    if (!isMediaDrag(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const drag = currentMediaDrag()!;
    const { target, start } = dropAt(e);
    if (dropHint?.target !== target || Math.abs(dropHint.start - start) > 1e-3)
      setDropHint({ target, start, length: drag.length });
  };
  const onDrop = async (e: ReactDragEvent) => {
    if (!isMediaDrag(e)) return;
    e.preventDefault();
    setDropHint(null);
    const { target, start } = dropAt(e);
    const drop = await currentMediaDrag()!.resolve();
    const s = useStudio.getState();
    s.setPlaying(false);
    let created: string | null = null;
    const ok = s.edit((t) => {
      const [next, id] = dropMedia(t, drop, start, target);
      created = id;
      return next;
    });
    if (ok) s.select(created);
  };

  const labels = useMemo(() => layerLabels(timeline), [timeline]);
  const words = useMemo(() => captionWords(timeline), [timeline]);
  const pages = useMemo(
    () => paginate(words, timeline.captions.style === "none" ? "clean" : timeline.captions.style),
    [words, timeline.captions.style],
  );

  return (
    <div className="timeline-band">
      <div
        ref={viewport}
        className={`tl-viewport${dropHint ? " is-dropping" : ""}`}
        onPointerDown={onBackground}
        onDragOver={onDragOver}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropHint(null);
        }}
        onDrop={onDrop}
      >
        <Ruler x={x} width={width} pps={pps} playhead={playhead} beats={timeline.beats} />
        <div
          ref={lanesRef}
          className="tl-lanes"
          // Lanes only scroll up and down: the film's position comes from the playhead.
          // Focusing a clip wider than the view made the browser scroll them sideways.
          onScroll={(e) => {
            if (e.currentTarget.scrollLeft) e.currentTarget.scrollLeft = 0;
          }}
        >
          <div className="tl-lane tl-main" data-track-id={timeline.tracks[0].id} style={{ height: MAIN_HEIGHT }}>
            <LaneHead track={timeline.tracks[0]} label={labels.get(timeline.tracks[0].id)!} />
            {timeline.tracks[0].items.map(
              (item) =>
                visible(item.start, itemEnd(item)) && (
                  <Clip
                    key={item.id}
                    item={item as VideoItem}
                    left={x(item.start)}
                    width={itemDuration(item) * pps}
                    selected={item.id === selected}
                    hidden={timeline.tracks[0].hidden}
                    onPointerDown={(e) => onItem(e, timeline.tracks[0], item)}
                    onHandle={(e, side) => onHandle(e, item, side)}
                  />
                ),
            )}
            {timeline.tracks[0].items.map((item, i) => {
              const t = (item as VideoItem).transition_in;
              // Only between clips that touch: a gap plays black, nothing to blend.
              if (!i || ((item as VideoItem).gap ?? 0) > 0) return null;
              return (
                <button
                  key={`tr-${item.id}`}
                  type="button"
                  className={`tl-cut${t ? " has" : ""}`}
                  style={{ left: x(item.start + (t ? t.duration / 2 : 0)) }}
                  title={t ? `Transition: ${t.kind}` : "Add a transition"}
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={() => {
                    const s = useStudio.getState();
                    s.select(item.id);
                    s.setTool("transition");
                  }}
                >
                  <Icon name="transition" size={12} />
                </button>
              );
            })}
            <button
              type="button"
              className="tl-add"
              style={{ left: Math.max(x(end) + 10, 10) }}
              title="Add footage at the end"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => useStudio.getState().setDrawer("add")}
            >
              <Icon name="plus" size={18} />
            </button>
          </div>
          {laneOrder(timeline).map((track) => (
            <div key={track.id} data-track-id={track.id} className={`tl-lane${track.hidden ? " is-hidden" : ""}${track.muted ? " is-muted" : ""}`} style={{ height: LANE_HEIGHT }}>
              <LaneHead track={track} label={labels.get(track.id)!} />
              {track.items.map(
                (item) =>
                  visible(item.start, itemEnd(item)) &&
                  (item.type === "video" ? (
                    <Clip
                      key={item.id}
                      item={item}
                      left={x(item.start)}
                      width={itemDuration(item) * pps}
                      selected={item.id === selected}
                      hidden={track.hidden}
                      height={LANE_HEIGHT}
                      onPointerDown={(e) => onItem(e, track, item)}
                      onHandle={(e, side) => onHandle(e, item, side)}
                    />
                  ) : (
                    <Pill
                      key={item.id}
                      item={item}
                      kind={track.kind}
                      left={x(item.start)}
                      width={itemDuration(item) * pps}
                      selected={item.id === selected}
                      beats={timeline.beats}
                      x={x}
                      onPointerDown={(e) => onItem(e, track, item)}
                      onHandle={(e, side) => onHandle(e, item, side)}
                    />
                  )),
              )}
            </div>
          ))}
          {timeline.captions.style !== "none" && pages.length > 0 && (
            <div className="tl-lane tl-captions" style={{ height: 22 }}>
              {pages.map(
                (page, i) =>
                  visible(page.start, page.end) && (
                    <button
                      key={i}
                      type="button"
                      className="tl-caption"
                      style={{ left: x(page.start), width: Math.max((page.end - page.start) * pps - 2, 4) }}
                      title={page.words.map((w) => w.text).join(" ")}
                      onPointerDown={(e) => e.stopPropagation()}
                      onClick={() => {
                        const s = useStudio.getState();
                        s.seek(page.start);
                        s.setTool("captions");
                      }}
                    >
                      {/* A page's words only when they fit (≈6.2 px a character at 11 px);
                          a clipped fragment like "I mu" reads worse than a bare chip. */}
                      {fits(page.words.map((w) => w.text).join(" "), (page.end - page.start) * pps - 2) &&
                        page.words.map((w) => w.text).join(" ")}
                    </button>
                  ),
              )}
            </div>
          )}
        </div>
        <div className="tl-playhead" style={{ left: width / 2 }} aria-hidden="true" />
        {dropHint && <DropGhost hint={dropHint} x={x} pps={pps} lanes={lanesRef} viewport={viewport} />}
      </div>
    </div>
  );
}

/** Lanes under the main track, grouped by kind: video layers first (right under the main
 * video), then text, stickers, and audio at the bottom. Only the display order: within a
 * kind they keep their drawing order, and drawing still follows `timeline.tracks`. */
const LANE_GROUP: Record<Track["kind"], number> = { main: 0, overlay: 1, text: 2, sticker: 3, audio: 4 };
function laneOrder(timeline: TimelineModel): Track[] {
  return timeline.tracks
    .slice(1)
    .map((track, index) => ({ track, index }))
    .sort((a, b) => LANE_GROUP[a.track.kind] - LANE_GROUP[b.track.kind] || a.index - b.index)
    .map(({ track }) => track);
}

/** Where dragged media would land: a box on the lane under the pointer, or a thin bar
 * under the last lane for a new layer. */
function DropGhost({
  hint,
  x,
  pps,
  lanes,
  viewport,
}: {
  hint: { target: string; start: number; length: number };
  x: (t: number) => number;
  pps: number;
  lanes: RefObject<HTMLDivElement | null>;
  viewport: RefObject<HTMLDivElement | null>;
}) {
  const origin = viewport.current?.getBoundingClientRect();
  const all = Array.from(lanes.current?.querySelectorAll<HTMLElement>("[data-track-id]") ?? []);
  const lane = all.find((l) => l.dataset.trackId === hint.target);
  const box = lane?.getBoundingClientRect();
  const lastBottom = Math.max(0, ...all.map((l) => l.getBoundingClientRect().bottom));
  if (!origin) return null;
  const top = box ? box.top - origin.top : lastBottom - origin.top + 4;
  const height = box ? box.height : 22;
  return (
    <div
      className={`tl-drop-ghost${box ? "" : " new-layer"}`}
      style={{ left: x(hint.start), width: Math.max(hint.length * pps, 6), top, height }}
      aria-hidden="true"
    />
  );
}

const fits = (text: string, width: number) => text.length * 6.2 + 12 <= width;

const KIND_NAMES: Record<Track["kind"], string> = { main: "Video", overlay: "Video", text: "Text", sticker: "Stickers", audio: "Audio" };

/** "Video 1" (the main track), "Video 2"…, "Audio 1"…, "Text", "Text 2"…: layers are
 * numbered per kind in drawing order, so a higher number draws on top. */
function layerLabels(timeline: TimelineModel): Map<string, string> {
  const counts: Record<string, number> = {};
  const totals: Record<string, number> = {};
  for (const t of timeline.tracks) totals[KIND_NAMES[t.kind]] = (totals[KIND_NAMES[t.kind]] ?? 0) + 1;
  const labels = new Map<string, string>();
  for (const t of timeline.tracks) {
    const name = KIND_NAMES[t.kind];
    counts[name] = (counts[name] ?? 0) + 1;
    labels.set(t.id, name === "Video" || name === "Audio" || totals[name] > 1 ? `${name} ${counts[name]}` : name);
  }
  return labels;
}

/** A layer's name with its mute (video, audio) and hide (anything drawn) switches. */
function LaneHead({ track, label }: { track: Track; label: string }) {
  const toggle = (flags: Partial<Pick<Track, "muted" | "hidden">>) => useStudio.getState().edit((t) => setTrackFlags(t, track.id, flags));
  const sound = track.kind === "main" || track.kind === "overlay" || track.kind === "audio";
  const drawn = track.kind !== "audio";
  return (
    <div className="tl-lane-head" onPointerDown={(e) => e.stopPropagation()}>
      <span className="tl-lane-name">{label}</span>
      {sound && (
        <button
          type="button"
          className={`tl-lane-toggle${track.muted ? " off" : ""}`}
          aria-pressed={track.muted}
          aria-label={track.muted ? `Unmute ${label}` : `Mute ${label}`}
          title={track.muted ? "Unmute" : "Mute"}
          onClick={() => toggle({ muted: !track.muted })}
        >
          <Icon name={track.muted ? "mute" : "volume"} size={13} />
        </button>
      )}
      {drawn && (
        <button
          type="button"
          className={`tl-lane-toggle${track.hidden ? " off" : ""}`}
          aria-pressed={track.hidden}
          aria-label={track.hidden ? `Show ${label}` : `Hide ${label}`}
          title={track.hidden ? "Show" : "Hide"}
          onClick={() => toggle({ hidden: !track.hidden })}
        >
          <Icon name={track.hidden ? "eyeOff" : "eye"} size={13} />
        </button>
      )}
    </div>
  );
}

function trimBy(
  t: TimelineModel,
  item: Item,
  side: "in" | "out",
  dt: number,
  snap: (t: number) => number,
  onDuration: () => void,
): TimelineModel {
  if (item.type === "video") {
    const parts = pieces(item);
    if (side === "in") {
      const rate = parts[0].rate;
      const next = Math.min(Math.max(item.source_in + dt * rate, 0), item.source_out - 0.1);
      const trimmed = trim(t, item.id, next, null);
      // The clip's end stays put; its start moves.
      const after = find(trimmed, item.id).item;
      const start = round(itemEnd(item) - itemDuration(after));
      return find(t, item.id).track === 0 ? withMainStarts(trimmed, new Map([[item.id, start]])) : update<VideoItem>(trimmed, item.id, { start });
    }
    const rate = parts[parts.length - 1].rate;
    const end = snap(itemEnd(item) + dt);
    let next = item.source_out + (end - itemEnd(item)) * rate;
    const limit = item.asset.video_id ? sourceDuration(item.asset.video_id, onDuration) : null;
    if (limit != null) next = Math.min(next, limit);
    return trim(t, item.id, null, Math.max(next, item.source_in + 0.1));
  }
  if (side === "in") {
    const start = Math.min(Math.max(snap(item.start + dt), 0), itemEnd(item) - 0.1);
    const shift = start - item.start;
    let next = retime(t, item.id, { start, duration: item.duration - shift });
    if (item.type === "audio") next = update<AudioItem>(next, item.id, { source_in: Math.max(item.source_in + shift, 0) });
    return next;
  }
  return retime(t, item.id, { duration: Math.max(snap(itemEnd(item) + dt) - item.start, 0.1) });
}

function Ruler({ x, width, pps, playhead, beats }: { x: (t: number) => number; width: number; pps: number; playhead: number; beats: number[] }) {
  const steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  const step = steps.find((s) => s * pps >= 70) ?? 600;
  const from = Math.max(0, Math.floor((playhead - width / 2 / pps) / step) * step);
  const to = playhead + width / 2 / pps;
  const ticks: number[] = [];
  for (let t = from; t <= to; t += step) ticks.push(Math.round(t * 1000) / 1000);
  return (
    <div className="tl-ruler">
      {ticks.map((t) => (
        <span key={t} className="tl-tick" style={{ left: x(t) }}>
          {formatRuler(t, step)}
        </span>
      ))}
      {beats.map((b, i) => {
        const px = x(b);
        return px > -4 && px < width + 4 ? <i key={i} className="tl-beat" style={{ left: px }} /> : null;
      })}
    </div>
  );
}

function formatRuler(t: number, step: number): string {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  if (step < 1) return `${m ? `${m}:` : ""}${s.toFixed(step < 0.5 ? 2 : 1).padStart(m ? 4 : 1, "0")}`;
  return `${m}:${Math.round(s).toString().padStart(2, "0")}`;
}

interface ItemProps {
  left: number;
  width: number;
  selected: boolean;
  onPointerDown: (e: ReactPointerEvent) => void;
  onHandle: (e: ReactPointerEvent, side: "in" | "out") => void;
}

function Handles({ onHandle }: Pick<ItemProps, "onHandle">) {
  return (
    <>
      <span className="tl-handle in" onPointerDown={(e) => onHandle(e, "in")} />
      <span className="tl-handle out" onPointerDown={(e) => onHandle(e, "out")} />
    </>
  );
}

/** A video clip (main track or a video layer): thumbnails edge to edge. */
function Clip({
  item,
  left,
  width,
  selected,
  hidden,
  height = MAIN_HEIGHT,
  onPointerDown,
  onHandle,
}: ItemProps & { item: VideoItem; hidden: boolean; height?: number }) {
  useThumbs();
  const footage = useFootage(item.asset, item.source_in, item.source_out);
  const tileWidth = Math.max(height * 0.62, 24);
  const count = Math.max(1, Math.ceil(width / tileWidth));
  const pps = width / Math.max(itemDuration(item), 0.001);
  const tiles = [];
  // Only the tiles on screen are asked for.
  const firstVisible = Math.max(0, Math.floor(-left / tileWidth) - 1);
  const lastVisible = Math.min(count, firstVisible + Math.ceil(window.innerWidth / tileWidth) + 3);
  for (let i = firstVisible; i < lastVisible; i++) {
    let src: string | null = null;
    if (footage?.kind === "image") src = footage.src;
    else if (footage) {
      const t = sourceAt(item, ((i + 0.5) * tileWidth) / pps) - footage.offset;
      src = thumb(footage.src, gridTime(t, tileWidth / pps));
    }
    tiles.push(
      <span key={i} className="tl-tile" style={{ left: i * tileWidth, width: tileWidth, backgroundImage: src ? `url(${src})` : undefined }} />,
    );
  }
  const rate = item.speed.length > 1 ? "ramp" : item.speed[0].rate !== 1 ? `${item.speed[0].rate}×` : null;
  return (
    <div
      className={`tl-clip${selected ? " selected" : ""}${hidden ? " is-hidden" : ""}${footage ? "" : " pending"}`}
      style={{ left, width: Math.max(width - 2, 2) }}
      onPointerDown={onPointerDown}
    >
      <div className="tl-tiles">{tiles}</div>
      {rate && <span className="tl-badge">{rate}</span>}
      {item.volume === 0 && (
        <span className="tl-badge right">
          <Icon name="mute" size={11} />
        </span>
      )}
      {selected && <Handles onHandle={onHandle} />}
    </div>
  );
}

const KIND_LABEL: Record<string, string> = { overlay: "Overlay", sticker: "Sticker" };

function Pill({ item, kind, left, width, selected, beats, x, onPointerDown, onHandle }: ItemProps & { item: Item; kind: string; beats: number[]; x: (t: number) => number }) {
  let label = KIND_LABEL[kind] ?? "";
  let colour = kind;
  if (item.type === "text") label = item.text;
  if (item.type === "audio") {
    label = item.asset.music ? item.asset.music.replace(/^[0-9a-f]{8}-/, "").replace(/\.[^.]+$/, "").replace(/[-_]/g, " ") : "Audio";
    if (voiceIds.has(item.asset.asset_id ?? "")) {
      colour = "voice";
      label = "Voiceover";
    }
  }
  const end = item.start + itemDuration(item);
  return (
    <div
      className={`tl-pill tl-${colour}${selected ? " selected" : ""}`}
      style={{ left, width: Math.max(width - 2, 4) }}
      onPointerDown={onPointerDown}
    >
      {item.type === "audio" &&
        beats.filter((b) => b > item.start && b < end).map((b, i) => <i key={i} className="tl-pill-beat" style={{ left: x(b) - left }} />)}
      <span className="tl-pill-label">{label}</span>
      {selected && <Handles onHandle={onHandle} />}
    </div>
  );
}

/** Imported audio recorded with the Voiceover tool (coloured as voice). */
export const voiceIds = new Set<string>();
