import { useEffect, useMemo, useState } from "react";
import { Icon } from "../Icon";
import { paginate } from "./captions";
import { clamp, sourceToOutput } from "./edlOps";
import { clock } from "./Preview";
import { useEditor } from "./store";
import type { CaptionStyle, Word } from "./types";

const STYLES: { value: CaptionStyle; label: string }[] = [
  { value: "bold-highlight", label: "Bold highlight" },
  { value: "clean", label: "Clean" },
  { value: "boxed", label: "Boxed" },
  { value: "none", label: "No captions" },
];

export function CaptionEditor() {
  const edl = useEditor((s) => s.edl)!;
  const selected = useEditor((s) => s.selectedWord);
  const { edit, selectWord, seek } = useEditor.getState();
  const words = edl.captions.words;
  // Pages are listed in the style's grouping, but "none" still lists words to edit.
  const pages = useMemo(
    () => paginate(words, edl.captions.style === "none" ? "clean" : edl.captions.style),
    [words, edl.captions.style],
  );

  const choose = (word: Word) => {
    selectWord(words.indexOf(word));
    seek(word.start);
  };

  return (
    <div className="tab-body">
      <label className="field">
        Style
        <select
          value={edl.captions.style}
          onChange={(event) =>
            edit((e) => ({ ...e, captions: { ...e.captions, style: event.target.value as CaptionStyle } }))
          }
        >
          {STYLES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </label>

      <CaptionPosition />

      {selected != null && words[selected] && <WordForm index={selected} word={words[selected]} />}

      <ol className="caption-pages">
        {pages.map((page) => (
          <li key={`${page.start}-${page.words[0].text}`}>
            <span className="timecode">{clock(sourceToOutput(page.start, edl.ranges))}</span>
            <span>
              {page.words.map((word) => (
                <button
                  type="button"
                  key={`${word.start}-${word.text}`}
                  className={`word${words[selected ?? -1] === word ? " selected" : ""}`}
                  onClick={() => choose(word)}
                >
                  {word.text}
                </button>
              ))}
            </span>
          </li>
        ))}
      </ol>
      {words.length === 0 && (
        <p className="empty-state">
          <strong>No words in this clip</strong>
          The transcript has no speech in the kept ranges.
        </p>
      )}
      {words.length > 0 && selected == null && <p className="hint">Click a word to fix its text or timing.</p>}
    </div>
  );
}

/** Where the captions sit: the style's own spot, or a height chosen by the user (the
 * bottom edge of the text, as a fraction of the frame). */
function CaptionPosition() {
  const y = useEditor((s) => s.edl?.captions.y ?? null);
  const { edit } = useEditor.getState();
  const [draft, setDraft] = useState<number | null>(null);
  const setY = (value: number | null) => edit((e) => ({ ...e, captions: { ...e.captions, y: value } }));
  const commit = () => {
    if (draft != null) setY(draft);
    setDraft(null);
  };
  return (
    <div className="caption-position">
      <label className="checkbox">
        <input type="checkbox" checked={y != null} onChange={(e) => setY(e.target.checked ? 0.8 : null)} />
        Set the height myself
      </label>
      {y != null && (
        <input
          type="range"
          min={0.1}
          max={0.98}
          step={0.01}
          value={draft ?? y}
          aria-label="Caption height"
          title="Bottom edge of the captions, top (left) to bottom (right)"
          onChange={(e) => setDraft(Number(e.target.value))}
          onPointerUp={commit}
          onKeyUp={commit}
        />
      )}
    </div>
  );
}

function WordForm({ index, word }: { index: number; word: Word }) {
  const ranges = useEditor((s) => s.edl!.ranges);
  const { edit, selectWord } = useEditor.getState();
  const [text, setText] = useState(word.text);
  useEffect(() => setText(word.text), [word]);

  const update = (patch: Partial<Word>) =>
    edit((e) => {
      const next = { ...word, ...patch };
      if (!next.text.trim() || next.end - next.start < 0.02) return e; // ignore invalid input
      const words = e.captions.words.map((w, i) => (i === index ? next : w)).sort((a, b) => a.start - b.start);
      return { ...e, captions: { ...e.captions, words } };
    });
  const nudge = (field: "start" | "end", delta: number) =>
    update({ [field]: Math.round(clamp(word[field] + delta, 0, Infinity) * 100) / 100 });

  return (
    <div className="form-card">
      <div className="form-card-head">
        Word
        <button
          type="button"
          className="danger small"
          onClick={() => {
            edit((e) => ({ ...e, captions: { ...e.captions, words: e.captions.words.filter((_, i) => i !== index) } }));
            selectWord(null);
          }}
        >
          <Icon name="trash" size={13} /> Delete
        </button>
      </div>
      <input
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={() => text !== word.text && update({ text })}
        onKeyDown={(event) => event.key === "Enter" && (event.target as HTMLInputElement).blur()}
        aria-label="Word text"
      />
      {(["start", "end"] as const).map((field) => (
        <div className="nudge" key={field}>
          <span>{field === "start" ? "Start" : "End"}</span>
          <button type="button" className="icon-button" aria-label={`${field} earlier`} onClick={() => nudge(field, -0.05)}>
            <Icon name="minus" size={13} />
          </button>
          <span className="timecode">{clock(sourceToOutput(word[field], ranges), 2)}</span>
          <button type="button" className="icon-button" aria-label={`${field} later`} onClick={() => nudge(field, 0.05)}>
            <Icon name="plus" size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}
