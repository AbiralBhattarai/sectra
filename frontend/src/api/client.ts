import type { Span, Timeline, Tracking, Zoom } from "../studio/model/types";
import type { BackgroundLibrary, Clip, MusicTrack, Export, FootageInfo, Job, MediaList, NewStory, PostStatus, Project, Segment, StoryOptions, Video, VideoFile, VideoKind } from "./types";

/** A failed request; `status` tells e.g. a version conflict (409) from a bad edit (422). */
export class HttpError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new HttpError(describeError(body) ?? `${response.status} ${response.statusText}`, response.status);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

function describeError(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  return null;
}

export const listVideos = () => request<Video[]>("/api/videos");

export const getVideo = (id: string) => request<Video>(`/api/videos/${id}`);

export const addVideoUrl = (url: string, clipPrompt = "", kind: VideoKind = "source") =>
  request<Video>("/api/videos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, clip_prompt: clipPrompt, kind }),
  });

export const listClips = (videoId: string) => request<Clip[]>(`/api/videos/${videoId}/clips`);

/** Generated zoom-ins for the clip cut to `ranges` (not saved). */
export const autoZoom = (clipId: string, ranges: Span[]) =>
  request<Zoom[]>(`/api/clips/${clipId}/auto-zoom`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ranges }),
  });

export const getMediaJson = <T>(videoId: string, file: VideoFile) => request<T>(mediaUrl(videoId, file));

export const deleteVideo = (id: string) =>
  request<void>(`/api/videos/${id}`, { method: "DELETE" });

export const retryJob = (jobId: string) =>
  request<unknown>(`/api/jobs/${jobId}/retry`, { method: "POST" });

export const mediaUrl = (videoId: string, file: VideoFile) =>
  `/api/videos/${videoId}/media/${file}`;

export const segmentUrl = (videoId: string, segmentId: string) =>
  `/api/videos/${videoId}/segments/${segmentId}`;

export const getFootage = (videoId: string, start: number, end: number) =>
  request<FootageInfo>(
    `/api/videos/${videoId}/footage?start=${start.toFixed(3)}&end=${end.toFixed(3)}`,
  );

/** Queue a download of another stretch of a transcript-first video. */
export const fetchFootage = (videoId: string, start: number, end: number) =>
  request<Job>(`/api/videos/${videoId}/segments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ start, end }),
  });

/** Streams the file as the raw request body. XHR because fetch can't report upload progress. */
export function uploadVideo(
  file: File,
  onProgress: (fraction: number) => void,
  clipPrompt = "",
  kind: VideoKind = "source",
): Promise<Video> {
  const query = new URLSearchParams({ filename: file.name, clip_prompt: clipPrompt, kind });
  return uploadRaw<Video>(`/api/videos/upload?${query}`, file, onProgress);
}

function uploadRaw<T>(url: string, file: File, onProgress: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      const body = JSON.parse(xhr.responseText || "null");
      if (xhr.status < 300) resolve(body as T);
      else reject(new Error(describeError(body) ?? `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Upload failed: network error"));
    xhr.send(file);
  });
}

export const listMusic = () => request<MusicTrack[]>("/api/music");

export const musicUrl = (file: string) => `/api/music/${encodeURIComponent(file)}`;

export const uploadMusic = (file: File) =>
  request<MusicTrack>(`/api/music/upload?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    body: file,
  });

export const listExports = (clipId: string) => request<Export[]>(`/api/clips/${clipId}/exports`);

export const requestExport = (clipId: string) =>
  request<Export>(`/api/clips/${clipId}/exports`, { method: "POST" });

/** Render the clip into the outbox and have the host poster post it everywhere, with the
 * title followed by `postCaption` (saved on the clip) as the description. */
export const postClip = (clipId: string, postCaption: string) =>
  request<PostStatus>(`/api/clips/${clipId}/post`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ post_caption: postCaption }),
  });

/** The clip's latest Post, or undefined if it was never posted. */
export const getPostStatus = (clipId: string) => request<PostStatus | undefined>(`/api/clips/${clipId}/post`);

/** A face-tracking job covering the clip's ranges (an existing one when it can). */
export const requestTracking = (clipId: string) =>
  request<Job>(`/api/clips/${clipId}/tracking`, { method: "POST" });

export const getTracking = (jobId: string) => request<Tracking>(`/api/tracking/${jobId}`);

/** Re-runs clip finding; `clipPrompt` replaces the stored one ("" = default finder). */
export const findClipsAgain = (videoId: string, clipPrompt?: string) =>
  request<unknown>(`/api/videos/${videoId}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(clipPrompt === undefined ? {} : { clip_prompt: clipPrompt }),
  });

/** Narrator: narrate a story; it shows up in the video list with `kind: "story"`. */
export const createStory = (story: NewStory) =>
  request<Video>("/api/stories", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(story),
  });

export const getStoryOptions = () => request<StoryOptions>("/api/stories/options");

/** One SVG layer of a narrator character, e.g. `characterUrl("guy", "mouth/D.svg")`. */
export const characterUrl = (name: string, layer: string) => `/api/characters/${name}/${layer}`;

