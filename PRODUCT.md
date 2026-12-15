# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Individuals who want to make short clips from long videos without buying or subscribing to
clipping software. Each user runs Sectra for themselves, on their own machine, to feed their
own social accounts (YouTube Shorts, TikTok, Instagram Reels, X, Facebook). They are creators
or would-be clippers, not video professionals. They are comfortable running
`docker compose`, but are not expected to know an NLE.

## Product Purpose

Sectra turns long-form video into captioned vertical clips, and written stories into
narrated, multi-part shorts, entirely on the user's machine. It ingests a URL or upload,
finds speech (Silero VAD), transcribes it (Whisper), has an LLM propose and rank highlight
clips, lets the user edit them in a browser editor, then exports captioned MP4s to an
outbox that a separate poster can upload.

A good session is **curate, then post**. Automation drafts the clips: picks moments, scores
them, adds zooms, tracks faces and writes captions. The user then reviews, tweaks and chooses
what goes out. Time is meant to go into the clip list and the editor, judging and refining.
Babysitting the pipeline is not the point.

## Positioning

A free, MIT-licensed, open-source alternative to paid clipping services. The whole pipeline
(LLM, speech-to-text, TTS, rendering, posting) runs locally with no account and no per-clip
cost; cloud model APIs are optional. Because the user owns every stage, the output is fully
editable (an edit decision list, not a baked render), and the same editor serves both
clipped videos and narrated stories.

## Operating Context

- Single user, local web app at `localhost:5173`, backed by Docker services (API, worker,
  Postgres, Redis) plus host sidecars (GPU Whisper server, poster).
- Long jobs: ingesting and transcribing a multi-hour source can take tens of minutes. Progress
  arrives live over SSE. Users queue sources and come back later.
- Two tabs: **Clipper** (sources → clips → editor) and **Narrator** (story text → narrated
  parts over black or gameplay footage, with a lip-synced stick narrator).
- Output goes to the outbox folder and the poster CLI, which posts on a schedule or on the
  clip card's one-click **Post**. Platform logins, captchas and posting failures show up as
  per-platform status chips.

## Capabilities and Constraints

- Editor: live preview, trim/split/delete ranges, 9:16 / 1:1 / 16:9 crop with zoom, face
  tracking, split-screen and streamer (facecam) modes, editable word-level captions with
  presets, text overlays, background music with ducking, zoom-ins, undo/redo, autosave.
- Custom timeline: canvas waveform plus range, speech, caption, overlay and zoom lanes.
- Export renders with ffmpeg + libass and must match the preview exactly (fonts, caption
  pagination, crop). Preview logic and renderer are mirrored ports.
- **Local-first and private (binding):** no accounts, cloud dashboards, telemetry or hosted
  services in the UI.
- **Desktop browser only (binding):** laptop/desktop screens; mobile layouts are out of scope.
- Stack: React 19 + TypeScript + Vite, zustand (+ zundo for undo), plain CSS
  (`frontend/src/styles.css`). No component library.

## Brand Commitments

- Name: **Sectra**.
- **Dark UI (binding):** the interface stays dark so footage and colour read true.
- Narrator characters are named Sam, Jane, George and Anna Stick
  (`assets/characters/`).
- Bundled caption font is Montserrat (`assets/fonts/`); the export depends on it.

## Evidence on Hand

- Built-in music: 90 CC0 tracks with source and license per track
  (`assets/music/manifest.json`).
- Measured pipeline timings on a 5.5 h source, documented in `CLAUDE.md`.
- No testimonials, user counts, press or benchmarks against competitors exist. Do not invent
  them.

## Product Principles

1. **Automation drafts, the user decides.** Every automatic choice (clip, score, zoom, track,
   caption) arrives visible and editable, and nothing ships without the user able to change it.
2. **What you see is what exports.** The preview is a contract with the render. A UI that
   shows something the export won't reproduce is a bug.
3. **Free and yours.** No paywalled-feeling tiers, upsells, accounts or phoning home. The tool
   respects that it runs on the user's hardware.
4. **Long jobs stay legible.** Show multi-minute work honestly (stage, progress, failure,
   retry) so the user can leave and come back.
5. **Footage first.** Chrome recedes so the video, captions and framing are what the user
   judges.
