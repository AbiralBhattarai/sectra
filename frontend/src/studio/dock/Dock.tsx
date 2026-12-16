/** The tool dock under the timeline. With nothing selected it offers what can be added
 * and the project-wide tools; with an item selected, that item's own row (and a way
 * back). Actions (Split, Duplicate, Delete) act at once; tools open the right sheet. */

import { Icon, type IconName } from "../icons";
import { deleteItem, split } from "../model/ops";
import { itemEnd } from "../model/timing";
import { duplicate, extractAudio } from "../model/uiOps";
import { useSelection, useStudio, type ToolId } from "../store";

interface Tool {
  id: ToolId | "split" | "duplicate" | "delete" | "replace" | "add" | "overlay-add" | "sticker-add" | "audio-add" | "extract-audio";
  label: string;
  icon: IconName;
}

const DEFAULT: Tool[] = [
  { id: "add", label: "Media", icon: "media" },
  { id: "audio-add", label: "Audio", icon: "music" },
  { id: "text", label: "Text", icon: "text" },
  { id: "captions", label: "Captions", icon: "captions" },
  { id: "overlay-add", label: "Overlay", icon: "overlay" },
  { id: "sticker-add", label: "Stickers", icon: "sticker" },
  { id: "voiceover", label: "Voiceover", icon: "mic" },
  { id: "filters", label: "Filters", icon: "filters" },
  { id: "templates", label: "Templates", icon: "templates" },
  { id: "frame", label: "Frame", icon: "frame" },
];

const NARRATOR: Tool = { id: "narrator", label: "Narrator", icon: "face" };

const VIDEO: Tool[] = [
  { id: "split", label: "Split", icon: "split" },
  { id: "speed", label: "Speed", icon: "speed" },
  { id: "volume", label: "Volume", icon: "volume" },
  { id: "extract-audio", label: "Extract audio", icon: "music" },
  { id: "transition", label: "Transition", icon: "transition" },
  { id: "filters", label: "Filters", icon: "filters" },
  { id: "adjust", label: "Adjust", icon: "adjust" },
  { id: "frame", label: "Frame", icon: "crop" },
  { id: "zoom", label: "Zoom", icon: "zoom" },
  { id: "animate", label: "Animate", icon: "animate" },
  { id: "replace", label: "Replace", icon: "replace" },
  { id: "duplicate", label: "Duplicate", icon: "duplicate" },
  { id: "delete", label: "Delete", icon: "trash" },
];

const BY_KIND: Record<string, Tool[]> = {
  main: VIDEO,
  overlay: VIDEO.filter((t) => t.id !== "transition"),
  text: [
    { id: "edit-text", label: "Edit", icon: "text" },
    { id: "animate", label: "Animate", icon: "animate" },
    { id: "split", label: "Split", icon: "split" },
    { id: "duplicate", label: "Duplicate", icon: "duplicate" },
    { id: "delete", label: "Delete", icon: "trash" },
  ],
  sticker: [
    { id: "animate", label: "Animate", icon: "animate" },
    { id: "replace", label: "Replace", icon: "replace" },
    { id: "split", label: "Split", icon: "split" },
    { id: "duplicate", label: "Duplicate", icon: "duplicate" },
    { id: "delete", label: "Delete", icon: "trash" },
  ],
  audio: [
    { id: "split", label: "Split", icon: "split" },
    { id: "volume", label: "Volume", icon: "volume" },
    { id: "beats", label: "Beats", icon: "beats" },
    { id: "duplicate", label: "Duplicate", icon: "duplicate" },
    { id: "delete", label: "Delete", icon: "trash" },
  ],
};

export function Dock() {
  const selection = useSelection();
  const tool = useStudio((s) => s.tool);
  const playhead = useStudio((s) => s.playhead);
  const hasNarrator = useStudio((s) => s.timeline?.character != null);
  const tools = selection ? BY_KIND[selection.kind] : hasNarrator ? [...DEFAULT, NARRATOR] : DEFAULT;

  const run = (id: Tool["id"]) => {
    const s = useStudio.getState();
    const item = selection?.item;
    switch (id) {
      case "add":
        s.setDrawer("add");
        return;
      case "overlay-add":
        s.setDrawer("overlay");
        return;
      case "sticker-add":
        s.setDrawer("sticker");
        return;
      case "audio-add":
        s.setTool(null);
        s.setDrawer("audio");
        return;
      case "extract-audio": {
        if (!item) return;
        let created: string | null = null;
        const ok = s.edit((t) => {
          const [next, id] = extractAudio(t, item.id);
          created = id;
          return next;
        });
        if (ok && created) {
          s.select(created);
          s.notify("The clip's sound is on its own audio layer now");
        }
        return;
      }
      case "replace":
        s.setDrawer("replace");
        return;
      case "split":
        if (item && s.edit((t) => split(t, item.id, s.playhead)[0])) s.notify(null);
        return;
      case "duplicate":
        if (item) s.edit((t) => duplicate(t, item.id));
        return;
      case "delete":
        if (item && s.edit((t) => deleteItem(t, item.id))) s.select(null);
        return;
      default:
        s.setTool(tool === id ? null : id);
    }
  };

  const canSplit = selection ? playhead > selection.item.start + 0.05 && playhead < itemEnd(selection.item) - 0.05 : false;

  return (
    <nav className="dock" aria-label="Tools">
      {selection && (
        <button type="button" className="dock-back" onClick={() => useStudio.getState().select(null)} title="Back to all tools">
          <Icon name="back" size={22} />
          <span>Done</span>
        </button>
      )}
      <div className="dock-tools">
        {tools.map((t) => (
          <button
            key={t.id}
            type="button"
            className={`dock-tool${tool === t.id ? " on" : ""}${t.id === "delete" ? " danger" : ""}`}
            disabled={t.id === "split" && !canSplit}
            title={t.id === "split" && !canSplit ? "Move the playhead inside the selected item to split it" : undefined}
            onClick={() => run(t.id)}
          >
            <Icon name={t.icon} size={22} />
            <span>{t.label}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}
