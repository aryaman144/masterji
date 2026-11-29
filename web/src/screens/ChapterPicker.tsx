import { useState } from "react";
import { SCIENCE_CHAPTERS, SUBJECTS } from "../content/lifeProcesses";
import type { Profile } from "../store";

export function ChapterPicker({ profile, onOpen }: { profile: Profile; onOpen: (chapterNumber: number) => void }) {
  const [subject, setSubject] = useState("Science");
  const [chapter, setChapter] = useState(5);
  const chapters = subject === "Science" ? SCIENCE_CHAPTERS : [];
  const sel = chapters.find((c) => c.number === chapter);
  const runnable = subject === "Science" && chapter === 5;

  return (
    <div className="page">
      <div className="eyebrow">{profile.klass} · {profile.board} · {profile.medium} medium</div>
      <h1 className="h2" style={{ fontSize: 52 }}>
        What did you <em>study?</em>
      </h1>
      <div className="row2" style={{ maxWidth: 760 }}>
        <div>
          <label className="f">Subject</label>
          <select className="sel" value={subject} onChange={(e) => setSubject(e.target.value)}>
            {SUBJECTS.map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
        <div>
          <label className="f">Chapter</label>
          <select className="sel" value={chapter} onChange={(e) => setChapter(Number(e.target.value))} disabled={chapters.length === 0}>
            {chapters.map((c) => <option key={c.number} value={c.number}>{c.number}. {c.title}</option>)}
          </select>
        </div>
      </div>

      {chapters.length > 0 ? (
        <>
          <div className="chlist" style={{ marginTop: 26 }}>
            {chapters.map((c) => (
              <button key={c.number} className={`ch ${c.number === chapter ? "sel2" : ""}`} onClick={() => setChapter(c.number)}>
                <span className="n">{c.number}</span>
                <span>
                  <h5>{c.title}</h5>
                  <p>{c.topics} topics</p>
                </span>
                <span className={`pill ${c.state === "ready" ? "ready" : "prep"}`}>{c.state === "ready" ? "Ready" : "Preparing…"}</span>
              </button>
            ))}
          </div>
          <div style={{ marginTop: 26, display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn" disabled={!runnable} onClick={() => onOpen(chapter)}>
              Open {sel?.title ?? "chapter"}
            </button>
            {!runnable && <span className="muted small">In this mock only Life Processes runs. The real build prepares every chapter from DIKSHA.</span>}
          </div>
        </>
      ) : (
        <div className="card" style={{ marginTop: 26, maxWidth: 760 }}>
          <b>{subject}</b>
          <p className="muted" style={{ margin: "6px 0 0" }}>In the real build every chapter of every subject is prepared from DIKSHA. This mock runs Science, Chapter 5 only.</p>
        </div>
      )}
    </div>
  );
}
