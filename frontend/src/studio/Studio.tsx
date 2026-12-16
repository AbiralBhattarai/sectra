/** The Editor tab: stage, timeline and dock, with the media drawer on the left and the
 * open tool's sheet on the right. `StudioBar` fills the top bar's middle and right. */

import { useEffect } from "react";
import { useStore } from "zustand";
import { ErrorBoundary } from "../ErrorBoundary";
import { Dock } from "./dock/Dock";
import { Icon } from "./icons";
import { closeGaps, deleteItem, setAspect, split } from "./model/ops";
import { duration } from "./model/timing";
import type { AspectRatio, VideoItem } from "./model/types";
import { MediaDrawer } from "./panels/MediaDrawer";
import { Sheet } from "./panels/Sheet";
import { Stage } from "./preview/Stage";
import { useStudio } from "./store";
import { Timeline } from "./timeline/Timeline";
import { keepMine, loadTheirs, retrySave, useProject } from "./useProject";

export function Studio({ clipId, onBrowse }: { clipId: string | null; onBrowse: () => void }) {
  const load = useProject(clipId);
  const ready = useStudio((s) => s.timeline != null && s.project?.clip_id === clipId);
  useShortcuts(ready);

  if (!clipId) {
    return (
      <div className="studio-empty">
        <Icon name="library" size={34} />
        <h2>Open a clip to edit it</h2>
        <p>Every clip Sectra finds, and every story part, opens here as a project.</p>
        <button type="button" className="pill" onClick={onBrowse}>
          Browse clips
        </button>
      </div>
    );
  }
  if (load.status === "error") {
    return (
      <div className="studio-empty">
        <Icon name="alert" size={34} />
        <h2>This project didn't open</h2>
        <p>{load.error}</p>
        <button type="button" className="pill" onClick={onBrowse}>
          All projects
        </button>
      </div>
    );
  }
  if (!ready) return <div className="studio-empty loading" aria-busy="true">Opening the project…</div>;

  return (
    <div className="studio">
      <MediaDrawer />
      <section className="studio-centre">
        <ErrorBoundary label="Preview">
          <Stage />
        </ErrorBoundary>
        <Transport />
        <Notice />
      </section>
      <Sheet />
      <div className="studio-bottom">
        <ErrorBoundary label="Timeline">
          <Timeline />
        </ErrorBoundary>
        <Dock />
      </div>
    </div>
  );
}

function Transport() {
  const playing = useStudio((s) => s.playing);
  const playhead = useStudio((s) => s.playhead);
  const timeline = useStudio((s) => s.timeline)!;
  const total = duration(timeline);
  const gaps = (timeline.tracks[0].items as VideoItem[]).some((i) => (i.gap ?? 0) > 0);
  const toggle = () => {
    const s = useStudio.getState();
    if (!s.playing && s.playhead >= total - 0.01) s.seek(0);
    s.setPlaying(!s.playing);
  };
  const fit = () => {
    const band = document.querySelector(".tl-viewport")?.clientWidth ?? 1000;
    useStudio.getState().setPxPerSecond((band * 0.45) / Math.max(total, 1));
  };
  return (
    <div className="transport">
      <span className="timecode">
        <span>{timecode(playhead)}</span>
        <span className="total"> / {timecode(total)}</span>
      </span>
      <button type="button" className="play" onClick={toggle} title={playing ? "Pause (space)" : "Play (space)"} aria-label={playing ? "Pause" : "Play"}>
        <Icon name={playing ? "pause" : "play"} size={22} />
      </button>
      <span className="transport-tools">
        {gaps && (
          <button
            type="button"
            className="icon-button"
            onClick={() => useStudio.getState().edit(closeGaps, { hold: false })}
            title="Close the gaps between clips on the main track"
            aria-label="Close the gaps between clips"
          >
            <Icon name="magnet" size={18} />
          </button>
        )}
        <button type="button" className="icon-button" onClick={fit} title="Fit the whole film in the timeline" aria-label="Fit the whole film in the timeline">
          <Icon name="fit" size={18} />
        </button>
      </span>
    </div>
  );
}

function Notice() {
  const notice = useStudio((s) => s.notice);
  useEffect(() => {
    if (!notice) return;
    const id = window.setTimeout(() => useStudio.getState().notice === notice && useStudio.getState().notify(null), 4000);
    return () => window.clearTimeout(id);
  }, [notice]);
  return notice ? (
    <div className="toast" role="status">
      {notice}
    </div>
  ) : null;
}

