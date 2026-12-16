/** Panels for the selected clip: speed, volume, transition, filters, adjust, frame,
 * zoom and animation (keyframes). Each shows its change in the preview while you drag. */

import { useState } from "react";
import { autoZoom, getTracking, requestTracking, waitForJob } from "../../api/client";
import { Icon } from "../icons";
import { addZoom, DEFAULT_FACECAM, updateZoom } from "../model/framing";
import { placementAt } from "../model/keyframes";
import { PRESETS } from "../model/looks";
import { OpError, removeKeyframe, setAspect, setKeyframe, setSpeed, setTransition, update } from "../model/ops";
import { itemEnd, sourceAt } from "../model/timing";
import {
  FULL_FRAME,
  MAX_RATE,
  MIN_RATE,
  TRANSITIONS,
  type AspectRatio,
  type Ease,
  type Item,
  type LookPreset,
  type Placement,
  type TextAnimation,
  type TextItem,
  type Timeline,
  type TransitionKind,
  type VideoItem,
} from "../model/types";
import { RAMPS, rampSteps } from "../model/uiOps";
import { place } from "../preview/Stage";
import { findItem, useSelection, useStudio } from "../store";
import { flush } from "../useProject";
import { Section, Segmented, Slider, pct, secs, signed } from "./controls";

const upd = <T extends Item>(id: string, fields: Partial<T>) => (t: Timeline) => update<T>(t, id, fields);
const cur = <T extends Item>(t: Timeline, id: string) => findItem(t, id)!.item as T;

export function SpeedPanel() {
  const sel = useSelection();
  if (sel?.item.type !== "video") return <Empty what="a clip" />;
  const item = sel.item;
  const constant = item.speed.length === 1 ? item.speed[0].rate : null;
  const span = item.source_out - item.source_in;
  const edit = useStudio.getState().edit;
  return (
    <>
      <Section title="Constant">
        <div className="chips">
          {[0.25, 0.5, 1, 1.5, 2, 3, 4].map((r) => (
            <button key={r} type="button" className={`chip${constant === r ? " on" : ""}`} onClick={() => edit((t) => setSpeed(t, item.id, [{ at: 0, rate: r }]))}>
              {r}×
            </button>
          ))}
        </div>
        <Slider
          label="Speed"
          value={constant ?? 1}
          min={MIN_RATE}
          max={MAX_RATE}
          step={0.05}
          format={(v) => `${v.toFixed(2)}×`}
          reset={1}
          apply={(t, v) => setSpeed(t, item.id, [{ at: 0, rate: v }])}
        />
      </Section>
      <Section title="Ramps">
        <div className="chips">
          {Object.entries(RAMPS).map(([id, ramp]) => (
            <button key={id} type="button" className="chip" onClick={() => edit((t) => setSpeed(t, item.id, rampSteps(id, span)))}>
              <RampGlyph shape={ramp.shape} /> {ramp.label}
            </button>
          ))}
        </div>
        {item.speed.length > 1 && <p className="hint">A ramp plays {item.speed.length} speeds. Pick a constant speed to remove it.</p>}
      </Section>
    </>
  );
}

function RampGlyph({ shape }: { shape: [number, number][] }) {
  const points = shape.flatMap(([at, rate], i) => {
    const next = shape[i + 1]?.[0] ?? 1;
    const y = 14 - (Math.log2(rate) + 2) * 3;
    return [`${at * 24},${y}`, `${next * 24},${y}`];
  });
  return (
    <svg width="24" height="14" viewBox="0 0 24 14" aria-hidden="true">
      <polyline points={points.join(" ")} fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" />
    </svg>
  );
}

export function VolumePanel() {
  const sel = useSelection();
  const item = sel?.item;
  if (!item || (item.type !== "video" && item.type !== "audio")) return <Empty what="a clip or audio" />;
  const length = itemEnd(item) - item.start;
  return (
    <>
      <Section title="Volume">
        <Slider label="Volume" value={item.volume} min={0} max={2} format={pct} reset={1} apply={(t, v) => update(t, item.id, { volume: v })} />
        <div className="chips">
          <button type="button" className="chip" onClick={() => useStudio.getState().edit(upd(item.id, { volume: item.volume ? 0 : 1 }))}>
            <Icon name={item.volume ? "mute" : "volume"} size={16} /> {item.volume ? "Mute" : "Unmute"}
          </button>
        </div>
      </Section>
      <Section title="Fades">
        <Slider label="Fade in" value={item.fade_in} min={0} max={Math.min(5, length / 2)} step={0.1} format={secs} reset={0} apply={(t, v) => update(t, item.id, { fade_in: v })} />
        <Slider label="Fade out" value={item.fade_out} min={0} max={Math.min(5, length / 2)} step={0.1} format={secs} reset={0} apply={(t, v) => update(t, item.id, { fade_out: v })} />
      </Section>
      {item.type === "audio" && (
        <Section title="Behaviour">
          <label className="toggle">
            <input type="checkbox" checked={item.duck} onChange={(e) => useStudio.getState().edit(upd(item.id, { duck: e.target.checked }))} />
            Lower under speech
          </label>
          <label className="toggle">
            <input type="checkbox" checked={item.loop} onChange={(e) => useStudio.getState().edit(upd(item.id, { loop: e.target.checked }))} />
            Loop to fill its length
          </label>
        </Section>
      )}
    </>
  );
}

