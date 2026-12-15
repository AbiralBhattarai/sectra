import { useEffect, useMemo, useRef, useState } from "react";
import { listMusic, musicUrl, uploadMusic } from "../api/client";
import { Icon, Spinner } from "../Icon";
import { Progress } from "../status";
import { useEditor } from "./store";
import type { MusicTrack } from "./types";

const DEFAULT_VOLUME = 0.15;

export function MusicEditor() {
  const music = useEditor((s) => s.edl!.music);
  const { edit } = useEditor.getState();
  const [tracks, setTracks] = useState<MusicTrack[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** Upload progress 0..1 while a file is going up, else null. */
  const [uploading, setUploading] = useState<{ name: string; progress: number } | null>(null);
  // Volume while the slider is held; committed as one undo step on release.
  const [draftVolume, setDraftVolume] = useState<number | null>(null);

  // Plays the chosen track on its own, to audition it without playing the clip.
  const auditionRef = useRef<HTMLAudioElement>(null);
  const [audition, setAudition] = useState<"off" | "loading" | "playing">("off");

  const load = () => {
    setError(null);
    listMusic().then(setTracks, (e: Error) => setError(`Couldn't load the music list: ${e.message}`));
  };
  useEffect(load, []);

  const groups = useMemo(() => groupTracks(tracks ?? []), [tracks]);

  const toggleAudition = () => {
    const audio = auditionRef.current;
    if (!audio || !music) return;
    if (audition !== "off") {
      audio.pause();
      setAudition("off");
    } else {
      audio.currentTime = 0;
      audio.volume = 0.6;
      setAudition("loading");
      void audio.play().then(
        () => setAudition("playing"),
        () => setAudition("off"),
      );
    }
  };

  const choose = (file: string) =>
    edit((e) => ({
      ...e,
      music: file ? { file, volume: e.music?.volume ?? DEFAULT_VOLUME, duck: e.music?.duck ?? true } : null,
    }));

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploading({ name: file.name, progress: 0 });
    setError(null);
    try {
      const track = await uploadMusic(file, (progress) => setUploading({ name: file.name, progress }));
      setTracks((current) => [...(current ?? []), track].sort((a, b) => a.file.localeCompare(b.file)));
      choose(track.file);
    } catch (e) {
      setError(`Upload failed: ${(e as Error).message}`);
    } finally {
      setUploading(null);
    }
  };

  const commitVolume = () => {
    if (draftVolume != null) edit((e) => (e.music ? { ...e, music: { ...e.music, volume: draftVolume } } : e));
    setDraftVolume(null);
  };

  return (
    <div className="tab-body">
      <label className="field">
        <span className="field-row">
          Track
          {tracks && <span className="num">{tracks.length} available</span>}
        </span>
        <span className="track-picker">
          {tracks == null && !error ? (
            <span className="skeleton" style={{ flex: 1, height: 30 }} aria-label="Loading tracks" />
          ) : (
            <select
              value={music?.file ?? ""}
              onChange={(event) => {
                auditionRef.current?.pause();
                setAudition("off");
                choose(event.target.value);
              }}
            >
              <option value="">None</option>
              {groups.map(([label, items]) => (
                <optgroup key={label} label={label}>
                  {items.map((track) => (
                    <option key={track.file} value={track.file}>
                      {track.artist ? `${track.name} — ${track.artist}` : track.name}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          )}
          <button
            type="button"
            className="icon-button"
            disabled={!music}
            onClick={toggleAudition}
            aria-label={audition !== "off" ? "Stop preview" : "Preview track"}
            title="Listen to the track on its own"
          >
            {audition === "loading" ? <Spinner size={13} /> : <Icon name={audition === "playing" ? "pause" : "play"} size={14} />}
          </button>
        </span>
        {music && (
          <audio ref={auditionRef} src={musicUrl(music.file)} preload="none" onEnded={() => setAudition("off")} />
        )}
      </label>
      {tracks && tracks.length === 0 && (
        <p className="empty-state">
          <strong>No tracks yet</strong>
          <span>
            Run <code>make music</code> to download the 90 built-in CC0 tracks, or upload your own.
          </span>
        </p>
      )}
      {uploading ? (
        <div className="task" role="status" aria-live="polite">
          <div className="task-line">
            <Spinner />
            <span className="task-label">
              Uploading {uploading.name} <span className="num">· {Math.round(uploading.progress * 100)}%</span>
            </span>
          </div>
          <Progress value={uploading.progress} />
        </div>
      ) : (
        <label className="button">
          <Icon name="upload" size={14} /> Upload a track
          <input
            type="file"
            accept="audio/*"
            hidden
            onChange={(event) => {
              void upload(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
        </label>
      )}
      {error && (
        <p className="error">
          {error}{" "}
          {tracks == null && (
            <button type="button" className="small" onClick={load}>
              Retry
            </button>
          )}
        </p>
      )}
      {music && (
        <>
          <label className="field">
            <span className="field-row">
              Volume <span className="num">{Math.round((draftVolume ?? music.volume) * 100)}%</span>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={draftVolume ?? music.volume}
              onChange={(event) => setDraftVolume(Number(event.target.value))}
              onPointerUp={commitVolume}
              onKeyUp={commitVolume}
            />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={music.duck}
              onChange={(event) =>
                edit((e) => (e.music ? { ...e, music: { ...e.music, duck: event.target.checked } } : e))
              }
            />
            Lower the music while someone speaks
          </label>
          <p className="hint">The track starts with the clip and loops if it's shorter.</p>
        </>
      )}
    </div>
  );
}

/** Built-in tracks grouped by mood (alphabetically), then the user's uploads. */
function groupTracks(tracks: MusicTrack[]): [string, MusicTrack[]][] {
  const byMood = new Map<string, MusicTrack[]>();
  for (const track of tracks.filter((t) => t.default)) {
    const mood = track.mood ?? "other";
    byMood.set(mood, [...(byMood.get(mood) ?? []), track]);
  }
  const groups: [string, MusicTrack[]][] = [...byMood.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([mood, items]) => [capitalise(mood), [...items].sort((a, b) => a.name.localeCompare(b.name))]);
  const uploads = tracks.filter((t) => !t.default);
  if (uploads.length) groups.push(["Your uploads", uploads]);
  return groups;
}

function capitalise(text: string): string {
  return text === "lofi" ? "Lo-fi" : text === "hiphop" ? "Hip-hop" : text[0].toUpperCase() + text.slice(1);
}
