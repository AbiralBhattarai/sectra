import { useEffect, useState, type DragEvent, type FormEvent } from "react";
import { addVideoUrl, deleteVideo, listClips, mediaUrl, retryJob, uploadVideo } from "../api/client";
import type { Clip, Video } from "../api/types";
import { Icon } from "../studio/icons";
import { formatDuration } from "./SourcesPanel";

interface Props {
  /** Standalone edits (videos of kind "edit"), newest first. */
  edits: Video[];
  onAdded: (video: Video) => void;
  onDeleted: (id: string) => void;
  onOpen: (clip: Clip) => void;
}

interface Upload {
  key: string;
  name: string;
  progress: number;
}

/** Stages after which the project exists (it is made at the end of PREPARE). */
const PROJECT_READY_AFTER = new Set(["vad", "transcribe", "analyze"]);
/** Downloads come first for a link; say so instead of "Preparing". */
const STAGE_LINES: Record<string, string> = { probe: "Reading the link", ingest: "Downloading", normalize: "Preparing", prepare: "Preparing" };

/** Whether the edit's project can be opened yet, and what to show while it can't. */
function editState(video: Video): { open: boolean; line: string; progress?: number } {
  const job = video.current_job;
  if (video.status === "ready") return { open: true, line: formatDuration(video.duration) };
  if (video.status === "failed") {
    const open = job != null && PROJECT_READY_AFTER.has(job.type);
    return { open, line: open ? "No captions: transcription failed" : job?.error ?? "Failed" };
  }
  if (job && PROJECT_READY_AFTER.has(job.type)) {
    return { open: true, line: `${formatDuration(video.duration)} · captions ${Math.round(job.progress * 100)}%` };
  }
  if (job?.status === "queued") return { open: false, line: "Waiting for the worker", progress: 0 };
  const stage = (job && STAGE_LINES[job.type]) ?? "Preparing";
  return { open: false, line: job ? `${stage} · ${Math.round(job.progress * 100)}%` : stage, progress: job?.progress ?? 0 };
}

/** How often the cards look for clips made elsewhere (an MCP agent, the Clipper). */
const CLIPS_POLL_MS = 5000;

/** Oldest first: the first clip is the whole-video project PREPARE made. */
function byCreated(a: Clip, b: Clip): number {
  return a.created_at.localeCompare(b.created_at);
}

