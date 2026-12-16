# CLAUDE.md — Sectra

Repo-specific facts. The full design is in the approved plan; this file records
what is true _here_ and is expensive to rediscover.

## What this is

Local, single-user web app: download long-form video → Silero VAD → Whisper
transcription → LLM picks highlight clips → edit in the browser → export
captioned MP4. Everything runs in `docker compose`.

| Service    | Entrypoint                          | Port (host) |
| ---------- | ----------------------------------- | ----------- |
| `api`      | `sectra.api_main:create_app` (factory) | 8000     |
| `worker`   | `python -m sectra.worker_main`      | —           |
| `web`      | Vite dev server (`frontend/`)       | 5173        |
| `postgres` | —                                   | 5433        |
| `redis`    | —                                   | 6380        |

Host ports 5433/6380 avoid clashing with other projects' Postgres/Redis on the
defaults. `migrate` runs `alembic upgrade head` once before `api`/`worker` start.

## Architecture

Hexagonal, modelled on `~/Documents/veel/Reva`. **Dependency rule: adapters →
application → ports → domain.** The domain imports nothing outward.

```
backend/sectra/
├── api_main.py / worker_main.py   # entrypoints
├── domain/        # models, enums, services (pure logic), exceptions
├── ports/         # Protocols: input/ (use cases), output/ (repos, queue, progress, providers)
├── application/   # services implementing input ports, dto/, prompts/
├── adapters/
│   ├── input/     # rest/ (FastAPI routers, SSE), worker/ (Redis stream consumer)
│   └── output/    # persistence/, queue/, events/, (later: llm/, stt/, vad/, media/, …)
├── config/        # settings.py, container.py (API + shared), worker_container.py
└── utils/
```

ruff `TID251` bans importing `sectra.adapters` outside composition roots
(`config/container.py`, `config/worker_container.py`, `config/engine_container.py`,
the entrypoints, `alembic/`). Adapters may import each other. **Add to `per-file-ignores` rather
than working around the rule.**

## Jobs

- Every pipeline stage is a `Job` row in Postgres plus a message `{job_id}` on a
  Redis stream (`JobType.stream`). Consumer group `workers`.
- `PipelineDispatcher.run_job` never raises for a failure inside a job — it
  records `failed` + `error` — so the consumer always acks after it returns.
- Crash recovery: the worker has a **stable consumer name** (`WORKER_NAME`). On
  start it replays its own un-acked messages (`XREADGROUP … 0`) before reading new
  ones. `attempts` counts deliveries; past `JOB_MAX_ATTEMPTS` the job is failed.
  (Single worker, so no `XAUTOCLAIM`; add it if a second worker is ever run.)
- **Redis reads must not time out client-side**: the shared client has
  `socket_timeout=None` (redis-py 8 defaults to 5 s, and a briefly busy loop then killed
  the whole worker mid-XREADGROUP). A consumer catches Redis timeouts/connection errors
  and retries with backoff (1→30 s) instead of dying; `worker_main` still exits if any
  consumer task ends, and compose restarts `worker`/`api` (`restart: unless-stopped`).
- Keep CPU work off the event loop in the worker: ANALYZE parses the transcript, selects
  clips and builds 50 EDLs (+ auto zooms) in `asyncio.to_thread`.
- Shutdown: SIGTERM drains in-flight jobs for up to 30s, then cancels them
  (they stay pending → replayed). `stop_grace_period: 40s` in compose.
- Deleting a video cascades to its jobs; a running job notices its row is gone (the
  dispatcher polls every 3 s), cancels its handler (ffmpeg/Rhubarb are killed, Kokoro stops
  between sentences), acks, and deletes whatever it re-created under `data/videos/<id>/`.
  Before this, a deleted story kept narrating and blocked the next one on `jobs:analysis`.
- Progress: dispatcher saves + publishes `JobEvent` on Redis pub/sub
  `job-events`; `GET /api/events` relays it as SSE (`event: job`).

## Pipeline (so far)

`INGEST` (yt-dlp, URL only; only with `TRANSCRIPT_FIRST=false`, see below) → `NORMALIZE` → `PREPARE` → `VAD` → `TRANSCRIBE` →
`ANALYZE`; `JobType.next_stage` chains
them, and the dispatcher queues the next stage / marks the video `ready` or
`failed`. Uploads skip `INGEST` (the API streams the raw request body — no
multipart — to `raw.<ext>`). Retrying a failed job reuses the same job row.

Files live in `data/videos/<video_id>/` (`VideoFile` enum): `raw.*` exists only
until normalization; `source.mp4` (short side ≤ 1080, H.264/AAC/yuv420p — stream
copied when already compliant; **the editor plays it directly** — there is no proxy
any more: encoding one took ~1 h on a 6 h video), `audio.wav`
(16 kHz mono), `peaks.json` (20/s, 0..1), `thumbnail.jpg`, `speech.json` (VAD
segments), `transcript.json` (segments → words, seconds on the source timeline).
Sizing rules are pure functions in `domain/services/media_rules.py`.

Transcript-first (URLs, `TRANSCRIPT_FIRST=true`, the default; uploads unchanged):
- `PROBE` → (`ANALYZE` | `INGEST_AUDIO` → `VAD` → `TRANSCRIBE` → `ANALYZE`) →
  `FETCH_SEGMENTS`; all three new stages are on `jobs:ingest`. Code:
  `application/services/transcript_first_service.py`.
