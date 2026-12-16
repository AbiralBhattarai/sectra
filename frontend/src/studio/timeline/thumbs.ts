/** Filmstrip thumbnails, made in the browser: one hidden <video> per file seeks to each
 * asked-for time in turn and the frame is kept as a small JPEG object URL. Times are
 * rounded to a grid so scrolling and zooming reuse what was already drawn. */

import { useEffect, useState } from "react";

const HEIGHT = 96;
const MAX = 1500;

const done = new Map<string, string>();
const queues = new Map<string, { video: HTMLVideoElement; wanted: number[]; busy: boolean }>();
const listeners = new Set<() => void>();
let notifyScheduled = false;

const key = (src: string, t: number) => `${src}@${t.toFixed(2)}`;

/** The thumbnail of `src` at `t` seconds (in the file), or null while it's being made. */
export function thumb(src: string, t: number): string | null {
  const found = done.get(key(src, t));
  if (found) return found;
  let queue = queues.get(src);
  if (!queue) {
    const video = document.createElement("video");
    video.muted = true;
    video.preload = "auto";
    video.crossOrigin = "anonymous";
    video.src = src;
    queue = { video, wanted: [], busy: false };
    queues.set(src, queue);
  }
  if (!queue.wanted.includes(t)) queue.wanted.push(t);
  pump(src);
  return null;
}

/** Quantise a time to the thumbnail grid for a tile `seconds` long. */
export function gridTime(t: number, seconds: number): number {
  const step = seconds <= 0.5 ? 0.25 : seconds <= 2 ? 0.5 : seconds <= 8 ? 2 : 10;
  return Math.max(0, Math.round(t / step) * step);
}

function pump(src: string) {
  const queue = queues.get(src)!;
  if (queue.busy || !queue.wanted.length) return;
  queue.busy = true;
  // Only the latest requests matter (what's on screen now); within them, the order they
  // were asked in, which is left to right from the start of the strip.
  if (queue.wanted.length > 60) queue.wanted.splice(0, queue.wanted.length - 60);
  const t = queue.wanted.shift()!;
  const { video } = queue;
  const grab = () => {
    video.removeEventListener("seeked", grab);
    try {
      const canvas = document.createElement("canvas");
      canvas.height = HEIGHT;
      canvas.width = Math.round((HEIGHT * video.videoWidth) / Math.max(video.videoHeight, 1));
      canvas.getContext("2d")!.drawImage(video, 0, 0, canvas.width, canvas.height);
      canvas.toBlob(
        (blob) => {
          if (blob) store(key(src, t), URL.createObjectURL(blob));
          queue.busy = false;
          pump(src);
        },
        "image/jpeg",
        0.7,
      );
    } catch {
      queue.busy = false;
      pump(src);
    }
  };
  const seek = () => {
    video.addEventListener("seeked", grab);
    video.currentTime = Math.min(t, Math.max((video.duration || t) - 0.05, 0));
  };
  if (video.readyState >= 1) seek();
  else {
    video.addEventListener("loadedmetadata", seek, { once: true });
    video.addEventListener(
      "error",
      () => {
        queue.wanted = [];
        queue.busy = false;
      },
      { once: true },
    );
  }
}

function store(k: string, url: string) {
  done.set(k, url);
  if (done.size > MAX) {
    const oldest = done.keys().next().value!;
    URL.revokeObjectURL(done.get(oldest)!);
    done.delete(oldest);
  }
  if (!notifyScheduled) {
    notifyScheduled = true;
    requestAnimationFrame(() => {
      notifyScheduled = false;
      listeners.forEach((l) => l());
    });
  }
}

/** Re-renders the caller when new thumbnails arrive. */
export function useThumbs() {
  const [, set] = useState(0);
  useEffect(() => {
    const l = () => set((n) => n + 1);
    listeners.add(l);
    return () => void listeners.delete(l);
  }, []);
}