export function TransitionPanel() {
  const sel = useSelection();
  if (sel?.kind !== "main" || sel.item.type !== "video") return <Empty what="a clip on the main track" />;
  const timeline = useStudio.getState().timeline!;
  const index = timeline.tracks[0].items.findIndex((i) => i.id === sel.item.id);
  if (index === 0) return <p className="sheet-empty">The first clip has nothing before it. Select a later clip to set the cut into it.</p>;
  const item = sel.item;
  const current = item.transition_in;
  const edit = useStudio.getState().edit;
  const set = (kind: TransitionKind | null) =>
    edit((t) => setTransition(t, item.id, kind ? { kind, duration: current?.duration ?? 0.5 } : null));
  const NAMES: Record<TransitionKind, string> = {
    fade: "Fade",
    dissolve: "Dissolve",
    wipeleft: "Wipe left",
    wiperight: "Wipe right",
    slideup: "Slide up",
    slidedown: "Slide down",
    zoomin: "Zoom in",
    blur: "Blur",
  };
  return (
    <>
      <Section title="Into this clip">
        <div className="chips grid">
          <button type="button" className={`chip${!current ? " on" : ""}`} onClick={() => set(null)}>
            Cut
          </button>
          {TRANSITIONS.map((k) => (
            <button key={k} type="button" className={`chip${current?.kind === k ? " on" : ""}`} onClick={() => set(k)}>
              {NAMES[k]}
            </button>
          ))}
        </div>
      </Section>
      {current && (
        <Section title="Length">
          <Slider
            label="Overlap"
            value={current.duration}
            min={0.1}
            max={2}
            step={0.05}
            format={secs}
            reset={0.5}
            apply={(t, v) => setTransition(t, item.id, { kind: current.kind, duration: v })}
          />
        </Section>
      )}
    </>
  );
}

const LOOKS: { id: LookPreset; label: string; swatch: string }[] = [
  { id: "none", label: "Original", swatch: "linear-gradient(135deg,#6d7478,#c9c3b8)" },
  { id: "warm", label: "Warm", swatch: "linear-gradient(135deg,#8a5a2b,#f0c48a)" },
  { id: "cool", label: "Cool", swatch: "linear-gradient(135deg,#2b4f6e,#a9d0ea)" },
  { id: "vivid", label: "Vivid", swatch: "linear-gradient(135deg,#b3261e,#f2c12e)" },
  { id: "mono", label: "Mono", swatch: "linear-gradient(135deg,#202020,#d8d8d8)" },
  { id: "fade", label: "Faded", swatch: "linear-gradient(135deg,#7d7b76,#d6d0c4)" },
  { id: "noir", label: "Noir", swatch: "linear-gradient(135deg,#050505,#9a9a9a)" },
  { id: "teal-orange", label: "Teal & orange", swatch: "linear-gradient(135deg,#1f6f78,#f08a3c)" },
  { id: "vintage", label: "Vintage", swatch: "linear-gradient(135deg,#6b4e2e,#e2c99a)" },
];

/** Filters and Adjust act on the selected clip, or (nothing selected) on every clip. */
function lookTargets(t: Timeline, selected: string | null): VideoItem[] {
  if (selected) {
    const found = findItem(t, selected);
    return found?.item.type === "video" ? [found.item] : [];
  }
  return t.tracks[0].items as VideoItem[];
}

function setLook(t: Timeline, selected: string | null, patch: Partial<VideoItem["look"]>): Timeline {
  let next = t;
  for (const item of lookTargets(t, selected)) next = update<VideoItem>(next, item.id, { look: { ...item.look, ...patch } });
  return next;
}

