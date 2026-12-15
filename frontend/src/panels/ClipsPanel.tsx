import { useEffect, useState } from "react";
import { useActivity } from "../api/activity";
import { findClipsAgain, listClips } from "../api/client";
import type { Clip, Video } from "../api/types";
import { useEditor } from "../editor/store";
import { Icon, Spinner } from "../Icon";
import { Progress, TaskStatus } from "../status";
import { formatDuration, stageLabel } from "./SourcesPanel";
import { platformState, useClipPosting, type PostState } from "./useClipPosting";

interface Props {
  video: Video | null;
  selectedClipId: string | null;
  onSelect: (clip: Clip) => void;
}

export function ClipsPanel({ video, selectedClipId, onSelect }: Props) {
  const [clips, setClips] = useState<Clip[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // "Find clips again" form: the prompt being edited, or null when closed.
  const [refind, setRefind] = useState<string | null>(null);
  const [requesting, setRequesting] = useState(false);
  // The clip open in the editor changes length as it's edited; reflect saved edits here.
  const saved = useEditor((s) => s.clip);
  const saveState = useEditor((s) => s.saveState);
  const shown = clips.map((c) =>
    c.id === saved?.id ? { ...c, start: saved.start, end: saved.end, updated_at: saved.updated_at } : c,
  );
  const { states: posts, post } = useClipPosting(clips);
  // Post captions being typed, per clip; saved on the clip when it's posted.
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  // The clip whose Post is waiting for a confirming click.
  const [confirming, setConfirming] = useState<string | null>(null);
  const postCaption = (clip: Clip) => drafts[clip.id] ?? clip.post_caption ?? "";
  const postWith = (clip: Clip) => {
    const text = postCaption(clip).trim();
    setConfirming(null);
    setClips((current) => current.map((c) => (c.id === clip.id ? { ...c, post_caption: text } : c)));
    void post(clip, text);
  };
  const job = video?.current_job;
  const story = video?.kind === "story";
  const item = story ? "part" : "clip";
  const reanalysing = video?.status === "processing" && job?.type === "analyze" && clips.length > 0;
  // Refetch when the selected video changes or its analysis finishes (again).
  const analysisKey = job?.type === "analyze" ? `${job.id}:${job.status}` : "";

  // The Activity tray names render and tracking jobs after their clips.
  const name = useActivity((s) => s.name);
  useEffect(() => name(Object.fromEntries(clips.map((c) => [c.id, c.title]))), [clips, name]);

  useEffect(() => {
    if (!video) {
      setClips([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    listClips(video.id)
      .then((result) => !cancelled && (setClips(result), setError(null)))
      .catch((e: Error) => !cancelled && setError(`Couldn't load the ${item}s: ${e.message}`))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [video?.id, analysisKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const runAnalysis = (prompt?: string) => {
    if (!video) return;
    setRequesting(true);
    findClipsAgain(video.id, prompt)
      .catch((e: Error) => setError(e.message))
      .finally(() => setRequesting(false));
  };

  return (
    <section className="panel clips">
      <header className="panel-header">
        <h2>
          {story ? "Parts" : "Clips"}
          {clips.length > 0 && <span className="num muted"> · {clips.length}</span>}
        </h2>
        {video?.status === "ready" && !story && (
          <button
            type="button"
            className="small"
            title="Run clip finding again on this video"
            onClick={() => setRefind(refind === null ? video.clip_prompt : null)}
          >
            <Icon name="refresh" size={13} /> Find again
          </button>
        )}
        {video?.status === "ready" && story && (
          <button
            type="button"
            className="small"
            disabled={requesting}
            title="Rebuild the parts (title cards, expressions, captions) from the narration; replaces your edits"
            onClick={() => {
              if (!window.confirm("Rebuild the parts? Your edits to them are replaced.")) return;
              runAnalysis();
            }}
          >
            {requesting ? <Spinner size={12} /> : <Icon name="refresh" size={13} />} Rebuild parts
          </button>
        )}
      </header>
      {video && refind !== null && (
        <form
          className="refind"
          onSubmit={(event) => {
            event.preventDefault();
            setRefind(null);
            runAnalysis(refind);
          }}
        >
          <textarea
            rows={2}
            maxLength={1000}
            autoFocus
            placeholder="What kind of clips? Empty = find the most viral moments."
            value={refind}
            onChange={(event) => setRefind(event.target.value)}
          />
          {clips.length > 0 && (
            <p className="hint">This replaces all {clips.length} clips, including your edits.</p>
          )}
          <div className="row">
            <button type="submit" className="primary small">
              Find clips
            </button>
            <button type="button" className="ghost small" onClick={() => setRefind(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {reanalysing && job && (
        <div className="clips-progress">
          <TaskStatus
            status={job.status}
            label={story ? "Rebuilding the parts" : "Finding clips again"}
            progress={job.progress}
            queuedHint="It starts when the worker is free."
          />
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {!video && <p className="placeholder">Select a {story ? "story" : "video"} to see its {item}s.</p>}
      {video && loading && clips.length === 0 && (
        <div className="video-list" aria-busy="true">
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-card" />
        </div>
      )}
      {video && !loading && clips.length === 0 && !error && <EmptyClips video={video} />}
      <ul className="clip-list">
        {shown.map((clip) => {
          const state = posts[clip.id];
          return (
            <li
              key={clip.id}
              className={`clip-card${clip.id === selectedClipId ? " selected" : ""}`}
              onClick={() => onSelect(clip)}
              title={clip.reason}
            >
              <div className="clip-row">
                <span className="clip-title">{clip.title}</span>
                {!story && <span className={`score num ${scoreClass(clip.score)}`}>{clip.score}</span>}
              </div>
              {clip.hook && <p className="clip-hook">{clip.hook}</p>}
              <input
                className="post-caption"
                type="text"
                maxLength={2000}
                placeholder="Text after the title when posted, e.g. #lacy"
                title={`Posted as: ${[clip.title, postCaption(clip).trim()].filter(Boolean).join(" ")}`}
                value={postCaption(clip)}
                onClick={(event) => event.stopPropagation()} // don't open the clip
                onKeyDown={(event) => event.stopPropagation()} // editor shortcuts (Space, S…)
                onChange={(event) => setDrafts((d) => ({ ...d, [clip.id]: event.target.value }))}
              />
              <div className="clip-row">
                <span className="stage num">
                  {formatDuration(clip.start)} · {Math.round(clip.end - clip.start)}s
                </span>
                <PostButton
                  state={state}
                  // An open clip with unsaved edits would post the previous version.
                  blocked={clip.id === saved?.id && saveState !== "saved"}
                  onClick={() => setConfirming(clip.id)}
                />
              </div>
              {confirming === clip.id && (
                <div className="post-confirm" onClick={(event) => event.stopPropagation()}>
                  <p>
                    Post publicly now as <strong>“{[clip.title, postCaption(clip).trim()].filter(Boolean).join(" ")}”</strong>?
                  </p>
                  <div className="row">
                    <button type="button" className="primary small" onClick={() => postWith(clip)} autoFocus>
                      <Icon name="send" size={13} /> Post now
                    </button>
                    <button type="button" className="ghost small" onClick={() => setConfirming(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
              {state?.phase === "rendering" && (
                <div className="post-progress">
                  <span className="stage">
                    Rendering for posting <span className="num">· {Math.round(state.progress * 100)}%</span>
                  </span>
                  <Progress value={state.progress > 0 ? state.progress : null} />
                </div>
              )}
              {state && <PostDetails state={state} />}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function EmptyClips({ video }: { video: Video }) {
  const job = video.current_job;
  const story = video.kind === "story";
  if (video.status === "processing" && job) {
    return (
      <div className="empty-state">
        <strong>{story ? "Building the parts" : "Finding clips"}</strong>
        {stageLabel(job, story ? { analyze: "split into parts" } : {})}
        <Progress value={job.status === "running" && job.progress > 0 ? job.progress : null} />
        <span>
          The {story ? "parts" : "clips"} appear here when {story ? "narration and captions are" : "analysis is"} done.
        </span>
      </div>
    );
  }
  if (video.status === "failed")
    return (
      <p className="empty-state">
        <strong>Processing stopped</strong>
        {job?.error ?? "A stage failed"}. Retry it from the list on the left.
      </p>
    );
  return (
    <p className="empty-state">
      <strong>No {story ? "parts" : "clips"}</strong>
      {story ? "Rebuild the parts to try again." : "The LLM found no clip-worthy moments. Try Find again with a hint."}
    </p>
  );
}

function scoreClass(score: number): string {
  return score >= 75 ? "high" : score >= 50 ? "mid" : "low";
}

interface PostButtonProps {
  state: PostState | undefined;
  blocked: boolean;
  onClick: () => void;
}

const PLATFORM_NAMES: Record<string, string> = {
  youtube: "YouTube",
  tiktok: "TikTok",
  instagram: "Instagram",
  x: "X",
  facebook: "Facebook",
};

function PostButton({ state, blocked, onClick }: PostButtonProps) {
  const phase = state?.phase;
  const busy = phase === "starting" || phase === "rendering" || phase === "posting";
  const again = phase === "done" || phase === "failed";
  return (
    <button
      type="button"
      className={`small${again ? "" : " primary"}`}
      disabled={busy || blocked}
      title="Render this clip and post it (title + your text as the description) to every platform; needs `make poster` running"
      onClick={(event) => {
        event.stopPropagation(); // don't also open the clip
        onClick();
      }}
    >
      {busy ? <Spinner size={12} /> : <Icon name={again ? "refresh" : "send"} size={13} />}
      {phase === "starting"
        ? "Starting…"
        : phase === "rendering"
          ? `Rendering ${Math.round(state!.progress * 100)}%`
          : phase === "posting"
            ? "Posting…"
            : blocked
              ? "Saving edits…"
              : again
                ? "Post again"
                : "Post"}
    </button>
  );
}

/** One chip per platform: posted (links to the post), failed, needs login, or waiting. */
function PostDetails({ state }: { state: PostState }) {
  if (state.phase === "failed") return <span className="error">{state.error}</span>;
  const status = state.status;
  if (!status || state.phase === "starting" || state.phase === "rendering") return null;
  return (
    <div className="post-platforms" onClick={(event) => event.stopPropagation()}>
      {!status.in_outbox && (
        <span className="hint">
          <Spinner size={11} /> Waiting for the outbox…
        </span>
      )}
      {status.in_outbox &&
        status.platforms.map((platform) => {
          const name = PLATFORM_NAMES[platform] ?? platform;
          const at = platformState(status, platform);
          if (at === "posted") {
            const url = status.posted[platform].url;
            return url ? (
              <a key={platform} className="chip posted" href={url} target="_blank" rel="noreferrer" title="Open the post">
                <Icon name="check" size={11} /> {name}
                <Icon name="external" size={10} />
              </a>
            ) : (
              <span key={platform} className="chip posted">
                <Icon name="check" size={11} /> {name}
              </span>
            );
          }
          const title =
            at === "failed"
              ? `Gave up: ${status.failures[platform]?.error ?? "unknown error"}`
              : at === "blocked"
                ? `Needs you: ${status.blocked[platform].reason}. Run \`poster login ${platform}\`.`
                : status.failures[platform]
                  ? `Retrying (${status.failures[platform].count} failed): ${status.failures[platform].error ?? ""}`
                  : "Waiting for the poster (is `make poster` running?)";
          return (
            <span key={platform} className={`chip ${at}`} title={title}>
              {at === "failed" ? (
                <Icon name="x" size={11} />
              ) : at === "blocked" ? (
                <Icon name="lock" size={11} />
              ) : (
                <Spinner size={10} />
              )}
              {name}
            </span>
          );
        })}
    </div>
  );
}
