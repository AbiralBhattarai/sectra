/** The Studio's state: the project being edited, the playhead, the selection and which
 * tool is open. zundo tracks only `timeline`, and every edit goes through `edit()` (one
 * undo step) or a `liveEdit()` drag (one undo step when it ends). */

import { temporal } from "zundo";
import { create } from "zustand";
import type { Project } from "../api/types";
import { holdMain, OpError } from "./model/ops";
import { duration } from "./model/timing";
import type { Item, Timeline } from "./model/types";

export type ToolId =
  | "media"
  | "audio"
  | "text"
  | "captions"
  | "overlay"
  | "stickers"
  | "transition"
  | "filters"
  | "adjust"
  | "voiceover"
  | "templates"
  | "frame"
  | "speed"
  | "volume"
  | "animate"
  | "zoom"
  | "edit-text"
  | "beats"
  | "narrator"
  | "export";

export type SaveState = "saved" | "pending" | "saving" | "error" | "conflict";

interface StudioState {
  project: Omit<Project, "timeline"> | null;
  timeline: Timeline | null;
  playhead: number;
  playing: boolean;
  selected: string | null;
  tool: ToolId | null;
  /** The media drawer (left), and which purpose it was opened for. */
  drawer: "add" | "overlay" | "replace" | "sticker" | "audio" | null;
  /** Timeline zoom. */
  pxPerSecond: number;
  save: SaveState;
  saveMessage: string | null;
  /** A short message shown over the stage (an op refused, a job failed). */
  notice: string | null;
  /** Set while a drag edits without history (autosave waits for the end). */
  dragging: boolean;

  open: (project: Project) => void;
  close: () => void;
  /** Apply a change as one undo step. Returns false (and shows why) if an op refuses.
   * Main-track clips keep their place unless the change set their gap (`hold: false`: let them slide). */
  edit: (change: (t: Timeline) => Timeline, options?: { hold?: boolean }) => boolean;
  /** Replace the timeline from the server (an agent's edit, a reload): no undo step. */
  replace: (project: Project) => void;
  select: (id: string | null) => void;
  setTool: (tool: ToolId | null) => void;
  setDrawer: (drawer: StudioState["drawer"]) => void;
  seek: (t: number) => void;
  setPlaying: (playing: boolean) => void;
  setPxPerSecond: (pps: number) => void;
  setSave: (save: SaveState, message?: string | null) => void;
  setVersion: (version: number) => void;
  notify: (notice: string | null) => void;
}

export const useStudio = create<StudioState>()(
  temporal(
    (set, get) => ({
      project: null,
      timeline: null,
      playhead: 0,
      playing: false,
      selected: null,
      tool: null,
      drawer: null,
      pxPerSecond: 60,
      save: "saved",
      saveMessage: null,
      notice: null,
      dragging: false,

      open: (project) => {
        const { timeline, ...rest } = project;
        set({
          project: rest,
          timeline,
          playhead: 0,
          playing: false,
          selected: null,
          tool: null,
          drawer: null,
          save: "saved",
          saveMessage: null,
          notice: null,
        });
        useStudio.temporal.getState().clear();
      },
      close: () => {
        set({ project: null, timeline: null, playing: false, selected: null, tool: null, drawer: null });
        useStudio.temporal.getState().clear();
      },
      edit: (change, options) => {
        const current = get().timeline;
        if (!current) return false;
        try {
          const changed = change(current);
          // Main-track clips stay where they are unless the edit placed them.
          const next = changed !== current && options?.hold !== false ? holdMain(current, changed) : changed;
          if (next !== current) set({ timeline: next, notice: null });
          return true;
        } catch (e) {
          if (e instanceof OpError) {
            set({ notice: e.message });
            return false;
          }
          throw e;
        }
      },
      replace: (project) => {
        const { timeline, ...rest } = project;
        const temporalState = useStudio.temporal.getState();
        temporalState.pause();
        set({ project: rest, timeline, save: "saved", saveMessage: null });
        temporalState.resume();
        temporalState.clear();
        const { selected } = get();
        if (selected && !findItem(timeline, selected)) set({ selected: null });
        const end = duration(timeline);
        if (get().playhead > end) set({ playhead: end });
      },
      select: (id) => set({ selected: id }),
      setTool: (tool) => set({ tool }),
      setDrawer: (drawer) => set({ drawer }),
      seek: (t) => {
        const timeline = get().timeline;
        const end = timeline ? duration(timeline) : 0;
        set({ playhead: Math.min(Math.max(t, 0), end) });
      },
      setPlaying: (playing) => set({ playing }),
      setPxPerSecond: (pps) => set({ pxPerSecond: Math.min(Math.max(pps, 8), 600) }),
      setSave: (save, message = null) => set({ save, saveMessage: message }),
      setVersion: (version) => {
        const project = get().project;
        if (project) set({ project: { ...project, version } });
      },
      notify: (notice) => set({ notice }),
    }),
    {
      partialize: (state) => ({ timeline: state.timeline }),
      equality: (a, b) => a.timeline === b.timeline,
      limit: 200,
    },
  ),
);

/** A drag that edits continuously but lands as one undo step. */
export function liveEdit() {
  const temporalState = useStudio.temporal.getState();
  const original = useStudio.getState().timeline;
  temporalState.pause();
  useStudio.setState({ dragging: true });
  let last = original;
  return {
    update(change: (t: Timeline) => Timeline) {
      if (!original) return;
      try {
        const changed = change(original);
        last = changed !== original ? holdMain(original, changed) : changed;
        useStudio.setState({ timeline: last, notice: null });
      } catch (e) {
        if (!(e instanceof OpError)) throw e;
        useStudio.setState({ notice: e.message });
      }
    },
    commit() {
      useStudio.setState({ timeline: original, dragging: false });
      temporalState.resume();
      if (last && last !== original) useStudio.setState({ timeline: last });
    },
    cancel() {
      useStudio.setState({ timeline: original, dragging: false });
      temporalState.resume();
    },
  };
}

export function findItem(timeline: Timeline, id: string): { track: number; item: Item } | null {
  for (let t = 0; t < timeline.tracks.length; t++) {
    const item = timeline.tracks[t].items.find((i) => i.id === id);
    if (item) return { track: t, item };
  }
  return null;
}

/** The selected item and its track kind, if any. */
export function useSelection() {
  const timeline = useStudio((s) => s.timeline);
  const selected = useStudio((s) => s.selected);
  if (!timeline || !selected) return null;
  const found = findItem(timeline, selected);
  if (!found) return null;
  return { ...found, kind: timeline.tracks[found.track].kind };
}
