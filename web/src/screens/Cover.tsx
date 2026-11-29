import type { Chapter } from "../content/lifeProcesses";
import type { Profile } from "../store";

interface Props {
  chapter: Chapter;
  profile: Profile;
  startTopic: string;
  perSession: number;
  muted: boolean;
  confirmEnabled: boolean;
  onToggleMute: () => void;
  onToggleConfirm: () => void;
  onBegin: () => void;
}

export function Cover({ chapter, profile, startTopic, perSession, muted, confirmEnabled, onToggleMute, onToggleConfirm, onBegin }: Props) {
  const start = Math.max(0, chapter.topics.findIndex((t) => t.id === startTopic));
  const today = chapter.topics.slice(start, start + perSession).map((t) => t.id);
  return (
    <div className="page">
      <div className="grid2" style={{ alignItems: "stretch" }}>
        <div className="cover">
          <div className="eyebrow">{profile.klass} · {chapter.subject} · Chapter {chapter.number}</div>
          <h1>
            {chapter.title.split(" ")[0]} <em>{chapter.title.split(" ").slice(1).join(" ")}</em>
          </h1>
          <span className="hi">{chapter.titleHi}</span>
          <svg className="art" viewBox="0 0 200 200" fill="none" stroke="#CFE3DD" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="100" cy="100" r="86" strokeDasharray="3 6" opacity=".5" />
            <path d="M100 168V70" />
            <path d="M100 118c-16-2-30-14-34-32 18 0 32 12 34 32zM100 100c14-4 26-18 28-34-16 2-28 16-28 34zM100 140c-12-2-24-10-28-22 14 0 26 8 28 22z" />
            <path d="M100 70c-6-14-2-28 8-36 6 12 2 26-8 36z" />
            <circle cx="138" cy="132" r="13" />
            <path d="M131 132h14M138 125v14" opacity=".7" />
            <circle cx="58" cy="142" r="7" />
            <circle cx="150" cy="62" r="5" />
            <circle cx="48" cy="70" r="4" />
          </svg>
        </div>
        <div style={{ display: "flex", flexDirection: "column" }}>
          <div className="eyebrow">Today's viva</div>
          <h2 className="h2">
            {today.length} topics, <em>one at a time.</em>
          </h2>
          <div className="tlist">
            {chapter.topics.map((t, i) => (
              <div key={t.id} className={`tp ${i < start ? "done" : today.includes(t.id) ? "today" : ""}`}>
                {t.id} {t.title}
              </div>
            ))}
          </div>
          <p className="muted" style={{ lineHeight: 1.55, margin: "0 0 20px" }}>
            Tap the mic to start each answer and tap again when you are done. Three seconds of silence also ends your turn. Each answer has up to 90 seconds.
          </p>
          <button className="btn" onClick={onBegin}>Close the book · Begin</button>
          <div className="toggles">
            <div className="toggle" onClick={onToggleMute}>
              <span>Masterji's voice</span>
              <span className={`sw ${muted ? "" : "on"}`} />
            </div>
            <div className="toggle" onClick={onToggleConfirm}>
              <span>"Check the word" step (engine flag)</span>
              <span className={`sw ${confirmEnabled ? "on" : ""}`} />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
