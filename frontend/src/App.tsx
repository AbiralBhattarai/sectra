import { useState } from "react";
import type { Clip, VideoKind } from "./api/types";
import { useVideos } from "./api/useVideos";
import { ErrorBoundary } from "./ErrorBoundary";
import { ClipsPanel } from "./panels/ClipsPanel";
import { EditorHome } from "./panels/EditorHome";
import { NarratorPanel } from "./panels/NarratorPanel";
import { SourcesPanel } from "./panels/SourcesPanel";
import { Studio, StudioBar } from "./studio/Studio";
import { flush } from "./studio/useProject";

type Tab = "clipper" | "narrator" | "editor";
type Library = Exclude<Tab, "editor">;

const LIBRARIES: { id: Library; label: string; kind: VideoKind; hint: string }[] = [
  { id: "clipper", label: "Clipper", kind: "source", hint: "Long videos → highlight clips" },
  { id: "narrator", label: "Narrator", kind: "story", hint: "Stories → narrated, captioned videos" },
];
const TAB_KEY = "sectra.tab";
const CLIP_KEY = "sectra.openClip";

function recall(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function forget(key: string) {
  try {
    localStorage.removeItem(key);
  } catch {
    // nothing stored
  }
}

function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // not remembered
  }
}

export function App() {
  const { videos, error, upsert, remove } = useVideos();
  const [tab, setTab] = useState<Tab>(() => {
    const saved = recall(TAB_KEY);
    return saved === "narrator" || saved === "editor" ? saved : "clipper";
  });
  const [library, setLibrary] = useState<Library>(() => (recall(TAB_KEY) === "narrator" ? "narrator" : "clipper"));
  const [selectedIds, setSelectedIds] = useState<Partial<Record<Library, string | null>>>({});
  const [openClip, setOpenClip] = useState<string | null>(() => recall(CLIP_KEY));

  const switchTab = (next: Tab) => {
    if (tab === "editor" && next !== "editor") void flush();
    setTab(next);
    if (next !== "editor") setLibrary(next);
    remember(TAB_KEY, next);
  };
  const open = (clip: Clip) => {
    void flush();
    setOpenClip(clip.id);
    remember(CLIP_KEY, clip.id);
    switchTab("editor");
  };
  const closeProject = () => {
    void flush();
    setOpenClip(null);
    forget(CLIP_KEY);
  };
  const edits = videos.filter((v) => v.kind === "edit");

  const kind = LIBRARIES.find((l) => l.id === library)!.kind;
  const shown = videos.filter((v) => (v.kind ?? "source") === kind);
  const selectedId = selectedIds[library];
  // Until something is picked, show the newest source/story rather than an empty pane.
  const selected = shown.find((v) => v.id === selectedId) ?? (selectedId === undefined ? shown[0] ?? null : null);
  const selectVideo = (id: string | null) => setSelectedIds((current) => ({ ...current, [library]: id }));
  const onDeleted = (id: string) => {
    remove(id);
    if (id === selectedId) selectVideo(null);
  };

  return (
    <div className={`app-shell${tab === "editor" ? " editing" : ""}`}>
      <header className="topbar">
        <nav className="tabs" role="tablist" aria-label="Sectra">
          <span className="brand">Sectra</span>
          {LIBRARIES.map((l) => (
            <button
              key={l.id}
              type="button"
              role="tab"
              aria-selected={tab === l.id}
              className={tab === l.id ? "on" : undefined}
              title={l.hint}
              onClick={() => switchTab(l.id)}
            >
              {l.label}
              <span className="count">{videos.filter((v) => (v.kind ?? "source") === l.kind).length}</span>
            </button>
          ))}
          <button
            type="button"
            role="tab"
            aria-selected={tab === "editor"}
            className={tab === "editor" ? "on" : undefined}
            onClick={() => switchTab("editor")}
          >
            Editor
            <span className="count">{edits.length}</span>
          </button>
        </nav>
        {tab === "editor" && openClip && <StudioBar onClose={closeProject} />}
      </header>
      {tab === "editor" ? (
        openClip ? (
          <ErrorBoundary label="Editor">
            <Studio clipId={openClip} onBrowse={closeProject} />
          </ErrorBoundary>
        ) : (
          <EditorHome
            edits={edits}
            onAdded={upsert}
            onOpen={open}
            onDeleted={(id) => {
              remove(id);
            }}
          />
        )
      ) : (
        <div className="library">
          {library === "clipper" ? (
            <SourcesPanel videos={shown} selectedId={selected?.id ?? null} onSelect={selectVideo} onAdded={upsert} onDeleted={onDeleted} />
          ) : (
            <NarratorPanel videos={shown} selectedId={selected?.id ?? null} onSelect={selectVideo} onAdded={upsert} onDeleted={onDeleted} />
          )}
          <div className="library-main">
            {error && <p className="error">{error}</p>}
            <ClipsPanel video={selected} kind={kind} selectedClipId={openClip} onSelect={open} />
          </div>
        </div>
      )}
    </div>
  );
}
