---
name: Sectra
description: Local short-form video clipper and editor; the playhead stands still and the film moves under it.
colors:
  stage: "#0a0a0b"
  chrome: "#141416"
  raised: "#1c1c1f"
  raised-2: "#232327"
  line: "#26262a"
  line-strong: "#36363c"
  ink: "rgb(255 255 255 / 94%)"
  ink-2: "rgb(255 255 255 / 66%)"
  ink-3: "rgb(255 255 255 / 50%)"
  primary-white: "#ffffff"
  primary-white-hover: "#e8e8e8"
  c-text: "#f5b544"
  c-sticker: "#f06a8a"
  c-overlay: "#3fc7c0"
  c-audio: "#5bd17a"
  c-voice: "#a58bfa"
  danger: "#ff6b63"
  ok: "#5bd17a"
  caption-highlight: "#ffe14d"
typography:
  headline:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "18px"
    fontWeight: 650
    lineHeight: 1.4
  title:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.4
  body:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.4
  label:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "12.5px"
    fontWeight: 600
    lineHeight: 1.4
  micro:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "11.5px"
    fontWeight: 400
    lineHeight: 1.4
    fontFeature: "tnum"
  frame-title:
    fontFamily: "Montserrat, sans-serif"
    fontSize: "5.5cqmin"
    fontWeight: 800
    lineHeight: 1.15
  frame-label:
    fontFamily: "Montserrat, sans-serif"
    fontSize: "4cqmin"
    fontWeight: 600
    lineHeight: 1.15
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
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "10px"
  xl: "12px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "14px"
  lg: "18px"
  xl: "24px"
components:
  button-export:
    backgroundColor: "{colors.primary-white}"
    textColor: "{colors.stage}"
    rounded: "{rounded.pill}"
    padding: "8px 18px"
  button-export-hover:
    backgroundColor: "{colors.primary-white-hover}"
  button-default:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "7px 12px"
  button-default-hover:
    backgroundColor: "{colors.raised-2}"
  button-icon:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.pill}"
    padding: "6px"
  input:
    backgroundColor: "{colors.stage}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "7px 10px"
  chip:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "6px 11px"
  chip-on:
    backgroundColor: "{colors.primary-white}"
    textColor: "{colors.stage}"
  tab:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.pill}"
    padding: "7px 12px"
  tab-on:
    backgroundColor: "{colors.raised-2}"
    textColor: "{colors.ink}"
  dock-tool:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.xl}"
    height: "64px"
    width: "74px"
  timeline-pill:
    rounded: "{rounded.md}"
    padding: "0 8px"
    typography: "{typography.label}"
  sheet:
    backgroundColor: "{colors.chrome}"
    width: "340px"
  drawer:
    backgroundColor: "{colors.chrome}"
    width: "330px"
---

# Design System: Sectra

## Overview

**Creative North Star: "The Still Playhead"**

The playhead stands still and the film moves under it. Sectra's editor is a dark cutting room translated from a phone editor's conventions to the desktop: one fixed centre playhead over a thumbnail filmstrip, pill lanes beneath it, a bottom dock whose tools swap to the selected item's, a right sheet per tool and a left media drawer. It refuses the tiled NLE pane grid; only one panel opens at a time.

The chrome recedes so footage reads true. Everything outside the frame is near-black and graphite, white type at three opacities, hairline borders. Colour appears only to say what kind of item a lane pill is. White is the one emphasis: the selection frame, the playhead, trim handles, and a single filled Export pill. Dense and quiet, built for daily repeat use.

Inside the frame is a different contract: it must match the ffmpeg/libass render pixel for pixel, so in-frame type is Montserrat sized in container units and laid out at export resolution.

**Key Characteristics:**
- Near-black stage, graphite chrome, white type at three opacities.
- Colour marks item type only (text, sticker, overlay, audio, voice).
- One white filled primary pill per view.
- Fixed centre playhead; the film moves, not the cursor.
- system-ui chrome; Montserrat only in the frame.
- Own 24px icon set, 1.75px round-cap strokes.

## Colors

A monochrome dark ground with five type-coding hues and two status colours.

### Primary
- **Signal White** (primary-white): the only filled emphasis. Export pill, playhead and its cap, selection polygon and handles, trim handles, active chip, slider thumb, progress fill, focus ring. Hover drops to **Bone** (primary-white-hover). Text on white is the stage black.

### Item-Type Hues
- **Amber** (c-text): text items.
- **Rose** (c-sticker): stickers.
- **Lagoon Teal** (c-overlay): overlays / picture-in-picture.
- **Leaf Green** (c-audio): audio items, beat dots, audio tiles in the drawer.
- **Lilac** (c-voice): voiceover.

