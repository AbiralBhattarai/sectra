/** Text, captions, audio + beats, voiceover and templates. */

import { useEffect, useMemo, useRef, useState } from "react";
import { applyTemplate, deleteTemplate, detectBeats, getBeats, getMediaTranscript, getStoryOptions, HttpError, listMedia, listTemplates, saveTemplate, transcribeMedia, uploadMedia, waitForJob } from "../../api/client";
import { Icon } from "../icons";
import { captionWords, paginate } from "../model/captions";
import { addAudio, addText, snap, update } from "../model/ops";
import { itemEnd } from "../model/timing";
import { narrationTime } from "../model/narrator";
import { EMOTIONS, type AudioItem, type CaptionStyle, type Emotion, type TextItem, type Timeline, type VideoItem, type Word } from "../model/types";
import { forgetMedia } from "../preview/footage";
import { voiceIds } from "../timeline/Timeline";
import { useSelection, useStudio } from "../store";
import { flush, loadTheirs } from "../useProject";
import { Section, Segmented, Slider, pct } from "./controls";

export function TextPanel() {
  const [text, setText] = useState("");
  const add = (style: TextItem["style"]) => {
    const s = useStudio.getState();
    let created: string | null = null;
    const ok = s.edit((t) => {
      const [next, id] = addText(t, text.trim() || (style === "title" ? "Your title" : "Your text"), s.playhead, 3, {
        style,
        placement: { x: 0.5, y: style === "title" ? 0.14 : 0.5, scale: 1, rotation: 0, opacity: 1 },
        animation_in: style === "title" ? "pop" : "fade",
        animation_out: "fade",
      });
      created = id;
      return next;
    });
    if (ok) {
      s.select(created);
      s.setTool("edit-text");
      setText("");
    }
  };
  return (
    <Section title="Add text at the playhead">
      <textarea className="text-input" rows={3} placeholder="Type, then pick a style" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="text-styles">
        <button type="button" className="text-style title" onClick={() => add("title")}>
          Title
        </button>
        <button type="button" className="text-style label" onClick={() => add("label")}>
          Label
        </button>
      </div>
    </Section>
  );
}

export function EditTextPanel() {
  const sel = useSelection();
  const [draft, setDraft] = useState<string | null>(null);
  useEffect(() => setDraft(null), [sel?.item.id]);
  if (sel?.item.type !== "text") return <p className="sheet-empty">Select a text on the timeline or in the frame.</p>;
  const item = sel.item;
  const edit = useStudio.getState().edit;
  const commit = () => {
    if (draft != null && draft.trim() && draft !== item.text) edit((t) => update<TextItem>(t, item.id, { text: draft }));
    setDraft(null);
  };
  return (
    <>
      <Section title="Text">
        <textarea
          className="text-input"
          rows={3}
          value={draft ?? item.text}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && (e.metaKey || e.ctrlKey) && commit()}
          autoFocus
        />
      </Section>
      <Section title="Style">
        <Segmented
          label="Style"
          value={item.style}
          options={[
            { id: "title", label: "Title" },
            { id: "label", label: "Label" },
          ]}
          onChange={(style) => edit((t) => update<TextItem>(t, item.id, { style }))}
        />
        <Slider label="Length" value={item.duration} min={0.3} max={30} step={0.1} format={(v) => `${v.toFixed(1)} s`} apply={(t, v) => update<TextItem>(t, item.id, { duration: v })} />
      </Section>
    </>
  );
}

const CAPTION_STYLES: { id: CaptionStyle; label: string }[] = [
  { id: "bold-highlight", label: "Bold" },
  { id: "clean", label: "Clean" },
  { id: "boxed", label: "Boxed" },
  { id: "none", label: "Off" },
];

