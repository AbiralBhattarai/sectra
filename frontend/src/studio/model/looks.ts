/** Colour looks as numbers. Mirrors backend/sectra/domain/services/looks.py: the
 * preview's shader and the renderer's eq/colortemperature filters apply `LookParams`. */

import type { Look, LookPreset } from "./types";

/** Preset → [exposure, contrast, saturation, temperature, mono], each -1..1. */
export const PRESETS: Record<LookPreset, [number, number, number, number, boolean]> = {
  none: [0, 0, 0, 0, false],
  warm: [0.02, 0.05, 0.1, 0.35, false],
  cool: [0, 0.05, 0, -0.35, false],
  vivid: [0.02, 0.15, 0.4, 0, false],
  mono: [0, 0.1, 0, 0, true],
  fade: [0.06, -0.25, -0.2, 0.05, false],
  noir: [-0.04, 0.35, 0, 0, true],
  "teal-orange": [0, 0.15, 0.2, 0.2, false],
  vintage: [0.03, -0.1, -0.3, 0.35, false],
};

export interface LookParams {
  /** Added to every channel (ffmpeg eq brightness), -0.25..0.25. */
  brightness: number;
  /** Around mid-grey, 0..2. */
  contrast: number;
  /** 0 = grey, 1 = unchanged, 0..2. */
  saturation: number;
  /** Kelvin; 6500 = neutral. */
  kelvin: number;
}

const clamp = (v: number) => Math.min(Math.max(v, -1), 1);
const round = (v: number, d: number) => Math.round(v * 10 ** d) / 10 ** d;

export function lookParams(look: Look): LookParams {
  const [e, c, s, t, mono] = PRESETS[look.preset];
  const exposure = clamp(e + look.exposure);
  const contrast = clamp(c + look.contrast);
  const saturation = mono ? -1 : clamp(s + look.saturation);
  const temperature = clamp(t + look.temperature);
  return {
    brightness: round(0.25 * exposure, 4),
    contrast: round(1 + contrast, 4),
    saturation: round(1 + saturation, 4),
    kelvin: Math.round(6500 - 3000 * temperature),
  };
}
