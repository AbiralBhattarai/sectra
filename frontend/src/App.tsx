import { useEffect, useState } from "react";
import { ActivityTray } from "./ActivityTray";
import { useActivity } from "./api/activity";
import { mediaUrl } from "./api/client";
import type { Clip, VideoKind } from "./api/types";
import { useVideos } from "./api/useVideos";
import { Editor } from "./editor/Editor";
import { ErrorBoundary } from "./ErrorBoundary";
import { Icon } from "./Icon";
import { ClipsPanel } from "./panels/ClipsPanel";
import { NarratorPanel } from "./panels/NarratorPanel";
import { SourcesPanel, stageLabel } from "./panels/SourcesPanel";
import { Progress } from "./status";
import { Timeline } from "./timeline/Timeline";

type Mode = "clipper" | "narrator";

const MODES: { id: Mode; label: string; kind: VideoKind; hint: string }[] = [
  { id: "clipper", label: "Clipper", kind: "source", hint: "Long videos → highlight clips" },
  { id: "narrator", label: "Narrator", kind: "story", hint: "Stories → narrated, captioned videos" },
];
const MODE_KEY = "sectra.mode";

function initialMode(): Mode {
  try {
    return localStorage.getItem(MODE_KEY) === "narrator" ? "narrator" : "clipper";
  } catch {
    return "clipper";
  }
}

export function App() {
  const { videos, loading, error, upsert, remove } = useVideos();
  const [mode, setMode] = useState<Mode>(initialMode);
  // Each tab remembers its own selection.
  const [selectedIds, setSelectedIds] = useState<Record<Mode, string | null>>({ clipper: null, narrator: null });
  const [selectedClip, setSelectedClip] = useState<Clip | null>(null);
  const kind = MODES.find((m) => m.id === mode)!.kind;
  const shown = videos.filter((v) => (v.kind ?? "source") === kind);
  const selectedId = selectedIds[mode];
  const selected = shown.find((v) => v.id === selectedId) ?? null;
  const clip = selectedClip?.video_id === selectedId ? selectedClip : null;

  // The Activity tray names jobs after their videos, and lists stages already running.
  const seed = useActivity((s) => s.seed);
  useEffect(() => seed(videos), [videos, seed]);

  const selectVideo = (id: string | null) => {
    setSelectedIds((current) => ({ ...current, [mode]: id }));
    setSelectedClip(null);
  };
  const switchMode = (next: Mode) => {
    setMode(next);
    setSelectedClip(null);
    try {
      localStorage.setItem(MODE_KEY, next);
    } catch {
      // not remembered
    }
  };
  const onDeleted = (id: string) => {
    remove(id);
    if (id === selectedId) selectVideo(null);
  };

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">
          <BrandMark />
          Sectra
        </span>
        <nav className="mode-tabs" role="tablist" aria-label="Feature">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={mode === m.id}
              className={mode === m.id ? "active" : undefined}
              title={m.hint}
              onClick={() => switchMode(m.id)}
            >
              {m.label}
              <span className="count num">{videos.filter((v) => (v.kind ?? "source") === m.kind).length}</span>
            </button>
          ))}
        </nav>
        <ActivityTray />
      </header>
      {mode === "clipper" ? (
        <SourcesPanel
          videos={shown}
          loading={loading}
          selectedId={selectedId}
          onSelect={selectVideo}
          onAdded={upsert}
          onDeleted={onDeleted}
        />
      ) : (
        <NarratorPanel
          videos={shown}
          loading={loading}
          selectedId={selectedId}
          onSelect={selectVideo}
          onAdded={upsert}
          onDeleted={onDeleted}
        />
      )}
      <main className="panel editor">
        {error && (
          <p className="banner error" role="alert">
            <Icon name="alert" size={14} /> Couldn't reach the Sectra API: {error}. Is <code>docker compose up</code> running?
          </p>
        )}
        {clip && selected ? (
          <ErrorBoundary key={clip.id} label="Editor">
            <Editor clipId={clip.id} video={selected} />
          </ErrorBoundary>
        ) : (
          <EditorEmpty mode={mode} video={selected} />
        )}
      </main>
      <ClipsPanel video={selected} selectedClipId={clip?.id ?? null} onSelect={setSelectedClip} />
      {clip ? (
        <ErrorBoundary key={clip.id} label="Timeline">
          <Timeline />
        </ErrorBoundary>
      ) : (
        <section className="panel timeline timeline-empty">
          <p className="placeholder">The timeline appears when a {mode === "narrator" ? "part" : "clip"} is open.</p>
        </section>
      )}
    </div>
  );
}

/** The editor before a clip is open: what to do next, or what the pipeline is doing. */
function EditorEmpty({ mode, video }: { mode: Mode; video: ReturnType<typeof useVideos>["videos"][number] | null }) {
  const job = video?.current_job;
  const processing = video?.status === "processing";
  // width is set once normalization has written source.mp4 (minutes into a long
  // pipeline), so the video is watchable long before clips exist.
  const watchable = video != null && video.width != null;
  const item = mode === "narrator" ? "part" : "clip";
  return (
    <div className="editor-empty">
      {watchable && (
        <video key={video.id} className="preview" src={mediaUrl(video.id, "source.mp4")} controls preload="metadata" />
      )}
      <div className="empty-copy">
        {!video && (
          <>
            <h2>{mode === "narrator" ? "Narrate a story" : "Open a clip to edit it"}</h2>
            <p>
              {mode === "narrator"
                ? "Paste a story on the left. Sectra narrates it, cuts it into parts, and each part opens here."
                : "Add a video on the left. Once it's transcribed and analysed, its clips appear on the right; pick one to edit it here."}
            </p>
          </>
        )}
        {video && processing && job && (
          <>
            <h2>{video.title}</h2>
            <p className="stage">
              {stageLabel(job, mode === "narrator" ? { analyze: "split into parts" } : {})}
              {watchable ? ` · you can watch it while the ${item}s are found` : ""}
            </p>
            <Progress value={job.status === "running" && job.progress > 0 ? job.progress : null} />
          </>
        )}
        {video && video.status === "failed" && (
          <>
            <h2>{video.title}</h2>
            <p className="task-error">{job?.error ?? "Processing failed."} Retry it from the list on the left.</p>
          </>
        )}
        {video && video.status === "ready" && <p className="stage">Pick a {item} on the right to edit it.</p>}
      </div>
    </div>
  );
}

/** The wordmark's mark: a frame with a cut through it. */
function BrandMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
      <rect x="4.5" y="1.5" width="9" height="15" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M2 10.5 16 6.5" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
