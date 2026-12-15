import { useEffect, useRef, useState } from "react";
import { retryJob } from "./api/client";
import { DONE_FOR_MS, JOB_LABELS, useActivity, type ActivityJob } from "./api/activity";
import { useConnection, useJobEvents } from "./api/useJobEvents";
import { Icon, Spinner } from "./Icon";
import { Progress, TaskIcon } from "./status";

/** The top bar's "what is Sectra doing" button: live count of running jobs, and a list
 * of every job (waiting, working with %, done, failed with the reason and Retry). */
export function ActivityTray() {
  const record = useActivity((s) => s.record);
  useJobEvents((event) => {
    if (event.type !== "ping") record(event);
  });
  const connection = useConnection();
  const all = useActivity((s) => s.jobs);
  const dismissed = useActivity((s) => s.dismissed);
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(Date.now());
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", escape);
    };
  }, [open]);

  const jobs = Object.values(all)
    .filter((job) => !dismissed[job.id])
    .filter((job) => job.status !== "succeeded" || now - job.changedAt < DONE_FOR_MS)
    .sort((a, b) => rank(a) - rank(b) || b.changedAt - a.changedAt);
  const running = jobs.filter((j) => j.status === "running").length;
  const waiting = jobs.filter((j) => j.status === "queued").length;
  const failed = jobs.filter((j) => j.status === "failed").length;

  const summary =
    connection !== "open"
      ? connection === "lost"
        ? "Live updates off"
        : "Connecting…"
      : running
        ? `${running} running${waiting ? ` · ${waiting} waiting` : ""}`
        : waiting
          ? `${waiting} waiting`
          : failed
            ? `${failed} failed`
            : "All quiet";

  return (
    <div className="activity" ref={root}>
      <button
        type="button"
        className={`activity-button${failed ? " has-failed" : ""}${connection !== "open" ? " offline" : ""}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen(!open)}
        title="Everything Sectra is working on"
      >
        {connection !== "open" ? (
          <Icon name="offline" size={14} />
        ) : running ? (
          <Spinner />
        ) : failed ? (
          <Icon name="alert" size={14} />
        ) : (
          <Icon name="activity" size={14} />
        )}
        <span aria-live="polite">{summary}</span>
        <Icon name="chevronDown" size={12} />
      </button>
      {open && (
        <div className="activity-panel" role="dialog" aria-label="Activity">
          <header>
            <h2>Activity</h2>
            <span className={`connection ${connection}`}>
              <span className="dot" />
              {connection === "open" ? "Live" : connection === "lost" ? "Disconnected" : "Reconnecting…"}
            </span>
          </header>
          {connection !== "open" && (
            <p className="hint">
              Progress isn't arriving right now. Work keeps running in the worker; this list catches up once the
              connection is back.
            </p>
          )}
          {jobs.length === 0 ? (
            <p className="placeholder">Nothing is running. Downloads, transcriptions, renders and face tracking show up here.</p>
          ) : (
            <ul className="activity-list">
              {jobs.map((job) => (
                <ActivityRow key={job.id} job={job} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function ActivityRow({ job }: { job: ActivityJob }) {
  const names = useActivity((s) => s.names);
  const dismiss = useActivity((s) => s.dismiss);
  const [retrying, setRetrying] = useState(false);
  const target = (job.clipId && names[job.clipId]) || (job.videoId && names[job.videoId]) || targetFallback(job);
  return (
    <li className={`activity-row status-${job.status}`}>
      <TaskIcon status={job.status} />
      <div className="activity-text">
        <span className="activity-label">
          {JOB_LABELS[job.type] ?? job.type}
          {job.status === "running" && job.progress > 0 && <span className="num"> · {Math.round(job.progress * 100)}%</span>}
          {job.status === "queued" && <span className="muted"> · waiting</span>}
          {job.status === "succeeded" && <span className="muted"> · done</span>}
        </span>
        <span className="activity-target" title={target}>
          {target}
        </span>
        {(job.status === "running" || job.status === "queued") && (
          <Progress value={job.status === "running" && job.progress > 0 ? job.progress : null} />
        )}
        {job.status === "failed" && job.error && <span className="task-error">{job.error}</span>}
      </div>
      {job.status === "failed" && (
        <div className="activity-actions">
          <button
            type="button"
            className="ghost small"
            disabled={retrying}
            onClick={() => {
              setRetrying(true);
              retryJob(job.id).finally(() => setRetrying(false));
            }}
          >
            {retrying ? <Spinner size={12} /> : <Icon name="refresh" size={13} />} Retry
          </button>
          <button type="button" className="icon-button" aria-label="Dismiss" onClick={() => dismiss(job.id)}>
            <Icon name="x" size={13} />
          </button>
        </div>
      )}
    </li>
  );
}

function targetFallback(job: ActivityJob): string {
  if (job.type === "background") return "Gameplay library";
  if (job.clipId) return "A clip";
  return "A video";
}

function rank(job: ActivityJob): number {
  return { running: 0, queued: 1, failed: 2, succeeded: 3 }[job.status];
}