export function CaptionsPanel() {
  const timeline = useStudio((s) => s.timeline)!;
  const playhead = useStudio((s) => s.playhead);
  const words = useMemo(() => captionWords(timeline), [timeline]);
  const pages = useMemo(() => paginate(words, timeline.captions.style === "none" ? "clean" : timeline.captions.style), [words, timeline.captions.style]);
  const edit = useStudio.getState().edit;
  const current = pages.findIndex((p, i) => p.start <= playhead && playhead < (pages[i + 1]?.start ?? Infinity));
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    list.current?.querySelector(".now")?.scrollIntoView({ block: "nearest" });
  }, [current]);
  return (
    <>
      <Section title="Style">
        <Segmented label="Caption style" value={timeline.captions.style} options={CAPTION_STYLES} onChange={(style) => edit((t) => ({ ...t, captions: { ...t.captions, style } }))} />
        <p className="hint">Shown over the preview while you edit; burned into the video only when you export. Drag them in the frame to move them, double-click to retype.</p>
      </Section>
      {timeline.captions.y != null && (
        <Section title="Position">
          <Slider label="Height" value={timeline.captions.y} min={0.1} max={1} format={pct} apply={(t, v) => ({ ...t, captions: { ...t.captions, y: v } })} />
          <Slider label="Across" value={timeline.captions.x ?? 0.5} min={0.05} max={0.95} format={pct} apply={(t, v) => ({ ...t, captions: { ...t.captions, x: v } })} />
          <button type="button" className="chip" onClick={() => edit((t) => ({ ...t, captions: { ...t.captions, y: null, x: 0.5 } }))}>
            Back to the style's spot
          </button>
        </Section>
      )}
      <ImportedCaptions />
      <Section title={`Words · ${words.length}`}>
        {words.length === 0 ? (
          <p className="hint">No spoken words in the clips on the film yet. A new edit's words arrive once its transcription finishes.</p>
        ) : (
          <ol ref={list} className="caption-pages">
            {pages.map((page, i) => (
              <li key={`${page.start}-${i}`} className={i === current ? "now" : undefined}>
                <button type="button" className="caption-time" onClick={() => useStudio.getState().seek(page.start)}>
                  {page.start.toFixed(1)}
                </button>
                <span className="caption-words">
                  {page.words.map((w, j) => (
                    <WordField key={`${w.start}-${j}`} word={w} />
                  ))}
                </span>
              </li>
            ))}
          </ol>
        )}
      </Section>
    </>
  );
}

