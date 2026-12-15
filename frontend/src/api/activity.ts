import { create } from "zustand";
import type { JobEvent, JobStatus, JobType, Video } from "./types";

/** Every job the app has heard about this session, for the Activity tray: what is
 * running, waiting, done or failed, across all videos, clips and the library. */
export interface ActivityJob {
  id: string;
  type: JobType;
  status: JobStatus;
  progress: number;
  error: string | null;
  videoId: string | null;
  clipId: string | null;
  /** When it last changed status (ms), to drop finished jobs after a while. */
  changedAt: number;
}

interface ActivityState {
  jobs: Record<string, ActivityJob>;
  /** Display names of videos and clips the UI has loaded, by id. */
  names: Record<string, string>;
  dismissed: Record<string, true>;
  record: (event: JobEvent) => void;
  seed: (videos: Video[]) => void;
  name: (entries: Record<string, string>) => void;
  dismiss: (id: string) => void;
}

export const useActivity = create<ActivityState>()((set) => ({
  jobs: {},
  names: {},
  dismissed: {},
  record: (event) =>
    set((state) => {
      const previous = state.jobs[event.job_id];
      return {
        jobs: {
          ...state.jobs,
          [event.job_id]: {
            id: event.job_id,
            type: event.type,
            status: event.status,
            progress: event.progress,
            error: event.error,
            videoId: event.video_id,
            clipId: event.clip_id,
            changedAt: previous?.status === event.status ? previous.changedAt : Date.now(),
          },
        },
      };
    }),
  // Jobs already running when the page opened: each processing video's current stage.
  seed: (videos) =>
    set((state) => {
      const jobs = { ...state.jobs };
      const names = { ...state.names };
      for (const video of videos) {
        names[video.id] = video.title;
        const job = video.current_job;
        if (!job || jobs[job.id] || (job.status !== "queued" && job.status !== "running")) continue;
        jobs[job.id] = {
          id: job.id,
          type: job.type,
          status: job.status,
          progress: job.progress,
          error: job.error,
          videoId: video.id,
          clipId: null,
          changedAt: Date.now(),
        };
      }
      return { jobs, names };
    }),
  name: (entries) => set((state) => ({ names: { ...state.names, ...entries } })),
  dismiss: (id) => set((state) => ({ dismissed: { ...state.dismissed, [id]: true } })),
}));

export const JOB_LABELS: Record<JobType, string> = {
  ping: "Ping",
  ingest: "Downloading",
  normalize: "Converting video",
  prepare: "Preparing audio & thumbnail",
  vad: "Detecting speech",
  transcribe: "Transcribing",
  analyze: "Finding clips",
  export: "Rendering",
  track: "Tracking faces",
  narrate: "Narrating",
  compose: "Building the video",
  background: "Adding gameplay",
};

/** How long a finished job stays in the tray. */
export const DONE_FOR_MS = 90_000;
