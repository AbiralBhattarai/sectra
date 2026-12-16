import type { Timeline } from "../studio/model/types";
export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export type JobType =
  | "ping"
  | "ingest"
  | "normalize"
  | "prepare"
  | "vad"
  | "transcribe"
  | "analyze"
  | "export"
  | "track"
  | "narrate"
  | "compose"
  | "background"
  | "probe"
  | "ingest_audio"
  | "fetch_segments"
  | "frame"
  | "beats"
  | "import_media";

/** Mirrors the backend `JobEvent` pushed over /api/events. */
export interface JobEvent {
  job_id: string;
  type: JobType;
  status: JobStatus;
  progress: number;
  error: string | null;
  video_id: string | null;
  clip_id: string | null;
}

export interface Job {
  id: string;
  type: JobType;
  status: JobStatus;
  video_id: string | null;
  progress: number;
  error: string | null;
}

/** The latest Post of a clip: its render, then per platform what the host poster did. */
export interface PostStatus {
  export: Export;
  platforms: string[];
  in_outbox: boolean;
  posted: Record<string, { at: string; url: string | null }>;
  failures: Record<string, { count: number; error?: string; gave_up?: boolean }>;
  blocked: Record<string, { at: string; reason: string }>;
}

/** An export job plus download links once it succeeded. */
export interface Export extends Job {
  clip_id: string | null;
  created_at: string;
  video_url: string | null;
  subtitles_url: string | null;
}

export type VideoStatus = "processing" | "ready" | "failed";

export interface Video {
  id: string;
  title: string;
  source_url: string | null;
  status: VideoStatus;
  duration: number | null;
  width: number | null;
  height: number | null;
  /** What kind of clips the user asked for; "" = the default clip finder. */
  clip_prompt: string;
  /** "source" = Clipper (a long video to clip); "story" = Narrator. */
  kind: VideoKind;
  /** "segments": transcript-first, only the stretches around clips are downloaded. */
  footage: VideoFootage;
  story: StorySpec | null;
  created_at: string;
  current_job: Job | null;
}

/** "edit": a video uploaded straight to the Editor (one project of the whole file). */
export type VideoKind = "source" | "story" | "edit";
export type VideoFootage = "full" | "segments";

/** Which file plays source time `start..end` (GET /api/videos/{id}/footage). */
export interface FootageInfo {
  /** A downloaded segment, or null for the full source.mp4. */
  segment: string | null;
  /** Source time t is at `t - offset` in that file. */
  offset: number;
  start: number;
  end: number | null;
}
export type BackgroundMode = "black" | "gameplay";

/** Mirrors the backend `StorySpec`: what was asked for, plus what narration resolved. */
export interface StorySpec {
  text: string;
  title: string;
  polish: boolean;
  voice: string;
  speed: number;
  background_mode: BackgroundMode;
  /** A specific library clip, "<category>/<file>"; null = random. */
  background: string | null;
  category: string | null;
  character: string | null;
  narration: string;
  caption: string;
}

export type NewStory = Omit<StorySpec, "narration" | "caption">;

export interface StoryOptions {
  voices: { id: string; label: string }[];
  characters: { id: string; label: string; voice: string }[];
}

export interface Background {
  category: string;
  file: string;
  name: string;
  /** What a story's `background` takes. */
  ref: string;
}

export interface PendingBackground {
  job_id: string;
  category: string;
  source: string;
  status: JobStatus;
  progress: number;
  error: string | null;
}

export interface BackgroundLibrary {
  ready: Background[];
  pending: PendingBackground[];
}

export type VideoFile =
  | "source.mp4"
  | "peaks.json"
  | "thumbnail.jpg"
  | "speech.json"
  | "transcript.json"
  | "lipsync.json";

export interface Clip {
  id: string;
  video_id: string;
  title: string;
  hook: string;
  score: number;
  reason: string;
  /** Ready-to-post social caption with hashtags. */
  caption: string;
  /** The user's text posted after the title by the Post button (e.g. "#lacy"). */
  post_caption: string;
  /** Source span in seconds. */
  start: number;
  end: number;
  created_at: string;
  updated_at: string;
}

/** A clip as the Studio edits it (GET /api/clips/{id}/project). */
export interface Project {
  clip_id: string;
  video_id: string;
  title: string;
  timeline: Timeline;
  /** The next save must name this; a newer one means someone (an MCP agent) saved. */
  version: number;
  can_undo: boolean;
  can_redo: boolean;
}

export type MediaKind = "segment" | "video" | "image" | "audio";

export interface MediaAsset {
  id: string;
  kind: MediaKind;
  video_id: string | null;
  file: string;
  source_start: number;
  source_end: number | null;
  duration: number;
  width: number | null;
  height: number | null;
  has_audio: boolean;
  name: string;
  created_at: string;
}

export interface MediaList {
  items: MediaAsset[];
  pending: Job[];
}

/** A downloaded stretch of a transcript-first source. */
export interface Segment {
  id: string;
  start: number;
  end: number | null;
  duration: number;
}

export interface MusicTrack {
  file: string;
  name: string;
  artist: string | null;
  mood: string | null;
  /** Part of Sectra's built-in CC0 library rather than uploaded. */
  default: boolean;
}
