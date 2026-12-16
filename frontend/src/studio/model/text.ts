/** How a text item looks at a moment: placement (keyframes), in/out animations and the
 * typewriter reveal. Mirrors the ASS renderer (ass_builder._text_events) and the shared
 * timings in backend/sectra/domain/services/text_animation.py. */

import { placementAt } from "./keyframes";
import type { Placement, TextItem } from "./types";

export const ENTER_SECONDS = 0.3;
export const EXIT_SECONDS = 0.3;
export const POP_SECONDS = 0.2;
export const SLIDE_DISTANCE = 0.05;

export function typewriterSeconds(duration: number): number {
  return Math.min(1, duration * 0.4);
}

export interface TextState extends Placement {
  /** Letters shown (typewriter); the whole text otherwise. */
  letters: number;
}

/** The text's state `offset` seconds after it starts (null outside it). */
export function textAt(item: TextItem, offset: number): TextState | null {
  const length = item.duration;
  if (offset < 0 || offset >= length) return null;
  const p = placementAt(item.placement, item.keyframes, offset);
  let { y, scale, opacity } = p;
  if (item.animation_in === "fade" && offset < ENTER_SECONDS) opacity *= offset / ENTER_SECONDS;
  if (item.animation_out === "fade" && offset > length - EXIT_SECONDS)
    opacity *= Math.max(0, (length - offset) / EXIT_SECONDS);
  if (item.animation_in === "slide-up" && offset < ENTER_SECONDS)
    y += SLIDE_DISTANCE * (1 - offset / ENTER_SECONDS);
  if (item.animation_out === "slide-up" && offset > length - EXIT_SECONDS)
    y -= (SLIDE_DISTANCE * (offset - (length - EXIT_SECONDS))) / EXIT_SECONDS;
  if (item.animation_in === "pop" && offset < POP_SECONDS) scale *= offset / POP_SECONDS;
  if (item.animation_out === "pop" && offset > length - EXIT_SECONDS)
    scale *= Math.max(0, (length - offset) / EXIT_SECONDS);
  let letters = item.text.length;
  if (item.animation_in === "typewriter") {
    const reveal = typewriterSeconds(length);
    letters = Math.min(item.text.length, Math.floor((offset / reveal) * item.text.length + 1e-9));
  }
  return { ...p, y, scale, opacity, letters };
}
