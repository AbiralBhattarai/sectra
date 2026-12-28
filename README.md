# Sectra

Sectra turns long videos into short, captioned clips, and runs on your own machine.
Paste a YouTube URL or drop in a file. Sectra reads the video's own captions, or
transcribes the speech when there are none, asks an LLM for the best standalone moments,
and lets you polish each clip in a browser editor. For a link, it downloads only the
parts it picked. It exports vertical (or square or landscape) MP4s with captions
burned in.

A second tab, **Narrator**, goes the other way: paste a written story and Sectra narrates
it with a local voice, puts a lip-synced stick figure over black or gameplay footage,
and cuts it into Part 1, Part 2, … ready to post.

Every model can run locally or in the cloud: the LLM through **Ollama** or any
OpenAI-compatible/Anthropic API, and speech-to-text through **faster-whisper** or
any OpenAI-compatible transcription API.

## Features

- **Ingest:** YouTube (or anything yt-dlp supports) or a local upload. For a link, only
  the parts around the chosen clips are downloaded; an upload is kept whole. Video is
  stored with its short side capped at 1080 px.
- **Captions first:** a link's own captions are used as the transcript when it has them,
  so there is nothing to transcribe.
- **Speech detection:** for uploads and links without captions, Silero VAD (ONNX) finds
  speech, so only speech is transcribed.
- **Transcription:** word-level timestamps from local faster-whisper or a cloud API.
- **Highlight finding:** the LLM reads the transcript in overlapping windows and
  proposes clips. Sectra snaps them to sentence boundaries, keeps them 15–60 s,
  removes duplicates and keeps the best 10.
- **Editor:** every clip opens as a project in a full video editor, and so does any
  video you drop on the Editor's "New edit" tile or paste as a link (a normal edit: the
  whole video, its own shape, no clip finding; a link's own captions are reused, anything
  else is transcribed with faster-whisper; captions start off):
  - layers: as many video and audio layers as you need, drag items between them, mute or
    hide a layer
  - clips go anywhere in time: drag a clip along the timeline and the gap plays black;
    drag it up or down to stack it on another video layer; the magnet button closes
    every gap
  - drag anything from the media drawer (videos, imported files, sounds, music) straight
    onto the timeline: it lands where you drop it, on the layer under the pointer
  - audio: import sound effects, voice or songs, use the built-in music, take the sound of
    any video, or extract a clip's sound onto its own layer
  - captions you drag into place and retype right in the preview; burned in only when
    you export
  - a timeline whose playhead stays in the middle while the film moves under it
  - trim, split, reorder, duplicate and replace clips; speed and speed ramps;
    transitions
  - layers: text with in/out animations, stickers, picture-in-picture, keyframes for
    position, size, rotation and opacity
  - audio: music tracks, voiceover recording, beat detection with cuts snapped to the
    beat, ducking under speech
  - looks (filters) and adjustments; 9:16, 4:3, 16:9 or 1:1 frames with crop, zoom-ins,
    split screen, facecam and face tracking
  - captions with style presets and editable words; templates; undo/redo and autosave
  - the preview draws what the export renders (same crop, look and transition maths)
- **Export:** 1080p H.264 MP4 with captions and text burned in (rendered with the same
  fonts as the preview), plus an `.srt` file, from the editor's **Export** sheet.
- **Built-in music:** 90 public-domain (CC0) tracks grouped by mood, with preview, plus
  your own uploads.
- **Narrator:** pasted stories narrated by Kokoro TTS (10 US/UK voices, adjustable
  speed), with an optional LLM polish pass, a talking stick narrator (Sam, Jane, George
  or Anna Stick) lip-synced with Rhubarb and changing expression with the story, and
  automatic splitting into parts that fit Shorts/Reels/X.
- **Background library:** gameplay clips (from a URL or an upload, grouped in
  categories) for stories to play over.

## How it works

