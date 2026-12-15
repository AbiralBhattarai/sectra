---
name: Sectra
description: Local, open-source clip editor — long video in, captioned shorts out.
colors:
  desk-black: "#0e1013"
  well-black: "#0b0d10"
  panel-graphite: "#16191e"
  raised-graphite: "#1d2127"
  seam-grey: "#262b33"
  edge-grey: "#363c46"
  paper-white: "#e8eaed"
  pencil-grey: "#9aa1ac"
  placeholder-grey: "#7f8792"
  tally-blue: "#4f8cff"
  tally-fill: "#2c68dc"
  selected-ink: "#1b2433"
  cut-red: "#ff6b6b"
  cut-red-ground: "#3d1d21"
  go-green: "#3ecf8e"
  go-green-ground: "#163527"
  caution-amber: "#f2c94c"
  caution-amber-ground: "#3a321a"
  waveform-slate: "#4b5563"
  overlay-violet: "#3a2f55"
  overlay-violet-edge: "#b197fc"
  zoom-teal: "#1f3f5a"
  zoom-teal-edge: "#74c0fc"
  caption-yellow: "#ffe14d"
typography:
  body:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.4
  control:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
  title:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  headline:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 600
  label:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  hint:
    fontFamily: "Geist, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 500
  timecode:
    fontFamily: "Geist Mono, ui-monospace, monospace"
    fontSize: "12px"
    fontWeight: 400
    fontFeature: "tnum"
  caption-bold:
    fontFamily: "Montserrat, sans-serif"
    fontSize: "7cqmin"
    fontWeight: 800
    lineHeight: 1.15
  caption-clean:
    fontFamily: "Montserrat, sans-serif"
    fontSize: "4.6cqmin"
    fontWeight: 600
    lineHeight: 1.15
rounded:
  hairline: "2px"
  lane: "3px"
  sm: "4px"
  control: "6px"
  card: "8px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "14px"
components:
  button:
    backgroundColor: "{colors.raised-graphite}"
    textColor: "{colors.paper-white}"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "30px"
    typography: "{typography.control}"
  button-primary:
    backgroundColor: "{colors.tally-fill}"
    textColor: "#ffffff"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "30px"
  button-ghost:
    textColor: "{colors.pencil-grey}"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "30px"
  button-danger:
    textColor: "{colors.cut-red}"
    rounded: "{rounded.control}"
    padding: "0 11px"
  input:
    backgroundColor: "{colors.well-black}"
    textColor: "{colors.paper-white}"
    rounded: "{rounded.control}"
    padding: "6px 9px"
  card:
    backgroundColor: "{colors.panel-graphite}"
    textColor: "{colors.paper-white}"
    rounded: "{rounded.card}"
    padding: "10px"
  card-selected:
    backgroundColor: "{colors.selected-ink}"
    textColor: "{colors.paper-white}"
    rounded: "{rounded.card}"
    padding: "10px"
  segmented:
    backgroundColor: "{colors.well-black}"
    textColor: "{colors.pencil-grey}"
    rounded: "{rounded.control}"
    padding: "2px"
  task-status:
    backgroundColor: "{colors.well-black}"
    textColor: "{colors.paper-white}"
    rounded: "{rounded.control}"
    padding: "9px 10px"
  score-high:
    backgroundColor: "{colors.go-green-ground}"
    textColor: "{colors.go-green}"
    rounded: "{rounded.pill}"
    padding: "0 7px"
  chip:
    textColor: "{colors.pencil-grey}"
    rounded: "{rounded.pill}"
    padding: "0 7px"
    typography: "{typography.hint}"
---

# Design System: Sectra

## Overview

**Creative North Star: "The Night Shift Desk"**

Sectra looks like a solo workbench at one in the morning: dense, practical, lit by one cool
lamp. It is a tool the user owns, not a product selling itself, so nothing on screen is
decorative. Three near-black tones make up the desk. One blue marks what is live, selected or
the one thing to do next. The footage in the middle is the brightest thing in the room.

Everything happens in one viewport, a fixed grid with no page scroll:
- across the top, a 48px bar with the wordmark, the Clipper / Narrator switch and the
  Activity tray;
