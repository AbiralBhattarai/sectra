import { offsetOf, round } from "./timing";
import type { CaptionStyle, Timeline, Word } from "./types";

/** A group of words shown together. Mirrored by the backend's ASS renderer. */
export interface CaptionPage {
  words: Word[];
  start: number;
  end: number;
}

const RULES: Record<Exclude<CaptionStyle, "none">, { maxWords: number; maxGap: number; breakAfter: RegExp }> = {
  "bold-highlight": { maxWords: 3, maxGap: 0.5, breakAfter: /[.?!,;:]$/ },
  clean: { maxWords: 7, maxGap: 0.7, breakAfter: /[.?!]$/ },
  boxed: { maxWords: 7, maxGap: 0.7, breakAfter: /[.?!]$/ },
};

/** Captions linger this long after their last word unless the next page starts. */
export const HOLD_SECONDS = 0.3;

export function paginate(words: Word[], style: CaptionStyle): CaptionPage[] {
  if (style === "none") return [];
  const rule = RULES[style];
  const pages: CaptionPage[] = [];
  let current: Word[] = [];
  const flush = () => {
    if (current.length) pages.push({ words: current, start: current[0].start, end: current[current.length - 1].end });
    current = [];
  };
  for (const word of words) {
    const last = current[current.length - 1];
    if (last && (current.length >= rule.maxWords || word.start - last.end > rule.maxGap)) flush();
    current.push(word);
    if (rule.breakAfter.test(word.text)) flush();
  }
  flush();
  return pages;
}

/** The page on screen at source time `t`, if any. */
export function pageAt(pages: CaptionPage[], t: number): CaptionPage | null {
  for (let i = pages.length - 1; i >= 0; i--) {
    const page = pages[i];
    if (page.start > t) continue;
    const next = pages[i + 1];
    const hideAt = Math.min(page.end + HOLD_SECONDS, next ? next.start : Infinity);
    return t < hideAt ? page : null;
  }
  return null;
}

/** Words spoken in the main track's clips, in project time (the backend's
 * `timeline_planning._caption_words`). */
export function captionWords(timeline: Timeline): Word[] {
  const words: Word[] = [];
  for (const item of timeline.tracks[0].items) {
    if (item.type !== "video") continue;
    for (const word of item.words) {
      if (word.start < item.source_in || word.end > item.source_out) continue;
      words.push({
        ...word,
        start: round(item.start + offsetOf(item, word.start), 3),
        end: round(item.start + offsetOf(item, word.end), 3),
      });
    }
  }
  return words.sort((a, b) => a.start - b.start);
}