```
link with captions ─▶ read captions ─▶ analyze ─▶ fetch the clips' parts ─▶ clips
                      (yt-dlp)          (LLM)       (yt-dlp, ≤1080p)

link without ─▶ audio only ─▶ VAD ─▶ transcribe ─▶ analyze ─▶ fetch the clips' parts ─▶ clips
                (yt-dlp)     (Silero)  (Whisper)     (LLM)      (yt-dlp, ≤1080p)

upload ─▶ normalize ─▶ prepare ─▶ VAD ─▶ transcribe ─▶ analyze ─▶ clips
          (≤1080p)     (proxy,   (Silero)  (Whisper)     (LLM)
                        audio,
                        waveform)

clip ─▶ editor (timeline project, autosaved) ─▶ export (ffmpeg + libass) ─▶ MP4 + SRT

story text ─▶ narrate ─▶ compose ─▶ prepare ─▶ VAD ─▶ transcribe ─▶ split into parts
             (Kokoro,    (black or
              Rhubarb)    gameplay)
```

For a link, Sectra finds the clips before it downloads any video. It reads the captions the
video already has, or downloads just the audio and transcribes it when there are none. Then
it downloads only the parts it picked, with 20 seconds spare on each side
(`SEGMENT_PAD_SECONDS`) so a clip can still be trimmed longer. With a link's own captions
there is no audio to measure, so loud lines aren't flagged. Set `TRANSCRIPT_FIRST=false` to
download the whole video first instead.

A story builds its own `source.mp4` and then joins the same pipeline, so its parts use
the same editor, export, outbox and poster as clips.

Each stage is a background job on a Redis Stream, processed by an async worker.
Progress streams to the browser over Server-Sent Events. A failed stage can be
retried from the UI.

| Service    | What it is                                                     | Host port |
| ---------- | -------------------------------------------------------------- | --------- |
| `web`      | React + TypeScript (Vite)                                      | 5173      |
| `api`      | FastAPI (async), REST + SSE, serves media                       | 8000      |
| `worker`   | Async job runner: yt-dlp, ffmpeg, Silero, Whisper, LLM, render | —         |
| `whisper-server` (native, `make whisper`) | Whisper on the Apple GPU (MLX), outside Docker | 9000 |
| `postgres` | Postgres 17                                                    | 5433      |
| `redis`    | Redis (job queue + progress pub/sub)                           | 6380      |

Postgres and Redis use non-default host ports so they don't clash with other local
instances.

## Requirements

- **Docker** with Compose v2 (Docker Desktop on macOS/Windows). Everything runs in
  containers; no local Python or Node is needed to use the app.
