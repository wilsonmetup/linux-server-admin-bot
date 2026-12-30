import type { Level } from "../situation";

const inside = (value: number) => `${Math.min(100, Math.max(0, value))}%`;

/** The number is always written next to it, so screen readers skip the bar. */
export function Meter({ percent, limit, level = "neutral" }: { percent: number; limit?: number; level?: Level }) {
  return (
    <span className={`meter ${level}`} aria-hidden="true">
      <span className="fill" style={{ width: inside(percent) }} />
      {limit !== undefined && <span className="limit" style={{ left: inside(limit) }} />}
    </span>
  );
}
