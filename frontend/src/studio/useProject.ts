/** Loads a clip's project into the Studio and keeps it saved: 700 ms after the last edit
 * (never mid-drag) the timeline is PUT with the version it was based on. A 409 means
 * someone else saved first (an agent over MCP): the edit stays local and the top bar
 * offers to load theirs or keep yours. While nothing is unsaved the project is polled,
 * so an agent's edits appear live. */

import { useCallback, useEffect, useRef, useState } from "react";
import { getProject, HttpError, saveProject } from "../api/client";
import type { Project } from "../api/types";
import type { Timeline } from "./model/types";
import { useStudio } from "./store";

const SAVE_DELAY = 700;
const POLL_MS = 3000;

export type LoadState = { status: "loading" } | { status: "ready" } | { status: "error"; error: string };

/** The timeline last confirmed by the server (to tell unsaved edits from saved ones). */
let saved: Timeline | null = null;
let saving: Promise<void> | null = null;

export function useProject(clipId: string | null) {
  const [load, setLoad] = useState<LoadState>({ status: "loading" });
  const timer = useRef<number | null>(null);

  useEffect(() => {
    if (!clipId) return;
    let cancelled = false;
    setLoad({ status: "loading" });
    getProject(clipId)
      .then((project) => {
        if (cancelled) return;
        saved = project.timeline;
        useStudio.getState().open(project);
        setLoad({ status: "ready" });
      })
      .catch((e: Error) => !cancelled && setLoad({ status: "error", error: e.message }));
    return () => {
      cancelled = true;
      void flush();
    };
  }, [clipId]);

  // Autosave.
  useEffect(() => {
    return useStudio.subscribe((state, previous) => {
      if (!state.project || state.project.clip_id !== clipId) return;
      const changed = state.timeline !== previous.timeline || state.dragging !== previous.dragging;
      if (!changed || state.dragging || state.timeline === saved || state.save === "conflict") return;
      if (state.save !== "pending" && state.save !== "saving") state.setSave("pending");
      if (timer.current) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), SAVE_DELAY);
    });
  }, [clipId]);

  // Live updates from other editors.
  useEffect(() => {
    if (!clipId) return;
    const id = window.setInterval(async () => {
      const state = useStudio.getState();
      if (document.hidden || !state.project || state.save !== "saved" || state.dragging || saving) return;
      if (state.timeline !== saved) return;
      try {
        const project = await getProject(clipId);
        const now = useStudio.getState();
        if (project.version > (now.project?.version ?? 0) && now.timeline === saved && now.save === "saved") {
          saved = project.timeline;
          now.replace(project);
          now.notify("Updated by another editor");
          window.setTimeout(() => useStudio.getState().notice === "Updated by another editor" && useStudio.getState().notify(null), 2500);
        }
      } catch {
        // offline for a moment: the next poll tries again
      }
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, [clipId]);

  // Don't lose an edit to a closed tab.
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      const s = useStudio.getState();
      if (s.timeline !== saved && s.project) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  return load;
}

/** Save now (if there's anything to save); resolves when done. */
export async function flush(): Promise<void> {
  while (saving) await saving;
  const state = useStudio.getState();
  const { project, timeline } = state;
  if (!project || !timeline || timeline === saved || state.save === "conflict") return;
  state.setSave("saving");
  saving = (async () => {
    try {
      const result = await saveProject(project.clip_id, timeline, project.version);
      saved = timeline;
      const now = useStudio.getState();
      if (now.project?.clip_id !== result.clip_id) return;
      useStudio.setState({ project: { ...now.project, version: result.version, can_undo: result.can_undo, can_redo: result.can_redo } });
      now.setSave(now.timeline === timeline ? "saved" : "pending");
    } catch (e) {
      const conflict = e instanceof HttpError && e.status === 409;
      useStudio.getState().setSave(conflict ? "conflict" : "error", conflict ? "Edited elsewhere (an agent or another tab)" : (e as Error).message);
    } finally {
      saving = null;
    }
  })();
  await saving;
  const after = useStudio.getState();
  if (after.save === "pending" && !after.dragging) await flush();
}

/** Conflict: drop local edits and show the saved project. */
export async function loadTheirs() {
  const project = useStudio.getState().project;
  if (!project) return;
  const fresh = await getProject(project.clip_id);
  saved = fresh.timeline;
  useStudio.getState().replace(fresh);
}

/** Conflict: save local edits over theirs. */
export async function keepMine() {
  const state = useStudio.getState();
  if (!state.project) return;
  const fresh: Project = await getProject(state.project.clip_id);
  useStudio.setState({ project: { ...state.project, version: fresh.version }, save: "pending", saveMessage: null });
  await flush();
}

/** Retry after a save error. */
export const retrySave = () => {
  useStudio.getState().setSave("pending");
  return flush();
};

export function useSaved() {
  return useCallback(() => useStudio.getState().timeline === saved, []);
}
