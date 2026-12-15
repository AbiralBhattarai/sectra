/** Sectra's icon set: drawn on a 16-unit grid, 1.6 stroke, round caps, currentColor.
 * One family for the whole app (no emoji or text glyphs standing in for icons). */
const PATHS = {
  play: <path d="M5 3.2v9.6c0 .5.5.8.9.5l7.3-4.8a.6.6 0 0 0 0-1L5.9 2.7c-.4-.3-.9 0-.9.5Z" fill="currentColor" stroke="none" />,
  pause: (
    <>
      <rect x="4" y="3" width="2.6" height="10" rx=".8" fill="currentColor" stroke="none" />
      <rect x="9.4" y="3" width="2.6" height="10" rx=".8" fill="currentColor" stroke="none" />
    </>
  ),
  split: (
    <>
      <path d="M8 1.5v13" />
      <path d="M3 5 1.5 8 3 11M13 5l1.5 3L13 11" />
    </>
  ),
  trash: <path d="M2.5 4h11M6 4V2.6h4V4M4 4l.7 9.2c0 .5.5.8 1 .8h4.6c.5 0 1-.3 1-.8L12 4M6.6 6.6v4.6M9.4 6.6v4.6" />,
  undo: <path d="M5.5 3.5 2.5 6.5l3 3M2.8 6.5h6.7a4 4 0 0 1 0 8H7" />,
  redo: <path d="m10.5 3.5 3 3-3 3M13.2 6.5H6.5a4 4 0 0 0 0 8H9" />,
  check: <path d="m3 8.5 3.2 3.2L13 4.8" />,
  x: <path d="M4 4l8 8M12 4l-8 8" />,
  plus: <path d="M8 3v10M3 8h10" />,
  minus: <path d="M3 8h10" />,
  lock: (
    <>
      <rect x="3" y="7" width="10" height="7" rx="1.6" />
      <path d="M5.4 7V5a2.6 2.6 0 0 1 5.2 0v2" />
    </>
  ),
  upload: <path d="M8 10.5V2.5M4.8 5.5 8 2.3l3.2 3.2M2.5 10.5v2a1.5 1.5 0 0 0 1.5 1.5h8a1.5 1.5 0 0 0 1.5-1.5v-2" />,
  download: <path d="M8 2.5v8M4.8 7.5 8 10.7l3.2-3.2M2.5 10.5v2a1.5 1.5 0 0 0 1.5 1.5h8a1.5 1.5 0 0 0 1.5-1.5v-2" />,
  send: <path d="M14 2 7 9M14 2l-4.5 12-2.5-5-5-2.5L14 2Z" />,
  refresh: <path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9M13.5 2.5v3.2h-3.2" />,
  fit: <path d="M2 5.5V3a1 1 0 0 1 1-1h2.5M10.5 2H13a1 1 0 0 1 1 1v2.5M14 10.5V13a1 1 0 0 1-1 1h-2.5M5.5 14H3a1 1 0 0 1-1-1v-2.5" />,
  captions: (
    <>
      <rect x="1.8" y="3" width="12.4" height="10" rx="2" />
      <path d="M7 6.6a1.8 1.8 0 1 0 0 2.8M11.4 6.6a1.8 1.8 0 1 0 0 2.8" />
    </>
  ),
  text: <path d="M3 4V2.8h10V4M8 2.8V13.5M6 13.5h4" />,
  zoom: (
    <>
      <rect x="2" y="2" width="12" height="12" rx="2" />
      <rect x="5" y="5" width="6" height="6" rx="1" />
    </>
  ),
  music: (
    <>
      <path d="M6 12V3.2l7-1.4v8.6" />
      <circle cx="4.2" cy="12" r="1.9" />
      <circle cx="11.2" cy="10.4" r="1.9" />
    </>
  ),
  person: (
    <>
      <circle cx="8" cy="4.6" r="2.6" />
      <path d="M8 7.2V11M8 8.6 4.8 10M8 8.6l3.2 1.4M8 11l-2.4 3.4M8 11l2.4 3.4" />
    </>
  ),
  export: <path d="M8 1.8v8.4M5 4.6l3-2.8 3 2.8M5.5 7H4a1.5 1.5 0 0 0-1.5 1.5v4A1.5 1.5 0 0 0 4 14h8a1.5 1.5 0 0 0 1.5-1.5v-4A1.5 1.5 0 0 0 12 7h-1.5" />,
  alert: (
    <>
      <path d="M8 1.8 1.4 13.2a.8.8 0 0 0 .7 1.2h11.8a.8.8 0 0 0 .7-1.2L8 1.8Z" />
      <path d="M8 6.2v3.4M8 11.8v.1" />
    </>
  ),
  clock: (
    <>
      <circle cx="8" cy="8" r="6" />
      <path d="M8 4.6V8l2.4 1.6" />
    </>
  ),
  activity: <path d="M1.5 8.5h3l2-5 3 9 2-4h3" />,
  offline: (
    <>
      <path d="M1.5 6a9.5 9.5 0 0 1 13 0M3.8 8.6a6.2 6.2 0 0 1 8.4 0M6.2 11.1a2.8 2.8 0 0 1 3.6 0" />
      <path d="M2 2l12 12" />
    </>
  ),
  chevronDown: <path d="m4 6 4 4 4-4" />,
  chevronRight: <path d="m6 4 4 4-4 4" />,
  external: <path d="M9.5 2.5h4v4M13.5 2.5 7.5 8.5M12 9.5V13a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h3.5" />,
  frameStandard: <rect x="5" y="1.8" width="6" height="12.4" rx="1.2" />,
  frameSplit: (
    <>
      <rect x="5" y="1.8" width="6" height="12.4" rx="1.2" />
      <path d="M5 8h6" />
    </>
  ),
  frameStreamer: (
    <>
      <rect x="5" y="1.8" width="6" height="12.4" rx="1.2" />
      <rect x="7.6" y="9.6" width="2.4" height="3" rx=".5" fill="currentColor" stroke="none" />
    </>
  ),
  face: (
    <>
      <path d="M2 5V3.4A1.4 1.4 0 0 1 3.4 2H5M11 2h1.6A1.4 1.4 0 0 1 14 3.4V5M14 11v1.6a1.4 1.4 0 0 1-1.4 1.4H11M5 14H3.4A1.4 1.4 0 0 1 2 12.6V11" />
      <circle cx="8" cy="7" r="2.2" />
      <path d="M4.8 12a3.4 3.4 0 0 1 6.4 0" />
    </>
  ),
  film: (
    <>
      <rect x="2" y="2" width="12" height="12" rx="1.6" />
      <path d="M5 2v12M11 2v12M2 5.5h3M2 10.5h3M11 5.5h3M11 10.5h3" />
    </>
  ),
  link: <path d="M6.6 9.4 9.4 6.6M7 4.2l1-1a2.8 2.8 0 0 1 4 4l-1 1M9 11.8l-1 1a2.8 2.8 0 0 1-4-4l1-1" />,
} as const;

export type IconName = keyof typeof PATHS;

interface Props {
  name: IconName;
  size?: number;
  className?: string;
  /** A label for an icon that stands alone; omitted = decorative. */
  label?: string;
}

export function Icon({ name, size = 16, className, label }: Props) {
  return (
    <svg
      className={className ? `icon-svg ${className}` : "icon-svg"}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}

/** An indeterminate spinner, for work with no progress figure yet. */
export function Spinner({ size = 14, label }: { size?: number; label?: string }) {
  return (
    <svg
      className="spinner"
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
      <path d="M14 8a6 6 0 0 0-6-6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