- sources on the left, the editor in the centre, clips on the right;
- the timeline across the bottom.

Panels sit 1px apart, so the desk shows through as hairline seams. Inside the editor, the
preview sits in a recessed well, with a tool panel beside it that switches from a vertical
rail of icons. Density is high and type is small: 14px body, 12–13px controls and labels.

There are two type worlds. The chrome uses Geist, with Geist Mono for anything that ticks.
Inside the video frame, captions and overlays use Montserrat, sized in container units,
because the renderer burns the same font files into the MP4.

Long work is told honestly, everywhere:
- waiting for the worker, working with a percentage and time left, done, or failed with the
  reason and a Retry;
- the Activity tray lists every job in one place, and says when live updates stop arriving.

The user explicitly rejects three looks:
- **SaaS clip-tool gloss:** gradients, glowing purple CTAs, "AI magic" sparkles.
- **Pro NLE overload:** Premiere/Resolve walls of tiny icon-only panels.
- **Social-app playfulness:** bubbly CapCut/TikTok styling, emoji chrome, bouncy motion.

**Key Characteristics:**
- Dark graphite with a faint cool cast; `color-scheme: dark`; themed selection, focus and scrollbars.
- One accent, Tally Blue, for action, selection, focus and progress.
- Quiet bordered buttons by default; one filled primary per area.
- A single-viewport grid of panels with 1px seams; the preview sits in a recessed well.
- Geist for the UI and Geist Mono for timecodes; Montserrat only inside the frame.
- Drawn SVG icons on a 16-unit grid (`src/Icon.tsx`), never emoji or text glyphs.
- Colour-coded timeline lanes, named in a label gutter.

## Colors

A cool graphite desk lit by one blue lamp, with status colours as bright-on-dark pairs.

### Primary
- **Tally Blue** (`tally-blue`): marks what is live or selected:
  - the selected card's border, the active rail icon and the focus ring;
  - progress bars and timeline ranges (16% fill, 30% selected) with their trim handles.
- **Tally Fill** (`tally-fill`): the fill behind white text on primary buttons. It is darker
  than Tally Blue so the text passes AA (5.1:1).

### Neutral
- **Desk Black** (`desk-black`): the app background, showing as the seams between panels.
- **Well Black** (`well-black`): inputs, the preview well, segmented controls and task
  blocks. Darker than the panel, so they read as recessed.
- **Panel Graphite** (`panel-graphite`): every panel's surface.
- **Raised Graphite** (`raised-graphite`): buttons, hovered rows and cards, popovers.
- **Seam Grey** / **Edge Grey** (`seam-grey`, `edge-grey`): 1px borders; Edge Grey for
  controls and anything that needs to stand out from the panel.
- **Paper White** (`paper-white`): primary text.
- **Pencil Grey** (`pencil-grey`): secondary text, at least 5.4:1 on every surface.
- **Placeholder Grey** (`placeholder-grey`): placeholders and disabled text (4.85:1).
- **Selected Ink** (`selected-ink`): the blue-tinted ground behind a selected card or row.

### Status
- **Cut Red** (`cut-red`, on `cut-red-ground`): errors, destructive actions, failed jobs, the playhead.
- **Go Green** (`go-green`, on `go-green-ground`): high scores, posted chips, done, the speech lane.
- **Caution Amber** (`caution-amber`, on `caution-amber-ground`): mid scores, outdated
  renders, unsaved changes, a dropped live connection.