Pills mix the hue into chrome: fill 26% hue over chrome, label 30% hue over white, border 55% hue. Untyped items fall back to grey (#8b8b92).

### Status
- **Signal Red** (danger): errors, conflict save state, failed/blocked post chips, delete hover, record.
- **OK Green** (ok): posted chips and high scores. Shares Leaf Green's value.

### Neutral
- **Stage** (stage): app background, the preview surround, input fills. Text on white fills.
- **Chrome** (chrome): top bar, timeline band, dock, sheet, drawer, sources column.
- **Raised / Raised 2** (raised, raised-2): default buttons and hover; active tab, dock tool and segmented option.
- **Hairline / Strong Hairline** (line, line-strong): region dividers; button and input borders, slider track, scrollbar thumb.
- **Ink 94 / 66 / 50** (ink, ink-2, ink-3): primary text; secondary labels and idle tools; tertiary meta, ticks, placeholders, totals.

### In-frame
- **Caption Yellow** (caption-highlight): the active word in the bold-highlight caption style only. It is render content, not chrome.

### Named Rules
**The Type-Only Colour Rule.** A hue from the item-type set appears only where it identifies that item type. Status uses red and green; everything else is white or grey.

**The One White Pill Rule.** Each view has one white filled primary action (Export in the editor, Add / Create in the library form, the render button in the Export sheet). Secondary actions are graphite. Elsewhere white fill only marks state (an on chip, a cut with a transition) or the timeline's own "+" at the film's end.

## Typography

**Chrome Font:** system-ui (with -apple-system, Segoe UI, Roboto, sans-serif)
**In-frame Font:** Montserrat SemiBold 600 / ExtraBold 800 (bundled, the same files the renderer uses)
**Code:** ui-monospace (Cascadia Mono, Consolas)

**Character:** Native, unbranded chrome type that disappears; a heavy geometric sans that belongs to the video.

### Hierarchy
- **Headline** (650, 18px; 20px for the empty-editor heading): library panel titles.
- **Title** (650, 15px): sheet and drawer heads, the brand word (700); bar title 600 at 14px.
- **Body** (400, 14px, 1.4): default; card titles 550–600.
- **Label** (600, 12.5px): sheet section heads in Ink 66, hints, sliders, fields, pill labels (12px).
- **Micro** (11–11.5px, tabular): ruler ticks, dock tool labels, badges, caption times.
- **In-frame** (Montserrat, 1.15): title 800 at 5.5cqmin on a 70% black box; label 600 at 4cqmin with a soft shadow; captions 800 uppercase 7cqmin with a 0.9cqmin black stroke, or 600 at 4.6cqmin clean / boxed.

### Named Rules
**The Two Worlds Rule.** Chrome never uses Montserrat; in-frame text never uses system-ui. The only chrome use of Montserrat is the text-style picker, which previews in-frame type.

**The Export-Pixel Rule.** In-frame text is laid out at the export's pixel size inside a layer that is then scaled to fit the preview (scale = fit), so line breaks match libass. Sizes are in cqmin, wrap width is 86cqw (libass's 7% margins), title boxes use content-box padding. Outlines inside the scaled layer multiply by `--screen-px` to stay 1.5 screen pixels.

**The Tabular Rule.** Every timecode, duration, count, score, tick and slider value uses tabular numerals.

## Layout

Full-height app, no page scroll. A 52px top bar (tabs left, title + save state centred, frame picker, undo/redo, Export right) over the working area.

- **Editor:** a three-column, two-row grid: drawer | centre | sheet over a full-width bottom. The centre is the stage (padding 20px 24px 8px) with the framed preview centred and a transport row (timecode left, play centred, fit right). Bottom: a 250px timeline band (26px ruler, lanes 6px apart) and a 76px dock. Sheet 340px on the right, drawer 330px on the left, each only when open.
- **Library:** a 340px chrome sources column beside a stage-coloured main area (padding 22px 26px); clip cards in an auto-fill grid, min 210px, 18px gaps.
- **Rhythm:** 4 / 8 / 14 / 18 / 24px. Sheets pad 18px at the sides; sections divide with a hairline and 12–14px of vertical padding.
- Desktop only; no mobile breakpoints.

### Named Rules
**The Still Playhead Rule.** The playhead is fixed at the timeline's centre across every lane. Scrubbing moves the film; ctrl+wheel zooms it.

**The One Panel Rule.** Tools open the right sheet and media opens the left drawer; never a floating inspector, never all panes at once.

## Elevation & Depth

