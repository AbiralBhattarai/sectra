import { useRef, useState, type KeyboardEvent } from "react";
import { Icon, type IconName } from "../Icon";
import { CaptionEditor } from "./CaptionEditor";
import { CharacterEditor } from "./CharacterEditor";
import { ExportPanel } from "./ExportPanel";
import { MusicEditor } from "./MusicEditor";
import { OverlayEditor } from "./OverlayEditor";
import { useEditor } from "./store";
import { ZoomEditor } from "./ZoomEditor";

const TABS: Record<string, { label: string; title: string; icon: IconName }> = {
  captions: { label: "Captions", title: "Captions", icon: "captions" },
  narrator: { label: "Narrator", title: "Narrator", icon: "person" },
  overlays: { label: "Text", title: "Text overlays", icon: "text" },
  zooms: { label: "Zoom", title: "Zoom-ins", icon: "zoom" },
  music: { label: "Music", title: "Background music", icon: "music" },
  export: { label: "Export", title: "Export", icon: "export" },
};
type Tab = "captions" | "narrator" | "overlays" | "zooms" | "music" | "export";

/** The editor's tools: one panel at a time, picked from a rail of icons. */
export function SidePanel() {
  const [tab, setTab] = useState<Tab>("captions");
  const overlayCount = useEditor((s) => s.edl?.overlays.length ?? 0);
  const hasMusic = useEditor((s) => s.edl?.music != null);
  const zoomCount = useEditor((s) => s.edl?.zooms.length ?? 0);
  const hasNarrator = useEditor((s) => s.edl?.character != null);
  const rail = useRef<HTMLElement>(null);
  // The Narrator tab only exists for clips that have a narrator (stories).
  const tabs = (Object.keys(TABS) as Tab[]).filter((key) => key !== "narrator" || hasNarrator);
  const current = tabs.includes(tab) ? tab : "captions";
  const badge = (key: Tab) =>
    key === "overlays" && overlayCount > 0
      ? overlayCount
      : key === "zooms" && zoomCount > 0
        ? zoomCount
        : key === "music" && hasMusic
          ? 1
          : null;

  // Arrow keys move between tabs, as in any tab list.
  const onKeyDown = (event: KeyboardEvent) => {
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = tabs[(tabs.indexOf(current) + step + tabs.length) % tabs.length];
    setTab(next);
    rail.current?.querySelector<HTMLButtonElement>(`[data-tab="${next}"]`)?.focus();
  };

  return (
    <aside className="side-panel">
      <section className="side-content" role="tabpanel" id={`panel-${current}`} aria-labelledby={`tab-${current}`}>
        <header>
          <h2>{TABS[current].title}</h2>
        </header>
        {current === "captions" && <CaptionEditor />}
        {current === "narrator" && <CharacterEditor />}
        {current === "overlays" && <OverlayEditor />}
        {current === "zooms" && <ZoomEditor />}
        {current === "music" && <MusicEditor />}
        {current === "export" && <ExportPanel />}
      </section>
      <nav className="rail" role="tablist" aria-label="Editor tools" aria-orientation="vertical" ref={rail} onKeyDown={onKeyDown}>
        {tabs.map((key) => {
          const count = badge(key);
          return (
            <button
              key={key}
              id={`tab-${key}`}
              data-tab={key}
              type="button"
              role="tab"
              aria-selected={current === key}
              aria-controls={`panel-${key}`}
              tabIndex={current === key ? 0 : -1}
              onClick={() => setTab(key)}
              title={TABS[key].title}
            >
              <Icon name={TABS[key].icon} size={18} />
              {TABS[key].label}
              {count != null &&
                (key === "music" ? (
                  <span className="badge dot" aria-label="A track is set" />
                ) : (
                  <span className="badge">{count}</span>
                ))}
            </button>
          );
        })}
      </nav>
    </aside>
  );
}
