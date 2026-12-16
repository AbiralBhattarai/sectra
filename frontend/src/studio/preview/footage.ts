/** Where an item's footage plays from: a source video (whole, or the downloaded segment
 * that covers the item), an imported media file, or a music track. Resolved once per
 * span and cached; the preview and the filmstrip share the answers. */

import { useEffect, useState } from "react";
import { getFootage, getVideo, listMedia, mediaFileUrl, mediaUrl, musicUrl, segmentUrl } from "../../api/client";
import type { MediaAsset } from "../../api/types";
import type { AssetRef } from "../model/types";

export interface Footage {
  src: string;
  /** Source time t is at `t - offset` in the file. */
  offset: number;
  kind: "video" | "image" | "audio";
}

export type FootageResult = { ok: true; footage: Footage } | { ok: false; missing: boolean; error: string };

const cache = new Map<string, Promise<FootageResult>>();
let mediaIndex: Promise<Map<string, MediaAsset>> | null = null;

/** Imported media by id (refreshed with `forgetMedia` after an import). */
export function mediaById(): Promise<Map<string, MediaAsset>> {
  mediaIndex ??= listMedia()
    .then((list) => new Map(list.items.map((m) => [m.id, m])))
    .catch(() => {
      mediaIndex = null;
      return new Map();
    });
  return mediaIndex;
}

export function forgetMedia() {
  mediaIndex = null;
}

export function assetKey(asset: AssetRef): string {
  if (asset.video_id) return `video:${asset.video_id}`;
  if (asset.asset_id) return `asset:${asset.asset_id}`;
  return `music:${asset.music}`;
}

export function resolveFootage(asset: AssetRef, start: number, end: number): Promise<FootageResult> {
  // Whole sources resolve the same for every span; segments depend on it.
  const key = `${assetKey(asset)}@${start.toFixed(2)}-${end.toFixed(2)}`;
  let found = cache.get(key);
  if (!found) {
    found = resolve(asset, start, end);
    cache.set(key, found);
    // A missing stretch may be downloaded later: ask again next time.
    void found.then((r) => !r.ok && cache.delete(key));
  }
  return found;
}

async function resolve(asset: AssetRef, start: number, end: number): Promise<FootageResult> {
  try {
    if (asset.video_id) {
      const info = await getFootage(asset.video_id, start, Math.max(end, start + 0.05));
      const src = info.segment ? segmentUrl(asset.video_id, info.segment) : mediaUrl(asset.video_id, "source.mp4");
      return { ok: true, footage: { src, offset: info.offset, kind: "video" } };
    }
    if (asset.asset_id) {
      const media = (await mediaById()).get(asset.asset_id);
      if (!media) return { ok: false, missing: true, error: "This imported file was deleted" };
      const kind = media.kind === "image" ? "image" : media.kind === "audio" ? "audio" : "video";
      return { ok: true, footage: { src: mediaFileUrl(asset.asset_id), offset: 0, kind } };
    }
    if (asset.music) return { ok: true, footage: { src: musicUrl(asset.music), offset: 0, kind: "audio" } };
    return { ok: false, missing: true, error: "No footage" };
  } catch (e) {
    const status = (e as { status?: number }).status;
    return { ok: false, missing: status === 422 || status === 404, error: (e as Error).message };
  }
}

/** Footage of one item, once resolved (null while resolving or when it can't play). */
export function useFootage(asset: AssetRef, start: number, end: number): Footage | null {
  const [footage, setFootage] = useState<Footage | null>(null);
  const key = `${assetKey(asset)}@${start.toFixed(2)}-${end.toFixed(2)}`;
  useEffect(() => {
    let cancelled = false;
    void resolveFootage(asset, start, end).then((r) => !cancelled && setFootage(r.ok ? r.footage : null));
    return () => {
      cancelled = true;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return footage;
}

const durations = new Map<string, number | null>();

/** A source video's length in seconds, if known (loaded on first ask). */
export function sourceDuration(videoId: string, onLoad?: () => void): number | null {
  if (durations.has(videoId)) return durations.get(videoId) ?? null;
  durations.set(videoId, null);
  void getVideo(videoId)
    .then((v) => {
      durations.set(videoId, v.duration);
      onLoad?.();
    })
    .catch(() => undefined);
  return null;
}