export function FiltersPanel() {
  const selected = useStudio((s) => s.selected);
  const timeline = useStudio((s) => s.timeline)!;
  const targets = lookTargets(timeline, selected);
  if (!targets.length) return <Empty what="a clip" />;
  const current = targets[0].look.preset;
  return (
    <Section title={selected ? "This clip" : "Every clip"}>
      <div className="looks">
        {LOOKS.map((l) => (
          <button
            key={l.id}
            type="button"
            className={`look${current === l.id ? " on" : ""}`}
            onClick={() => useStudio.getState().edit((t) => setLook(t, selected, { preset: l.id }))}
            title={PRESETS[l.id][4] ? "Black and white" : undefined}
          >
            <span className="look-swatch" style={{ background: l.swatch }} />
            {l.label}
          </button>
        ))}
      </div>
    </Section>
  );
}

export function AdjustPanel() {
  const selected = useStudio((s) => s.selected);
  const timeline = useStudio((s) => s.timeline)!;
  const targets = lookTargets(timeline, selected);
  if (!targets.length) return <Empty what="a clip" />;
  const look = targets[0].look;
  const slider = (label: string, key: "exposure" | "contrast" | "saturation" | "temperature") => (
    <Slider label={label} value={look[key]} min={-1} max={1} format={signed} reset={0} apply={(t, v) => setLook(t, selected, { [key]: v })} />
  );
  return (
    <Section title={selected ? "This clip" : "Every clip"}>
      {slider("Exposure", "exposure")}
      {slider("Contrast", "contrast")}
      {slider("Saturation", "saturation")}
      {slider("Temperature", "temperature")}
    </Section>
  );
}

const ASPECT_OPTIONS: { id: AspectRatio; label: string }[] = [
  { id: "9:16", label: "9:16" },
  { id: "4:3", label: "4:3" },
  { id: "16:9", label: "16:9" },
  { id: "1:1", label: "1:1" },
];

export function FramePanel() {
  const sel = useSelection();
  const timeline = useStudio((s) => s.timeline)!;
  const clipId = useStudio((s) => s.project?.clip_id);
  const [tracking, setTracking] = useState<string | null>(null);
  const edit = useStudio.getState().edit;
  const item = sel?.item.type === "video" ? sel.item : null;
  const main = sel?.kind === "main";
  const framing = item?.framing;
  const layout = framing?.facecam ? "facecam" : framing?.split_screen ? "split" : "single";

  const track = async () => {
    if (!clipId) return;
    setTracking("Saving…");
    try {
      await flush();
      const job = await requestTracking(clipId);
      if (job.status !== "succeeded") await waitForJob(job.id, (p) => setTracking(`Finding faces… ${Math.round(p * 100)}%`));
      const result = await getTracking(job.id);
      edit((t) => {
        let next = t;
        for (const it of t.tracks[0].items as VideoItem[]) {
          if (it.asset.video_id == null) continue;
          next = update<VideoItem>(next, it.id, { framing: { ...it.framing, split_screen: false, facecam: null, tracking: { ...result, enabled: true } } });
        }
        return next;
      });
      setTracking(null);
    } catch (e) {
      setTracking(`Couldn't track: ${(e as Error).message}`);
    }
  };

  return (
    <>
      <Section title="Frame">
        <Segmented label="Frame shape" value={timeline.aspect} options={ASPECT_OPTIONS} onChange={(a) => edit((t) => setAspect(t, a))} />
      </Section>
      {item && framing ? (
        <>
          <Section title="Crop">
            <p className="hint">Drag the picture to move it inside the frame.</p>
            <Slider
              label="Zoom"
              value={framing.crop.scale}
              min={1}
              max={4}
              step={0.01}
              format={(v) => `${v.toFixed(2)}×`}
              reset={1}
              apply={(t, v) => {
                const it = cur<VideoItem>(t, item.id);
                return update<VideoItem>(t, item.id, { framing: { ...it.framing, crop: { ...it.framing.crop, scale: v } } });
              }}
            />
          </Section>
          {main && (
            <Section title="Layout">
              <Segmented
                label="Layout"
                value={layout}
                options={[
                  { id: "single", label: "Single" },
                  { id: "split", label: "Split", title: "Left half over right half" },
                  { id: "facecam", label: "Facecam", title: "Gameplay with the streamer's camera in a corner" },
                ]}
                onChange={(l) =>
                  edit(upd<VideoItem>(item.id, {
                    framing: {
                      ...framing,
                      split_screen: l === "split",
                      facecam: l === "facecam" ? (framing.facecam ?? DEFAULT_FACECAM) : null,
                      tracking: l === "single" ? framing.tracking : null,
                    },
                  }))
                }
              />
              {framing.facecam && (
                <>
                  <Slider label="Camera x" value={framing.facecam.x} min={0} max={1} format={pct} apply={(t, v) => setFacecam(t, item.id, { x: v })} />
                  <Slider label="Camera y" value={framing.facecam.y} min={0} max={1} format={pct} apply={(t, v) => setFacecam(t, item.id, { y: v })} />
                  <Slider label="Camera zoom" value={framing.facecam.scale} min={1} max={8} step={0.05} format={(v) => `${v.toFixed(1)}×`} apply={(t, v) => setFacecam(t, item.id, { scale: v })} />
                </>
              )}
            </Section>
          )}
          {main && item.asset.video_id && (
            <Section title="Face tracking">
              <p className="hint">Follows whoever is speaking. Applies to every clip from a source.</p>
              <div className="chips">
                <button type="button" className="chip" disabled={tracking != null && !tracking.startsWith("Couldn")} onClick={() => void track()}>
                  <Icon name="face" size={16} /> {framing.tracking?.enabled ? "Track again" : "Track faces"}
                </button>
                {framing.tracking?.enabled && (
                  <button type="button" className="chip" onClick={() => edit(upd<VideoItem>(item.id, { framing: { ...framing, tracking: { ...framing.tracking!, enabled: false } } }))}>
                    Stop following
                  </button>
                )}
              </div>
              {tracking && <p className="hint">{tracking}</p>}
            </Section>
          )}
        </>
      ) : (
        <p className="sheet-empty">Select a clip to crop it, split it or follow faces.</p>
      )}
    </>
  );
}