/** The Editor with nothing open: start a normal edit from a video file, or reopen one. */
export function EditorHome({ edits, onAdded, onDeleted, onOpen }: Props) {
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [opening, setOpening] = useState<string | null>(null);
  const [link, setLink] = useState("");
  const [adding, setAdding] = useState(false);
  const [clips, setClips] = useState<Record<string, Clip[]>>({});

  const openIds = edits.filter((video) => editState(video).open).map((video) => video.id).join(",");
  useEffect(() => {
    if (!openIds) return;
    let alive = true;
    const load = async () => {
      const entries = await Promise.all(
        openIds.split(",").map(async (id) => [id, (await listClips(id).catch(() => [])).sort(byCreated)] as const),
      );
      if (alive) setClips(Object.fromEntries(entries));
    };
    void load();
    const timer = window.setInterval(() => void load(), CLIPS_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [openIds]);

  const addLink = (event: FormEvent) => {
    event.preventDefault();
    const url = link.trim();
    if (!url || adding) return;
    setAdding(true);
    void run(async () => {
      try {
        onAdded(await addVideoUrl(url, "", "edit"));
        setLink("");
      } finally {
        setAdding(false);
      }
    });
  };

  const run = async (action: () => Promise<void>) => {
    setError(null);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const upload = (files: FileList | null) => {
    for (const file of files ?? []) {
      const key = `${file.name}-${file.size}-${Date.now()}`;
      setUploads((current) => [...current, { key, name: file.name, progress: 0 }]);
      const setProgress = (progress: number) =>
        setUploads((current) => current.map((u) => (u.key === key ? { ...u, progress } : u)));
      void run(async () => {
        try {
          onAdded(await uploadVideo(file, setProgress, "", "edit"));
        } finally {
          setUploads((current) => current.filter((u) => u.key !== key));
        }
      });
    }
  };

  const open = (video: Video) =>
    void run(async () => {
      setOpening(video.id);
      try {
        const [clip] = (await listClips(video.id)).sort(byCreated);
        if (!clip) throw new Error(`"${video.title}" is still being prepared`);
        onOpen(clip);
      } finally {
        setOpening(null);
      }
    });

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    upload(event.dataTransfer.files);
  };

  return (
    <section
      className={`editor-home${dragging ? " dragging" : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={onDrop}
    >
      <header className="panel-header">
        <h2>Projects</h2>
        <p className="home-note">Clips from Clipper and Narrator open here too.</p>
      </header>
      <form className="edit-link" onSubmit={addLink}>
        <Icon name="link" size={16} />
        <input
          type="url"
          placeholder="Or paste a video link (YouTube, TikTok…): its captions come along when it has them"
          value={link}
          onChange={(e) => setLink(e.target.value)}
          disabled={adding}
          aria-label="Video link to edit"
        />
        <button type="submit" className="pill" disabled={adding || !/^https?:\/\//.test(link.trim())}>
          {adding ? "Adding…" : "Edit"}
        </button>
      </form>
      {error && <p className="error">{error}</p>}

      <ul className="project-grid">
        <li>
          <label className="new-edit">
            <Icon name="plus" size={26} />
            <span className="new-edit-title">New edit</span>
            <span className="new-edit-hint">Choose a video or drop it here</span>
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
        </li>
        {uploads.map((u) => (
          <li key={u.key} className="project-card pending">
            <div className="project-thumb">
              <progress value={u.progress} max={1} aria-label={`Uploading ${u.name}`} />
            </div>
            <span className="project-title">{u.name}</span>
            <span className="stage">Uploading · {Math.round(u.progress * 100)}%</span>
          </li>
        ))}
        {edits.map((video) => {
          const state = editState(video);
          const job = video.current_job;
          const failedEarly = video.status === "failed" && !state.open;
          const extra = (clips[video.id] ?? []).slice(1);
          return [
            <li key={video.id} className={`project-card${state.open ? "" : " pending"}`}>
              <button
                type="button"
                className="project-thumb"
                disabled={!state.open || opening === video.id}
                onClick={() => open(video)}
                aria-label={`Open ${video.title}`}
                style={state.open ? { backgroundImage: `url(${mediaUrl(video.id, "thumbnail.jpg")})` } : undefined}
              >
                {state.open ? (
                  <span className="clip-open">
                    <Icon name="play" size={14} /> {opening === video.id ? "Opening…" : "Edit"}
                  </span>
                ) : failedEarly ? (
                  <Icon name="alert" size={22} />
                ) : (
                  <progress value={state.progress ?? 0} max={1} aria-label={`${state.line} ${video.title}`} />
                )}
                {video.width && video.height && state.open ? (
                  <span className="clip-length">{video.width > video.height ? "Landscape" : video.width < video.height ? "Portrait" : "Square"}</span>
                ) : null}
              </button>
              <div className="clip-row">
                <span className="project-title" title={video.title}>
                  {video.title}
                </span>
                <button
                  type="button"
                  className="icon-button small"
                  aria-label={`Delete ${video.title}`}
                  onClick={() => {
                    if (!window.confirm(`Delete "${video.title}" and its project?`)) return;
                    void run(async () => {
                      await deleteVideo(video.id);
                      onDeleted(video.id);
                    });
                  }}
                >
                  <Icon name="trash" size={15} />
                </button>
              </div>
              <span className={failedEarly ? "error" : "stage"}>{state.line}</span>
              {video.status === "failed" && job && (
                <button type="button" className="chip small" onClick={() => void run(() => retryJob(job.id).then(() => undefined))}>
                  {state.open ? "Retry captions" : "Retry"}
                </button>
              )}
            </li>,
            ...extra.map((clip) => (
              <li key={clip.id} className="project-card">
                <button
                  type="button"
                  className="project-thumb"
                  onClick={() => onOpen(clip)}
                  aria-label={`Open ${clip.title || video.title}`}
                  style={{ backgroundImage: `url(${mediaUrl(video.id, "thumbnail.jpg")})` }}
                >
                  <span className="clip-open">
                    <Icon name="play" size={14} /> Edit
                  </span>
                </button>
                <span className="project-title" title={clip.title}>
                  {clip.title || "Untitled clip"}
                </span>
                <span className="stage" title={video.title}>
                  Clip of {video.title}
                </span>
              </li>
            )),
          ];
        })}
      </ul>
    </section>
  );
}
