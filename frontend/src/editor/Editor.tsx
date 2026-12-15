import { useEffect, useState } from "react";
import { useStore } from "zustand";
import type { Video } from "../api/types";
import { Icon, Spinner } from "../Icon";
import { Progress } from "../status";
import { DEFAULT_FACECAM } from "./crop";
import { deleteRange, outputDuration, splitAt } from "./edlOps";
import { loadClip, type LoadStep } from "./loadClip";
import { clock, Preview } from "./Preview";
import { SidePanel } from "./SidePanel";
import { redo, undo, useEditor } from "./store";
import type { AspectRatio, Edl } from "./types";
import { retrySave, useAutosave } from "./useAutosave";
import { useFaceTracking, withoutTracking } from "./useFaceTracking";

interface Props {
  clipId: string;
  video: Video;
}

const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl+";

export function Editor({ clipId, video }: Props) {
  const clip = useEditor((s) => s.clip);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Set<LoadStep>>(new Set());
  const [attempt, setAttempt] = useState(0);
  useAutosave();

  useEffect(() => {
    let cancelled = false;
    setError(null);
    setDone(new Set());
    loadClip(clipId, video, (step) => !cancelled && setDone((current) => new Set(current).add(step)))
      .then(({ clip, assets }) => !cancelled && useEditor.getState().open(clip, video, assets))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
      useEditor.getState().close();
    };
  }, [clipId, attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  useShortcuts();

  if (error) {
    return (
      <div className="editor-empty">
        <div className="empty-copy">
          <h2>This clip didn't open</h2>
          <p className="task-error">{error}</p>
          <p>Check that the API is running, then try again.</p>
          <div>
            <button type="button" className="primary" onClick={() => setAttempt((n) => n + 1)}>
              <Icon name="refresh" size={14} /> Try again
            </button>
          </div>
        </div>
      </div>
    );
  }
  if (!clip || clip.id !== clipId) return <EditorLoading done={done} />;
  return (
    <>
      <EditorHead />
      <Toolbar />
      <div className="editor-body">
        <Preview />
        <SidePanel />
      </div>
    </>
  );
}

/** While a clip opens: the editor's outline, and which parts are still on their way. */
function EditorLoading({ done }: { done: Set<LoadStep> }) {
  const steps: [LoadStep, string][] = [
    ["edit", "The clip's edit"],
    ["media", "Transcript, speech map and waveform"],
  ];
  return (
    <div className="editor-loading" aria-busy="true">
      <div className="editor-head">
        <div className="skeleton" style={{ width: 260, height: 18 }} />
      </div>
      <div className="editor-body">
        <div className="preview-column">
          <div className="preview-area">
            <div className="loading-steps" role="status" aria-live="polite">
              <Progress value={done.size / steps.length || null} />
              <ul>
                {steps.map(([step, label]) => (
                  <li key={step} className={done.has(step) ? "done" : undefined}>
                    {done.has(step) ? <Icon name="check" size={14} className="tone-ok" /> : <Spinner />}
                    {label}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
        <div className="side-panel skeleton-side">
          <div className="skeleton" style={{ height: 30 }} />
          <div className="skeleton" style={{ height: 14, width: "70%" }} />
          <div className="skeleton" style={{ height: 14, width: "85%" }} />
          <div className="skeleton" style={{ height: 14, width: "60%" }} />
        </div>
      </div>
    </div>
  );
}

function EditorHead() {
  const clip = useEditor((s) => s.clip)!;
  const total = useEditor((s) => outputDuration(s.edl!.ranges));
  return (
    <header className="editor-head">
      <div className="editor-title">
        <h1 title={clip.reason || clip.title}>{clip.title}</h1>
        <span className="num">{clock(total)}</span>
      </div>
      <SaveState />
    </header>
  );
}

/** Autosave, said plainly: saved / unsaved / saving / failed (with why, and Retry). */
function SaveState() {
  const saveState = useEditor((s) => s.saveState);
  const saveError = useEditor((s) => s.saveError);
  return (
    <span className={`save-state ${saveState}`} role="status" aria-live="polite">
      {saveState === "saved" && (
        <>
          <Icon name="check" size={13} /> Saved
        </>
      )}
      {saveState === "pending" && (
        <>
          <span className="dot" /> Unsaved changes
        </>
      )}
      {saveState === "saving" && (
        <>
          <Spinner size={12} /> Saving…
        </>
      )}
      {saveState === "error" && (
        <>
          <Icon name="alert" size={13} />
          <span className="save-error" title={saveError ?? undefined}>
            Not saved{saveError ? `: ${saveError}` : ""}
          </span>
          <button type="button" className="small" onClick={retrySave}>
            Retry
          </button>
        </>
      )}
    </span>
  );
}

type Layout = "standard" | "split" | "streamer";

function Toolbar() {
  const edl = useEditor((s) => s.edl)!;
  const selectedRange = useEditor((s) => s.selectedRange);
  const canUndo = useStore(useEditor.temporal, (s) => s.pastStates.length > 0);
  const canRedo = useStore(useEditor.temporal, (s) => s.futureStates.length > 0);
  const { edit } = useEditor.getState();
  const faces = useFaceTracking();
  // Stories (a narrator over built footage) have no use for the clipper's framing modes.
  const story = edl.character != null;
  const layout: Layout = edl.facecam ? "streamer" : edl.split_screen && !faces.checked ? "split" : "standard";

  const setLayout = (next: Layout) => {
    if (next !== "standard") faces.stop();
    edit((e): Edl => {
      if (next === "split") return { ...withoutTracking(e), split_screen: true, facecam: null };
      if (next === "streamer")
        return { ...withoutTracking(e), split_screen: false, facecam: e.facecam ?? DEFAULT_FACECAM };
      return { ...e, split_screen: false, facecam: null };
    });
  };

  return (
    <div className="toolbar" role="toolbar" aria-label="Edit">
      <div className="segmented" role="group" aria-label="Aspect ratio">
        {(["9:16", "1:1", "16:9"] as AspectRatio[]).map((aspect) => (
          <button
            key={aspect}
            type="button"
            aria-pressed={edl.aspect === aspect}
            onClick={() => edit((e) => ({ ...e, aspect }))}
          >
            {aspect}
          </button>
        ))}
      </div>
      {!story && (
        <>
          <div className="segmented" role="group" aria-label="Layout">
            <button
              type="button"
              aria-pressed={layout === "standard"}
              onClick={() => setLayout("standard")}
              title="One window of the video"
            >
              <Icon name="frameStandard" size={14} /> Single
            </button>
            <button
              type="button"
              aria-pressed={layout === "split"}
              onClick={() => setLayout("split")}
              title="Split screen: the left half of the video stacked over the right half (two-person calls, OmeTV)"
            >
              <Icon name="frameSplit" size={14} /> Split
            </button>
            <button
              type="button"
              aria-pressed={layout === "streamer"}
              onClick={() => setLayout("streamer")}
              title="Streamer: gameplay fills the frame, with the face cam in a box (drag the box's picture onto the face)"
            >
              <Icon name="frameStreamer" size={14} /> Streamer
            </button>
          </div>
          <FaceTrackingToggle faces={faces} />
        </>
      )}
      <span className="spacer" />
      <div className="tool-group">
        <button type="button" className="ghost" onClick={splitAtPlayhead} title="Cut at the playhead (S)">
          <Icon name="split" size={14} /> Cut
        </button>
        <button
          type="button"
          className="ghost"
          onClick={deleteSelected}
          disabled={selectedRange == null || edl.ranges.length < 2}
          title={selectedRange == null ? "Select a kept range on the timeline to remove it" : "Remove the selected range (Delete)"}
        >
          <Icon name="trash" size={14} /> Remove
        </button>
      </div>
      <span className="tool-divider" />
      <div className="tool-group">
        <button type="button" className="icon-button" onClick={undo} disabled={!canUndo} aria-label="Undo" title={`Undo (${MOD}Z)`}>
          <Icon name="undo" />
        </button>
        <button
          type="button"
          className="icon-button"
          onClick={redo}
          disabled={!canRedo}
          aria-label="Redo"
          title={`Redo (${MOD}Shift+Z)`}
        >
          <Icon name="redo" />
        </button>
      </div>
    </div>
  );
}

/** Face tracking, with its job's progress right beside it. */
function FaceTrackingToggle({ faces }: { faces: ReturnType<typeof useFaceTracking> }) {
  const state = faces.state;
  return (
    <>
      <button
        type="button"
        className="toggle"
        aria-pressed={faces.checked}
        onClick={() => faces.toggle(!faces.checked)}
        title="Follow whoever is speaking: the crop cuts between faces (drag the preview to reframe a shot)"
      >
        <Icon name="face" size={14} /> Face tracking
      </button>
      {state?.status === "tracking" && (
        <span className="tracking-status" role="status" aria-live="polite">
          {state.queued ? (
            <>
              <Icon name="clock" size={13} /> Waiting for the worker
            </>
          ) : (
            <>
              <Spinner size={12} /> Tracking <span className="num">{Math.round(state.progress * 100)}%</span>
              <Progress value={state.progress > 0 ? state.progress : null} />
            </>
          )}
        </span>
      )}
      {state?.status === "failed" && (
        <span className="tracking-status failed" role="alert" title={state.error}>
          <Icon name="alert" size={13} /> Tracking failed
          <button type="button" className="small" onClick={faces.retry}>
            Retry
          </button>
        </span>
      )}
    </>
  );
}

function splitAtPlayhead() {
  const { edit, playhead } = useEditor.getState();
  edit((e) => splitAt(e, playhead));
}

function deleteSelected() {
  const { edit, selectedRange, selectRange } = useEditor.getState();
  if (selectedRange == null) return;
  edit((e) => deleteRange(e, selectedRange));
  selectRange(null);
}

function useShortcuts() {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (target.closest("input, textarea, select, [contenteditable=true]")) return;
      const mod = event.metaKey || event.ctrlKey;
      if (mod && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
      } else if (mod && event.key.toLowerCase() === "y") {
        event.preventDefault();
        redo();
      } else if (event.key === " " && !target.closest("button")) {
        event.preventDefault();
        useEditor.getState().togglePlay();
      } else if (event.key.toLowerCase() === "s" && !mod) {
        splitAtPlayhead();
      } else if (event.key === "Delete" || event.key === "Backspace") {
        deleteSelected();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