export const listBackgrounds = () => request<BackgroundLibrary>("/api/backgrounds");

export const addBackgroundUrl = (url: string, category: string) =>
  request<Job>("/api/backgrounds", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, category }),
  });

export const uploadBackground = (file: File, category: string, onProgress: (fraction: number) => void) =>
  uploadRaw<Job>(
    `/api/backgrounds/upload?${new URLSearchParams({ filename: file.name, category })}`,
    file,
    onProgress,
  );

export const backgroundUrl = (ref: string) => `/api/backgrounds/${ref}`;

export const deleteBackground = (ref: string) =>
  request<void>(`/api/backgrounds/${ref}`, { method: "DELETE" });

// --- projects (the Studio) ------------------------------------------------------------

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const getProject = (clipId: string) => request<Project>(`/api/clips/${clipId}/project`);

/** Rejects with an HttpError of status 409 when the project changed since `version`. */
export const saveProject = (clipId: string, timeline: Timeline, version: number) =>
  request<Project>(`/api/clips/${clipId}/project`, { ...json({ timeline, version }), method: "PUT" });

export const undoProject = (clipId: string) => request<Project>(`/api/clips/${clipId}/project/undo`, { method: "POST" });
export const redoProject = (clipId: string) => request<Project>(`/api/clips/${clipId}/project/redo`, { method: "POST" });

export const createClip = (videoId: string, start: number, end: number, title = "") =>
  request<{ id: string }>(`/api/videos/${videoId}/clips`, json({ start, end, title }));

export const requestFrame = (clipId: string, at: number) =>
  request<Job>(`/api/clips/${clipId}/frames?at=${at.toFixed(3)}`, { method: "POST" });
export const frameUrl = (jobId: string) => `/api/frames/${jobId}`;

export const listTemplates = () => request<string[]>("/api/templates");
export const saveTemplate = (clipId: string, name: string) =>
  request<{ name: string }>("/api/templates", json({ clip_id: clipId, name }));
export const applyTemplate = (clipId: string, name: string) =>
  request<Project>(`/api/clips/${clipId}/project/template`, json({ name }));
export const deleteTemplate = (name: string) =>
  request<void>(`/api/templates/${encodeURIComponent(name)}`, { method: "DELETE" });

export const listSegments = (videoId: string) => request<Segment[]>(`/api/videos/${videoId}/segments`);

// --- imported media + beats ---------------------------------------------------------------

export const listMedia = () => request<MediaList>("/api/media");
export const mediaFileUrl = (id: string) => `/api/media/${id}/file`;
export const mediaThumbUrl = (id: string) => `/api/media/${id}/thumbnail`;
/** Captions for an imported video or audio file (a TRANSCRIBE_MEDIA job). */
export const transcribeMedia = (id: string) => request<Job>(`/api/media/${id}/transcribe`, { method: "POST" });
/** Words spoken in an imported file (asset time); HttpError 404 until transcribed. */
export const getMediaTranscript = (id: string) =>
  request<{ language: string | null; segments: { words: { text: string; start: number; end: number }[] }[] }>(`/api/media/${id}/transcript`);
export const deleteMedia = (id: string) => request<void>(`/api/media/${id}`, { method: "DELETE" });

/** Streams the file as the raw request body (video, image or audio); returns the import job. */
export function uploadMedia(file: File | Blob, filename: string, onProgress?: (fraction: number) => void) {
  return new Promise<Job>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/media/upload?filename=${encodeURIComponent(filename)}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(JSON.parse(xhr.responseText) as Job);
      else {
        const body = (() => {
          try {
            return JSON.parse(xhr.responseText);
          } catch {
            return null;
          }
        })();
        reject(new HttpError(describeError(body) ?? `Upload failed (${xhr.status})`, xhr.status));
      }
    };
    xhr.onerror = () => reject(new Error("Upload failed: the server didn't answer"));
    xhr.send(file);
  });
}

export const getBeats = (source: string) =>
  request<{ source: string; beats: number[] | null }>(`/api/beats?source=${encodeURIComponent(source)}`);
export const detectBeats = (source: string) => request<Job>("/api/beats", json({ source }));

export const getJob = (id: string) => request<Job>(`/api/jobs/${id}`);

/** Polls a job until it finishes; rejects with its error when it fails. */
export async function waitForJob(id: string, onProgress?: (fraction: number) => void, timeoutMs = 600_000): Promise<Job> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const job = await getJob(id);
    if (job.status === "succeeded") return job;
    if (job.status === "failed") throw new Error(job.error ?? `${job.type} failed`);
    onProgress?.(job.progress);
    if (Date.now() > deadline) throw new Error("The worker hasn't finished this yet; try again later");
    await new Promise((r) => setTimeout(r, 500));
  }
}

/** Title, social caption and/or Post caption of a clip; fields left out are unchanged. */
export const updateClipDetails = (id: string, details: { title?: string; caption?: string; post_caption?: string }) =>
  request<Clip>(`/api/clips/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(details),
  });

export const getClipSummary = (videoId: string, clipId: string) =>
  listClips(videoId).then((clips) => clips.find((c) => c.id === clipId) ?? null);