- **Handlers can route:** a `StageHandler` returns a `JobType` (queue that next),
  `STOP` (mark the video ready) or None (the type's `next_stage`). PROBE picks
  ANALYZE/INGEST_AUDIO; ANALYZE returns FETCH_SEGMENTS for segmented videos and skips
  the autopilot hand-on, which FETCH_SEGMENTS does once the footage is on disk.
- PROBE: `extract_info(download=False)`, title/duration/thumbnail, and captions
  (`yt_dlp_adapter.choose_captions`): uploaded captions only in the **spoken** language
  (never a translation), else the automatic `*-orig` track; json3 before vtt.
  `captions_to_transcript.parse_captions` (pure) makes `transcript.json` + a
  `speech.json` from the words; fewer than 20 words ⇒ the audio path. The caption path
  has no `peaks.json` (no ‼ marks; auto zoom skips loudness).
- Automatic captions have no punctuation: segments also break on any ≥ 0.2 s pause once
  6 s long (max 12 s), and a word-timed word ends when it could have been said, not at
  the next word (so pauses exist). Checked on real YouTube json3 and vtt.
- `Video.footage` = `full` | `segments`. Segments are `media_assets` rows
  (`kind=segment`, `source_start/end`, `file` relative to the data dir) at
  `videos/<id>/segments/<asset>.mp4` + `.wav`: each clip's footprint ± `SEGMENT_PAD_SECONDS`
  (20), merged within 10 s, normalised like `source.mp4`. `segment_planning` fetches only
  spans no **single** segment covers (a clip never straddles two files).
- `FootageResolver.locate(video, start, end)` → `Footage(video, audio, offset)`: source t
  is at `t - offset` in that file. Export (always the timeline path for segmented videos;
  `assign_footage` sets each speed piece's file/offset), tracking (local span, shots back
  in source time) and the Studio (`/api/videos/{id}/footage` via `preview/footage.ts`, the item's offset
  on every `currentTime`) all go through it. Missing footage ⇒ `FootageMissingException`
  (422) at request time; `POST /api/videos/{id}/segments {start,end}` / MCP
  `fetch_footage` queue an extra FETCH_SEGMENTS (`payload.spans`, no pad, no hand-on).
- yt-dlp sections: `download_range_func` + `force_keyframes_at_cuts`; the file starts at
  0. On a host without Deno, YouTube is throttled to a crawl (a 10 s section took > 4 min).

Speech → text:
- `SileroOnnxAdapter` only yields per-frame probabilities (32 ms frames, v5+
  interface: 64-sample context prepended, state `[2,1,128]`); turning them into
  segments is `domain/services/speech_detection.py`. Model pinned to Silero
  v6.2.3 (checksummed in `Dockerfile.worker`; `make models` for the host).
- `vad_chunking.build_chunks` packs padded segments into ≤ 30 s, non-overlapping
  chunks that break in pauses; silences > 2 s are skipped. Chunks are
  transcribed concurrently (TaskGroup) under the STT semaphore.
- STT adapters return timestamps relative to the chunk; `transcript_merging`
  shifts them onto the source timeline and moves each chunk's first word to the
  VAD onset (Whisper always stamps the first word from 0).
- **Default STT is the native GPU sidecar** `whisper-server/` (mlx-whisper, Metal;
  `make whisper`, 127.0.0.1:9000). Docker on macOS can't reach the GPU, so it runs on
  the host; the worker calls it through `openai_compat` at
  `host.docker.internal:9000/v1`. It implements only what `OpenAICompatSTTAdapter`
  sends (multipart file/model/language) and answers verbose_json with words flattened
  out of mlx's `segments[].words`; one GPU job at a time (asyncio lock). Own uv
  project + tests (`cd whisper-server && uv run pytest`). faster-whisper in the worker
  remains the CPU fallback (`STT_PROVIDER=faster_whisper`).
- Timings on a 5.5 h video, old → new: download 27 min (now yt-dlp
  `concurrent_fragment_downloads=8`), proxy 64 min (removed), CPU Whisper 68 min (GPU).
- STT provider is env-only (`STT_PROVIDER`, `STT_MODEL`, `STT_BASE_URL`, …);
  `Settings` validates it at startup. faster-whisper loads lazily on first use
  and caches weights in the `hf-cache` volume.
- Paths that differ between host and container (`DATABASE_URL`, `VAD_MODEL_PATH`,
  …) are set in compose `environment:`, which overrides `.env`. Don't put them
  back in `.env.example`.

- yt-dlp's `format_sort` `res:1080` uses the **shorter side**, so portrait videos
  are capped correctly. YouTube needs a JS runtime: the worker image ships Deno.
- Packaging: `backend/` is the installable `sectra` package. Main deps = the headless
  engine (yt-dlp, numpy, onnxruntime, faster-whisper, …). Extras: `server` (FastAPI,
  uvicorn, asyncpg, redis) and `post` (playwright). The dev group pulls in
  `sectra-mcp[server,post]` (the distribution is `sectra-mcp`: `sectra` on PyPI belongs to someone else; the import package stays `sectra`). The API image installs `--extra server` and skips the ML
  packages with `--no-install-package`; the worker installs everything plus apt
  `ffmpeg`. Never import worker-only libs outside adapters that only
  `worker_container.py` builds, and never import redis/fastapi outside the server
  composition (`container._redis_infrastructure` imports redis lazily).
- ffmpeg runs as an async subprocess under the shared ffmpeg semaphore; it's
  killed if the job task is cancelled. Progress comes from `-progress pipe:1`.

Clips (ANALYZE):
- `transcript_windowing` splits the transcript into overlapping windows of whole
  segments. `.env` uses `LLM_WINDOW_SECONDS=600`, which needs an 8k context; the
  OpenAI-compatible endpoint can't set `num_ctx` and Ollama defaults to 4k (silently
  truncating), so `.env` points at a derived model `qwen2.5:7b-8k` (Modelfile
  `PARAMETER num_ctx 8192`; check with `ollama ps` → CONTEXT). Windows are sent
  concurrently under the LLM semaphore.
- The LLM answers with **segment ids**, never seconds (`application/prompts/
  highlight_prompt.py`). `clip_candidates.select_clips` resolves ids to
  first-word/last-word times, grows/shrinks on segment boundaries to fit
  `CLIP_MIN/MAX_SECONDS`, drops IoU > 0.5 duplicates (higher score wins), keeps
  `CLIP_MAX_COUNT`.
- Scoring (`domain/services/virality.py`): the LLM rates hook/emotion/payoff/
  standalone/shareability 0-10 and the score is **computed** (weights in
  `RUBRIC_WEIGHTS`) — asked for one 0-100 number, models put everything at 85-95.
  The loudest 20% of segments (mean `peaks.json` level) are marked `‼` in the
  prompt. The top `2 × CLIP_MAX_COUNT` (≤ 20) candidates then get one head-to-head
  ranking request; final score = ½ rubric + ½ rank; malformed ranking → rubric order.
