/** The media drawer (left): footage from sources and their clips, imported files,
 * music and stickers. Opened to add to the film, add an overlay, add a sticker, or
 * replace the selected clip's footage; picking an entry does that and closes it.
 * Every entry can also be dragged onto the timeline: dropped where it lands, on the
 * layer under the pointer (the drawer stays open). */

import { useEffect, useRef, useState } from "react";
import { getMediaJson, getMediaTranscript, listClips, listMedia, listMusic, listVideos, mediaThumbUrl, mediaUrl, musicUrl, uploadMedia, waitForJob } from "../../api/client";
import type { Clip, MediaAsset, MusicTrack, Video } from "../../api/types";
import { Icon } from "../icons";
import { addAudio, addSticker, insertVideo, OpError } from "../model/ops";
import { itemEnd } from "../model/timing";
import type { AssetRef, Timeline, Word } from "../model/types";
import { replaceFootage } from "../model/uiOps";
import { forgetMedia } from "../preview/footage";
import { mediaDraggable } from "../timeline/mediaDrag";
import { voiceIds } from "../timeline/Timeline";
import { useStudio } from "../store";

type Tab = "sources" | "media" | "music" | "sounds" | "video-sound";

/** The tabs each purpose offers, first one open. */
const TABS: Record<NonNullable<ReturnType<typeof useStudio.getState>["drawer"]>, Tab[]> = {
  add: ["sources", "media", "music"],
  overlay: ["sources", "media"],
  replace: ["sources", "media"],
  sticker: ["media"],
  audio: ["sounds", "music", "video-sound"],
};
const TAB_NAMES: Record<Tab, string> = { sources: "Sources", media: "Imported", music: "Music", sounds: "Your audio", "video-sound": "From videos" };
const transcripts = new Map<string, Promise<Word[]>>();

/** Transcript words of a source (cached). */
export function sourceWords(videoId: string): Promise<Word[]> {
  if (!transcripts.has(videoId))
    transcripts.set(
      videoId,
      getMediaJson<{ segments: { words: Word[] }[] }>(videoId, "transcript.json")
        .then((t) => t.segments.flatMap((s) => s.words))
        .catch(() => []),
    );
  return transcripts.get(videoId)!;
}

export function MediaDrawer() {
  const mode = useStudio((s) => s.drawer);
  const [tab, setTab] = useState<Tab>(mode ? TABS[mode][0] : "sources");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (mode) setTab(TABS[mode][0]);
    setError(null);
  }, [mode]);
  if (!mode) return null;

  const close = () => useStudio.getState().setDrawer(null);
  const title = { add: "Add to the film", overlay: "Add an overlay", replace: "Replace footage", sticker: "Add a sticker", audio: "Add audio" }[mode];

  /** Sound on an audio layer at the playhead (a free layer, or a new one). */
  const placeSound = (asset: AssetRef, length: number) => {
    const s = useStudio.getState();
    let created: string | null = null;
    const ok = s.edit((t) => {
      const [next, id] = addAudio(t, asset, s.playhead, Math.max(length, 0.5));
      created = id;
      return next;
    });
    if (ok) {
      s.select(created);
      close();
    }
  };

  /** Put footage where the drawer was opened for. */
  const placeFootage = async (asset: AssetRef, start: number, end: number, words: Word[] = []) => {
    const s = useStudio.getState();
    const at = s.playhead;
    let created: string | null = null;
    const ok = s.edit((t: Timeline) => {
      if (mode === "replace") {
        if (!s.selected) throw new OpError("Select a clip to replace first");
        return replaceFootage(t, s.selected, asset, start, end - start, words);
      }
      const [next, id] = insertVideo(t, asset, start, end, { at: mode === "add" ? at : at, words, overlay: mode === "overlay" });
      created = id;
      return next;
    });
    if (ok) {
      if (created) s.select(created);
      close();
    }
  };

  const placeAsset = (media: MediaAsset) => {
    const s = useStudio.getState();
    const asset = { asset_id: media.id };
    if (media.kind === "audio" || mode === "audio") {
      placeSound(asset, media.duration);
      return;
    }
    if (mode === "sticker" || (media.kind === "image" && mode === "overlay")) {
      let created: string | null = null;
      const ok = s.edit((t) => {
        const [next, id] = addSticker(t, asset, s.playhead, 3);
        created = id;
        return next;
      });
      if (ok) {
        s.select(created);
        close();
      }
      return;
    }
    if (media.kind === "image") return void placeFootage(asset, 0, 3);
    // Words already transcribed for this file come along as captions.
    void getMediaTranscript(media.id)
      .then((t) => t.segments.flatMap((s) => s.words))
      .catch(() => [])
      .then((words) => placeFootage(asset, 0, media.duration, words));
  };

  return (
    <aside className="drawer" aria-label={title}>
      <header className="drawer-head">
        <h2>{title}</h2>
        <button type="button" className="icon-button" onClick={close} title="Close">
          <Icon name="close" />
        </button>
      </header>
      {TABS[mode].length > 1 && (
        <div className="drawer-tabs" role="tablist">
          {TABS[mode].map((t) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? "on" : undefined} onClick={() => setTab(t)}>
              {TAB_NAMES[t]}
            </button>
          ))}
        </div>
      )}
      {error && <p className="drawer-error">{error}</p>}
      <div className="drawer-body">
        {tab === "sources" && <SourcesTab onPick={placeFootage} onError={setError} />}
        {tab === "media" && <MediaTab onPick={placeAsset} onError={setError} only={mode === "sticker" ? "image" : null} />}
        {tab === "sounds" && <MediaTab onPick={placeAsset} onError={setError} only="audio" />}
        {tab === "video-sound" && <VideoSoundTab onPick={placeSound} onError={setError} />}
        {tab === "music" && <MusicTab onPick={(m) => {
          const s = useStudio.getState();
          let created: string | null = null;
          const ok = s.edit((t) => {
            const end = t.tracks[0].items.length ? itemEnd(t.tracks[0].items[t.tracks[0].items.length - 1]) : 30;
            const [next, id] = addAudio(t, { music: m.file }, 0, Math.max(end, 1), { loop: true, duck: true, volume: 0.6 });
            created = id;
            return next;
          });
          if (ok) {
            s.select(created);
            close();
          }
        }} />}
      </div>
    </aside>
  );
}

