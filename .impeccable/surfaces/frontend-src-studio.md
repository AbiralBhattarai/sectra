---
version: 1
slug: "frontend-src-studio"
primary_target: "frontend/src/studio"
related_targets: ["frontend/src/App.tsx"]
---

# Studio (Editor tab) — surface brief

Scope: `frontend/src/studio` — the full-screen project editor that replaces the per-clip
editor, plus the Clipper/Narrator library views that open into it. Mode: **Operate**.
Build path: code-led (Operate surface).

Audience and job: one self-hosting creator at a desk, cutting short vertical (and now
horizontal) videos from AI-picked clips; sometimes an agent edits the same project over
MCP while the UI is open. Task: trim, rearrange, ramp, layer text/stickers/PiP, add and
snap music, grade, check the frame, export/post. Constraints: desktop only, preview ≡
render, no Instagram/Meta names, logos, icons or artwork.

## Direction contract

THESIS: The playhead stands still and the film moves under it — one fixed centre
playhead over a thumbnail filmstrip, tools in a dock that changes with the selection.
Refuses the tiled NLE pane-grid (bin / viewer / inspector / timeline all open at once).

OWN-WORLD: Near-black stage (#0A0A0B) so footage reads true; graphite chrome
(#141416 / #1C1C1F / #26262A hairlines); white type at three opacities; white selection
frame with heavy grab handles. Colour encodes item type only: text amber, sticker
rose, overlay teal, audio green, voice violet. Pills with 8px radii, filmstrip tiles
edge to edge, authored 1.75px round-cap icons. One primary action: a white Export pill.

STORY: The creator sees their clip big and dark, scrubs by dragging the film, taps a
clip to get its tools, and trusts that what plays is what exports.

FIRST VIEWPORT: 52px top bar (tabs left, title + save state centre, frame picker,
undo/redo, Export pill right). Stage fills the middle with the framed preview centred;
timecode/play row under it. Timeline band (~250px) with the centre playhead across all
lanes, ruler on top, filmstrip main track, pill lanes below, "+" at the film's end. Tool
dock (76px) at the bottom. Panels open as a right sheet (340px); media as a left drawer.

FORM: Edits' conventions translated to desktop (pinned), item 1 of 1.
seed: none (pinned)

FINISH: every dock tool opens a working panel with live preview; selection, trim
handles, split, speed, transitions, text, stickers, PiP, audio + beats, looks,
keyframes, captions, frame/crop/zoom/tracking, voiceover, templates, export + post;
autosave with version conflicts surfaced; empty/loading/error/segment-missing states.

Memorable moment: dragging anywhere on the film scrubs it under the still playhead,
thumbnails flowing, preview following frame-accurately.