/** Imported clips on the film have no words until their file is transcribed. */
function ImportedCaptions() {
  const timeline = useStudio((s) => s.timeline)!;
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const missing = useMemo(() => {
    const ids = new Set<string>();
    for (const item of timeline.tracks[0].items as VideoItem[]) if (item.asset.asset_id && item.words.length === 0) ids.add(item.asset.asset_id);
    return [...ids];
  }, [timeline]);
  if (!missing.length) return null;

  const run = async () => {
    setError(null);
    const found = new Map<string, Word[]>();
    try {
      for (const [n, id] of missing.entries()) {
        const label = missing.length > 1 ? ` ${n + 1} of ${missing.length}` : "";
        let transcript = await getMediaTranscript(id).catch((e) => {
          if (e instanceof HttpError && e.status === 404) return null;
          throw e;
        });
        if (!transcript) {
          setBusy(`Transcribing${label}…`);
          const job = await transcribeMedia(id);
          await waitForJob(job.id, (f) => setBusy(`Transcribing${label}… ${Math.round(f * 100)}%`), 3_600_000);
          transcript = await getMediaTranscript(id);
        }
        found.set(id, transcript.segments.flatMap((s) => s.words));
      }
      const words = [...found.values()].reduce((n, w) => n + w.length, 0);
      useStudio.getState().edit((t) => ({
        ...t,
        tracks: t.tracks.map((track, i) =>
          i
            ? track
            : {
                ...track,
                items: (track.items as VideoItem[]).map((item) =>
                  item.asset.asset_id && found.has(item.asset.asset_id) && item.words.length === 0 ? { ...item, words: found.get(item.asset.asset_id)! } : item,
                ),
              },
        ),
      }));
      if (!words) setError("No speech found in those clips.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Section title="Imported clips">
      <p className="hint">
        {missing.length === 1 ? "One imported clip has" : `${missing.length} imported clips have`} no captions yet. Sectra can transcribe {missing.length === 1 ? "it" : "them"} on this
        machine.
      </p>
      <button type="button" className="chip" disabled={busy != null} onClick={() => void run()}>
        <Icon name="captions" size={16} /> {busy ?? "Transcribe"}
      </button>
      {error && <p className="error">{error}</p>}
    </Section>
  );
}

/** One caption word; editing it changes the word on the clip it was spoken in. */
function WordField({ word }: { word: Word }) {
  const [draft, setDraft] = useState<string | null>(null);
  const commit = () => {
    const text = draft?.trim();
    setDraft(null);
    if (!text || text === word.text) return;
    useStudio.getState().edit((t) => renameWord(t, word, text));
  };
  return (
    <input
      className="word"
      value={draft ?? word.text}
      size={Math.max((draft ?? word.text).length, 1)}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
    />
  );
}

/** The word shown at project time `word.start`, renamed on its clip (source time). */
function renameWord(t: Timeline, word: Word, text: string): Timeline {
  for (const item of t.tracks[0].items as VideoItem[]) {
    if (!(item.start <= word.start && word.start < itemEnd(item))) continue;
    const projected = captionWords({ ...t, tracks: [{ ...t.tracks[0], items: [item] }] });
    const index = projected.findIndex((w) => Math.abs(w.start - word.start) < 0.002 && w.text === word.text);
    if (index < 0) continue;
    const inSpan = item.words.filter((w) => !(w.start < item.source_in || w.end > item.source_out));
    const target = inSpan[index];
    return update<VideoItem>(t, item.id, { words: item.words.map((w) => (w === target ? { ...w, text } : w)) });
  }
  return t;
}

export function AudioPanel() {
  const sel = useSelection();
  if (sel?.item.type === "audio") return <BeatsPanel />;
  return (
    <Section title="Music and sound">
      <p className="hint">Add a track from the built-in library or your own files. It starts at 0, loops to the film's length and ducks under speech.</p>
      <div className="chips">
        <button type="button" className="chip" onClick={() => useStudio.getState().setDrawer("add")}>
          <Icon name="music" size={16} /> Browse music
        </button>
        <button type="button" className="chip" onClick={() => useStudio.getState().setTool("voiceover")}>
          <Icon name="mic" size={16} /> Record a voiceover
        </button>
      </div>
    </Section>
  );
}

export function BeatsPanel() {
  const sel = useSelection();
  const beats = useStudio((s) => s.timeline!.beats);
  const [state, setState] = useState<string | null>(null);
  if (sel?.item.type !== "audio") return <p className="sheet-empty">Select a music track to find its beats.</p>;
  const item = sel.item as AudioItem;
  const source = item.asset.music ? `music:${item.asset.music}` : item.asset.asset_id ? `asset:${item.asset.asset_id}` : null;
  const find = async () => {
    if (!source) return;
    setState("Listening for the beat…");
    try {
      let result = await getBeats(source);
      if (!result.beats) {
        const job = await detectBeats(source);
        await waitForJob(job.id, (p) => setState(`Listening for the beat… ${Math.round(p * 100)}%`));
        result = await getBeats(source);
      }
      const inFile = result.beats ?? [];
      // File time → project time, over the item's length (looping if it loops).
      const fileLength = inFile.length ? inFile[inFile.length - 1] + 0.5 : 0;
      const projected: number[] = [];
      for (let loop = 0; fileLength > 0 && loop < 200; loop++) {
        for (const b of inFile) {
          const t = item.start + b - item.source_in + loop * fileLength;
          if (t >= item.start && t < itemEnd(item)) projected.push(Math.round(t * 1000) / 1000);
        }
        if (!item.loop || item.start + (loop + 1) * fileLength - item.source_in > itemEnd(item)) break;
      }
      useStudio.getState().edit((t) => ({ ...t, beats: projected }));
      setState(projected.length ? null : "No clear beat in this track.");
    } catch (e) {
      setState((e as Error).message);
    }
  };
  const snapCuts = () =>
    useStudio.getState().edit((t) => {
      let next = t;
      for (const it of t.tracks[0].items as VideoItem[]) {
        const end = itemEnd(it);
        const target = snap(end, t.beats, 0.3);
        if (target < end && target > it.start + 0.2) {
          const rate = it.speed[it.speed.length - 1].rate;
          next = update<VideoItem>(next, it.id, { source_out: Math.round((it.source_out - (end - target) * rate) * 1000) / 1000 });
        }
      }
      return next;
    });
  return (
    <>
      <Section title="Beats">
        <p className="hint">{beats.length ? `${beats.length} beats marked on the ruler. Edges snap to them.` : "Mark the music's beats so cuts and text snap to them."}</p>
        <div className="chips">
          <button type="button" className="chip" disabled={!source || state?.startsWith("Listening")} onClick={() => void find()}>
            <Icon name="beats" size={16} /> {beats.length ? "Find again" : "Find beats"}
          </button>
          {beats.length > 0 && (
            <>
              <button type="button" className="chip" onClick={snapCuts}>
                <Icon name="magnet" size={16} /> Cut clips on the beat
              </button>
              <button type="button" className="chip" onClick={() => useStudio.getState().edit((t) => ({ ...t, beats: [] }))}>
                Clear
              </button>
            </>
          )}
        </div>
        {state && <p className="hint">{state}</p>}
      </Section>
    </>
  );
}

export function VoiceoverPanel() {
  const [recording, setRecording] = useState<{ started: number; at: number } | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  useEffect(() => {
    if (!recording) return;
    const id = window.setInterval(() => setElapsed((performance.now() - recording.started) / 1000), 100);
    return () => window.clearInterval(id);
  }, [recording]);
  useEffect(() => () => recorder.current?.stop(), []);

  const start = async () => {
    setStatus(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      setStatus("The browser didn't allow the microphone. Allow it in the address bar and try again.");
      return;
    }
    const chunks: Blob[] = [];
    const rec = new MediaRecorder(stream);
    recorder.current = rec;
    const s = useStudio.getState();
    const at = s.playhead;
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      useStudio.getState().setPlaying(false);
      setRecording(null);
      const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
      const length = (performance.now() - started) / 1000;
      if (length < 0.3) return;
      try {
        setStatus("Saving the recording…");
        const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
        const job = await uploadMedia(blob, `voiceover-${stamp}.webm`);
        await waitForJob(job.id);
        // Imports are listed newest first: this recording is the first voiceover.
        const assetId = await latestVoice();
        if (!assetId) throw new Error("The recording was saved but couldn't be found");
        forgetMedia();
        voiceIds.add(assetId);
        let created: string | null = null;
        useStudio.getState().edit((t) => {
          const [next, id] = addAudio(t, { asset_id: assetId }, at, Math.max(length, 0.5), { volume: 1 });
          created = id;
          return next;
        });
        useStudio.getState().select(created);
        setStatus(null);
      } catch (e) {
        setStatus((e as Error).message);
      }
    };
    const started = performance.now();
    rec.start(250);
    setRecording({ started, at });
    setElapsed(0);
    // Record over the film playing (muted ducking is up to the mix).
    s.setPlaying(true);
  };

  return (
    <Section title="Voiceover">
      <p className="hint">Records from the playhead while the film plays. Use headphones so the film isn't recorded too.</p>
      <button type="button" className={`record${recording ? " on" : ""}`} onClick={() => (recording ? recorder.current?.stop() : void start())}>
        <Icon name={recording ? "stop" : "record"} size={22} />
        {recording ? `Stop · ${elapsed.toFixed(1)} s` : "Record"}
      </button>
      {status && <p className="hint">{status}</p>}
    </Section>
  );
}

async function latestVoice(): Promise<string | null> {
  const list = await listMedia();
  return list.items.find((m) => m.name.toLowerCase().startsWith("voiceover"))?.id ?? null;
}

export function TemplatesPanel() {
  const [names, setNames] = useState<string[] | null>(null);
  const [name, setName] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const clipId = useStudio((s) => s.project?.clip_id);
  const refresh = () => listTemplates().then(setNames, (e: Error) => setStatus(e.message));
  useEffect(() => void refresh(), []);
  if (!clipId) return null;
  const save = async () => {
    if (!name.trim()) return;
    setStatus("Saving…");
    try {
      await flush();
      await saveTemplate(clipId, name.trim());
      setName("");
      setStatus(null);
      await refresh();
    } catch (e) {
      setStatus((e as Error).message);
    }
  };
  const apply = async (template: string) => {
    if (!window.confirm(`Apply "${template}"? Its cuts, text and look replace this project's (your footage stays).`)) return;
    setStatus("Applying…");
    try {
      await flush();
      await applyTemplate(clipId, template);
      await loadTheirs();
      setStatus(null);
    } catch (e) {
      setStatus((e as Error).message);
    }
  };
  return (
    <>
      <Section title="Save this edit as a template">
        <p className="hint">Keeps the cuts, speeds, transitions, text, stickers, look and music; drops the footage.</p>
        <div className="inline-form">
          <input value={name} placeholder="Template name" maxLength={60} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void save()} />
          <button type="button" className="chip" disabled={!name.trim()} onClick={() => void save()}>
            Save
          </button>
        </div>
      </Section>
      <Section title="Templates">
        {!names && <p className="hint">Loading…</p>}
        {names?.length === 0 && <p className="hint">No templates yet.</p>}
        <ul className="template-list">
          {names?.map((n) => (
            <li key={n}>
              <button type="button" className="template-apply" onClick={() => void apply(n)}>
                <Icon name="templates" size={18} /> {n}
              </button>
              <button type="button" className="icon-button" title={`Delete ${n}`} onClick={() => deleteTemplate(n).then(refresh, (e: Error) => setStatus(e.message))}>
                <Icon name="trash" size={16} />
              </button>
            </li>
          ))}
        </ul>
        {status && <p className="hint">{status}</p>}
      </Section>
    </>
  );
}

