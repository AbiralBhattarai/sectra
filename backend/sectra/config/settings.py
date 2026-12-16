import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: `STT_LANGUAGE=` in .env means "use the default", not "".
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://sectra:sectra@localhost:5433/sectra"
    redis_url: str = "redis://localhost:6380/0"
    #: "redis": the Docker app (API and worker are separate processes). "memory": the
    #: headless engine (sectra-mcp), where jobs run in the server's own process.
    queue_backend: Literal["redis", "memory"] = "redis"
    #: Root of the shared media volume (downloads, transcripts, exports).
    data_dir: Path = Path("data")

    #: Stable consumer name: on restart the worker replays its own un-acked messages.
    worker_name: str = "worker-1"
    #: Jobs one worker runs at once per stream; resource semaphores bound the real work.
    job_concurrency: int = Field(default=4, ge=1)
    #: Jobs at once on the analysis stream (NORMALIZE … ANALYZE). 1 = one video at a time:
    #: each runs through every stage before the next starts, while downloads (their own
    #: stream, JOB_CONCURRENCY) keep going in parallel and line up behind it.
    analysis_concurrency: int = Field(default=1, ge=1)
    #: Deliveries before a job that keeps crashing the worker is marked failed.
    job_max_attempts: int = Field(default=3, ge=1)

    #: Threads for blocking libraries (yt-dlp, numpy, file writes).
    blocking_threads: int = Field(default=8, ge=1)
    download_concurrency: int = Field(default=2, ge=1)
    ffmpeg_concurrency: int = Field(default=2, ge=1)
    #: Netscape cookies file for sites that need a login (e.g. age-restricted YouTube).
    ytdlp_cookies_file: Path | None = None
    #: URLs: read the platform's captions (or download only the audio), find clips, then
    #: download just the clips' stretches of video. False = download the whole video.
    transcript_first: bool = True
    #: Extra video kept on each side of a clip, so it can be trimmed wider later.
    segment_pad_seconds: float = Field(default=20.0, ge=0, le=300)

    vad_model_path: Path = Path("models/silero_vad.onnx")
    vad_concurrency: int = Field(default=2, ge=1)

    #: Face tracking: YuNet faces + Light-ASD speaking scores (both from Dockerfile.worker).
    face_model_path: Path = Path("models/face_detection_yunet.onnx")
    asd_model_path: Path = Path("models/light_asd.onnx")
    #: Clips tracked at once; each uses up to TRACK_THREADS cores for the model.
    track_concurrency: int = Field(default=1, ge=1)
    track_threads: int = Field(default=max(1, (os.cpu_count() or 2) // 2), ge=1)
    #: Chunk lengths (s) whose scores are averaged: more passes are steadier but slower
    #: ({1,2,4,6} is ~3x cheaper than the default, which is Light-ASD's demo set).
    asd_durations: list[int] = [1, 1, 1, 2, 2, 2, 3, 3, 4, 5, 6]
    #: Shorter shots merge into a neighbour, so the cut doesn't flicker.
    track_min_shot_seconds: float = Field(default=1.5, gt=0)

    #: faster_whisper runs locally in the worker; openai_compat calls STT_BASE_URL
    #: (OpenAI, Groq, or any whisper server with verbose_json word timestamps).
    stt_provider: Literal["faster_whisper", "openai_compat"] = "faster_whisper"
    #: Whisper size for faster_whisper (tiny/base/small/medium/large-v3), or the API model.
    stt_model: str = "small"
    #: faster_whisper only: "cuda" needs an NVIDIA GPU (docker-compose.gpu.yaml).
    stt_device: Literal["cpu", "cuda"] = "cpu"
    #: faster_whisper only; unset = int8 on the CPU, int8_float16 on the GPU (least VRAM).
    stt_compute_type: str | None = None
    stt_base_url: str | None = None
    stt_api_key: str | None = None
    #: Chunks transcribed at once: ~1 for local CPU, higher for cloud APIs.
    stt_concurrency: int = Field(default=1, ge=1)
    #: ISO code like "en"; unset = auto-detect per chunk.
    stt_language: str | None = None

    #: openai_compat covers Ollama (http://host.docker.internal:11434/v1), OpenAI, Groq,
    #: OpenRouter, LM Studio, vLLM; anthropic is the native Claude API.
    llm_provider: Literal["openai_compat", "anthropic"] = "openai_compat"
    llm_base_url: str | None = "http://host.docker.internal:11434/v1"
    llm_model: str = "qwen2.5:14b"
    llm_api_key: str | None = None
    #: Requests in flight at once: 1-2 for local Ollama, ~4 for cloud APIs.
    llm_concurrency: int = Field(default=2, ge=1)
    llm_timeout_seconds: float = Field(default=300, gt=0)
    #: Transcript minutes per LLM request. Raise it only with a larger context window
    #: (for Ollama, OLLAMA_CONTEXT_LENGTH); the default fits a 4k context.
    llm_window_seconds: float = Field(default=300, ge=60)

    #: Narrator: Kokoro TTS (kokoro-onnx model files, from Dockerfile.worker / `make models`).
    tts_model_path: Path = Path("models/kokoro-v1.0.int8.onnx")
    tts_voices_path: Path = Path("models/voices-v1.0.bin")
    #: Stories narrated at once (each uses several CPU cores).
    tts_concurrency: int = Field(default=1, ge=1)
    #: Silence between sentences, seconds.
    tts_pause_seconds: float = Field(default=0.25, ge=0, le=2)
    #: Rhubarb Lip Sync binary (its res/ folder must sit next to it).
    rhubarb_path: Path = Path("models/rhubarb/rhubarb")
    #: Narrator characters: <dir>/<name>/{base,mouth}/*.svg, blink.svg.
    characters_dir: Path = Path("../assets/characters")
    #: Stories longer than this are split into parts (Shorts/Reels cap at 3 minutes).
    story_part_max_seconds: float = Field(default=140, ge=30)

    #: The Montserrat files the preview uses; libass renders captions with the same ones.
    fonts_dir: Path = Path("../assets/fonts")
    #: Built-in CC0 music library (manifest.json + files from `make music`).
    default_music_dir: Path = Path("../assets/music")

    clip_min_seconds: float = Field(default=15, gt=0)
    clip_max_seconds: float = Field(default=60, gt=0)
    clip_max_count: int = Field(default=10, ge=1)
    #: Clips the LLM is asked for per transcript window; raise it with CLIP_MAX_COUNT.
    llm_clips_per_window: int = Field(default=3, ge=1, le=10)
    #: Clips overlapping a better one by more than this (intersection over union) are
    #: dropped; lower it for more distinct clips.
    clip_max_overlap: float = Field(default=0.5, ge=0, le=1)

    #: The automatic edit after analysis: zoom-ins on every clip, then face tracking
    #: (AUTO_TRACK) and a render into the outbox (AUTO_EXPORT).
    auto_zoom: bool = True
    auto_track: bool = False
    auto_export: bool = False
    #: Finished clips named after their social caption, for posting; default
    #: ``<DATA_DIR>/outbox``.
    outbox_dir: Path | None = None
    #: Where the clip card's Post button posts (the host poster, `poster serve`, does
    #: the posting), comma-separated.
    post_platforms: str = "youtube,tiktok,instagram,x"

    @property
    def post_platform_list(self) -> tuple[str, ...]:
        return tuple(p.strip().lower() for p in self.post_platforms.split(",") if p.strip())

    @model_validator(mode="after")
    def _check_providers(self) -> "Settings":
        if self.stt_provider == "openai_compat" and not self.stt_base_url:
            raise ValueError("STT_BASE_URL is required when STT_PROVIDER=openai_compat")
        if self.llm_provider == "openai_compat" and not self.llm_base_url:
            raise ValueError("LLM_BASE_URL is required when LLM_PROVIDER=openai_compat")
        if self.llm_provider == "anthropic" and not self.llm_api_key:
            raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=anthropic")
        if self.clip_min_seconds >= self.clip_max_seconds:
            raise ValueError("CLIP_MIN_SECONDS must be less than CLIP_MAX_SECONDS")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
