# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Creators who self-host Sectra (open source, MIT) to make short-form vertical video:
people running clipping channels from long videos (podcasts, streams, interviews) and
people running "faceless" story channels. One person runs one install on their own
desktop or laptop. They are comfortable running `docker compose` but are not
necessarily professional video editors.

## Product Purpose

Sectra turns long videos into short, captioned clips, and written stories into narrated
multi-part videos, all on the user's own machine. It finds the moments, edits them and,
when the user wants, posts them.

A session succeeds in either of two modes, and the product must serve both equally:

- **Autopilot:** drop in sources, let automatic zooms, face tracking, export and the
  outbox/poster do the work, and only check in.
- **Hands-on:** review what the AI picked, keep the best, and spend real time editing
  each clip by hand.

## Positioning

A local, open-source alternative to hosted AI clippers. Every stage runs on hardware
the user controls: download, VAD, transcription, LLM clip-picking, editing, rendering
and posting. Cloud model APIs are optional adapters, never required. The same pipeline
handles both clips and stories, and everything ends in one shared editor, render and
outbox.

## Operating Context

- Tabs today: **Clipper** (sources → clips → editor → timeline → export) and
  **Narrator** (story text → narration → parts, plus the gameplay background library).
- Long jobs (hours for long sources) run in the background. The UI follows them live
  over SSE, so a lot of time is spent watching progress and coming back later.
- Output goes to TikTok, YouTube Shorts, Instagram Reels, X and Facebook through the
  outbox folder and the `poster` host tool (Playwright, logged-in browser profiles).
- Clips are edited in the browser: trim/split, 9:16 / 1:1 / 16:9 crop, captions, text
  overlays, music with ducking, zoom-ins, face tracking, split screen, streamer
  facecam, and a lip-synced stick narrator for stories. Renders reproduce the preview
  exactly (same fonts, same maths).

## Capabilities and Constraints

- **Desktop only.** Used in a desktop or laptop browser. Mobile layouts are out of
  scope.
- **Local-first.** Runs on the user's machine in Docker. No hosted or cloud-only
  features, and no accounts. Cloud LLM/STT providers stay optional.
- Single user, single install. Each install may be driven by the UI, by an agent over
  MCP, or by both at once. There are no roles, teams or sharing.
- Stack is settled: React 19 + Vite + zustand/zundo in `frontend/`. The timeline is
  custom-built, not a library.
- Preview and render must stay identical. Anything shown in the editor has to be
  reproducible by the ffmpeg/libass renderer.
- **Frames:** 9:16 is the default. 4:3 and 16:9 can be chosen per project, and 1:1 is
  kept for existing clips. Clip lengths are the same for every frame.
- **Two ways to run it, one core:**
  - The full app: Docker, with the web UI.
  - A **headless MCP server on PyPI** (`sectra-mcp`), with no UI and no Docker: SQLite,
    an in-process job queue, ffmpeg from PATH, and models downloaded on first use.
- **Every capability is an MCP tool**, usable from Claude or any coding agent: library
  and pipeline, editing and render, narrator and libraries, and posting. Agents edit
  through small, validated timeline operations, with a get/put of the whole timeline
  for full control.
- **Transcript-first ingest:**
  - For a URL, Sectra reads the platform's own captions without downloading the video.
    It finds clips in those captions and then downloads only the clip segments. The
    platform captions are used as they are.
  - With no captions, it downloads the audio only and transcribes it with Whisper before
    fetching segments.
  - Uploads keep the full pipeline.
- **Planned (decided, being built):**
  - A third section, **Editor**, replaces the per-clip editor everywhere. It is a
    full-screen, multi-track video editor following Instagram Edits' conventions, for
    montages, deep polish of one clip, from-scratch edits and templates.
  - v1 tools:
    - cuts, transitions and speed ramps
    - text, stickers and picture-in-picture layers
    - audio tracks, voiceover and beat snapping
    - filters, adjustments and keyframes
  - Every clip becomes a project in this editor, and autopilot builds those projects.
  - Clipper and Narrator become libraries that open into Editor.
- Terminology: *source/video*, *clip*, *story*, *part*, *EDL* (a clip's edit decision
  list), *outbox*, *poster*, *background library*. Narrators are Sam, Jane, George and
  Anna Stick.

## Brand Commitments

- The name is **Sectra** and it is settled.
- Bundled caption font: Montserrat (SemiBold, ExtraBold, `assets/fonts`). It is used
  for captions in the preview and the render. Changing it means re-measuring
  `ASS_SIZE_PER_EM`.
- Stick-figure narrator characters (`assets/characters/`, drawn by
  `scripts/make_characters.py`): white figures with near-black outlines.
- No logo or visual identity for the app UI has been set.
- **The UI follows Instagram Edits' conventions** (pinned by the user): its interaction
  model, layout logic, density and dark ground, translated to desktop. It never uses
  Instagram or Meta names, logos, icons or artwork.

## Evidence on Hand

- Working product, README feature list, and the CLAUDE.md architecture notes.
- 90 CC0 music tracks (`assets/music/manifest.json`, with source and licence for each).
- There are no users, testimonials, benchmarks or showcase exports yet. Do not invent
  any.

## Product Principles

1. **Your machine, your clips.** Never add a dependency on a hosted service. Local is
   the default path, not the fallback.
2. **Autopilot and hands-on are equals.** Every automatic step leaves a result the user
   can inspect and edit, and every manual tool works on what the automation produced.
3. **What you see is what renders.** The preview is a promise about the exported file.
4. **Long jobs stay legible.** Background work always shows where it is and what
   failed, and can be retried without starting over.
5. **Built for repeat use.** A creator runs this daily across many clips. Speed,
   keyboard flow and density matter more than first-run spectacle.