- `POST /api/videos/{id}/analyze` ("Find clips again") re-runs ANALYZE and
  **replaces** the clips, edits included (the UI's form warns first).
- User guidance: `Video.clip_prompt` (migration `0005`; whitespace collapsed, ≤ 1000
  chars) — set on `POST /api/videos` (`clip_prompt`), upload (`?clip_prompt=`) or the
  optional body of `/analyze` (replaces it). It lives on the video because the dispatcher
  creates ANALYZE with no payload. `system_prompt(..., guidance)` /
  `rank_system_prompt(guidance)` add it before "Reply with JSON only."; **empty ⇒ the
  default prompts byte-for-byte** (tested).
- Malformed JSON is retried once per window; if *every* window is malformed the
  stage fails. Provider errors fail it immediately. Re-analysis replaces the
  video's clips (`ClipRepository.replace_for_video`).
- Each clip gets a default `Edl` (`domain/models/edl.py`): one range, 9:16, centre
  crop, caption words copied from the transcript (source time).
- LLM adapters: `openai_compat` asks for `response_format: json_schema` and parses
  leniently (`<think>` blocks, code fences); `anthropic` forces a single tool whose
  `input_schema` is the schema. **The Anthropic SDK v2 is built on `httpx2`** —
  test mocks must use `httpx2.MockTransport`, not `httpx`.

Overlays & music:
- `Edl.overlays` times are on the **output** (clip) timeline, unlike everything
  else; the timeline lane maps them with `outputToSource`. Styles: `OverlayStyle`
  (`title`, `label`).
- Built-in music: 90 CC0 tracks in `assets/music/manifest.json` (source + license
  per track); `make music` (`scripts/fetch_music.py`, stdlib, host Python 3.9-safe)
  downloads them; mp3s are gitignored. Mounted read-only at `/opt/music`
  (`DEFAULT_MUSIC_DIR`). `music_path()` tries uploads first, then built-ins — so
  `save_music` must write to the uploads dir explicitly (it once wrote into the
  built-in folder).
- Music library: `data/music/<8 hex>-<slug>.<ext>`, managed by
  `MusicLibraryService` (`/api/music`, raw-body upload). `Edl.music.file` must
  match a safe-name pattern, and saving a clip checks the file exists. Music time
  = clip output time, looped; the preview approximates ducking with the VAD
  speech map (the render will use a sidechain compressor).

Export (EXPORT job, `jobs:render` stream):
- An export **is** a job: `clip_id` set, `video_id` left null (so a failed render
  never fails the video), payload snapshots the EDL + title. Files go to
  `data/videos/<video_id>/exports/<job_id>.{mp4,srt}`; downloads at
  `/api/exports/<job_id>/{video,subtitles}`. No exports table.
- `domain/services/render_planning.plan_render` resolves the EDL to output
  pixels/time (`framing`, `caption_pages`, `edl_timing` are exact ports of the
  frontend's `studio/model/framing.ts` and `captions.ts`; `edl_timing` was the old editor's `edlOps.ts` — tests mirror the TS cases).
- `adapters/output/renderer/`: `ass_builder` (captions + overlays for libass),
  `srt_builder`, `ffmpeg_command` (one `-ss/-t` input per range → concat → crop →
  scale → subtitles; music `-stream_loop`ed, `sidechaincompress`ed by the voice).
- **libass sizes fonts by Windows ascent+descent**, not the em: ASS size = CSS em
  × 1.562 for Montserrat (measured). Change fonts → re-measure `ASS_SIZE_PER_EM`.
- Inline ASS colours are `\c&HBBGGRR&`; style colours are `&HAABBGGRR`.
- **Host Homebrew ffmpeg has no libass** — the real-render test skips on the host;
  the worker image (Debian ffmpeg) has it. Fonts reach the worker via the
  `./assets/fonts:/opt/fonts` mount (`FONTS_DIR`).
- ffmpeg subprocess handling lives in `adapters/output/media/ffmpeg_process.py`,
  shared by media prep and rendering; both use one ffmpeg semaphore.

Zoom-ins:
- `Edl.zooms` (source time, sorted, non-overlapping): `scale` 1–2 over the framed picture,
  centred on the crop (so on the tracked face); `ramp` 0 = hard punch-in, > 0 = linear push.
  Ignored with `split_screen`. `framing.zoom_at` ≡ `framing.ts zoomAt` (mirrored tests).
- Render: `RenderPlan.zooms` (output time) → after `crop,scale=W:H` the pane gets
  `scale=w='2*trunc(W*Z(t)/2)':…:eval=frame,crop=W:H` with `Z(t)` written flat (one
  `gte*lt` term per zoom, `clip()` ramp for pushes). `subtitles=` comes after, so captions
  never zoom. Needs ffmpeg ≥ 5 (`t` in `scale` with `eval=frame`).
- `domain/services/auto_zoom.py` (pure) places them: hook push, punches alternating on
  sentence changes every 3–6 s, ×1.3 on loud stretches (`peaks.json`, clearly above the
  clip's median), ×1.25 on the payoff (last sentence). Priority energy > payoff > hook >
  beats; pieces < 0.8 s dropped. `POST /api/clips/{id}/auto-zoom` returns them unsaved
  (the editor's "Auto zoom" applies them as one undo step).

Automatic edit → outbox (`AUTO_ZOOM`, `AUTO_TRACK`, `AUTO_EXPORT`):
- ANALYZE adds zooms to each clip, then hands clips on best first with `rank = i+1`:
  `request_tracking(auto_rank=…)` (never reuses a job) or `request_export(outbox_rank=…)`.
- An `auto_rank` TRACK job applies the shots to the clip **in the worker** (nobody has it
  open) and queues the export; if tracking fails (no faces, tracker error) it exports
  centre-cropped anyway.
- An `outbox_rank` EXPORT also copies the mp4 to
  `<OUTBOX_DIR>/<video title> [<id8>]/<NN> <caption>.mp4` + `.json` sidecar (caption,
  rank, score, ids, `posted`, `failures`). Names via `domain/services/outbox_naming.py`
  (Windows-safe, ≤ 120 chars, ` (2)` on collision); the **sidecar holds the exact
  caption** and is written last. Default `OUTBOX_DIR` = `<DATA_DIR>/outbox` = `./data/outbox`.
- `Clip.caption` (LLM: hook line + 3–5 hashtags; editable in the Export tab, sent as
  `caption` on `PUT /api/clips/{id}`, omitted = unchanged). Migration `0004`.
- 50 clips: `CLIP_MAX_COUNT=50`, `LLM_CLIPS_PER_WINDOW=5`, `CLIP_MAX_OVERLAP=0.2`. Only the
  top 20 (by rubric) go to the head-to-head ranking (context size); the rest follow in rubric
  order and are never scored above a ranked clip.

Poster (`sectra/poster/`, script `sectra-poster`, host only — it drives your Chrome):
- Part of the backend package (`[post]` extra = playwright); tests in `tests/poster/`.
  `poster/` at the repo root only keeps `.env`, `profiles/` (gitignored — logged-in
  sessions), `logs/` and `state.json`; `config._root()` uses it when present, else
  `POSTER_HOME`, else `SECTRA_HOME/poster`. Playwright with the installed Chrome
  (`BROWSER_CHANNEL=chrome`), one persistent profile per platform.
- `sectra-poster login <platform>` opens **plain Chrome** (not Playwright-driven) on that
  profile for a by-hand login; `sectra-poster serve [--dry-run]` (`make poster`) posts
  Post-button clips right away; `sectra-poster run [--dry-run] [--once]`
  (`make poster-schedule`) posts the automatic outbox on schedule; `sectra-poster status`.
- Sidecars carry `aspect`: only 9:16 is a YouTube Short (`#Shorts` tag, 180 s limit); other
  shapes post to YouTube as normal videos (`video_info.SHORT_FORM_ONLY`).
- Platforms: youtube, tiktok, instagram, **x**, facebook (`PLATFORMS` in `poster/.env`;
  default the first four). X text is cut to 280 chars (`platforms/x.py fit_text`).
- **Post button**: `POST /api/clips/{id}/post` = an EXPORT with `outbox_rank=0` plus
  `post_now`, `description` (= clip **title** + `Clip.post_caption`, joined by
  `outbox_naming.post_description`) and `platforms` (`POST_PLATFORMS`) in the
  payload and sidecar. `post_caption` (migration `0006`) is the card's free-text field
  ("#lacy"); the optional body `{post_caption}` saves it on the clip, omitted = keep. `serve` polls every 5 s and posts each `post_now` clip to each
  named platform it has enabled (no schedule/cap); `run` skips `post_now` clips.
  `GET /api/clips/{id}/post` reads the sidecar back (204 if never posted); the card polls it.
- The sidecars are the queue's state (`posted`/`failures`/`blocked` per platform);
  `state.json` only keeps each platform's planned next slot and a `paused` reason.
  Login/captcha pages pause the platform (no evasion) and, for Post clicks, write
  `blocked[platform].reason`; errors **after** the upload starts count as a failure
  (`MAX_FAILURES` → `gave_up`), errors before it (site slow, browser won't start) don't.
  Failures back off (serve: 1 min doubling; run: 15 min).
- `schedule.py` (pure): `POSTS_PER_DAY` (10) spread over `ACTIVE_HOURS` (9-23) with ±25%
  jitter; cap reached → next day's opening.
- `poster delete [--platform P] [--check | --yes] [--limit N]` (`deleting.py`) takes down
  only what the sidecars record as posted: YouTube/X by the saved link (Studio "Delete
  forever"; X caret → Delete), TikTok by caption in Studio's content list (skipped unless
  exactly one row matches). Default lists only; `--check` opens each delete dialog and
  cancels; `--yes` deletes and writes `deleted[platform]` (keeps `posted`, so nothing is
  re-uploaded). Its selectors were written without a live check — verify with `--check`.
- Selectors live at the top of each `platforms/*.py`; failures save a screenshot to
  `poster/logs/`. They will need updating when the sites change.

Face tracking (TRACK job, `jobs:tracking` stream):
- "Face tracking" checkbox → `POST /api/clips/{id}/tracking` → a TRACK job over the clip's
  bounds ± 2 s. A queued/running/succeeded job that covers the ranges is **reused**.
  The worker writes `data/videos/<video_id>/tracking/<job_id>.json`; the **editor**
  applies it to the EDL (`GET /api/tracking/{job_id}` → `mergeTracking`), so autosave
  can't clobber it. Trimming past `tracking.span` re-tracks and keeps the old shots.
- `OnnxFaceTrackerAdapter`: ffmpeg streams 25 fps `bgr24` (long side ≤ 1280) → YuNet
  faces → greedy IoU tracker → Light-ASD scores per frame from 112 px grayscale crops +
  MFCC (`python_speech_features`, must match training). It holds its own semaphore, not
  the ffmpeg one (the decode lasts the whole job). ~0.6–1.2× realtime on CPU.
- Light-ASD is PyTorch-only upstream: `Dockerfile.worker`'s `asd-export` stage converts
  it with `scripts/export_light_asd.py` (pinned commit, checksummed weights, ONNX vs torch
  check), so torch never reaches the runtime image. Its audio encoder's `MaxPool3d` on
  4-D input doesn't export; the script swaps in the equivalent `MaxPool2d`.
- `speaker_shots.build_shots` (pure): joins track pieces of one person, picks the top
  positive score per frame (held through silence), merges shots < 1.5 s.
- `Edl.tracking.shots` are source time with x/y only; **zoom is shared** (`edl.crop.scale`)
  so the crop size never changes and the render switches position with a step
  expression in the crop filter (`RenderPlan.crop_moves`) — no extra inputs.
  `framing.crop_at` ≡ `framing.ts cropAt`. Tracking on ⇒ `split_screen` is ignored.
- The first shot starts **exactly** at `span.start` (other shot times are rounded to ms)
  and the span start is rounded to ms; `edl_rules` allows 1 ms. (A rounded first shot vs
  an unrounded span once made every autosave of a tracked clip 422.)
- The editor waits for autosave (`whenSaved`) before `POST …/tracking`, since the server
  tracks the clip's *saved* bounds. A queued job shows "waiting for the worker…".

Streamer mode (`Edl.facecam`):
- `Facecam(x, y, scale)` = the source window (4:3, centre + zoom) shown in a fixed box at
  the bottom right: 40% of the frame's shorter side wide, 4% inset (`framing.pip_box` ≡
  `framing.ts pipBox`, `facecam_window` ≡ `facecamWindow`, mirrored tests). Main frame =
  the normal `crop` (gameplay); zooms apply to it only.
- Facecam set ⇒ split and tracking are ignored (`tracking_on` is false); the toolbar keeps
  the three exclusive. Render: `[cut]split=2[main][cam]` → gameplay pane, `crop,scale`
  facecam → `overlay` → `subtitles` (captions stay on top). `RenderPlan.pip`; not part of
  `crops` (the pane height divides by `len(crops)`).
- Preview: a `.pip` canvas fed from the one `<video>` (like the split's bottom pane); its
  pointer handlers `stopPropagation` so dragging it pans the facecam, not the gameplay.

## Narrator (stories)

The UI has two tabs: **Clipper** (everything above) and **Narrator**. A story is a `Video`
with `kind = "story"` and `story: StorySpec` (JSONB, migration `0007`); its `source.mp4`
is *built*, then it joins the clipping pipeline, so the editor/render/outbox/poster are
shared. The frontend filters `GET /api/videos` by `kind` per tab.

Standalone edits (`kind = "edit"`, `edit_project_service.py`): an upload with `?kind=edit`
(MCP `new_edit`) runs NORMALIZE → PREPARE → VAD → TRANSCRIBE → ANALYZE like any upload;
a URL (`POST /api/videos {kind: "edit"}`) runs PROBE first, which keeps the platform's
captions as `transcript.json` and routes to INGEST (whole video, `footage` stays full);
PREPARE then goes straight to ANALYZE when a transcript exists (no STT),
but PREPARE (wrapped by `after_prepare`) makes **one** clip of the whole file in the frame
closest to its shape (`frame_for`), captions style `none`, so the Studio can open it while
it transcribes; ANALYZE (`AnalysisRouter` → `add_words`) only puts the transcript's words
on items that have none (compare-and-set, retried). No clip finding, no outbox; "find clips
again" is refused. A silent upload fails NORMALIZE: silent footage goes in through the
Media drawer.

- Pipeline: `NARRATE` → `COMPOSE` → `PREPARE` → `VAD` → `TRANSCRIBE` → `ANALYZE`
  (`_NEXT_STAGE`; all on `jobs:analysis`). `AnalysisRouter` (the ANALYZE handler) sends
  stories to `StoryClipService` instead of clip finding. `POST /api/stories` queues NARRATE.
- NARRATE (`StoryNarrationService`): `story_text.clean_for_speech` → optional LLM polish →
  Kokoro → `narration.wav` (24 kHz) → Rhubarb → `lipsync.json` (only with a character).
  Saves the narration length in `video.duration`; COMPOSE cuts `source.mp4` to exactly that.
- **Polish is shaped for a 7B model**: ~500-word chunks rewritten as *plain text*
  (`LLMPort.complete_text`, not JSON), each kept only if `rewrite_ok` (70–140% of the
  words); title/caption is a separate tiny JSON call. Any LLM failure falls back to the
  user's text — the stage never fails because of the LLM.
- COMPOSE: black 1080×1920 (`-f lavfi color`, `-tune stillimage`) or a gameplay clip from
  the library (chosen file / random in category / random), random offset, looped if short.
- Story ANALYZE: `story_parts.split_parts` cuts at pauses into parts ≤
  `STORY_PART_MAX_SECONDS` (140: X without Premium; Reels/Shorts allow 180) that tile the timeline. Each
  part: `Edl.for_span` + title overlay (Part 1: title, else "Part N") + `edl.character` +
  `captions.y` just above the head. One 7B JSON call per 60 lines picks expressions
  (`moods`), merged by `character_timeline.merge_moods`; malformed ⇒ neutral. Parts go to
  the outbox in order (`outbox_rank = part`) when AUTO_EXPORT/AUTO_TRACK is on.
- **Captions `y`** (`Captions.y`, `RenderPlan.caption_y`): bottom edge of the caption block
  as a fraction of the height; ASS `\an2\pos`, CSS `padding-bottom: (1-y)·100cqh`. None =
  the style's own spot (so clipper clips are unchanged).
- Kokoro: `kokoro-onnx` int8 model + voices, checksummed in `Dockerfile.worker`,
  `make models` for the host. Voices in `domain/models/story.py VOICES` (the API image
  validates without Kokoro). Rhubarb 1.14.0 (Linux zip, checksummed) lives in
  `/opt/rhubarb` with its `res/` folder; it runs with `--dialogFile` (the known text).

Characters (`assets/characters/<name>/`, drawn by `scripts/make_characters.py`, stdlib):
- Layers on one 1000×1500 canvas (`CANVAS_ASPECT` 2:3): `base/<emotion>.svg` (figure +
  eyes, no mouth), `mouth/{A..H,X}.svg` (Rhubarb shapes), `blink.svg`, `preview.svg`.
  White figures with near-black outlines; the guy's dark hair/beard have a grey rim so
  they read on black. Change the script and re-run `make characters`.
- `domain/services/character_timeline.py` ≡ `editor/character.ts` (mirrored tests): box
  geometry, mouth at t (binary search), moods, **deterministic blinks** (Park–Miller, exact
  in JS doubles), idle bob. All source time; the render maps output→source with
  `edl_timing.output_to_source`.
- Render: `character_frames.write_character_video` rasterises each layer once with
  `resvg-py` (cv2 decodes the PNG), composites BGRA frames at 30 fps and pipes them into
  ffmpeg (`run_ffmpeg_fed`) → `<export>.character.mov` (qtrle, alpha); the main command
  overlays it after crop/zoom and before `subtitles=` (`bob_margin` rows pad the box).
- Preview: `CharacterLayer` mounts every layer once and toggles `visibility` (no flicker);
  drag moves it. Mouth cues come from `lipsync.json` (editor assets `mouthCues`).

Background library (gameplay for stories): `data/backgrounds/<category>/<8hex>-<slug>.mp4`,
video only, short side ≤ 1080. `BACKGROUND` jobs (`jobs:ingest`, no video/clip id) download
via yt-dlp or take an upload from `data/backgrounds/.incoming/<job_id>/`, re-encode to
`.partial.mp4`, then rename (a story never picks a half-written clip). A failed upload keeps
its scratch file so Retry works. `GET /api/backgrounds` lists ready clips + unfinished jobs
(`JobRepository.list_by_type`).

## Headless engine + MCP (`sectra-mcp`, the PyPI package)

- `sectra/mcp_main.py`:
  - `sectra-mcp`: the stdio server
  - `sectra-mcp --http`: streamable HTTP on `127.0.0.1:8765/mcp`
  - `sectra-mcp models`: downloads every model
  - `sectra-mcp doctor`: checks ffmpeg/libass, Deno, models and the LLM settings
- `config/engine_container.py` builds the same `Container` + `WorkerContainer` in one
  process with `QUEUE_BACKEND=memory`:
  - SQLite at `SECTRA_HOME/sectra.db`
  - data in `SECTRA_HOME/data`
  - `SECTRA_HOME` defaults to `platformdirs.user_data_dir("sectra")`
  - `engine_settings()` sets defaults only for keys that are absent from both the
    environment and `.env`
- `container.Infrastructure` = queue + progress + consumer factory:
  - Redis streams/pub-sub for Docker
  - `InProcessBroker`/`InProcessConsumer`/`InProcessProgressAdapter` for the engine
- Crash recovery in the engine: on start, `JobRepository.list_unfinished()` is re-queued
  with `JobScheduler.requeue` (attempts kept).
- Persistence is dialect-neutral (`models.Json` = JSONB on Postgres / JSON on SQLite,
  `UtcDateTime`; window function instead of `DISTINCT ON`):
  - the engine creates tables with `ensure_schema` (create_all)
  - Docker keeps alembic
  - repository tests run on both dialects (`db_sessionmaker`; Postgres is skipped when
    it is down)
- `adapters/output/models/model_store.py`: the same sha256 pins as
  `Dockerfile.worker`, plus Rhubarb's Windows/macOS zips. Light-ASD has no download
  yet (it is built by Docker), so face tracking is unavailable headless until
  `light_asd.onnx` is placed in the models folder. Copy it out of a built worker:
  `docker compose cp worker:/opt/models/light_asd.onnx <SECTRA_HOME>/models/`.
- Bundled assets: the wheel `force-include`s `../assets/{fonts,characters}` and the
  music manifest as `sectra/assets/`. `config/paths.assets_dir()` falls back to the
  repo's `assets/`.
- MCP tools live in `adapters/input/mcp/server.py`:
  - they call input ports only (`SectraPorts`), like the REST routers
  - they return compact dicts
  - `wait_for_job` follows a whole pipeline (until the video is ready/failed) with
    progress notifications
  - the MCP SDK is v2 (`mcp.server.mcpserver.MCPServer`; FastMCP is gone)
  - tests use `mcp.Client(server)` in-process
- Releases: `.github/workflows/publish.yml` (trusted publishing, no tokens). Tag `vX.Y.Z`
  equal to `backend/pyproject.toml` `version` → PyPI; "Run workflow" → TestPyPI. The build
  job lints, builds, refuses model/data files in the sdist and checks the wheel's assets.
  `hatch_build.py` copies `../assets/*` into `sectra/assets/`; the sdist includes only the
  package (it once swept in 180 MB of `backend/models/`).
- ffmpeg filter option paths go through `ffmpeg_command.filter_path` (escaped and
  single-quoted). Unescaped, a Windows drive's `C:` broke `subtitles=`.

## Timeline (projects; replacing the EDL)

- `domain/models/timeline.py` ≡ `frontend/src/studio/model/types.ts`. Project time places
  items; footage-bound data (zooms, tracking shots, caption words) stays in **source time**
  on each `VideoItem`. Keyframe `at` is seconds after the item's start.
- Speed = `SpeedStep`s → constant-rate pieces (`timeline_timing.pieces`); preview and render
  play the same pieces. The main track is ordered: every op ends in `relayout`, which puts
  each clip `gap` seconds after the previous one (gap 0 = back to back; a transition
  overlaps instead, and a clip with a gap > 0 loses its transition; the first never has
  one). Gaps render black + silent (`timeline_command._gap`). `duration` = where the last
  **picture** ends (main track, video layers, stickers, text; audio never lengthens it).
- Free placement: `place_main`/`placeMain` drops a main clip at a time (refused over
  another clip) and recomputes gaps; `close_gaps`/`closeGaps` packs it again (MCP
  `move_item start=`, `close_gaps`). The Studio's `edit()`/`liveEdit()` run every change
  through `ops.holdMain`, so trimming, cutting or deleting a clip never slides the others
  (Python ops and MCP don't hold: there, deleting closes up). `setTransition` zeroes the gap.
- `domain/services/timeline_layers.py` ≡ the layer half of `uiOps.ts` (`move_to_layer`,
  `set_layer`, `extract_audio`, `place_footage` ≡ `dropMedia`'s footage branch). MCP:
  `move_item track_id=<id|"new">`, `add_footage track_id=` (exact time on main / full frame
  on a layer), `add_audio video_id= source_in= track_id=`, `set_layer`, `extract_audio`,
  `set_captions x=`; `get_project` names each track's `layer` ("Video 2") and shows `gap`.
- Pure ops in `timeline_ops.py` ≡ `studio/model/ops.ts`; `timing`, `keyframes`, `looks`
  likewise. **Shared cases** in `frontend/src/studio/model/cases.json` run in both
  `test_timeline_timing.py` and `model.test.ts` — add a case there, not in one suite.
- `Clip.timeline` (nullable) + `Clip.version` (migration `0008`). Until a clip is edited as a
  timeline it is derived from its EDL (`clip_project.project_of`, **deterministic** item
  ids `<clip8>t000`/`i000` so an MCP agent can address them across reads); autopilot still
  writes the EDL it starts from. `ClipRepository.save_timeline(id, t, version)` is
  compare-and-set (returns None if someone saved first); `save()` never touches either.
- `ProjectService` (`/api/clips/{id}/project` GET/PUT `{timeline, version}`, `…/undo`,
  `…/redo`; MCP `get_project`/`put_timeline`/every edit tool): validates, saves with the
  version, keeps an in-memory undo history per clip (100). A stale version →
  `ConflictException` → 409. Templates: `templates/<name>.json` (footage stripped,
  `domain/services/templates.py`), `/api/templates`, `…/project/template`.
- Preview-only jobs on `jobs:preview`: `FRAME` (one PNG from the real renderer,
  `/api/clips/{id}/frames?at=` → `/api/frames/{job}`; kept: 200) and `BEATS`
  (`beat_detection.py`, pure: onset envelope → autocorrelation tempo with a 120 BPM prior →
  phase grid; cached in `beats/<music-file|asset-id>.json`). `IMPORT_MEDIA` (`jobs:ingest`):
  `/api/media/upload?filename=` (raw body) → `media/<id>.mp4|png|m4a` + a library
  `media_assets` row (`video_id` null); audio gets beats on import. Items refer to it as
  `asset_id`; stills are inputs with `-loop 1`.
- `POST /api/videos/{id}/clips {start,end,title}` makes a hand-picked clip (≥ 1 s).
  `PATCH /api/clips/{id}` sets title/caption/post_caption without an EDL.
- Export: a clip with a timeline snapshots `timeline` in the EXPORT payload and renders via
  `timeline_planning.plan_timeline` → `renderer/timeline_command.py`; otherwise the old EDL
  path. `render_frame` = the same graph with output `-ss` + one frame (MCP preview).
- Render graph: one `-ss/-t` input per speed piece (setpts + chained `atempo`), framing as
  before in **item time**, look via `eq` + `colortemperature`, keyframed layers via
  `rotate`/`scale eval=frame`/`overlay` expressions, `xfade`/`acrossfade` for transitions,
  text animations in ASS (`build_timeline_ass`), ducked audio items through
  `sidechaincompress`. The narrator's clock is `map_to_source(plan.character_map, t)`.

## Things that will bite you

- **`rotate` with `c=none` smears:** it leaves the reused frame buffer unpainted, so a
  keyframed rotation drew every earlier angle into the corners. Use `c=black@0`.
- **Frame-evaluated zoom must centre by hand:** after `scale=…:eval=frame`, `crop`'s
  `iw/ih` (and its default centring) keep the configured size, so a plain `crop=W:H`
  cropped the **top-left**. `_zoom` writes `x/y` from `t` with the same factor as the scale.
- **`xfade` needs one timebase:** after a concat the stream is AVTB while a fresh item is
  1/fps, and xfade refused to configure. Main-track items end in
  `format=yuv420p,setsar=1,fps=…,settb=AVTB`.
- **One-frame grabs at the very end write nothing:** `-ss` exactly on the last frame's
  time gives an empty output; `_frame_seek` seeks to the frame's middle (floor·fps − ¼).
- **MCP SDK hides exception text:** anything but `ToolError` becomes a generic message.
  `_SectraServer` turns `AppException`/`ValueError`/`TimeoutError`/`FileNotFoundError`
  into `ToolError(f"{tool}: {cause}")` so agents see why an edit was refused.
- **Never `loseContext()` the preview canvas:** a canvas keeps one WebGL context for life,
  and StrictMode remounts reuse it, so the next `Compositor` couldn't compile a shader.
  `dispose()` deletes its program/buffer/textures instead.
- **Docker on Windows/macOS sends no file events into bind mounts:** Vite polls with
  `VITE_POLL=1` and uvicorn `--reload` with `WATCHFILES_FORCE_POLLING` (both in compose);
  without them the dev servers kept serving stale code.
- **The MCP session manager runs in its own task** (`api_main` lifespan): entered in the
  lifespan and left from another task, anyio refused ("exit cancel scope in a different
  task"), which broke every API test that ran the lifespan.
- **SSE and shutdown:** `/api/events` never ends, so uvicorn must run with
  `--timeout-graceful-shutdown` (set in compose and `Dockerfile.api`); without it
  every reload/stop hangs while a browser tab is open.
- **Redis pub/sub ignores the db number:** tests on db 15 still share channels with
  the running app. Give pub/sub tests their own channel
  (`RedisPubSubProgressAdapter(redis, channel)`).

## Conventions

- ruff: `E,F,I,N,UP,B,SIM,TID`, line 100, py312; N818 ignored (`App*Exception` names).
- pytest: `asyncio_mode = "auto"`, session-scoped loop, `pythonpath = ["."]`.
- App code only calls `logging.getLogger(__name__)`; setup is in `config/logging_config.py`.
- Async everywhere. Blocking libs go through a thread pool; each external
  resource gets an `asyncio.Semaphore` inside its adapter.

## Tests

`make test` (or `docker compose up -d postgres redis && cd backend && uv run pytest`).
Persistence/Redis tests hit the compose services: Postgres db `sectra_test`
(created by `tests/conftest.py`, schema from ORM metadata, tables truncated per
test) and Redis db 15 (flushed per test). Application tests use the in-memory
fakes in `tests/unit/fakes.py`. Media tests generate clips with the host's
`ffmpeg` (`tests/unit/media_samples.py`).

## Frontend

Three tabs (`App.tsx`): **Clipper** and **Narrator** are libraries (source list left, clip /
part cards right); clicking a card opens it in **Editor** (`frontend/src/studio/`, the
Studio), remembered in localStorage. With nothing open, Editor shows `panels/EditorHome.tsx`:
"New edit" uploads a video with `?kind=edit` and lists those projects; the Studio's back
arrow closes the project and returns there. Direction contract:
`.impeccable/surfaces/frontend-src-studio.md` (Edits-style conventions, own icons in
`studio/icons.tsx` — never Instagram/Meta artwork).

Studio:
- `model/` is the mirrored pure logic (types, ops, timing, keyframes, looks, framing,
  captions, character, text animation, narrator clock) plus `uiOps.ts` (duplicate,
  replace footage, ramps — UI-only, validated by the server on save).
- `store.ts`: one zustand store; zundo tracks **only `timeline`**. `edit(fn)` = one undo
  step (an `OpError` becomes a toast, nothing changes); drags use `liveEdit()` (edits
  without history, one step on `commit`). `useProject` autosaves 700 ms after the last
  edit (never mid-drag) with the version; 409 → "Edited elsewhere" with Load theirs /
  Keep mine; while saved it polls the project every 3 s so MCP edits show up live.
- Preview (`preview/`): `scene.ts` (pure, tested) turns the timeline at t into panes +
  textured quads exactly as `timeline_planning` does (crop window → zoom about the
  window centre → pane, split halves, facecam box, transitions as xfade draws them);
  `compositor.ts` draws them with WebGL2, the look as ffmpeg's `eq` (luma/chroma) then
  `colortemperature` (`kelvinToRgb` ≡ kelvin2rgb). Text, captions and the narrator are DOM
  on top (Montserrat in `cqmin`, like the ASS). `media.ts` keeps one hidden element per
  item near the playhead: paused → seeked to the exact frame; playing → rate = speed
  piece, re-seeked only past 0.3 s drift; the playing main video **is the clock**.
- `footage.ts` resolves an item's file (`/footage` for segmented sources); a stretch that
  isn't downloaded shows a hatched notice with "Download it" (FETCH_SEGMENTS ±20 s).
- Timeline (`timeline/`): fixed centre playhead, the film moves (drag/scroll scrubs,
  ctrl+wheel zooms); filmstrip thumbnails are grabbed in the browser (`thumbs.ts`, one
  hidden video per file, grid-quantised times); pills coloured by item type; edges snap to
  the playhead, beats and other edges.
- Layers: free tracks are layers. `ops.add`/`insertVideo` (and Python `_track`) put a new
  item on the first track of its kind that is free over its span, else a new track on top;
  `uiOps.moveToLayer` (vertical drag in the timeline; "new" below the last lane; video
  clips move between the main track and video layers, keeping full frame) and
  `setTrackFlags` (lane head mute/hide). An emptied layer is removed. Labels "Video N" /
  "Audio N" count in drawing order (higher draws on top). Item drags listen on `window`:
  moving to another lane re-creates the pill, which loses its pointer capture (the drag
  never committed, so never saved).
- Audio: the Audio tool opens the drawer in `audio` mode (your imported audio, music, the
  sound of a whole video); "Extract audio" (`uiOps.extractAudio`, normal speed only) copies a
  clip's sound to an audio item with the same `asset` (a `video_id` is allowed:
  `source_videos` includes audio items, `assign_footage` maps them onto segments) and mutes
  the clip.
- Captions are DOM over the preview (never in the WebGL frame) and burned in only by the
  export. Dragging sets `captions.x`/`y` (bottom centre, ASS `\an2\pos`, clamped so the
  block stays inside); double-click retypes a page (`uiOps.rewritePage`: same count keeps
  timings, else spread evenly within one clip). Imported clips get words from
  TRANSCRIBE_MEDIA (`media_transcription_service.py`, VAD → chunked STT on the file →
  `media/<id>.transcript.json`; `POST /api/media/{id}/transcribe`, `GET …/transcript`; the
  Captions sheet's "Transcribe"; MCP `caption_imported_clips`).
- Drag and drop: every media-drawer entry is `draggable` (`timeline/mediaDrag.ts` keeps a
  resolver, since words may still be loading; the dataTransfer only carries a marker type).
  The timeline shows a ghost where it lands and calls `uiOps.dropMedia`: footage on the main
  track at the drop time if free (else the nearest cut), on a video lane full frame if free
  (else a new layer), below the lanes a new layer; sounds on the audio lane dropped on if
  free, else the first free. Lanes are listed video → text → stickers → audio
  (`laneOrder`, display only).
- Dock: default tools with nothing selected, the item's own row when selected; tools
  open the right sheet (`panels/Sheet.tsx`), media opens the left drawer.
- Keys: space play, ←/→ frame (shift = 1 s), ctrl+z / ctrl+shift+z, S split,
  Delete, +/- zoom, Esc closes.
- Sources take several URLs at once (one per line); each is a separate `POST /api/videos`.
- Clip cards have one-click **Post** (`panels/useClipPosting.ts`): render into the
  outbox, then per-platform chips (posted with link, gave up, needs `sectra-poster
  login`, waiting) from polling `GET /api/clips/{id}/post`. Blocked while the open clip
  has unsaved edits. Renders and downloads live in the Studio's Export sheet.
- Sources has a "What kind of clips?" field sent with every URL/upload; "Find clips
  again" opens a form prefilled with the video's `clip_prompt`.

UI checks without a desktop browser: run Playwright headless in Docker on the web
container's network (so `localhost:5173` is Vite and its host check passes):
`docker run --rm --network container:sectra-web-1 -v <dir>:/ui
mcr.microsoft.com/playwright/python:v1.64.1-noble sh -c 'pip install
--break-system-packages playwright==1.64.1 && python /ui/script.py'`. Its
Chromium plays the H.264 proxy fine.

On the Windows dev machine Node 24 is on the host and `frontend/node_modules` is
installed, so `npx vitest run` / `npx tsc -b` work from `frontend/` without Docker.
Elsewhere run npm inside the `web` container (`docker compose exec web npm …`);
its `node_modules` is an anonymous volume, so after changing dependencies run
`docker compose up -d --build web`.
