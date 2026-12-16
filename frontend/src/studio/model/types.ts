/** The project timeline. Mirrors the backend `Timeline` (domain/models/timeline.py).
 *
 * Two clocks, each where it belongs:
 * - project time (seconds from the start of the video being made) places things on the
 *   timeline: item starts, text, stickers, audio, keyframes (relative to their item),
 *   beats;
 * - source time (seconds into an item's footage) is used for what moves with the
 *   footage: zooms, tracking shots and caption words live on the video item. */

export type AspectRatio = "9:16" | "1:1" | "4:3" | "16:9";
export const ASPECTS: Record<AspectRatio, number> = {
  "9:16": 9 / 16,
  "1:1": 1,
  "4:3": 4 / 3,
  "16:9": 16 / 9,
};
/** Output pixels of each frame (domain/services/framing.py OUTPUT_SIZES). */
export const OUTPUT_SIZES: Record<AspectRatio, [number, number]> = {
  "9:16": [1080, 1920],
  "1:1": [1080, 1080],
  "4:3": [1440, 1080],
  "16:9": [1920, 1080],
};

export type CaptionStyle = "bold-highlight" | "clean" | "boxed" | "none";
export type OverlayStyle = "title" | "label";

export const MIN_RATE = 0.25;
export const MAX_RATE = 4;

export interface Word {
  text: string;
  start: number;
  end: number;
  probability?: number | null;
}

export interface Span {
  start: number;
  end: number;
}

/** Exactly one is set. */
export interface AssetRef {
  video_id?: string | null;
  asset_id?: string | null;
  music?: string | null;
}

/** From `at` seconds into the item's source span, play at `rate`. */
export interface SpeedStep {
  at: number;
  rate: number;
}

export type TransitionKind =
  | "fade"
  | "dissolve"
  | "wipeleft"
  | "wiperight"
  | "slideup"
  | "slidedown"
  | "zoomin"
  | "blur";
export const TRANSITIONS: TransitionKind[] = [
  "fade",
  "dissolve",
  "wipeleft",
  "wiperight",
  "slideup",
  "slidedown",
  "zoomin",
  "blur",
];

export interface Transition {
  kind: TransitionKind;
  /** Seconds the two items overlap, (0, 3]. */
  duration: number;
}

export interface Crop {
  x: number;
  y: number;
  scale: number;
}

export interface Shot {
  start: number;
  face: number;
  x: number;
  y: number;
}

export interface Tracking {
  enabled: boolean;
  span: Span;
  shots: Shot[];
}

export interface Zoom {
  start: number;
  end: number;
  scale: number;
  ramp: number;
}

export interface Facecam {
  x: number;
  y: number;
  scale: number;
}

/** How the source picture fills the item's box (source time). */
export interface Framing {
  crop: Crop;
  split_screen: boolean;
  tracking: Tracking | null;
  zooms: Zoom[];
  facecam: Facecam | null;
}

export type LookPreset =
  | "none"
  | "warm"
  | "cool"
  | "vivid"
  | "mono"
  | "fade"
  | "noir"
  | "teal-orange"
  | "vintage";

/** A preset plus adjustments, each -1..1 (0 = unchanged). */
export interface Look {
  preset: LookPreset;
  exposure: number;
  contrast: number;
  saturation: number;
  temperature: number;
}

/** Centre (fractions of the frame), width as a fraction of the frame width, rotation in
 * degrees (clockwise), opacity 0..1. */
export interface Placement {
  x: number;
  y: number;
  scale: number;
  rotation: number;
  opacity: number;
}

export type Ease = "linear" | "ease-in" | "ease-out" | "ease-in-out" | "hold";

/** The placement `at` seconds after the item starts. */
export interface Keyframe {
  at: number;
  placement: Placement;
  ease: Ease;
}

export interface VideoItem {
  type: "video";
  id: string;
  asset: AssetRef;
  start: number;
  /** Main track only: empty time before the item (0 = right after the previous one). */
  gap?: number;
  source_in: number;
  source_out: number;
  speed: SpeedStep[];
  transition_in: Transition | null;
  framing: Framing;
  look: Look;
  placement: Placement;
  keyframes: Keyframe[];
  volume: number;
  fade_in: number;
  fade_out: number;
  words: Word[];
}

export type TextAnimation = "none" | "fade" | "pop" | "slide-up" | "typewriter";

export interface TextItem {
  type: "text";
  id: string;
  start: number;
  duration: number;
  text: string;
  style: OverlayStyle;
  placement: Placement;
  animation_in: TextAnimation;
  animation_out: TextAnimation;
  keyframes: Keyframe[];
}

export interface StickerItem {
  type: "sticker";
  id: string;
  asset: AssetRef;
  start: number;
  duration: number;
  placement: Placement;
  keyframes: Keyframe[];
}

export interface AudioItem {
  type: "audio";
  id: string;
  asset: AssetRef;
  start: number;
  duration: number;
  source_in: number;
  volume: number;
  fade_in: number;
  fade_out: number;
  loop: boolean;
  duck: boolean;
}

export type Item = VideoItem | TextItem | StickerItem | AudioItem;
export type TrackKind = "main" | "overlay" | "text" | "sticker" | "audio";
export const TRACK_ITEMS: Record<TrackKind, Item["type"]> = {
  main: "video",
  overlay: "video",
  text: "text",
  sticker: "sticker",
  audio: "audio",
};

export interface Track {
  id: string;
  kind: TrackKind;
  items: Item[];
  muted: boolean;
  hidden: boolean;
}

export interface CaptionSettings {
  style: CaptionStyle;
  /** Bottom edge of the caption block as a fraction of the height; null = the style's. */
  y: number | null;
  /** Centre of the block as a fraction of the width, used with `y` (dragged captions). */
  x?: number;
}

export type Emotion = "neutral" | "happy" | "sad" | "angry" | "shocked" | "smug";
export const EMOTIONS: Emotion[] = ["neutral", "happy", "sad", "angry", "shocked", "smug"];

/** One Rhubarb mouth shape from `start` to `end` (narration source time). */
export interface MouthCue {
  start: number;
  end: number;
  shape: string;
}

export interface Mood {
  start: number;
  end: number;
  emotion: Emotion;
}

export interface CharacterTrack {
  name: string;
  x: number;
  y: number;
  scale: number;
  enabled: boolean;
  moods: Mood[];
}

export interface Timeline {
  aspect: AspectRatio;
  fps: number;
  /** `tracks[0]` is the main video track; later tracks draw on top. */
  tracks: Track[];
  captions: CaptionSettings;
  character: CharacterTrack | null;
  /** Beat markers (project time) that edits snap to. */
  beats: number[];
}

export const NEUTRAL_LOOK: Look = {
  preset: "none",
  exposure: 0,
  contrast: 0,
  saturation: 0,
  temperature: 0,
};
export const FULL_FRAME: Placement = { x: 0.5, y: 0.5, scale: 1, rotation: 0, opacity: 1 };

export function newId(): string {
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
