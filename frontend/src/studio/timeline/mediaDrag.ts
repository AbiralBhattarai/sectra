/** Drag and drop from the media drawer onto the timeline. A drag's data can't carry
 * objects (and words may still be loading), so the drawer leaves a resolver here and the
 * dataTransfer only marks the drag as ours. */

import type { DragEvent } from "react";
import type { MediaDrop } from "../model/uiOps";

export const MEDIA_TYPE = "application/x-sectra-media";

let pending: { kind: MediaDrop["kind"]; length: number; resolve: () => Promise<MediaDrop> } | null = null;

/** `draggable` props for a drawer tile. `length` (s) sizes the drop preview. */
export function mediaDraggable(kind: MediaDrop["kind"], length: number, resolve: () => Promise<MediaDrop>) {
  return {
    draggable: true,
    onDragStart: (e: DragEvent) => {
      pending = { kind, length, resolve };
      e.dataTransfer.effectAllowed = "copy";
      e.dataTransfer.setData(MEDIA_TYPE, kind);
      e.dataTransfer.setData("text/plain", "");
    },
    onDragEnd: () => {
      pending = null;
    },
  };
}

/** The drag in progress, if it came from the drawer. */
export function currentMediaDrag() {
  return pending;
}

export function isMediaDrag(e: DragEvent): boolean {
  return Array.from(e.dataTransfer.types).includes(MEDIA_TYPE) && pending != null;
}
