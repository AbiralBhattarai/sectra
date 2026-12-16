# sectra

A local AI video studio as an MCP server. Sectra turns long videos into captioned
short clips, and written stories into narrated videos, entirely on your own machine.
You drive it from Claude or any other MCP-capable coding agent.

```sh
uvx sectra-mcp            # stdio MCP server
claude mcp add sectra -- uvx sectra-mcp
uvx sectra-mcp --http     # streamable HTTP on http://127.0.0.1:8765/mcp
uvx sectra-mcp doctor     # checks ffmpeg/libass, Deno, models and the LLM settings
uvx sectra-mcp models     # downloads every model up front
```

Requirements: `ffmpeg` (≥ 5, with libass) on PATH. Optionally, Deno for YouTube
downloads. Models are downloaded on first use. Configure an LLM with `LLM_PROVIDER`,
`LLM_BASE_URL` and `LLM_MODEL` (for example, Ollama) or with `LLM_API_KEY`. Data lives in
`SECTRA_HOME` (default: your platform's user data folder).

## What an agent can do

- **Library and pipeline:** add a URL or a file, find clips (optionally guided by a
  prompt), read transcripts, follow jobs. For URLs Sectra reads the platform's captions,
  finds clips and downloads only those stretches; `fetch_footage` gets more.
- **Editing:** every clip is a timeline project with versioned saves and undo/redo:
  trim, split, move, speed and ramps, transitions, text, stickers, picture-in-picture,
  keyframes, looks, crop/zoom/layout, face tracking, captions, music, voiceover files,
  beats and snapping to them, templates. `get_timeline`/`put_timeline` edit the whole
  thing at once. `new_edit` starts a normal edit of any video file (the whole file, no
  clip finding).
- **Seeing the edit:** `render_frame` returns a PNG from the real renderer, so the agent
  sees what it made; `export_clip` renders the MP4 and SRT.
- **Narrator:** narrated stories with a lip-synced stick character, over black or
  gameplay from a background library.
- **Posting** (`pip install "sectra-mcp[post]"`): `sectra-poster` uploads through your own
  logged-in Chrome; the agent can list the outbox and its per-platform state.

The full app (web editor, Docker) lives at the project repository.