function setFacecam(t: Timeline, id: string, patch: Partial<NonNullable<VideoItem["framing"]["facecam"]>>): Timeline {
  const it = cur<VideoItem>(t, id);
  return update<VideoItem>(t, id, { framing: { ...it.framing, facecam: { ...(it.framing.facecam ?? DEFAULT_FACECAM), ...patch } } });
}

export function ZoomPanel() {
  const sel = useSelection();
  const playhead = useStudio((s) => s.playhead);
  const clipId = useStudio((s) => s.project?.clip_id);
  const [busy, setBusy] = useState<string | null>(null);
  if (sel?.item.type !== "video") return <Empty what="a clip" />;
  const item = sel.item;
  const edit = useStudio.getState().edit;
  const at = sourceAt(item, Math.max(playhead - item.start, 0));
  const add = () =>
    edit((t) => {
      const it = cur<VideoItem>(t, item.id);
      const framing = addZoom(it.framing, Math.min(at, it.source_out - 0.3), it.source_out);
      if (!framing) throw new OpError("No room for a zoom at the playhead");
      return update<VideoItem>(t, item.id, { framing });
    });
  const auto = async () => {
    if (!clipId || !item.asset.video_id) return;
    setBusy("Placing zooms…");
    try {
      const zooms = await autoZoom(clipId, [{ start: item.source_in, end: item.source_out }]);
      edit(upd<VideoItem>(item.id, { framing: { ...item.framing, zooms } }));
      setBusy(null);
    } catch (e) {
      setBusy((e as Error).message);
    }
  };
  return (
    <>
      <Section title="Zoom-ins">
        <div className="chips">
          <button type="button" className="chip" onClick={add}>
            <Icon name="plus" size={16} /> At the playhead
          </button>
          {item.asset.video_id && (
            <button type="button" className="chip" disabled={busy === "Placing zooms…"} onClick={() => void auto()}>
              <Icon name="sparkle" size={16} /> Auto zoom
            </button>
          )}
          {item.framing.zooms.length > 0 && (
            <button type="button" className="chip" onClick={() => edit(upd<VideoItem>(item.id, { framing: { ...item.framing, zooms: [] } }))}>
              Clear
            </button>
          )}
        </div>
        {busy && <p className="hint">{busy}</p>}
      </Section>
      {item.framing.zooms.map((z, i) => (
        <Section key={`${z.start}-${i}`} title={`Zoom ${i + 1} · ${z.start.toFixed(1)}–${z.end.toFixed(1)} s`}>
          <Slider label="Scale" value={z.scale} min={1} max={2} step={0.01} format={(v) => `${v.toFixed(2)}×`} apply={(t, v) => setZoom(t, item.id, i, { scale: v })} />
          <Slider label="Push" value={z.ramp} min={0} max={Math.max(z.end - z.start, 0.1)} step={0.05} format={(v) => (v ? secs(v) : "Punch")} apply={(t, v) => setZoom(t, item.id, i, { ramp: v })} />
        </Section>
      ))}
    </>
  );
}

