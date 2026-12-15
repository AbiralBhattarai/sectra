import { useCallback, useEffect, useState } from "react";
import { listExports, requestExport, retryJob, updateClip } from "../api/client";
import type { Export } from "../api/types";
import { useJobEvents } from "../api/useJobEvents";
import { Icon, Spinner } from "../Icon";
import { TaskStatus } from "../status";
import { useEditor } from "./store";

export function ExportPanel() {
  const clip = useEditor((s) => s.clip)!;
  const saveState = useEditor((s) => s.saveState);
  const [exports, setExports] = useState<Export[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const refresh = useCallback(
    () =>
      listExports(clip.id).then(setExports, (e: Error) => {
        setExports((current) => current ?? []);
        setError(`Couldn't load past exports: ${e.message}`);
      }),
    [clip.id],
  );
  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Live progress; refetch on completion for the download links.
  useJobEvents((event) => {
    if (event.clip_id !== clip.id) return;
    setExports((current) =>
      (current ?? []).map((e) =>
        e.id === event.job_id ? { ...e, status: event.status, progress: event.progress, error: event.error } : e,
      ),
    );
    if (event.status === "succeeded" || event.status === "failed") void refresh();
  });

  const start = async () => {
    setError(null);
    setStarting(true);
    try {
      const created = await requestExport(clip.id);
      setExports((current) => [created, ...(current ?? [])]);
    } catch (e) {
      setError(`Couldn't start the render: ${(e as Error).message}`);
    } finally {
      setStarting(false);
    }
  };

  const retry = (job: Export) =>
    retryJob(job.id).then(
      () => setExports((current) => (current ?? []).map((e) => (e.id === job.id ? { ...e, status: "queued", progress: 0, error: null } : e))),
      (e: Error) => setError(`Retry failed: ${e.message}`),
    );

  const saved = saveState === "saved";
  const busy = (exports ?? []).some((e) => e.status === "queued" || e.status === "running");
  return (
    <div className="tab-body">
      <CaptionField />
      <button type="button" className="primary wide" onClick={start} disabled={!saved || starting}>
        {starting ? <Spinner size={13} /> : <Icon name="export" size={14} />}
        {starting ? "Starting…" : busy ? "Render another copy" : "Render MP4 + subtitles"}
      </button>
      {!saved && (
        <p className="hint" role="status">
          {saveState === "error" ? "Your latest edits didn't save. Fix that first (see the top right)." : "Waiting for your latest edits to save…"}
        </p>
      )}
      {error && <p className="error">{error}</p>}
      {exports == null ? (
        <div className="skeleton" style={{ height: 64, borderRadius: 8 }} aria-label="Loading exports" />
      ) : exports.length === 0 ? (
        <p className="empty-state">
          <strong>Not rendered yet</strong>
          Renders the clip at 1080p with captions, text and music burned in, plus an .srt subtitle file.
        </p>
      ) : (
        <ul className="export-list">
          {exports.map((e) => (
            <li key={e.id} className="export-item">
              <div className="clip-row">
                <span className="num">
                  {new Date(e.created_at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}
                </span>
                {e.status === "succeeded" && new Date(e.created_at) < new Date(clip.updated_at) && (
                  <span className="outdated" title="You edited the clip after this render; render again to include the changes">
                    Outdated
                  </span>
                )}
              </div>
              {e.status !== "succeeded" && (
                <TaskStatus
                  status={e.status}
                  label="Rendering"
                  progress={e.progress}
                  queuedHint="The worker renders one clip at a time; this starts when the current one finishes."
                  error={e.error ?? "The render failed."}
                  onRetry={() => void retry(e)}
                />
              )}
              {e.status === "succeeded" && e.video_url && e.subtitles_url && (
                <div className="downloads">
                  <a className="button primary small" href={e.video_url} download>
                    <Icon name="download" size={13} /> MP4
                  </a>
                  <a className="button small" href={e.subtitles_url} download>
                    <Icon name="download" size={13} /> Subtitles (.srt)
                  </a>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The social caption the outbox file is named after and the poster posts. Saved on blur,
 * together with the current edit. */
function CaptionField() {
  const clip = useEditor((s) => s.clip)!;
  const [text, setText] = useState(clip.caption);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  useEffect(() => setText(clip.caption), [clip.id, clip.caption]);

  const save = async () => {
    const { edl, setSaved } = useEditor.getState();
    if (!edl || text.trim() === clip.caption) return;
    setState("saving");
    try {
      setSaved(await updateClip(clip.id, edl, text));
      setState("saved");
    } catch {
      setState("error");
    }
  };

  return (
    <label className="caption-field field">
      <span className="field-row">
        Post caption
        <span className={state === "error" ? "error" : "num"} role="status" aria-live="polite">
          {state === "saving" ? "saving…" : state === "error" ? "couldn't save, click away to retry" : state === "saved" ? "saved" : `${text.length}/2200`}
        </span>
      </span>
      <textarea
        rows={3}
        value={text}
        maxLength={2200}
        placeholder="Hook line + #hashtags, used when posting"
        onChange={(event) => {
          setText(event.target.value);
          setState("idle");
        }}
        onBlur={() => void save()}
      />
    </label>
  );
}