const EMOTION_LABELS: Record<Emotion, string> = {
  neutral: "Neutral",
  happy: "Happy",
  sad: "Sad",
  angry: "Angry",
  shocked: "Shocked",
  smug: "Smug",
};

/** The story narrator: show/hide, swap, move, size, and its expressions over time. */
export function NarratorToolPanel() {
  const track = useStudio((s) => s.timeline!.character);
  const playhead = useStudio((s) => s.playhead);
  const timeline = useStudio((s) => s.timeline)!;
  const [characters, setCharacters] = useState<{ id: string; label: string }[]>([]);
  useEffect(() => {
    getStoryOptions().then((o) => setCharacters(o.characters), () => undefined);
  }, []);
  if (!track) return <p className="sheet-empty">This project has no narrator. Stories made in Narrator get one.</p>;
  const edit = useStudio.getState().edit;
  const set = (patch: Partial<NonNullable<Timeline["character"]>>) => edit((t) => ({ ...t, character: { ...t.character!, ...patch } }));
  const source = narrationTime(timeline, playhead);
  const mood = track.moods.findIndex((m) => m.start <= source && source < m.end);
  return (
    <>
      <Section title="Narrator">
        <label className="toggle">
          <input type="checkbox" checked={track.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
          Show the narrator
        </label>
        <div className="chips">
          {characters.map((c) => (
            <button key={c.id} type="button" className={`chip${track.name === c.id ? " on" : ""}`} onClick={() => set({ name: c.id })}>
              {c.label}
            </button>
          ))}
        </div>
        <Slider label="Size" value={track.scale} min={0.15} max={0.8} format={pct} apply={(t, v) => ({ ...t, character: { ...t.character!, scale: v } })} />
        <Slider label="Left–right" value={track.x} min={0} max={1} format={pct} apply={(t, v) => ({ ...t, character: { ...t.character!, x: v } })} />
        <Slider label="Up–down" value={track.y} min={0} max={1} format={pct} apply={(t, v) => ({ ...t, character: { ...t.character!, y: v } })} />
      </Section>
      <Section title="Expression at the playhead">
        {mood < 0 ? (
          <p className="hint">Neutral here (no expression set).</p>
        ) : (
          <div className="chips">
            {EMOTIONS.map((e) => (
              <button
                key={e}
                type="button"
                className={`chip small${track.moods[mood].emotion === e ? " on" : ""}`}
                onClick={() => set({ moods: track.moods.map((m, i) => (i === mood ? { ...m, emotion: e } : m)) })}
              >
                {EMOTION_LABELS[e]}
              </button>
            ))}
          </div>
        )}
      </Section>
    </>
  );
}