### Timeline lanes
- Each lane type has its own muted ground and a brighter selected edge:
  - **Overlay Violet** for text overlays;
  - **Zoom Teal** for zoom-ins (a push-in's gradient encodes its ramp);
  - four muted grounds for face-tracking shots.
- The waveform is Waveform Slate.

### In-frame (render-matched)
- **Caption Yellow** (`caption-yellow`): the active word in Bold Highlight. Not a UI colour.

### Named Rules
**The One Lamp Rule.** Tally Blue is the only accent in the chrome. A new state needs a
reason before it gets a new hue. Status uses the red/green/amber pairs, and timeline lanes
use their own muted grounds.

**The One Primary Rule.** Each area has at most one filled Tally button: the action that
moves the work forward (Add, Narrate, Render, Post, Auto zoom, Add text, Play). Everything
else is a quiet bordered, ghost or icon button.

**The Footage Is Brightest Rule.** No chrome surface is lighter than Raised Graphite except
text. The preview well is where the eye goes.

## Typography

**UI Font:** Geist (variable, bundled in `frontend/src/ui-fonts`), fallback system-ui
**Numbers that tick:** Geist Mono (`.num`, `.timecode`), tabular
**In-frame Font:** Montserrat 600/800 (`assets/fonts`, shared with the renderer)

**Character:** Geist is a compact, precise sans that stays out of the way; its mono sibling
keeps timecodes and percentages from jittering. Montserrat belongs to the video, not the
interface.

### Hierarchy
- **Title** (600, 15px, −0.01em): the open clip's title in the editor header.
- **Headline** (600, 13px, sentence case): panel and tool-panel titles ("Clips", "Zoom-ins").
- **Body** (400, 14px): default text.
- **Control** (500, 13px): buttons, segmented controls, inputs.
- **Label** (400, 12px, Pencil Grey): field labels, stage text, hints.
- **Hint** (500, 11px): chips, rail labels, counts. Nothing in the chrome goes below 11px.

### Named Rules
**The Two Worlds Rule.** Montserrat appears only inside `.frame`. Its sizes are in `cqmin`,
because the export ports them exactly (`ASS_SIZE_PER_EM`). Never use it for chrome, and never
size in-frame text in px.

**The Ticking Numbers Rule.** Timecodes, durations, percentages and counts use `.num` /
`.timecode` (Geist Mono, tabular), so they don't jump while they change.

## Layout

A fixed, full-height CSS grid. Panels scroll on their own and the page never scrolls.

| Width | Columns | Rows |
|---|---|---|
| Default | `288px | 1fr | 320px` | `48px | 1fr | 236px` |
| ≤ 1366px | `256px | 1fr | 292px` | unchanged |

Inside the editor, from the top:
- a header: the title, its duration and the save status;
- a toolbar:
  - framing on the left: aspect segmented control; for clips also layout (Single / Split /
    Streamer) and the Face tracking toggle with its live progress;
  - editing on the right: Cut, Remove, then Undo/Redo after a divider;
- the body: the preview well (with the transport under it) beside the tool panel. The tool
  panel is 316px wide, or 284px at ≤ 1366px, with a 58px icon rail on its right edge.

The timeline has a 70px lane-label gutter beside the track.

Spacing follows a tight 4px rhythm: 4 inside lists, 6 between inline controls, 8–10 between
cards, 12–14 panel padding. Desktop only: no mobile layout, by product decision.

## Elevation & Depth

Mostly flat. Depth comes from tone: Well Black recesses (inputs, the preview well), Panel
Graphite is the surface, Raised Graphite lifts (buttons, hover, popovers). Shadows appear
only where something truly floats or frames the work:
- the preview frame: a 1px light edge and a soft drop;
- the active mode tab: a small lift;
- the Activity popover: a deep, soft shadow.

## Shapes

Small, consistent corners:
- **8px:** cards, the preview well, the tool panel, popovers;
- **6px:** buttons, inputs, segmented controls, task blocks;
- **4px:** thumbnails, the frame, the waveform well, timeline ranges;
- **3px:** lane blocks;
- **pills:** chips, counts and badges.

Borders are 1px. Selection turns a border Tally Blue and the ground Selected Ink.

## Components

### Buttons
- **Default:** Raised Graphite with an Edge Grey border, 30px tall, 13px/500. Icon + label
  wherever the action has an icon.
- **Primary:** Tally Fill with white text, one per area (see the One Primary Rule).
- **Ghost:** no border or fill, Pencil Grey. For secondary toolbar actions and Cancel.
- **Danger:** ghost in Cut Red, with a red ground on hover. Small and next to what it
  deletes, never a full-width block.
- **Icon button:** 30×30 (24×24 small), transparent, label in `aria-label`.
- **Disabled:** transparent, Seam Grey border, Placeholder Grey text.
- **Small:** 26px tall, 12px.

### Segmented controls and toggles
- **Segmented:** a well with 2px padding; the pressed segment is raised with an Edge Grey ring
  and a Tally icon. Used for aspect and layout.
- **Toggle** (Face tracking): a button with `aria-pressed`; pressed shows a Tally ground and border.

### Status (signature)
- **Progress:** a 4px pill. Determinate, or a sweeping indeterminate bar when the size is
  unknown (queued, starting).
- **Task status:** a recessed block with an icon, the label, % and time left, the bar, then
  either why it's waiting, or the error with Retry. Used for renders, uploads and re-analysis.
- **Activity tray:** the top-bar button shows "N running · M waiting", "All quiet", or a
  warning when live updates drop. Its popover lists every job (running, waiting, failed with
  Retry/Dismiss, done for 90 s), named after its video or clip.
- **Save state:** a check and "Saved" / an amber dot and "Unsaved changes" / a spinner and
  "Saving…" / "Not saved: reason" with Retry.
- **Loading:** shimmer skeletons in the shape of what's coming. Opening a clip lists the parts
  still on their way. The preview shows "Loading video…" / "Buffering…" over the frame after
  a short delay, so quick seeks don't flash it.

### Cards
- **Video and clip cards:** 8px radius, Seam Grey border; hover raises them; selected is a
  Tally border on Selected Ink.
- **Clip cards** hold the title, a score pill (clips only), a two-line hook, the post text and
  the Post button. Post asks for an inline confirmation before it publishes. Below that come
  render progress and the per-platform chips (drawn check / x / lock / spinner icons).
- **Form card:** Raised Graphite. Holds the selected word, text or zoom, with a small Delete
  in its header.

### Inputs
- Well Black fill, Edge Grey border, 6px radius. Focus is a Tally border plus a 3px soft
  Tally ring. Placeholders are Placeholder Grey.

### Navigation
- **Mode switch:** a segmented well in the top bar, with count pills.
- **Tool rail:** a vertical tab list (arrow keys move between tabs) with an 18px icon and an
  11px label. The active tab is raised with a Tally icon; counts show as small Tally badges.

### Timeline (signature)
- **Header:** title, gesture hint, zoom − / + and Fit.
- **Lanes,** each named in the gutter:
  - a ruler;
  - a 64px waveform well with Tally ranges and 9px handles with a grip line;
  - a speech strip;
  - caption blocks (text only where it fits; full text on hover);
  - Text, Zoom and Faces lanes.
- **Playhead:** a 2px Cut Red line with a notch.

### Preview frame (signature)
- A black box with `container-type: size`, so in-frame type scales in `cqmin`. It shows a
  grab cursor for panning the crop.
- Draggable layers (overlays, facecam, narrator) show a dashed outline on hover or selection.

## Do's and Don'ts

### Do:
- **Do** use the CSS variables (`--bg`, `--sunken`, `--panel`, `--raised`, `--border`,
  `--border-strong`, `--text`, `--muted`, `--placeholder`, `--accent`, `--accent-fill`,
  `--ok`, `--warn`, `--danger` and their `-ground`s) rather than new literals.
- **Do** give every long-running task a waiting / working / failed (with Retry) state, and
  report it to the Activity tray via job events.
- **Do** use `Icon` / `Spinner` from `src/Icon.tsx` for every icon.
- **Do** show times on the clip's own clock in the side panel (`clock(sourceToOutput(t))`).
- **Do** size in-frame text in `cqmin` with Montserrat, and update the renderer to match.
- **Do** use `.num` / `.timecode` for anything that ticks.

### Don't:
- **Don't** add SaaS clip-tool gloss: gradients on buttons, glowing purple CTAs, sparkle
  "AI" iconography.
- **Don't** drift into pro-NLE overload: walls of tiny icon-only controls with no labels.
- **Don't** add social-app playfulness: bubbly oversized radii, emoji or text glyphs as
  icons, bouncy motion.
- **Don't** fill more than one button per area with Tally, or put white text on raw Tally
  Blue (3.2:1). Use Tally Fill.
- **Don't** make any chrome surface lighter than the footage, or add a light theme.
- **Don't** use Montserrat or in-frame caption styling outside the preview frame.
