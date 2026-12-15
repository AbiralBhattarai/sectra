import { useEffect, useRef, useState, type ReactNode } from "react";
import type { JobStatus } from "./api/types";
import { Icon, Spinner } from "./Icon";

/** Seconds since `running` last turned true (ticks once a second while it is). */
export function useElapsed(running: boolean): number {
  const started = useRef<number | null>(null);
  const [, tick] = useState(0);
  if (running && started.current == null) started.current = Date.now();
  if (!running) started.current = null;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  return started.current == null ? 0 : (Date.now() - started.current) / 1000;
}

/** "about 2 min left", from how fast the progress moved over the last ~20 s. Jobs don't
 * advance evenly (a render prepares its layers before ffmpeg reports anything), so the
 * average since the start badly overestimates; nothing is shown until 10% is done. */
export function useTimeLeft(progress: number, running: boolean): string | null {
  const samples = useRef<{ at: number; progress: number }[]>([]);
  if (!running) samples.current = [];
  const now = Date.now();
  const list = samples.current;
  if (running && (list.length === 0 || list[list.length - 1].progress !== progress)) {
    list.push({ at: now, progress });
  }
  while (list.length > 2 && now - list[1].at > 20_000) list.shift();
  if (!running || progress < 0.1 || progress >= 1 || list.length < 2) return null;
  const first = list[0];
  const rate = (progress - first.progress) / ((now - first.at) / 1000);
  if (!(rate > 0)) return null;
  return remaining((1 - progress) / rate);
}

function remaining(left: number): string {
  if (left < 10) return "a few seconds left";
  if (left < 60) return `about ${Math.round(left / 5) * 5} s left`;
  return `about ${Math.round(left / 60)} min left`;
}

export function duration(seconds: number): string {
  const s = Math.round(seconds);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

/** A thin bar: a fraction 0..1, or `null` for work whose size isn't known yet. */
export function Progress({ value, tone = "accent" }: { value: number | null; tone?: "accent" | "ok" | "danger" }) {
  return (
    <div
      className={`progress tone-${tone}${value == null ? " indeterminate" : ""}`}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value == null ? undefined : Math.round(value * 100)}
    >
      <span style={value == null ? undefined : { width: `${Math.max(2, value * 100)}%` }} />
    </div>
  );
}

interface TaskProps {
  status: JobStatus | "starting";
  /** What's happening, e.g. "Rendering" or "Tracking faces". */
  label: string;
  progress?: number;
  /** Shown while queued: why it's waiting. */
  queuedHint?: string;
  error?: string | null;
  onRetry?: () => void;
  children?: ReactNode;
}

/** One long-running task, told honestly: waiting / working (with % and time left) /
 * done / failed with the reason and a retry. */
export function TaskStatus({ status, label, progress = 0, queuedHint, error, onRetry, children }: TaskProps) {
  const running = status === "running" || status === "starting";
  const elapsed = useElapsed(running);
  const left = useTimeLeft(progress, status === "running");
  return (
    <div className={`task task-${status}`} role="status" aria-live="polite">
      <div className="task-line">
        <TaskIcon status={status} />
        <span className="task-label">
          {status === "queued" ? `${label} · waiting for the worker` : label}
          {status === "running" && progress > 0 && <span className="num"> · {Math.round(progress * 100)}%</span>}
        </span>
        {running && elapsed >= 2 && <span className="task-time num">{left ?? duration(elapsed)}</span>}
        {status === "failed" && onRetry && (
          <button type="button" className="ghost small" onClick={onRetry}>
            <Icon name="refresh" size={13} /> Retry
          </button>
        )}
      </div>
      {(status === "running" || status === "queued" || status === "starting") && (
        <Progress value={status === "running" && progress > 0 ? progress : null} />
      )}
      {status === "queued" && queuedHint && <p className="hint">{queuedHint}</p>}
      {status === "failed" && error && <p className="task-error">{error}</p>}
      {children}
    </div>
  );
}

export function TaskIcon({ status }: { status: JobStatus | "starting" }) {
  if (status === "succeeded") return <Icon name="check" className="tone-ok" size={14} />;
  if (status === "failed") return <Icon name="alert" className="tone-danger" size={14} />;
  if (status === "queued") return <Icon name="clock" className="tone-muted" size={14} />;
  return <Spinner />;
}
