import { useEffect } from "react";
import { updateClip } from "../api/client";
import type { Edl } from "./types";
import { useEditor } from "./store";

const DEBOUNCE_MS = 800;

/** Retries the last save that failed (the toolbar's "Retry"). */
let retryLastSave: (() => void) | null = null;
export const retrySave = () => retryLastSave?.();

/** Saves the edit shortly after it stops changing. Saves run one at a time; a change
 * made while one is in flight is saved right after it. Switching clips flushes. */
export function useAutosave(): void {
  useEffect(() => {
    let pending: { clipId: string; edl: Edl } | null = null;
    let failed: { clipId: string; edl: Edl } | null = null;
    let timer: number | undefined;
    let saving = false;

    const flush = async () => {
      window.clearTimeout(timer);
      if (saving || !pending) return;
      const { clipId, edl } = pending;
      pending = null;
      saving = true;
      const isCurrent = () => useEditor.getState().clip?.id === clipId;
      if (isCurrent()) useEditor.getState().setSaveState("saving");
      try {
        const saved = await updateClip(clipId, edl);
        failed = null;
        if (isCurrent() && !pending) useEditor.getState().setSaved(saved);
      } catch (e) {
        failed = { clipId, edl };
        if (isCurrent()) useEditor.getState().setSaveState("error", (e as Error).message);
      } finally {
        saving = false;
        if (pending) void flush();
      }
    };

    retryLastSave = () => {
      if (!failed || pending) return;
      pending = failed;
      void flush();
    };

    const unsubscribe = useEditor.subscribe((state, previous) => {
      // Opening a clip (or leaving one) replaces the edit without changing it: nothing to
      // save. Leaving one flushes its pending change right away instead of waiting.
      if (previous.clip?.id !== state.clip?.id) {
        if (previous.clip) void flush();
        return;
      }
      if (!state.clip || !state.edl || state.edl === previous.edl) return;
      pending = { clipId: state.clip.id, edl: state.edl };
      state.setSaveState("pending");
      window.clearTimeout(timer);
      timer = window.setTimeout(() => void flush(), DEBOUNCE_MS);
    });

    const warn = (event: BeforeUnloadEvent) => {
      if (pending || saving) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      unsubscribe();
      retryLastSave = null;
      window.removeEventListener("beforeunload", warn);
      void flush();
    };
  }, []);
}
