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
  live?: boolean; // real viva on the server: whole chapter (D67), no "check the word" (D70)
}

export function Cover({ chapter, profile, startTopic, perSession, muted, confirmEnabled, onToggleMute, onToggleConfirm, onBegin, live = false }: Props) {
  const start = Math.max(0, chapter.topics.findIndex((t) => t.id === startTopic));
  const today = chapter.topics.slice(start, start + perSession).map((t) => t.id);
  const mins = today.length * 3;
  return (
    <div className="page wide fitpage">
      <div className="covergrid">
        <div className="cover">
          <div className="eyebrow">{profile.klass} · {chapter.subject} · Chapter {chapter.number}</div>
          <h1>
            {chapter.title.split(" ")[0]} <em>{chapter.title.split(" ").slice(1).join(" ")}</em>
          </h1>
          <span className="hi">{chapter.titleHi}</span>
          <div className="cover-facts">
            <span><b>{chapter.topics.length}</b> topics</span>
            <span><b>{chapter.topics.reduce((n, t) => n + t.ideas.length, 0)}</b> subtopics</span>
            <span><b>~{mins}</b> min today</span>
          </div>
          <svg className="art" viewBox="0 0 200 200" fill="none" stroke="#CFE3DD" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <circle cx="100" cy="100" r="86" strokeDasharray="3 6" opacity=".5" />
            <path d="M100 168V70" />
            <path d="M100 118c-16-2-30-14-34-32 18 0 32 12 34 32zM100 100c14-4 26-18 28-34-16 2-28 16-28 34zM100 140c-12-2-24-10-28-22 14 0 26 8 28 22z" />
            <path d="M100 70c-6-14-2-28 8-36 6 12 2 26-8 36z" />
            <circle cx="138" cy="132" r="13" />
            <path d="M131 132h14M138 125v14" opacity=".7" />
            <circle cx="58" cy="142" r="7" />
            <circle cx="150" cy="62" r="5" />
          </svg>
        </div>

        <div className="cover-side">
          <div className="eyebrow">Today's viva</div>
          <h2 className="h2" style={{ marginBottom: 14 }}>
            {today.length} topics, <em>one at a time.</em>
          </h2>
          <div className="outline">
            {chapter.topics.map((t, i) => {
              const state = i < start ? "done" : today.includes(t.id) ? "today" : "later";
              return (
                <div key={t.id} className={`ol-topic ${state}`}>
                  <div className="ol-head">
                    <span className="ol-dot" />
                    <b>{t.id} {t.title}</b>
                    <span className="ol-tag">{state === "done" ? "Done" : state === "today" ? "Today" : "Next time"}</span>
                  </div>
                  {state === "today" && (
                    <div className="ol-subs">
                      {t.ideas.map((idea) => (
                        <span key={idea.id}>{idea.label}</span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <div className="cover-cta">
            <button className="btn" onClick={onBegin}>Close the book · Begin</button>
            <span className="muted small">Tap the mic to answer, tap again when done. Up to 90 seconds an answer.</span>
          </div>
          <div className="toggles row">
            <div className="toggle" onClick={onToggleMute}>
              <span className={`sw ${muted ? "" : "on"}`} />
              <span>Masterji's voice</span>
            </div>
            {!live && (
              <div className="toggle" onClick={onToggleConfirm}>
                <span className={`sw ${confirmEnabled ? "on" : ""}`} />
                <span>"Check the word" step</span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
