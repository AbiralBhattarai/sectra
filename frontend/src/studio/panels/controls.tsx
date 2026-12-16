/** Small controls shared by the panels: a slider row that previews while dragging and
 * lands as one undo step, segmented choices and a chip grid. */

import { useRef, useState, type ReactNode } from "react";
import type { Timeline } from "../model/types";
import { liveEdit } from "../store";

interface SliderProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  format?: (v: number) => string;
  /** The timeline with the value applied (called on every move). */
  apply: (t: Timeline, v: number) => Timeline;
  /** Double-click resets to this. */
  reset?: number;
}

export function Slider({ label, value, min, max, step = 0.01, format, apply, reset }: SliderProps) {
  const drag = useRef<ReturnType<typeof liveEdit> | null>(null);
  const [draft, setDraft] = useState<number | null>(null);
  const shown = draft ?? value;
  const set = (v: number) => {
    setDraft(v);
    drag.current ??= liveEdit();
    drag.current.update((t) => apply(t, v));
  };
  const end = () => {
    drag.current?.commit();
    drag.current = null;
    setDraft(null);
  };
  return (
    <label className="slider" onDoubleClick={() => reset != null && (set(reset), end())}>
      <span className="slider-label">{label}</span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={shown}
        onChange={(e) => set(Number(e.target.value))}
        onPointerUp={end}
        onKeyUp={end}
        onBlur={() => drag.current && end()}
      />
      <output className="slider-value">{format ? format(shown) : shown.toFixed(2)}</output>
    </label>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { id: T; label: ReactNode; title?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          className={value === o.id ? "on" : undefined}
          title={o.title}
          onClick={() => onChange(o.id)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="sheet-section">
      <header>
        <h3>{title}</h3>
        {aside}
      </header>
      {children}
    </section>
  );
}

export const pct = (v: number) => `${Math.round(v * 100)}`;
export const signed = (v: number) => `${v > 0 ? "+" : ""}${Math.round(v * 100)}`;
export const secs = (v: number) => `${v.toFixed(1)} s`;
