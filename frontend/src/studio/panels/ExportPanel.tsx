/** Export: render the project to MP4 (+ SRT), download earlier renders, and Post it —
 * rendered into the outbox, then posted by the host poster with per-platform status. */

import { useEffect, useState } from "react";
import { getClipSummary, getPostStatus, listExports, postClip, requestExport, updateClipDetails } from "../../api/client";
import type { Clip, Export, PostStatus } from "../../api/types";
import { useJobEvents } from "../../api/useJobEvents";
import { platformState } from "../../panels/useClipPosting";
import { Icon } from "../icons";
import { duration } from "../model/timing";
import { OUTPUT_SIZES } from "../model/types";
import { useStudio } from "../store";
import { flush } from "../useProject";
import { Section } from "./controls";

const PLATFORM_NAMES: Record<string, string> = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram", x: "X", facebook: "Facebook" };

export function ExportPanel() {
  const project = useStudio((s) => s.project)!;
  const timeline = useStudio((s) => s.timeline)!;
  const [exports, setExports] = useState<Export[]>([]);
  const [clip, setClip] = useState<Clip | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [post, setPost] = useState<PostStatus | null>(null);
  const [draft, setDraft] = useState<{ title?: string; caption?: string; post_caption?: string }>({});
  const [W, H] = OUTPUT_SIZES[timeline.aspect];

  const refresh = () => listExports(project.clip_id).then(setExports, (e: Error) => setError(e.message));
  useEffect(() => {
    void refresh();
    getClipSummary(project.video_id, project.clip_id).then(setClip, () => undefined);
    getPostStatus(project.clip_id).then((s) => setPost(s ?? null), () => undefined);
  }, [project.clip_id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Post status changes come from the host poster (files, no events): poll while it runs.
  useEffect(() => {
    if (!post || post.platforms.every((p) => platformState(post, p) !== "pending")) return;
    const id = window.setInterval(() => getPostStatus(project.clip_id).then((s) => setPost(s ?? null), () => undefined), 4000);
    return () => window.clearInterval(id);
  }, [post, project.clip_id]);

  useJobEvents((event) => {
    if (event.type !== "export") return;
    setExports((list) => list.map((e) => (e.id === event.job_id ? { ...e, status: event.status, progress: event.progress, error: event.error ?? null } : e)));
    if (event.status === "succeeded" || event.status === "failed") void refresh();
  });

  const saveDetails = async () => {
    if (!Object.keys(draft).length) return;
    try {
      setClip(await updateClipDetails(project.clip_id, draft));
      setDraft({});
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const render = async () => {
    setBusy(true);
    setError(null);
    try {
      await flush();
      if (useStudio.getState().save !== "saved") throw new Error("Save the project first (see the top bar)");
      const created = await requestExport(project.clip_id);
      setExports((list) => [created, ...list]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const postNow = async () => {
    setBusy(true);
    setError(null);
    try {
      await flush();
      await saveDetails();
      if (useStudio.getState().save !== "saved") throw new Error("Save the project first (see the top bar)");
      setPost(await postClip(project.clip_id, draft.post_caption ?? clip?.post_caption ?? ""));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const length = duration(timeline);
  return (
    <>
      <Section title="Video">
        <p className="hint">
          {W}×{H} · {length.toFixed(1)} s · H.264 MP4 with burned-in captions, plus an SRT file
        </p>
        <button type="button" className="primary-wide" disabled={busy || length <= 0} onClick={() => void render()}>
          <Icon name="export" size={18} /> Render
        </button>
      </Section>
      {exports.length > 0 && (
        <Section title="Renders">
          <ul className="export-list">
            {exports.map((e) => (
              <li key={e.id}>
                <span className="export-when">{new Date(e.created_at).toLocaleString()}</span>
                {e.status === "succeeded" ? (
                  <span className="export-links">
                    {e.video_url && (
                      <a className="chip small" href={e.video_url} download>
                        <Icon name="download" size={14} /> MP4
                      </a>
                    )}
                    {e.subtitles_url && (
                      <a className="chip small" href={e.subtitles_url} download>
                        SRT
                      </a>
                    )}
                  </span>
                ) : e.status === "failed" ? (
                  <span className="export-failed" title={e.error ?? undefined}>
                    Failed{e.error ? `: ${e.error}` : ""}
                  </span>
                ) : (
                  <span className="export-progress">
                    <span className="bar" style={{ width: `${Math.round(e.progress * 100)}%` }} />
                    {e.status === "queued" ? "Waiting for the worker…" : `Rendering ${Math.round(e.progress * 100)}%`}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Post">
        <label className="field">
          <span>Title</span>
          <input value={draft.title ?? clip?.title ?? ""} onChange={(e) => setDraft({ ...draft, title: e.target.value })} onBlur={() => void saveDetails()} />
        </label>
        <label className="field">
          <span>Added after the title</span>
          <input
            value={draft.post_caption ?? clip?.post_caption ?? ""}
            placeholder="#tags"
            onChange={(e) => setDraft({ ...draft, post_caption: e.target.value })}
            onBlur={() => void saveDetails()}
          />
        </label>
        <label className="field">
          <span>Caption for the automatic outbox</span>
          <textarea rows={3} value={draft.caption ?? clip?.caption ?? ""} onChange={(e) => setDraft({ ...draft, caption: e.target.value })} onBlur={() => void saveDetails()} />
        </label>
        <button type="button" className="primary-wide" disabled={busy || length <= 0} onClick={() => void postNow()}>
          <Icon name="send" size={18} /> Post now
        </button>
        {post && <PostChips status={post} />}
      </Section>
      {error && <p className="sheet-error">{error}</p>}
    </>
  );
}

function PostChips({ status }: { status: PostStatus }) {
  if (status.export.status !== "succeeded")
    return <p className="hint">{status.export.status === "failed" ? `The render failed: ${status.export.error ?? ""}` : `Rendering for posting… ${Math.round(status.export.progress * 100)}%`}</p>;
  return (
    <ul className="post-chips">
      {status.platforms.map((p) => {
        const state = platformState(status, p);
        const url = status.posted[p]?.url;
        const label = PLATFORM_NAMES[p] ?? p;
        return (
          <li key={p} className={`post-chip ${state}`}>
            {state === "posted" ? <Icon name="check" size={14} /> : state === "failed" || state === "blocked" ? <Icon name="alert" size={14} /> : <span className="dot" />}
            {url ? (
              <a href={url} target="_blank" rel="noreferrer">
                {label}
              </a>
            ) : (
              label
            )}
            <small>
              {state === "posted"
                ? "posted"
                : state === "failed"
                  ? "gave up"
                  : state === "blocked"
                    ? `run sectra-poster login ${p}`
                    : status.in_outbox
                      ? "waiting for the poster"
                      : "queued"}
            </small>
          </li>
        );
      })}
    </ul>
  );
}