Flat tonal layering: stage < chrome < raised < raised-2, separated by hairlines. Shadows are reserved for things that float over footage or lift on hover.

### Shadow Vocabulary
- **Frame drop** (`0 18px 50px rgb(0 0 0 / 60%)`): the preview frame on the stage.
- **Card lift** (`0 12px 28px rgb(0 0 0 / 55%)`): clip thumbnail on hover, with a 2px rise.
- **Toast** (`0 8px 24px rgb(0 0 0 / 45%)`): the white toast pill.
- **Selected ring** (`0 0 0 2px <surface>, 0 0 0 3.5–4px #fff`): selected clip card, active look swatch, Export while its sheet is open.
- **Timeline selection** (`0 0 0 2px #fff`): selected filmstrip clip or pill.

### Named Rules
**The Flat Chrome Rule.** Chrome surfaces never cast shadows; depth comes from tone. Selection is a white ring, not a glow.

## Shapes

Gently rounded, never sharp, never bubbly. Base radius 8px for buttons, inputs, timeline pills and look swatches; 6px for filmstrip clips, thumbnails and trim handles; 10–12px for segmented controls, video cards, dock tools and clip thumbnails; full pills for tabs, chips, badges, the Export pill and the toast. Filmstrip tiles sit edge to edge inside the clip. Missing or pending footage is hatched at 135°.

## Components

### Buttons
- **Shape:** gently curved (8px), 1px Strong Hairline border on Raised; padding 7px 12px; 120ms background/border transitions.
- **Primary (Export pill):** white fill, stage text, full pill, 8px 18px, weight 650; Bone on hover.
- **Icon button:** borderless, round, Ink 66; on hover Ink 94 on Raised.
- **Disabled:** 42% opacity.

### Chips
- **Style:** full pill on Raised with a hairline border, 13px.
- **State:** on = white fill with stage text; posted = OK Green text, failed/blocked = Signal Red text.

### Inputs / Fields
- **Style:** stage fill, Strong Hairline border, 8px radius, 7px 10px; selects use an own chevron.
- **Focus:** border turns 55% white; keyboard focus everywhere is a 2px white outline offset 2px.
- **Sliders:** 3px Strong Hairline track, 14px white thumb; label / track / tabular value in three columns.
- **Segmented:** stage well with hairline border, 10px radius; active option on Raised 2.

### Navigation
- **Tabs:** pill buttons in Ink 66; hover Raised, active Raised 2 with Ink 94; counts in tabular Ink 50.

### Timeline
- **Filmstrip clip:** thumbnails edge to edge, 6px radius; hatched while frames load. Selected: white ring plus 12px white trim handles with a dark grip.
- **Pills:** 8px radius, colour-coded by item type (see Colors); beat ticks inside audio pills.
- **Playhead:** 2px white line with a rounded 12×8px cap, above all lanes.
- **Cuts:** 22px squares between clips; white when a transition exists. **Add:** 34px white square at the film's end.

### Dock
- 76px. Tools are 74×64px stacked icon-over-label (11.5px) in Ink 66, 12px radius; hover Raised, active Raised 2, Delete turns red on hover. With an item selected, a "Done" back button sits left of a hairline.

### Sheet and Drawer
- Chrome panels slide in 16px from their edge over 240ms (`cubic-bezier(0.16, 1, 0.3, 1)`). Head 15px/650 with a close button; sections separated by hairlines.

### Icons
- Own set: 24px grid, 1.75px round-cap, round-join strokes, `currentColor`; fills only where a shape needs weight (play, pause, record). Drawn for Sectra.

## Do's and Don'ts

### Do:
- **Do** keep footage on the stage black (#0a0a0b) and chrome on graphite (#141416).
- **Do** use Ink 94 / 66 / 50 for text hierarchy instead of new greys.
- **Do** colour a timeline pill by its item type and nothing else.
- **Do** keep one white filled primary action per view.
- **Do** size in-frame text in cqmin with Montserrat, inside the export-sized scaled layer.
- **Do** use tabular numerals for all numbers.
- **Do** draw new icons on the 24px grid with 1.75px round-cap strokes.
- **Do** honour reduced motion: animations and transitions collapse to 1ms.

### Don't:
- **Don't** use Instagram or Meta names, logos, icons or artwork.
- **Don't** use an item-type hue for status, emphasis or decoration.
- **Don't** open more than one tool panel, or tile bin / viewer / inspector / timeline at once.
- **Don't** move the playhead to scrub; move the film.
- **Don't** use Montserrat in the chrome or system-ui in the frame.
- **Don't** put shadows on chrome surfaces.
