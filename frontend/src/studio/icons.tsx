/** Sectra's own icon set: 24px grid, 1.75px round-cap strokes, no fills except where a
 * shape needs weight (play, record). Drawn for this app — no third-party artwork. */

import type { SVGProps } from "react";

const PATHS = {
  play: <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none" />,
  pause: (
    <>
      <rect x="7" y="5.5" width="3.2" height="13" rx="1" fill="currentColor" stroke="none" />
      <rect x="13.8" y="5.5" width="3.2" height="13" rx="1" fill="currentColor" stroke="none" />
    </>
  ),
  undo: <path d="M9 7 4.5 11.5 9 16M5 11.5h9.5a4.5 4.5 0 0 1 0 9H12" />,
  redo: <path d="m15 7 4.5 4.5L15 16m4-4.5H9.5a4.5 4.5 0 0 0 0 9H12" />,
  plus: <path d="M12 5v14M5 12h14" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  back: <path d="M14.5 6 8.5 12l6 6" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  alert: <path d="M12 8v5m0 3.2v.3M10.3 4.2 2.9 17.5A2 2 0 0 0 4.6 20.5h14.8a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0Z" />,
  split: (
    <>
      <path d="M12 3v18" />
      <path d="M8.5 7H5a1.5 1.5 0 0 0-1.5 1.5v7A1.5 1.5 0 0 0 5 17h3.5M15.5 7H19a1.5 1.5 0 0 1 1.5 1.5v7A1.5 1.5 0 0 1 19 17h-3.5" />
    </>
  ),
  speed: (
    <>
      <path d="M4.2 16.5a8.5 8.5 0 1 1 15.6 0" />
      <path d="m12 13 4-4.5" />
      <circle cx="12" cy="13" r="1.3" fill="currentColor" stroke="none" />
    </>
  ),
  volume: (
    <>
      <path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z" />
      <path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" />
    </>
  ),
  mute: (
    <>
      <path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z" />
      <path d="m16 9.5 5 5m0-5-5 5" />
    </>
  ),
  trash: <path d="M4.5 7h15M9.5 7V4.8h5V7M6.5 7l.9 12.2a1.5 1.5 0 0 0 1.5 1.3h6.2a1.5 1.5 0 0 0 1.5-1.3L17.5 7M10 11v5.5m4-5.5v5.5" />,
  duplicate: (
    <>
      <rect x="8.5" y="8.5" width="11" height="11" rx="2.2" />
      <path d="M15.5 8.5V6.2a1.7 1.7 0 0 0-1.7-1.7H6.2a1.7 1.7 0 0 0-1.7 1.7v7.6a1.7 1.7 0 0 0 1.7 1.7h2.3" />
    </>
  ),
  replace: <path d="M4.5 9.5a7.5 7.5 0 0 1 13.4-3.2M19.5 4v4h-4M19.5 14.5a7.5 7.5 0 0 1-13.4 3.2M4.5 20v-4h4" />,
  text: <path d="M5 6.5V5h14v1.5M12 5v14m-3 0h6" />,
  captions: (
    <>
      <rect x="3" y="5.5" width="18" height="13" rx="2.5" />
      <path d="M10.5 10.3a2.2 2.2 0 1 0 0 3.4M17 10.3a2.2 2.2 0 1 0 0 3.4" />
    </>
  ),
  overlay: (
    <>
      <rect x="3" y="4.5" width="13" height="10" rx="2" />
      <rect x="9" y="10" width="12" height="9.5" rx="2" fill="var(--icon-cut, #141416)" />
    </>
  ),
  sticker: <path d="M20 12.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h6.5M20 12.5 12.5 20M20 12.5h-5.5a2 2 0 0 0-2 2V20M8.8 9.5h.01M15.2 9.5h.01" />,
  transition: <path d="M4 5.5v13l8-6.5zM20 5.5v13l-8-6.5z" />,
  filters: (
    <>
      <circle cx="9" cy="9.5" r="5" />
      <circle cx="15" cy="9.5" r="5" />
      <circle cx="12" cy="14.5" r="5" />
    </>
  ),
  adjust: <path d="M4 7h9m4 0h3M4 17h3m4 0h9M15 4.5v5M9 14.5v5" />,
  mic: (
    <>
      <rect x="9" y="3.5" width="6" height="11" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />
    </>
  ),
  templates: (
    <>
      <rect x="4" y="4" width="7" height="9" rx="1.6" />
      <rect x="13" y="4" width="7" height="5" rx="1.6" />
      <rect x="4" y="15" width="7" height="5" rx="1.6" />
      <rect x="13" y="11" width="7" height="9" rx="1.6" />
    </>
  ),
  frame: <path d="M4 8.5V5.5a1.5 1.5 0 0 1 1.5-1.5h3M15.5 4h3A1.5 1.5 0 0 1 20 5.5v3M20 15.5v3a1.5 1.5 0 0 1-1.5 1.5h-3M8.5 20h-3A1.5 1.5 0 0 1 4 18.5v-3" />,
  animate: (
    <>
      <path d="m12 4 5 8-5 8-5-8z" />
      <path d="M3.5 12H7m10 0h3.5" />
    </>
  ),
  zoom: (
    <>
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5M10.5 8v5M8 10.5h5" />
    </>
  ),
  media: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2.5" />
      <path d="M3 9h18M3 15h18M7.5 5v4m0 6v4m9-14v4m0 6v4" />
    </>
  ),
  music: (
    <>
      <path d="M9 17.5V6l10-2v11.5" />
      <circle cx="6.5" cy="17.5" r="2.5" />
      <circle cx="16.5" cy="15.5" r="2.5" />
    </>
  ),
  beats: <path d="M4 10v4m4-7v10m4-13v16m4-11v6m4-3v0" />,
  export: (
    <>
      <path d="M12 15V4m-4.5 4.5L12 4l4.5 4.5" />
      <path d="M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14" />
    </>
  ),
  crop: <path d="M7 3.5V17h13.5M3.5 7H17v13.5" />,
  face: (
    <>
      <path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8m8 0h2.5A1.5 1.5 0 0 1 20 5.5V8m0 8v2.5a1.5 1.5 0 0 1-1.5 1.5H16m-8 0H5.5A1.5 1.5 0 0 1 4 18.5V16" />
      <circle cx="12" cy="10.5" r="2.8" />
      <path d="M7.5 17a5 5 0 0 1 9 0" />
    </>
  ),
  layout: (
    <>
      <rect x="6" y="3" width="12" height="18" rx="2" />
      <path d="M6 12h12" />
    </>
  ),
  record: <circle cx="12" cy="12" r="6.5" fill="currentColor" stroke="none" />,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" stroke="none" />,
  upload: <path d="M12 15.5V4.5M7.5 9 12 4.5 16.5 9M4.5 15v3.5a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5V15" />,
  download: <path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M4.5 15v3.5a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5V15" />,
  send: <path d="M20.5 3.5 10 14M20.5 3.5 14 20.5l-4-6.5-6.5-4z" />,
  keyframe: <path d="m12 6 6 6-6 6-6-6z" />,
  magnet: <path d="M6 4.5v7a6 6 0 0 0 12 0v-7M6 8.5h3.5M14.5 8.5H18M9.5 4.5v7a2.5 2.5 0 0 0 5 0v-7" />,
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="2.8" />
    </>
  ),
  eyeOff: <path d="M4 4l16 16M10 5.7A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-2.6 3.4M6.6 6.9C3.9 8.6 2.5 12 2.5 12S6 18.5 12 18.5a9 9 0 0 0 4.4-1.1M9.9 9.9a2.8 2.8 0 0 0 4.2 4.2" />,
  sparkle: <path d="M12 3.5 13.8 10l6.7 2-6.7 2L12 20.5 10.2 14l-6.7-2 6.7-2zM18.5 3.5v3m-1.5-1.5h3" />,
  library: (
    <>
      <rect x="3.5" y="4" width="7" height="7" rx="1.6" />
      <rect x="13.5" y="4" width="7" height="7" rx="1.6" />
      <rect x="3.5" y="13" width="7" height="7" rx="1.6" />
      <rect x="13.5" y="13" width="7" height="7" rx="1.6" />
    </>
  ),
  link: <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />,
  refresh: <path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4" />,
  // Fit the whole film into the timeline: two edges with arrows pushing out to them.
  fit: <path d="M4 5v14M20 5v14M7.5 12h9M10 9.5 7.5 12l2.5 2.5M14 9.5l2.5 2.5-2.5 2.5" />,
  chevron: <path d="m6.5 9.5 5.5 5.5 5.5-5.5" />,
  ratio: <path d="M8.5 3.5h7A1.5 1.5 0 0 1 17 5v14a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 7 19V5a1.5 1.5 0 0 1 1.5-1.5Z" />,
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {PATHS[name]}
    </svg>
  );
}
