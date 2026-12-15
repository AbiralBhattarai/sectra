import { useEffect, useRef, useSyncExternalStore } from "react";
import type { JobEvent } from "./types";

/** One /api/events connection for the whole app. Each hook used to open its own, and a
 * browser allows only ~6 connections per host over HTTP/1.1: with a few panels open, the
 * never-ending SSE streams starved ordinary requests (clip loads hung). */
type Listener = (event: JobEvent) => void;
export type Connection = "connecting" | "open" | "lost";

const listeners = new Set<Listener>();
const connectionListeners = new Set<() => void>();
let source: EventSource | null = null;
let connection: Connection = "connecting";

function setConnection(next: Connection) {
  if (next === connection) return;
  connection = next;
  connectionListeners.forEach((notify) => notify());
}

function ensureSource() {
  if (source) return;
  // EventSource reconnects on its own after a dropped connection.
  source = new EventSource("/api/events");
  source.onopen = () => setConnection("open");
  source.onerror = () => setConnection(source?.readyState === EventSource.CLOSED ? "lost" : "connecting");
  source.addEventListener("job", (message) => {
    const event = JSON.parse((message as MessageEvent<string>).data) as JobEvent;
    listeners.forEach((listener) => listener(event));
  });
}

/** Calls `onEvent` for every job event from the shared /api/events stream. */
export function useJobEvents(onEvent: (event: JobEvent) => void): void {
  const handler = useRef(onEvent);
  handler.current = onEvent;

  useEffect(() => {
    ensureSource();
    const listener: Listener = (event) => handler.current(event);
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }, []);
}

/** Whether live job updates are arriving, so the UI can say when they aren't. */
export function useConnection(): Connection {
  return useSyncExternalStore(
    (notify) => {
      ensureSource();
      connectionListeners.add(notify);
      return () => {
        connectionListeners.delete(notify);
      };
    },
    () => connection,
  );
}
