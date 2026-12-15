import { getClip, getMediaJson } from "../api/client";
import type { Video } from "../api/types";
import type { EditorAssets } from "./store";
import type { MouthCue, Peaks, SpeechMap, Transcript } from "./types";

const assetCache = new Map<string, Promise<EditorAssets>>();

/** Transcript words, VAD speech and waveform for a video; fetched once per video. */
function videoAssets(videoId: string): Promise<EditorAssets> {
  let assets = assetCache.get(videoId);
  if (!assets) {
    assets = Promise.all([
      getMediaJson<Transcript>(videoId, "transcript.json"),
      getMediaJson<SpeechMap>(videoId, "speech.json"),
      getMediaJson<Peaks>(videoId, "peaks.json").catch(() => null),
      // Only stories with a narrator have lip sync.
      getMediaJson<{ cues: MouthCue[] }>(videoId, "lipsync.json").catch(() => null),
    ]).then(([transcript, speech, peaks, lipsync]) => ({
      transcript: transcript.segments.flatMap((s) => s.words),
      speech: speech.segments,
      peaks,
      mouthCues: lipsync?.cues ?? [],
    }));
    assets.catch(() => assetCache.delete(videoId));
    assetCache.set(videoId, assets);
  }
  return assets;
}

export type LoadStep = "edit" | "media";

/** Loads a clip and its video's transcript/waveform; `onDone` reports each part as it
 * arrives, so the editor can say what it is still waiting for. */
export async function loadClip(clipId: string, video: Video, onDone?: (step: LoadStep) => void) {
  const [clip, assets] = await Promise.all([
    getClip(clipId).then((loaded) => {
      onDone?.("edit");
      return loaded;
    }),
    videoAssets(video.id).then((loaded) => {
      onDone?.("media");
      return loaded;
    }),
  ]);
  return { clip, assets };
}
