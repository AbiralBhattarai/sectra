/** The right sheet: the open tool's panel. */

import { Icon } from "../icons";
import { useStudio, type ToolId } from "../store";
import { AdjustPanel, AnimatePanel, FiltersPanel, FramePanel, SpeedPanel, TransitionPanel, VolumePanel, ZoomPanel } from "./ClipPanels";
import { ExportPanel } from "./ExportPanel";
import { AudioPanel, BeatsPanel, CaptionsPanel, EditTextPanel, NarratorToolPanel, TemplatesPanel, TextPanel, VoiceoverPanel } from "./MorePanels";

const PANELS: Partial<Record<ToolId, { title: string; body: () => React.ReactNode }>> = {
  audio: { title: "Audio", body: () => <AudioPanel /> },
  beats: { title: "Beats", body: () => <BeatsPanel /> },
  text: { title: "Text", body: () => <TextPanel /> },
  "edit-text": { title: "Edit text", body: () => <EditTextPanel /> },
  captions: { title: "Captions", body: () => <CaptionsPanel /> },
  transition: { title: "Transition", body: () => <TransitionPanel /> },
  filters: { title: "Filters", body: () => <FiltersPanel /> },
  adjust: { title: "Adjust", body: () => <AdjustPanel /> },
  voiceover: { title: "Voiceover", body: () => <VoiceoverPanel /> },
  templates: { title: "Templates", body: () => <TemplatesPanel /> },
  frame: { title: "Frame", body: () => <FramePanel /> },
  speed: { title: "Speed", body: () => <SpeedPanel /> },
  volume: { title: "Volume", body: () => <VolumePanel /> },
  animate: { title: "Animate", body: () => <AnimatePanel /> },
  zoom: { title: "Zoom", body: () => <ZoomPanel /> },
  export: { title: "Export", body: () => <ExportPanel /> },
  narrator: { title: "Narrator", body: () => <NarratorToolPanel /> },
};

export function Sheet() {
  const tool = useStudio((s) => s.tool);
  const panel = tool ? PANELS[tool] : null;
  if (!panel) return null;
  return (
    <aside className="sheet" aria-label={panel.title}>
      <header className="sheet-head">
        <h2>{panel.title}</h2>
        <button type="button" className="icon-button" title="Close" onClick={() => useStudio.getState().setTool(null)}>
          <Icon name="close" />
        </button>
      </header>
      <div className="sheet-body">{panel.body()}</div>
    </aside>
  );
}
