// Masterji mark: an M drawn as seven rounded waveform bars (outer stems full height, the inner
// bars stepping down to a low centre, so the top edge traces the M and the bottom reads as a voice).
// With `level` (0..1) the bars move with the live mic input, keeping the M's shape.

const BARS: [number, number][] = [
  // [top, bottom] in a 124-high box
  [0, 124],
  [8, 72],
  [22, 92],
  [38, 106],
  [22, 92],
  [8, 72],
  [0, 124],
];
const W = 17; // bar width
const GAP = 6;
export const MARK_VIEW = { w: BARS.length * W + (BARS.length - 1) * GAP, h: 124 };

interface Props {
  size?: number | string; // height
  color?: string;
  level?: number; // live input 0..1; undefined = still
  live?: boolean; // gentle idle motion
  className?: string;
  title?: string;
}

export function MjMark({ size = 24, color = "currentColor", level, live, className, title }: Props) {
  const moving = level !== undefined || live;
  return (
    <svg
      className={`mj-mark ${live ? "mj-live" : ""} ${className ?? ""}`}
      viewBox={`0 0 ${MARK_VIEW.w} ${MARK_VIEW.h}`}
      height={size}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      {BARS.map(([top, bottom], i) => {
        const x = i * (W + GAP);
        const len = bottom - top;
        // live: scale each bar around its own centre, outer stems move least
        const k = level !== undefined ? 0.55 + 0.45 * Math.min(1, level * (0.7 + ((i * 53) % 7) / 10)) : 1;
        const h = moving && level !== undefined ? Math.max(W, len * k) : len;
        const y = top + (len - h) / 2;
        return <rect key={i} x={x} y={y} width={W} height={h} rx={W / 2} fill={color} style={live ? { animationDelay: `${i * 0.11}s` } : undefined} />;
      })}
    </svg>
  );
}

export function Wordmark({ size = 26, color = "#1A1A1A", markColor = "#034F46" }: { size?: number; color?: string; markColor?: string }) {
  return (
    <span className="mj-wordmark" style={{ display: "inline-flex", alignItems: "center", gap: size * 0.32, color }}>
      <MjMark size={size * 0.82} color={markColor} />
      <span style={{ fontFamily: "var(--display)", fontSize: size, letterSpacing: "-.01em", lineHeight: 1 }}>Masterji</span>
    </span>
  );
}