function setZoom(t: Timeline, id: string, index: number, patch: Parameters<typeof updateZoom>[2]): Timeline {
  const it = cur<VideoItem>(t, id);
  return update<VideoItem>(t, id, { framing: updateZoom(it.framing, index, patch) });
}

const EASES: { id: Ease; label: string }[] = [
  { id: "linear", label: "Linear" },
  { id: "ease-in", label: "In" },
  { id: "ease-out", label: "Out" },
  { id: "ease-in-out", label: "Smooth" },
  { id: "hold", label: "Hold" },
];

const ANIMATIONS: { id: TextAnimation; label: string }[] = [
  { id: "none", label: "None" },
  { id: "fade", label: "Fade" },
  { id: "pop", label: "Pop" },
  { id: "slide-up", label: "Slide up" },
  { id: "typewriter", label: "Typewriter" },
];

export function AnimatePanel() {
  const sel = useSelection();
  const playhead = useStudio((s) => s.playhead);
  const item = sel?.item;
  if (!item || item.type === "audio") return <Empty what="a clip, text or sticker" />;
  const offset = Math.round(Math.max(playhead - item.start, 0) * 1000) / 1000;
  const p = placementAt(item.placement, item.keyframes, offset);
  const edit = useStudio.getState().edit;
  const at = item.keyframes.find((k) => Math.abs(k.at - offset) < 1e-3);
  const field = (label: string, key: keyof Placement, min: number, max: number, format: (v: number) => string, reset: number) => (
    <Slider
      label={label}
      value={p[key]}
      min={min}
      max={max}
      format={format}
      reset={reset}
      apply={(t, v) => {
        const it = cur<Exclude<Item, { type: "audio" }>>(t, item.id);
        const base = placementAt(it.placement, it.keyframes, offset);
        return place(t, it, offset, { ...base, [key]: v });
      }}
    />
  );
  return (
    <>
      {item.type === "text" && (
        <Section title="In and out">
          <label className="field">
            <span>In</span>
            <Segmented label="Entrance" value={item.animation_in} options={ANIMATIONS} onChange={(v) => edit(upd<TextItem>(item.id, { animation_in: v }))} />
          </label>
          <label className="field">
            <span>Out</span>
            <Segmented label="Exit" value={item.animation_out} options={ANIMATIONS.filter((a) => a.id !== "typewriter")} onChange={(v) => edit(upd<TextItem>(item.id, { animation_out: v }))} />
          </label>
        </Section>
      )}
      <Section
        title={item.keyframes.length ? `Keyframes · ${item.keyframes.length}` : "Position"}
        aside={
          <button
            type="button"
            className={`chip small${at ? " on" : ""}`}
            title={at ? "Remove the keyframe at the playhead" : "Add a keyframe at the playhead"}
            onClick={() => edit((t) => (at ? removeKeyframe(t, item.id, at.at) : setKeyframe(t, item.id, { at: offset, placement: p, ease: "ease-in-out" })))}
          >
            <Icon name="keyframe" size={14} /> {at ? "Remove" : "Keyframe"}
          </button>
        }
      >
        {field("Left–right", "x", 0, 1, pct, 0.5)}
        {field("Up–down", "y", 0, 1, pct, 0.5)}
        {field("Size", "scale", 0.05, item.type === "video" && sel?.kind === "main" ? 3 : 2, pct, item.type === "sticker" ? 0.3 : 1)}
        {field("Rotation", "rotation", -180, 180, (v) => `${Math.round(v)}°`, 0)}
        {field("Opacity", "opacity", 0, 1, pct, 1)}
        {at && (
          <label className="field">
            <span>Ease to the next</span>
            <Segmented label="Ease" value={at.ease} options={EASES} onChange={(ease) => edit((t) => setKeyframe(t, item.id, { ...at, ease }))} />
          </label>
        )}
        {item.keyframes.length > 0 && (
          <div className="chips">
            {item.keyframes.map((k) => (
              <button key={k.at} type="button" className={`chip small${k === at ? " on" : ""}`} onClick={() => useStudio.getState().seek(item.start + k.at)}>
                <Icon name="keyframe" size={12} /> {k.at.toFixed(2)} s
              </button>
            ))}
            <button type="button" className="chip small" onClick={() => edit(upd(item.id, { keyframes: [], placement: item.placement ?? FULL_FRAME }))}>
              Clear all
            </button>
          </div>
        )}
      </Section>
    </>
  );
}

export function Empty({ what }: { what: string }) {
  return <p className="sheet-empty">Select {what} on the timeline first.</p>;
}