- An **LLM**: either [Ollama](https://ollama.com) running natively, or an API key for a
  cloud provider.
- With the GPU Whisper service, 6 GB of RAM for Docker is enough (Docker Desktop →
  Settings → Resources). That leaves room for Whisper and the LLM on a 16 GB Mac.

## Quick start

```bash
cp .env.example .env      # then pick your LLM, see below
make music                # one-time: download the built-in CC0 music library (~560 MB)
make whisper              # in its own terminal: GPU speech-to-text (Apple Silicon), keep it running
make up                   # = docker compose up -d --build
```

Open **http://localhost:5173**, paste a YouTube URL in the left panel, and watch it
go through the stages. When the clips appear on the right, click one to edit it, and
use the **Export** tab to render it.

```bash
make logs                 # follow the api + worker logs
make down                 # stop (data is kept)
```

The first transcription downloads the Whisper model (~500 MB for `small`) into a
Docker volume, so it is slower than later runs.

### Windows (NVIDIA GPU)

`make whisper` needs Apple Silicon, so on Windows Whisper runs inside the worker
container on CUDA instead. Windows usually has no `make`; the plain commands are below
(PowerShell, from the repo root).

1. Install Docker Desktop (WSL 2 backend) and a current NVIDIA driver; `nvidia-smi`
   should list your GPU.
2. Install [Ollama](https://ollama.com) and create the 8k model (see *Choosing the LLM*):
   ```powershell
   ollama pull qwen2.5:7b
   "FROM qwen2.5:7b`nPARAMETER num_ctx 8192" | Out-File -Encoding ascii Modelfile
   ollama create qwen2.5:7b-8k -f Modelfile
   ```
3. Configure:
   ```powershell
   Copy-Item .env.example .env
   Copy-Item docker-compose.gpu.yaml docker-compose.override.yaml   # GPU for the worker
   ```
   and in `.env`:
   ```env
   STT_PROVIDER=faster_whisper
   STT_MODEL=small            # or medium / large-v3 if your GPU has the memory
   STT_DEVICE=cuda
   STT_CONCURRENCY=1
   LLM_MODEL=qwen2.5:7b-8k
   # optional: keep videos on a roomier drive
   # SECTRA_DATA_DIR=D:/sectra-data
   ```
4. Start it:
   ```powershell
   python scripts/fetch_music.py   # optional, one-time: built-in music library
   docker compose up -d --build
   ```

| `make` target | Plain command                                              |
| ------------- | ---------------------------------------------------------- |
| `make up`     | `docker compose up -d --build`                             |
| `make down`   | `docker compose down`                                      |
| `make logs`   | `docker compose logs -f api worker`                        |
| `make music`  | `python scripts/fetch_music.py`                            |
| `make characters` | `python scripts/make_characters.py`                    |
| `make test`   | `docker compose up -d postgres redis; cd backend; uv run pytest` |
| `make poster` | `cd backend; uv run sectra-poster serve`                   |

After changing `.env`, restart the worker with `docker compose up -d worker`.

## Choosing the LLM

All provider settings come from `.env`. Restart the worker after changing them
(`docker compose up -d worker`).

### Ollama (local, the default)

Ollama should run **natively** (not in Docker) so it can use your GPU / Apple Silicon.
The containers reach it at `host.docker.internal`.

```bash
ollama pull qwen2.5:14b
```

```env
LLM_PROVIDER=openai_compat
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_MODEL=qwen2.5:14b
LLM_CONCURRENCY=1
```

Sectra sends 10 minutes of transcript per request (`LLM_WINDOW_SECONDS=600`), which
needs an **8k context**, but Ollama defaults to 4k and would silently cut the transcript.
The simplest fix is an 8k variant of your model. It shares the same weights, so it costs
no extra disk:

```bash
printf 'FROM qwen2.5:7b\nPARAMETER num_ctx 8192\n' > Modelfile
ollama create qwen2.5:7b-8k -f Modelfile     # then LLM_MODEL=qwen2.5:7b-8k
```

Alternatively, keep the 4k context and set `LLM_WINDOW_SECONDS=300`. On Linux, start
Ollama with `OLLAMA_HOST=0.0.0.0` so containers can reach it.

### OpenAI-compatible cloud (OpenAI, Groq, OpenRouter, LM Studio, vLLM, …)

```env
LLM_PROVIDER=openai_compat
LLM_BASE_URL=https://api.openai.com/v1      # or https://api.groq.com/openai/v1, …
LLM_MODEL=<model-name>                      # any chat model the provider offers
LLM_API_KEY=sk-...
LLM_CONCURRENCY=4
```

### Anthropic (Claude)

```env
LLM_PROVIDER=anthropic
LLM_MODEL=claude-sonnet-5-5
LLM_API_KEY=sk-ant-...
LLM_CONCURRENCY=4
```

## Choosing speech-to-text

### Local on the Apple GPU (default, fastest)

Docker on macOS can't use the GPU, so Sectra includes a small native Whisper service
(`whisper-server/`, [mlx-whisper](https://pypi.org/project/mlx-whisper/)) that runs next
to Ollama. Start it with `make whisper` and keep it running. The first request downloads
`whisper-large-v3-turbo` (~1.6 GB) into your Hugging Face cache.

```env
STT_PROVIDER=openai_compat
STT_BASE_URL=http://host.docker.internal:9000/v1
STT_MODEL=mlx-community/whisper-large-v3-turbo
STT_CONCURRENCY=2
```

If it isn't running, transcription fails with a connection error. Start it, then press
*Retry* on the video.

### Local on the CPU, inside Docker (no extra service, much slower)

```env
# Sizes: tiny, base, small, medium, large-v3.
STT_PROVIDER=faster_whisper
STT_MODEL=small
STT_CONCURRENCY=1

# Or any OpenAI-compatible /audio/transcriptions API that returns word timestamps:
STT_PROVIDER=openai_compat
STT_BASE_URL=https://api.groq.com/openai/v1
STT_MODEL=whisper-large-v3
STT_API_KEY=gsk_...
STT_CONCURRENCY=4
```

For long videos, use the GPU service or a cloud provider. Set `STT_LANGUAGE=en` (or
another ISO code) to skip language detection.

### Local on an NVIDIA GPU, inside Docker (Windows/Linux)

Same `faster_whisper` provider, on CUDA. Copy `docker-compose.gpu.yaml` to
`docker-compose.override.yaml` (gitignored; compose loads it automatically), then
`docker compose up -d --build`:

```env
STT_PROVIDER=faster_whisper
STT_MODEL=small
STT_DEVICE=cuda
STT_CONCURRENCY=1
```

## How clips are picked

The LLM reads the transcript in overlapping windows. When Sectra has the audio (uploads
and links without captions), lines among the loudest 20% of the video are flagged, because
shouting, celebrating and reactions are often the best moments. For each clip it
proposes, the LLM rates five qualities from 0 to 10, and Sectra computes the score from
them with fixed weights:

| Quality      | Weight | Question                                   |
| ------------ | ------ | ------------------------------------------ |
| Hook         | 30%    | Do the first seconds stop the scroll?      |
| Emotion      | 25%    | Hype, anger, laughter, shock, tension      |
| Payoff       | 20%    | Is there a punchline, reveal or result?    |
| Standalone   | 15%    | Does it make sense with no context?        |
| Shareability | 10%    | Is it quotable, or would people send it on? |

The best ~20 candidates from the whole video then go to the LLM in one request, which
ranks them against each other. That ranking counts for half of the final score.

A bigger model picks noticeably better clips than a small local one. If results feel
flat, try a larger Ollama model or a cloud LLM, then use **Find clips again** in the
clips panel. Note that it replaces the video's clips, including your edits.

## Built-in music

`make music` downloads 90 tracks listed in `assets/music/manifest.json` into
`assets/music/`. They show up in the editor's media drawer under **Music**. Every
track is **CC0 1.0 (public domain)**: you can use, modify and redistribute it,
commercially too, with no attribution. They come from:

- [FreePD](https://archive.org/details/abook-music-freepd-cc0): 40 tracks, via an
  attributed CC0 mirror (the FreePD site has closed).
- [Loyalty Freak Music](https://archive.org/search?query=creator%3A%22Loyalty+Freak+Music%22): 25 tracks.
- [Komiku](https://archive.org/search?query=creator%3AKomiku): 16 tracks.
- [Monplaisir](https://archive.org/details/Monplaisir-Power_Animal): 9 tracks.

The manifest records each track's exact source page and license. Moods are a best
guess from titles and albums. Tracks you upload are stored in `data/music/` and are
listed after the built-in ones.

## Narrator (stories)

Open the **Narrator** tab, paste a story (up to 20,000 characters, about 25 minutes of
narration) and press **Narrate** (`Ctrl`/`⌘` + `Enter`). Options:

| Option        | What it does                                                              |
| ------------- | ------------------------------------------------------------------------- |
| Title         | Optional. Left empty, Sectra derives one (from the LLM when polishing, else the first sentence). |
| Polish        | Your LLM rewrites the text for narration (hook first, no Reddit leftovers) and writes the title and social caption. If the LLM fails or changes the text too much, your own text is used. |
| Character     | Sam, Jane, George or Anna Stick, or none. Each has a matching default voice. |
| Voice / speed | 10 Kokoro voices (US and UK, male and female), speed 0.7–1.5×.            |
| Background    | Black, or gameplay from the library: a chosen clip, a random clip from a category, or any random clip. |

The narrator's mouth is synced to the words, its expression (neutral, happy, sad, angry,
shocked, smug) follows the story, and it blinks and bobs while it talks. Stories longer
than `STORY_PART_MAX_SECONDS` (140 s, X's limit without Premium) are cut at pauses into
parts: Part 1 carries the title, the rest "Part 2", "Part 3", …. Each part opens in the
editor, where the **Narrator** tool shows/hides, swaps, moves or resizes the character
and edits its expressions, and captions sit just above its head. With
`AUTO_EXPORT`/`AUTO_TRACK` on, the parts go to the outbox in order.

Kokoro (TTS) and Rhubarb (lip sync) are built into the worker image, so nothing extra is
needed in Docker. For host runs/tests, `make models` also fetches Kokoro into
`backend/models/`.

**Background library:** the gameplay library in the Narrator tab downloads a video from
a URL (anything yt-dlp supports) or takes an upload, into a category such as
`minecraft`. Clips are stored video-only at ≤ 1080p in `data/backgrounds/<category>/`. A
story starts at a random offset and loops the clip if it is shorter than the narration.

**Characters** are SVG layers in `assets/characters/<name>/` drawn by
`scripts/make_characters.py` (stdlib only). Change the script and run `make characters`
to redraw them.

## Posting to social media

`sectra-poster` uploads finished clips to YouTube, TikTok, Instagram, X and Facebook. It
runs **on the host, not in Docker**, and drives your installed Google Chrome with
Playwright. It's part of the backend package: run it from `backend/` with `uv run
sectra-poster …` (or `pip install "sectra-mcp[post]"`). Its settings and browser profiles live
in the repo's `poster/` folder.

**Sectra only renders; the poster uploads.** The Post button on a clip card and the
automatic edit both write an `.mp4` plus a `.json` sidecar into the outbox
(`<data dir>/outbox/<video> [<id>]/`). Nothing is posted until a poster process
picks it up, so if a card sits on "… waiting", check that the poster is running.

### Setup (once)

```powershell
cd poster
Copy-Item .env.example .env      # cp on macOS/Linux
```

In `poster/.env`:

- `OUTBOX_DIR`: must be the same folder Sectra writes to. With the default data dir
  it is `../data/outbox`; with `SECTRA_DATA_DIR=D:/sectra-data` it is
  `D:/sectra-data/outbox`.
- `PLATFORMS`: where the poster may post (default `youtube,tiktok,instagram,x`; add
  `facebook` to use it).
- `BROWSER_CHANNEL=chrome` uses your installed Chrome. If Chrome is somewhere unusual,
  set `CHROME_PATH`. Without Chrome, set `chromium` and run
  `uv run playwright install chromium`.
- `<PLATFORM>_MAX_SECONDS`: the longest clip the poster sends to a platform. Defaults:
  YouTube and Instagram 180 s, X 140 s (raise `X_MAX_SECONDS` with Premium). A longer
  clip is not uploaded and is marked ✗ gave up with the reason: YouTube would publish it
  as a normal video instead of a Short, and the other sites accept the file and then hang.

Which platforms the **Post button** sends to is set separately, in the root `.env`
(`POST_PLATFORMS`).

### Logging in

Each platform gets its own Chrome profile in `poster/profiles/<platform>` (gitignored).
You log in by hand once, and every later upload reuses that session:

```powershell
cd backend
uv run sectra-poster login youtube
uv run sectra-poster login tiktok
uv run sectra-poster login instagram
uv run sectra-poster login x
```

1. A normal Chrome window opens on the sign-in page. It's a separate profile, so it
   doesn't touch your everyday Chrome.
2. Sign in as usual (2FA and "is this you?" checks included) with the account or channel
   you want to post from.
3. **Close the window.** The command waits for that, then prints `Saved the … session`.

Check the logins without publishing anything:

```powershell
uv run sectra-poster status                              # queue, today's count, paused platforms
uv run sectra-poster run --dry-run --platform youtube    # fills in an upload, doesn't publish
```

### Running it

Keep one of these running in its own terminal:

| Command                   | Posts                                                                   |
| ------------------------- | ----------------------------------------------------------------------- |
| `uv run sectra-poster serve`     | Clips sent with the **Post** button, right away (checks every 5 s), to each platform in the clip's list. Add `--dry-run` to test. |
| `uv run sectra-poster run`       | The automatic outbox (`AUTO_EXPORT`), on a schedule: `POSTS_PER_DAY` (10) per platform spread over `ACTIVE_HOURS` (9-23). `--once` does one pass. Skips Post-button clips. |

Uploads run one after another, so 10 clips to 4 platforms means 40 uploads. The clip
card shows a chip per platform: ✓ posted (with a link), … waiting, ✗ gave up, 🔒 needs
a login.

### Taking posts down

`sectra-poster delete` removes only what the poster itself uploaded, as recorded in the outbox
sidecars: YouTube and X by the saved link, TikTok by finding the caption in TikTok
Studio (skipped unless exactly one post matches).

```powershell
uv run sectra-poster delete                              # list what would be deleted
uv run sectra-poster delete --check                      # open each delete dialog, then cancel
uv run sectra-poster delete --yes                        # really delete (can't be undone)
uv run sectra-poster delete --platform x --yes --limit 5
```

Deletes are recorded in the sidecar, so those clips are never uploaded again. Run
`--check` first: the delete selectors are the newest and least tested.

### When something goes wrong

- **A card stays on "waiting":** nothing is posting. Start `uv run sectra-poster serve`.
- **🔒 / a platform is paused:** the site showed a login or captcha page. The poster
  doesn't try to get around these; it pauses that platform. Run
  `uv run sectra-poster login <platform>` again, which also un-pauses it.
- **✗ gave up:** an upload failed `MAX_FAILURES` (3) times after it had started.
  Failures back off (serve: 1 min, doubling; run: 15 min). Errors before an upload starts,
  like a slow site or Chrome failing to launch, aren't counted.
- Logs are in `poster/logs/poster.log`, and failed steps save a screenshot there. Sites
  change their pages, so the selectors at the top of `poster/src/poster/platforms/*.py`
  sometimes need updating.
- Only post content you have the rights to, and keep within each platform's rules.

## Configuration reference

All settings are environment variables in `.env`; `.env.example` documents each one.
The app checks them at startup and refuses to start with a clear message when a
combination is invalid.

| Variable                                          | Default                                | Meaning                                                          |
| ------------------------------------------------- | -------------------------------------- | ---------------------------------------------------------------- |
| `LLM_PROVIDER`                                    | `openai_compat`                        | `openai_compat` or `anthropic`                                   |
| `LLM_BASE_URL`                                    | `http://host.docker.internal:11434/v1` | Required for `openai_compat`                                     |
| `LLM_MODEL` / `LLM_API_KEY`                       | `qwen2.5:14b` / –                      | API key required for cloud providers and `anthropic`             |
| `LLM_CONCURRENCY`                                 | `2`                                    | LLM requests in flight at once                                   |
| `LLM_WINDOW_SECONDS`                              | `300`                                  | Seconds of transcript per LLM request                            |
| `STT_PROVIDER`                                    | `faster_whisper`                       | `faster_whisper` or `openai_compat`                              |
| `STT_MODEL` / `STT_BASE_URL` / `STT_API_KEY`      | `small` / – / –                        | Base URL required for `openai_compat`                            |
| `STT_CONCURRENCY`                                 | `1`                                    | Speech chunks transcribed at once                                |
| `STT_LANGUAGE`                                    | auto                                   | ISO language code                                                |
| `CLIP_MIN_SECONDS` / `CLIP_MAX_SECONDS`           | `15` / `60`                            | Clip length bounds                                               |
| `CLIP_MAX_COUNT`                                  | `10`                                   | Clips kept per video                                             |
| `TRANSCRIPT_FIRST`                                | `true`                                 | Links: find clips first, then fetch their parts; `false`: whole video |
| `SEGMENT_PAD_SECONDS`                             | `20`                                   | Extra seconds fetched on each side of a clip (0 to 300)          |
| `DOWNLOAD_CONCURRENCY`                            | `2`                                    | Parallel yt-dlp downloads                                        |
| `FFMPEG_CONCURRENCY`                              | `2`                                    | Parallel ffmpeg processes (preparation + export)                 |
| `VAD_CONCURRENCY`                                 | `2`                                    | Files scored by Silero at once                                   |
| `JOB_CONCURRENCY` / `JOB_MAX_ATTEMPTS`            | `4` / `3`                              | Jobs per queue at once; retries for a job that crashes the worker |
| `YTDLP_COOKIES_FILE`                              | –                                      | Netscape cookies file for videos that need a login; put it in `data/` and use `/data/cookies.txt` |
| `TTS_PAUSE_SECONDS`                               | `0.25`                                 | Narrator: silence between sentences                              |
| `TTS_CONCURRENCY`                                 | `1`                                    | Stories narrated at once (each uses several CPU cores)           |
| `STORY_PART_MAX_SECONDS`                          | `140`                                  | Longer stories are split into parts (Shorts/Reels allow 180)     |

`DATABASE_URL`, `REDIS_URL`, `DATA_DIR`, `VAD_MODEL_PATH`, `FONTS_DIR`, `TTS_MODEL_PATH`,
`TTS_VOICES_PATH`, `RHUBARB_PATH` and `CHARACTERS_DIR` are set by
`docker-compose.yaml` for the containers. The values in `.env` only apply when you
run the backend on the host.

## Using the editor

| Action                          | How                                                       |
| ------------------------------- | --------------------------------------------------------- |
| Play / pause                    | `Space`, or click the preview                             |
| Trim                            | Drag a range's edge handle on the timeline                |
| Cut a section out               | Put the playhead in it, press `S` twice, select the middle range, press `Delete` |
| Undo / redo                     | `⌘Z` / `⇧⌘Z` (`Ctrl` on Windows/Linux)                    |
| Reframe                         | Drag the picture; use the Zoom slider                     |
| Zoom / pan the timeline         | `⌘`/`Ctrl` + scroll / scroll                              |
| Fix a caption                   | **Captions** tab → click a word → edit text or timing     |
| Add a text overlay              | **Text** tab → *Add text at playhead*, then drag it on the preview |
| Background music                | **Music** tab → upload or pick a track, set volume and ducking |
| Narrator (story parts)          | **Narrator** tab → show/hide, swap, resize, expressions; drag it on the preview |
| Render                          | **Export** tab → *Export MP4 + captions* → download       |

Edits save automatically shortly after you stop. The toolbar shows the save state,
and export is enabled once everything is saved.

## Development

The compose stack is set up for development. The API reloads when `backend/src`
changes, the worker reads the same mounted source (restart it with
`docker compose restart worker`), and Vite hot-reloads the frontend.

### Backend on the host

```bash
cd backend
uv sync                      # Python 3.12 + all dependency groups
make -C .. models            # Silero VAD model for host runs/tests
docker compose up -d postgres redis
uv run alembic upgrade head
uv run uvicorn src.api_main:create_app --factory --reload
uv run python -m src.worker_main
```

### Tests and lint

```bash
make test                                   # backend: pytest (needs postgres + redis up)
make lint                                   # ruff check + format check
docker compose exec web npx vitest run      # frontend logic tests
docker compose exec web npx tsc -b          # frontend type-check
```

Backend tests use a separate `sectra_test` database and Redis db 15. Media tests need
`ffmpeg` on the host. The speech tests use macOS `say`. The real-render test skips
when the host ffmpeg has no libass (the worker image has it).

### Migrations

```bash
backend/scripts/make_migration.sh "describe the change"   # autogenerate
make migrate                                              # apply in the stack
```

### Architecture

The backend is hexagonal (ports and adapters), and dependencies point inwards:

```
backend/src/
├── domain/        # models, enums, pure services (VAD chunking, clip selection, framing, captions)
├── ports/         # Protocols — input/ (use cases), output/ (repos, queue, LLM, STT, VAD, media, renderer)
├── application/   # services implementing the use cases, DTOs, prompts
├── adapters/
│   ├── input/     # rest/ (FastAPI + SSE), worker/ (Redis Streams consumer)
│   └── output/    # persistence/, queue/, events/, llm/, stt/, vad/, tts/, lipsync/, downloader/, media/, renderer/, storage/
└── config/        # settings, composition roots (container.py, worker_container.py)
```

Ruff (`TID251`) enforces that only composition roots import adapters. Everything is
async. Blocking libraries run in a thread pool, and every external resource
(downloads, ffmpeg, VAD, STT, LLM) is guarded by its own semaphore. `CLAUDE.md` has
the deeper notes.

```
frontend/src/
├── panels/        # sources (left), clips (right), narrator + background library
├── editor/        # store (zustand + zundo), preview, captions/overlay/music/narrator/export tabs, pure EDL logic
└── timeline/      # canvas waveform + lanes
```

## Data

Everything lives in `./data` (bind-mounted) and in Docker volumes:

```
data/videos/<id>/   thumbnail.jpg, speech.json, transcript.json, exports/<export-id>.{mp4,srt}
                    uploads also: source.mp4 (what the editor plays), audio.wav, peaks.json
                    links also: segments/<id>.{mp4,wav}, only the parts around the clips
                    (plus audio.wav and peaks.json when the link has no captions)
                    stories also: narration.wav, lipsync.json
data/music/         uploaded background tracks
data/backgrounds/   gameplay library for stories, <category>/<id>-<name>.mp4
data/outbox/        rendered clips + .json sidecars for the poster
assets/music/       built-in CC0 library (manifest committed, mp3s from `make music`)
assets/characters/  narrator SVG layers (from `make characters`)
```

Deleting a video or story in the UI removes its files, clips, exports and outbox folder,
and stops any of its jobs that are still running. Older deletes could leave folders
behind; list and remove them with:

```bash
docker compose exec api python -m src.prune_main          # list leftovers and their size
docker compose exec api python -m src.prune_main --yes    # delete them
```

To start completely fresh, run `docker compose down -v && rm -rf data`.

## Troubleshooting

- **The "find clips" stage fails with a connection error:** the LLM isn't reachable.
  Check that Ollama is running (`curl localhost:11434/api/version`) or that your cloud
  key is set, then press *Retry* on the video.
- **A YouTube download fails:** update the worker image (`make up` rebuilds it with the
  latest yt-dlp). For videos that need a login, export your browser cookies to
  `data/cookies.txt` and set `YTDLP_COOKIES_FILE=/data/cookies.txt`.
- **Transcription is slow:** check that `make whisper` is running and `.env` points at
  it (see *Choosing speech-to-text*). On Windows/Linux with an NVIDIA GPU, check that
  `docker-compose.override.yaml` exists and `STT_DEVICE=cuda` is set. On the CPU path,
  use a smaller `STT_MODEL`.
- **Clips never get posted:** the poster isn't running. See *Posting to social media*.
- **"Video has no audio track":** clips are found from speech, so silent videos are
  rejected.
- **A clip shows ✗ gave up as too long:** it is over that platform's limit (see
  `<PLATFORM>_MAX_SECONDS`). Trim it, or lower `STORY_PART_MAX_SECONDS` for stories.
- **Disk filling up after deleting videos:** run `src.prune_main` (see *Data*).

## Licenses and responsible use

The caption fonts are Montserrat, under the SIL Open Font License
(`assets/fonts/OFL.txt`). The built-in music is CC0. Sources are in
`assets/music/manifest.json`. Narration uses the Kokoro-82M model (Apache 2.0) through
kokoro-onnx, and lip sync uses Rhubarb Lip Sync (MIT). Only download and republish videos
and stories you have the rights to.
