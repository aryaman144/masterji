import { Mic } from "../components/Mic";
import type { Profile, Progress } from "../store";
import { LIFE_PROCESSES } from "../content/lifeProcesses";

interface Props {
  profile: Profile;
  progress?: Progress;
  onStart: () => void; // big mic: continue where they stopped, or pick a chapter
  onPick: () => void;
  onSample: () => void;
  onQuick: () => void;
}

export function Home({ profile, progress, onStart, onPick, onSample, onQuick }: Props) {
  const ch = LIFE_PROCESSES;
  const nextIdx = progress ? ch.topics.findIndex((t) => t.id === progress.nextTopic) : -1;
  const pct = progress ? Math.round((Math.max(0, nextIdx) / ch.topics.length) * 100) : 0;
  return (
    <div className="page">
      <div className="homegrid">
        <div>
          <div className="eyebrow">{profile.klass} · {profile.board}</div>
          <h1 className="hello">
            Namaste, <em>{profile.name}.</em>
          </h1>
          <p className="lead">{progress ? `Day ${progress.days} of explaining. Pick up where you stopped, or choose a new chapter.` : "Pick a chapter you studied today, close the book, and explain it to Masterji."}</p>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <button className="btn" onClick={onPick}>Choose a chapter</button>
            <button className="btn ghost" onClick={onSample}>Try a sample viva</button>
            <button className="btn lav" onClick={onQuick}>Quick 30-second test</button>
          </div>
          {progress && (
            <div className="card lasttime" style={{ marginTop: 30, maxWidth: 520 }}>
              <div className="bookic" />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600 }}>Last time: {ch.title}</div>
                <div className="muted small" style={{ marginTop: 3, lineHeight: 1.4 }}>
                  {nextIdx >= 0 ? `Next up: ${progress.nextTopic} ${ch.topics[nextIdx].title}.` : "Chapter finished."}
                  {progress.gaps.length > 0 && ` To revisit: ${progress.gaps.slice(0, 2).join(", ")}.`}
                </div>
                <div className="progress"><i style={{ width: `${pct}%` }} /></div>
              </div>
            </div>
          )}
        </div>
        <div className="micstage">
          <Mic mode="ready" size={210} onPress={onStart} label="Start today's viva" />
          <div className="statetext">{progress ? `Tap to continue ${ch.title}` : "Tap the mic to start today's viva"}</div>
        </div>
      </div>
    </div>
  );
}
