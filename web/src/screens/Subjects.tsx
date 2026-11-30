import { SUBJECT_META } from "../content/lifeProcesses";
import type { Profile } from "../store";

function Glyph({ kind, ink }: { kind: string; ink: string }) {
  const common = { fill: "none", stroke: ink, strokeWidth: 1.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  if (kind === "leaf")
    return (
      <svg viewBox="0 0 64 64" {...common}>
        <path d="M32 56V22" />
        <path d="M32 40c-8-1-15-7-17-16 9 0 16 6 17 16zM32 30c7-2 13-9 14-17-8 1-14 8-14 17z" />
        <circle cx="48" cy="44" r="5" />
      </svg>
    );
  if (kind === "pi")
    return (
      <svg viewBox="0 0 64 64" {...common}>
        <path d="M14 20h36M24 20v30M40 20v24c0 4 3 6 7 5" />
        <path d="M10 56l12-8M54 8l-6 10" opacity=".6" />
      </svg>
    );
  if (kind === "globe")
    return (
      <svg viewBox="0 0 64 64" {...common}>
        <circle cx="32" cy="32" r="20" />
        <path d="M12 32h40M32 12c7 6 7 34 0 40M32 12c-7 6-7 34 0 40" />
      </svg>
    );
  if (kind === "quote")
    return (
      <svg viewBox="0 0 64 64" {...common}>
        <path d="M16 40c0-10 4-16 12-18M34 40c0-10 4-16 12-18" />
        <circle cx="20" cy="42" r="5" />
        <circle cx="38" cy="42" r="5" />
      </svg>
    );
  return (
    <svg viewBox="0 0 64 64">
      <text x="32" y="44" textAnchor="middle" fontSize="34" fill={ink} fontFamily="Noto Sans Devanagari, sans-serif" fontWeight="600">
        {kind}
      </text>
    </svg>
  );
}

export function Subjects({ profile, onPick }: { profile: Profile; onPick: (subject: string) => void }) {
  return (
    <div className="page wide">
      <div className="eyebrow">{profile.klass} · {profile.board} · {profile.medium} medium</div>
      <h1 className="h2" style={{ fontSize: 52, marginBottom: 8 }}>
        Which subject <em>today?</em>
      </h1>
      <p className="muted" style={{ margin: "0 0 30px", fontSize: 17 }}>Pick the subject you studied, then the chapter.</p>
      <div className="subjgrid">
        {SUBJECT_META.map((s, n) => (
          <button key={s.name} className="subjcard" onClick={() => onPick(s.name)} style={{ ["--c" as string]: s.color, ["--ink" as string]: s.ink, animationDelay: `${n * 60}ms` }}>
            <span className="sc-cover">
              <span className="sc-spine" />
              <span className="sc-glyph"><Glyph kind={s.glyph} ink={s.ink} /></span>
              <span className="sc-hi">{s.hi}</span>
            </span>
            <span className="sc-body">
              <b>{s.name}</b>
              <small>{s.books}</small>
              <span className="sc-go">{s.name === "Science" ? "13 chapters · ready" : "Chapters ready in the full build"} →</span>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
