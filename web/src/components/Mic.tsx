import type { Floor } from "../mock/engine";

const GLYPH = (
  <svg className="glyph" viewBox="0 0 24 24" fill="none" stroke="#FFFFEB" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3M8.5 21h7" />
  </svg>
);

export type MicMode = "ready" | "listen" | "think" | "speak" | "off";

export function modeFromFloor(f: Floor | undefined): MicMode {
  switch (f) {
    case "student_listening":
      return "listen";
    case "examiner_thinking":
      return "think";
    case "examiner_speaking":
      return "speak";
    case "student_ready":
      return "ready";
    default:
      return "off";
  }
}

interface Props {
  mode: MicMode;
  size?: number;
  level?: number; // 0..1 live input level
  secondsLeft?: number; // countdown for the 90 s answer cap
  cap?: number;
  onPress?: () => void;
  label?: string;
}

export function Mic({ mode, size = 180, level = 0, secondsLeft, cap = 90, onPress, label }: Props) {
  const cls = { ready: "", listen: "m-listen", think: "m-think", speak: "m-speak", off: "m-off" }[mode];
  const heights = [0.55, 0.85, 1, 0.8, 0.6].map((m, i) => {
    const wobble = 0.25 + 0.75 * Math.min(1, level * (0.8 + ((i * 37) % 5) / 10));
    return `${Math.max(18, Math.round(wobble * m * 100))}%`;
  });
  const showRing = mode === "listen" && secondsLeft !== undefined;
  const C = 2 * Math.PI * 52;
  const frac = showRing ? Math.max(0, secondsLeft!) / cap : 1;
  const warn = showRing && secondsLeft! <= 15;
  return (
    <div className={`micwrap ${cls}`} style={{ ["--size" as string]: `${size}px` }}>
      {showRing && (
        <svg className="timering" viewBox="0 0 110 110">
          <circle cx="55" cy="55" r="52" stroke="#E4E4D0" strokeWidth="3.5" fill="none" />
          <circle cx="55" cy="55" r="52" stroke={warn ? "#FFA946" : "#1A1A1A"} strokeWidth="3.5" fill="none" strokeDasharray={C} strokeDashoffset={C * (1 - frac)} transform="rotate(-90 55 55)" strokeLinecap="round" style={{ transition: "stroke-dashoffset 1s linear" }} />
        </svg>
      )}
      {mode !== "think" && mode !== "off" && (
        <>
          <div className="ring" />
          <div className="ring" />
          <div className="ring" />
        </>
      )}
      <button className="mic" onClick={onPress} aria-label={label ?? "Microphone"} disabled={mode === "off"}>
        {mode === "ready" && GLYPH}
        {mode === "off" && GLYPH}
        {mode === "listen" && (
          <span className="bars">
            {heights.map((h, i) => (
              <span key={i} style={{ height: h }} />
            ))}
          </span>
        )}
        {mode === "think" && (
          <span className="dots">
            <span />
            <span />
            <span />
          </span>
        )}
        {mode === "speak" && (
          <span className="wave">
            {Array.from({ length: 7 }).map((_, i) => (
              <span key={i} />
            ))}
          </span>
        )}
      </button>
    </div>
  );
}

export function fmt(sec: number) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