function SourcesTab({ onPick, onError }: { onPick: (a: AssetRef, s: number, e: number, w: Word[]) => void; onError: (e: string) => void }) {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [clips, setClips] = useState<Clip[] | null>(null);
  useEffect(() => {
    listVideos().then((v) => setVideos(v.filter((x) => x.status === "ready")), (e: Error) => onError(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setClips(null);
    if (open) listClips(open).then(setClips, (e: Error) => onError(e.message));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!videos) return <p className="drawer-empty">Loading…</p>;
  if (!videos.length) return <p className="drawer-empty">No finished sources yet. Add a video in Clipper or a story in Narrator.</p>;
  const video = videos.find((v) => v.id === open);
  if (video) {
    const pick = async (start: number, end: number) => onPick({ video_id: video.id }, start, end, await sourceWords(video.id));
    return (
      <>
        <button type="button" className="drawer-back" onClick={() => setOpen(null)}>
          <Icon name="back" size={16} /> {video.title || "Untitled"}
        </button>
        {video.footage === "full" && video.duration != null && (
          <button type="button" className="drawer-row" onClick={() => pick(0, video.duration!)} {...footageDrag({ video_id: video.id }, 0, video.duration!)}>
            <span className="drawer-thumb" style={{ backgroundImage: `url(${mediaUrl(video.id, "thumbnail.jpg")})` }} />
            <span className="drawer-row-text">
              <strong>Whole video</strong>
              <small>{formatLength(video.duration)}</small>
            </span>
          </button>
        )}
        {!clips && <p className="drawer-empty">Loading clips…</p>}
        {clips?.map((c) => (
          <button key={c.id} type="button" className="drawer-row" onClick={() => pick(c.start, c.end)} {...footageDrag({ video_id: video.id }, c.start, c.end)}>
            <span className="drawer-thumb" style={{ backgroundImage: `url(${mediaUrl(video.id, "thumbnail.jpg")})` }} />
            <span className="drawer-row-text">
              <strong>{c.title}</strong>
              <small>
                {formatLength(c.start)} · {formatLength(c.end - c.start)}
              </small>
            </span>
          </button>
        ))}
      </>
    );
  }
  return (
    <div className="drawer-grid">
      {videos.map((v) => (
        <button
          key={v.id}
          type="button"
          className="drawer-tile"
          onClick={() => setOpen(v.id)}
          title={v.title}
          {...(v.duration && v.footage === "full" ? footageDrag({ video_id: v.id }, 0, v.duration) : {})}
        >
          <span className="drawer-tile-img" style={{ backgroundImage: `url(${mediaUrl(v.id, "thumbnail.jpg")})` }} />
          <span className="drawer-tile-label">{v.title || "Untitled"}</span>
          {v.duration != null && <span className="drawer-tile-badge">{formatLength(v.duration)}</span>}
        </button>
      ))}
    </div>
  );
}

/** The sound of a whole video: a source or story, or an imported clip. */
function VideoSoundTab({ onPick, onError }: { onPick: (a: AssetRef, length: number) => void; onError: (e: string) => void }) {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [imported, setImported] = useState<MediaAsset[]>([]);
  useEffect(() => {
    listVideos().then((v) => setVideos(v.filter((x) => x.status === "ready" && x.footage === "full" && x.duration)), (e: Error) => onError(e.message));
    listMedia().then((m) => setImported(m.items.filter((x) => x.kind === "video" && x.has_audio)), () => undefined);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!videos) return <p className="drawer-empty">Loading…</p>;
  if (!videos.length && !imported.length) return <p className="drawer-empty">No finished videos with sound yet.</p>;
  return (
    <>
      <p className="drawer-note">Adds the video's whole soundtrack on an audio layer at the playhead.</p>
      <div className="drawer-grid">
        {videos.map((v) => (
          <button
            key={v.id}
            type="button"
            className="drawer-tile"
            onClick={() => onPick({ video_id: v.id }, v.duration!)}
            title={v.title}
            {...soundDrag({ video_id: v.id }, v.duration!)}
          >
            <span className="drawer-tile-img" style={{ backgroundImage: `url(${mediaUrl(v.id, "thumbnail.jpg")})` }} />
            <span className="drawer-tile-label">{v.title || "Untitled"}</span>
            <span className="drawer-tile-badge">{formatLength(v.duration!)}</span>
          </button>
        ))}
        {imported.map((m) => (
          <button
            key={m.id}
            type="button"
            className="drawer-tile"
            onClick={() => onPick({ asset_id: m.id }, m.duration)}
            title={m.name}
            {...soundDrag({ asset_id: m.id }, m.duration)}
          >
            <span className="drawer-tile-img" style={{ backgroundImage: `url(${mediaThumbUrl(m.id)})` }} />
            <span className="drawer-tile-label">{m.name}</span>
            <span className="drawer-tile-badge">{formatLength(m.duration)}</span>
          </button>
        ))}
      </div>
    </>
  );
}

function MediaTab({ onPick, onError, only }: { onPick: (m: MediaAsset) => void; onError: (e: string) => void; only: "image" | "audio" | null }) {
  const [items, setItems] = useState<MediaAsset[] | null>(null);
  const [uploading, setUploading] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const refresh = () =>
    listMedia().then((list) => {
      setItems(list.items.filter((m) => m.kind !== "segment"));
      for (const m of list.items) if (m.name.toLowerCase().startsWith("voiceover")) voiceIds.add(m.id);
    }, (e: Error) => onError(e.message));
  useEffect(() => void refresh(), []); // eslint-disable-line react-hooks/exhaustive-deps

  const upload = async (files: FileList | null) => {
    for (const file of Array.from(files ?? [])) {
      try {
        setUploading(`Uploading ${file.name}…`);
        const job = await uploadMedia(file, file.name, (f) => setUploading(`Uploading ${file.name}… ${Math.round(f * 100)}%`));
        setUploading(`Preparing ${file.name}…`);
        await waitForJob(job.id);
        forgetMedia();
        await refresh();
      } catch (e) {
        onError((e as Error).message);
      }
    }
    setUploading(null);
  };

  const shown = items?.filter((m) => !only || m.kind === only);
  return (
    <>
      <button type="button" className="drawer-upload" disabled={uploading != null} onClick={() => input.current?.click()}>
        <Icon name="upload" size={18} />{" "}
        {uploading ??
          (only === "image" ? "Import an image (PNG with transparency works best)" : only === "audio" ? "Import audio (mp3, wav, m4a…)" : "Import video, images or audio")}
      </button>
      <input
        ref={input}
        type="file"
        hidden
        multiple
        accept={only === "image" ? "image/*" : only === "audio" ? "audio/*" : "video/*,image/*,audio/*"}
        onChange={(e) => {
          void upload(e.target.files);
          e.target.value = "";
        }}
      />
      {!shown && <p className="drawer-empty">Loading…</p>}
      {shown?.length === 0 && (
        <p className="drawer-empty">{only === "image" ? "No images imported yet." : only === "audio" ? "No audio imported yet. Sound effects, voice and songs you import show up here." : "Nothing imported yet."}</p>
      )}
      <div className="drawer-grid">
        {shown?.map((m) => (
          <button key={m.id} type="button" className="drawer-tile" onClick={() => onPick(m)} title={m.name} {...assetDrag(m)}>
            {m.kind === "audio" ? (
              <span className="drawer-tile-img audio">
                <Icon name={voiceIds.has(m.id) ? "mic" : "music"} size={26} />
              </span>
            ) : (
              <span className="drawer-tile-img" style={{ backgroundImage: `url(${mediaThumbUrl(m.id)})` }} />
            )}
            <span className="drawer-tile-label">{m.name}</span>
            {m.kind !== "image" && <span className="drawer-tile-badge">{formatLength(m.duration)}</span>}
          </button>
        ))}
      </div>
    </>
  );
}

function MusicTab({ onPick }: { onPick: (m: MusicTrack) => void }) {
  const [tracks, setTracks] = useState<MusicTrack[] | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => {
    listMusic().then(setTracks, () => setTracks([]));
    return () => audio.current?.pause();
  }, []);
  const listen = (file: string) => {
    audio.current?.pause();
    if (playing === file) return setPlaying(null);
    audio.current = new Audio(musicUrl(file));
    void audio.current.play().catch(() => undefined);
    setPlaying(file);
  };
  if (!tracks) return <p className="drawer-empty">Loading…</p>;
  if (!tracks.length) return <p className="drawer-empty">No music yet. Run <code>make music</code> for the built-in library.</p>;
  return (
    <ul className="music-list">
      {tracks.map((t) => (
        <li key={t.file}>
          <button type="button" className="icon-button" onClick={() => listen(t.file)} title={playing === t.file ? "Stop" : "Listen"}>
            <Icon name={playing === t.file ? "pause" : "play"} size={16} />
          </button>
          <button type="button" className="music-pick" onClick={() => onPick(t)} {...musicDrag(t)}>
            <strong>{t.name}</strong>
            <small>{[t.artist, t.mood].filter(Boolean).join(" · ")}</small>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function formatLength(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

// --- drag sources ------------------------------------------------------------------------

/** A stretch of a source video (with its transcript words as captions). */
function footageDrag(asset: AssetRef, start: number, end: number) {
  return mediaDraggable("footage", end - start, async () => {
    const words = asset.video_id ? await sourceWords(asset.video_id) : [];
    return { kind: "footage", asset, sourceIn: start, sourceOut: end, words };
  });
}

function soundDrag(asset: AssetRef, length: number) {
  return mediaDraggable("sound", length, async () => ({ kind: "sound", asset, sourceIn: 0, sourceOut: Math.max(length, 0.5) }));
}

/** An imported file: a video (with its words, if transcribed), a still (3 s) or a sound. */
function assetDrag(media: MediaAsset) {
  const asset = { asset_id: media.id };
  if (media.kind === "audio") return soundDrag(asset, media.duration);
  if (media.kind === "image")
    return mediaDraggable("footage", 3, async () => ({ kind: "footage", asset, sourceIn: 0, sourceOut: 3 }));
  return mediaDraggable("footage", media.duration, async () => {
    const words = await getMediaTranscript(media.id)
      .then((t) => t.segments.flatMap((s) => s.words))
      .catch(() => []);
    return { kind: "footage", asset, sourceIn: 0, sourceOut: media.duration, words };
  });
}

/** Music: as long as the film (looped), ducked under speech, like picking it. */
function musicDrag(track: MusicTrack) {
  const filmLength = () => {
    const t = useStudio.getState().timeline;
    const main = t?.tracks[0].items ?? [];
    return main.length ? itemEnd(main[main.length - 1]) : 30;
  };
  return mediaDraggable("sound", filmLength(), async () => ({
    kind: "sound",
    asset: { music: track.file },
    sourceIn: 0,
    sourceOut: Math.max(filmLength(), 1),
    audio: { loop: true, duck: true, volume: 0.6 },
  }));
}
