import { useState, type DragEvent, type FormEvent } from "react";
import { addVideoUrl, deleteVideo, mediaUrl, retryJob, uploadVideo } from "../api/client";
import type { Job, Video } from "../api/types";
import { Icon, Spinner } from "../Icon";
import { Progress } from "../status";

interface Props {
  videos: Video[];
  loading?: boolean;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onAdded: (video: Video) => void;
  onDeleted: (id: string) => void;
}

interface Upload {
  name: string;
  progress: number;
}

export function SourcesPanel({ videos, loading, selectedId, onSelect, onAdded, onDeleted }: Props) {
  const [urls, setUrls] = useState("");
  const [clipPrompt, setClipPrompt] = useState("");
  const [adding, setAdding] = useState(false);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setError(null);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  // One URL per line (or separated by spaces). Added one by one, so they queue in order;
  // lines that fail stay in the box with the reason shown.
  const submitUrls = (event?: FormEvent) => {
    event?.preventDefault();
    const pending = [...new Set(urls.split(/\s+/).map((u) => u.trim()).filter(Boolean))];
    if (!pending.length || adding) return;
    setError(null);
    setAdding(true);
    void (async () => {
      const failed: string[] = [];
      const reasons: string[] = [];
      for (const url of pending) {
        try {
          onAdded(await addVideoUrl(url, clipPrompt));
        } catch (e) {
          failed.push(url);
          reasons.push(`${url}: ${(e as Error).message}`);
        }
      }
      setUrls(failed.join("\n"));
      setError(reasons.length ? reasons.join("\n") : null);
      setAdding(false);
    })();
  };
  const urlCount = new Set(urls.split(/\s+/).filter(Boolean)).size;

  const upload = (files: FileList | null) => {
    for (const file of files ?? []) {
      const setProgress = (progress: number) =>
        setUploads((current) =>
          current.map((u) => (u.name === file.name ? { ...u, progress } : u)),
        );
      setUploads((current) => [...current, { name: file.name, progress: 0 }]);
      void run(async () => {
        try {
          onAdded(await uploadVideo(file, setProgress, clipPrompt));
        } finally {
          setUploads((current) => current.filter((u) => u.name !== file.name));
        }
      });
    }
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    upload(event.dataTransfer.files);
  };

  return (
    <section
      className={`panel sources${dragging ? " dragging" : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <header className="panel-header">
        <h2>Sources</h2>
        <label className="button small" title="Upload video files (or drop them anywhere on this panel)">
          <Icon name="upload" size={13} /> Upload
          <input
            type="file"
            accept="video/*,.mkv"
            multiple
            hidden
            onChange={(event) => {
              upload(event.target.files);
              event.target.value = "";
            }}
          />
        </label>
      </header>

      <form className="add-url" onSubmit={submitUrls}>
        <textarea
          rows={Math.min(6, Math.max(1, urls.split("\n").length))}
          placeholder="Paste video URLs, one per line"
          value={urls}
          onChange={(event) => setUrls(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) submitUrls();
          }}
          disabled={adding}
        />
        <button type="submit" className="primary" disabled={adding || urlCount === 0} title="Ctrl+Enter">
          {adding ? <Spinner size={13} /> : null}
          {adding ? "Adding…" : urlCount > 1 ? `Add ${urlCount}` : "Add"}
        </button>
      </form>
      <textarea
        className="clip-prompt"
        rows={2}
        maxLength={1000}
        placeholder="What kind of clips? (optional, e.g. funny fails)"
        title="Added to the clip finder's prompt for the videos you add. Empty = find the most viral moments."
        value={clipPrompt}
        onChange={(event) => setClipPrompt(event.target.value)}
        aria-label="What kind of clips to find"
      />
      {error && <p className="error">{error}</p>}

      <ul className="video-list">
        {uploads.map((u) => (
          <li key={`upload-${u.name}`} className="video-card">
            <div className="thumb">
              <Icon name="upload" size={16} />
            </div>
            <div className="video-meta">
              <span className="video-title">{u.name}</span>
              <span className="stage">
                Uploading <span className="num">· {Math.round(u.progress * 100)}%</span>
              </span>
              <Progress value={u.progress} />
            </div>
          </li>
        ))}
        {videos.map((video) => (
          <VideoCard
            key={video.id}
            video={video}
            selected={video.id === selectedId}
            onSelect={() => onSelect(video.id)}
            onRetry={(job) => void run(() => retryJob(job.id).then(() => undefined))}
            onDelete={() => {
              if (!window.confirm(`Delete "${video.title}" and all its files?`)) return;
              void run(async () => {
                await deleteVideo(video.id);
                onDeleted(video.id);
              });
            }}
          />
        ))}
      </ul>
      {loading && videos.length === 0 && (
        <div className="video-list" aria-busy="true">
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-card" />
        </div>
      )}
      {!loading && videos.length === 0 && uploads.length === 0 && (
        <p className="empty-state">
          <strong>No videos yet</strong>
          Paste a YouTube (or any yt-dlp) URL above, or drop video files on this panel.
        </p>
      )}
    </section>
  );
}

interface CardProps {
  video: Video;
  selected: boolean;
  onSelect: () => void;
  onRetry: (job: Job) => void;
  onDelete: () => void;
  /** Overrides of the stage names (stories call ANALYZE "split into parts"). */
  stageNames?: Record<string, string>;
}

export function VideoCard({ video, selected, onSelect, onRetry, onDelete, stageNames }: CardProps) {
  const job = video.current_job;
  const names = { ...STAGE_NAMES, ...stageNames };
  return (
    <li
      className={`video-card${selected ? " selected" : ""}`}
      onClick={onSelect}
      title={video.source_url ?? video.title}
    >
      {video.status === "ready" ? (
        <img className="thumb" src={mediaUrl(video.id, "thumbnail.jpg")} alt="" />
      ) : (
        <div className="thumb">
          {video.status === "processing" ? <Spinner size={14} /> : <Icon name="alert" size={16} className="tone-danger" />}
        </div>
      )}
      <div className="video-meta">
        <span className="video-title">{video.title}</span>
        {video.status === "ready" && (
          <span className="stage num">
            {formatDuration(video.duration)} · {video.width}×{video.height}
          </span>
        )}
        {video.status === "processing" && job && (
          <>
            <span className="stage">{stageLabel(job, names)}</span>
            <Progress value={job.status === "running" && job.progress > 0 ? job.progress : null} />
          </>
        )}
        {video.status === "failed" && job && (
          <>
            <span className="error" title={job.error ?? undefined}>
              {names[job.type] ? `Couldn't ${names[job.type]}: ` : ""}
              {job.error ?? "failed"}
            </span>
            <button
              type="button"
              className="small"
              onClick={(event) => {
                event.stopPropagation();
                onRetry(job);
              }}
            >
              <Icon name="refresh" size={13} /> Retry {names[job.type] ?? job.type}
            </button>
          </>
        )}
      </div>
      <button
        type="button"
        className="icon-button small delete"
        aria-label={`Delete ${video.title}`}
        title="Delete the video and its files"
        onClick={(event) => {
          event.stopPropagation();
          onDelete();
        }}
      >
        <Icon name="trash" size={13} />
      </button>
    </li>
  );
}

const STAGE_NAMES: Record<string, string> = {
  ingest: "download",
  normalize: "normalize",
  prepare: "prepare",
  vad: "detect speech",
  transcribe: "transcribe",
  analyze: "find clips",
  export: "export",
  narrate: "narrate",
  compose: "build the video",
};

export function stageLabel(job: Job, names: Record<string, string>): string {
  const all = { ...STAGE_NAMES, ...names };
  const name = all[job.type] ?? job.type;
  const label = name[0].toUpperCase() + name.slice(1);
  if (job.status === "queued") return `Waiting to ${name} (the worker is busy or starting)`;
  if (job.status === "failed") return `Couldn't ${name}`;
  return job.progress > 0 ? `${label} · ${Math.round(job.progress * 100)}%` : `${label}…`;
}

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}