export function timecode(t: number): string {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${String(m).padStart(2, "0")}:${s.toFixed(2).padStart(5, "0")}`;
}

const ASPECTS: AspectRatio[] = ["9:16", "4:3", "16:9", "1:1"];

/** Title + save state (centre) and frame, undo/redo, Export (right). */
export function StudioBar({ onClose }: { onClose: () => void }) {
  const project = useStudio((s) => s.project);
  const timeline = useStudio((s) => s.timeline);
  const save = useStudio((s) => s.save);
  const message = useStudio((s) => s.saveMessage);
  const past = useStore(useStudio.temporal, (s) => s.pastStates.length);
  const future = useStore(useStudio.temporal, (s) => s.futureStates.length);
  const tool = useStudio((s) => s.tool);
  const back = (
    <button type="button" className="icon-button bar-back" onClick={onClose} title="All projects" aria-label="All projects">
      <Icon name="back" />
    </button>
  );
  if (!project || !timeline) return <div className="bar-centre">{back}</div>;
  const label = { saved: "Saved", pending: "Unsaved", saving: "Saving…", error: "Not saved", conflict: "Edited elsewhere" }[save];
  return (
    <>
      <div className="bar-centre">
        {back}
        <span className="bar-title" title={project.title}>
          {project.title}
        </span>
        <span className={`save-state ${save}`} title={message ?? undefined}>
          {label}
        </span>
        {save === "conflict" && (
          <span className="conflict">
            <button type="button" className="chip small" onClick={() => void loadTheirs()}>
              Load theirs
            </button>
            <button type="button" className="chip small" onClick={() => void keepMine()}>
              Keep mine
            </button>
          </span>
        )}
        {save === "error" && (
          <button type="button" className="chip small" onClick={() => void retrySave()} title={message ?? undefined}>
            Retry
          </button>
        )}
      </div>
      <div className="bar-right">
        <label className="aspect-pick" title="Frame shape">
          <Icon name="ratio" size={16} />
          <select value={timeline.aspect} onChange={(e) => useStudio.getState().edit((t) => setAspect(t, e.target.value as AspectRatio))}>
            {ASPECTS.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="icon-button" disabled={!past} onClick={() => useStudio.temporal.getState().undo()} title="Undo (Ctrl+Z)">
          <Icon name="undo" />
        </button>
        <button type="button" className="icon-button" disabled={!future} onClick={() => useStudio.temporal.getState().redo()} title="Redo (Ctrl+Shift+Z)">
          <Icon name="redo" />
        </button>
        <button type="button" className={`export-pill${tool === "export" ? " on" : ""}`} onClick={() => useStudio.getState().setTool(tool === "export" ? null : "export")}>
          Export
        </button>
      </div>
    </>
  );
}

function useShortcuts(active: boolean) {
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("input, textarea, select, [contenteditable]")) return;
      const s = useStudio.getState();
      const mod = e.ctrlKey || e.metaKey;
      const fps = s.timeline?.fps ?? 30;
      if (e.key === " ") {
        e.preventDefault();
        if (!s.playing && s.timeline && s.playhead >= duration(s.timeline) - 0.01) s.seek(0);
        s.setPlaying(!s.playing);
      } else if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) useStudio.temporal.getState().redo();
        else useStudio.temporal.getState().undo();
      } else if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        useStudio.temporal.getState().redo();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        s.setPlaying(false);
        const step = e.shiftKey ? 1 : 1 / fps;
        s.seek(s.playhead + (e.key === "ArrowLeft" ? -step : step));
      } else if ((e.key === "Delete" || e.key === "Backspace") && s.selected) {
        e.preventDefault();
        const id = s.selected;
        if (s.edit((t) => deleteItem(t, id))) s.select(null);
      } else if (e.key.toLowerCase() === "s" && !mod && s.selected) {
        const id = s.selected;
        s.edit((t) => split(t, id, s.playhead)[0]);
      } else if (e.key === "=" || e.key === "+") {
        s.setPxPerSecond(s.pxPerSecond * 1.25);
      } else if (e.key === "-") {
        s.setPxPerSecond(s.pxPerSecond / 1.25);
      } else if (e.key === "Escape") {
        if (s.drawer) s.setDrawer(null);
        else if (s.tool) s.setTool(null);
        else s.select(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active]);
}
