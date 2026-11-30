import { useState } from "react";
import { SCIENCE_CHAPTERS, SUBJECT_META } from "../content/lifeProcesses";
import type { Profile } from "../store";

interface Props {
  profile: Profile;
  subject: string;
  onBack: () => void;
  onOpen: (chapterNumber: number) => void;
}

export function ChapterPicker({ profile, subject, onBack, onOpen }: Props) {
  const [chapter, setChapter] = useState(5);
  const meta = SUBJECT_META.find((m) => m.name === subject) ?? SUBJECT_META[0];
  const chapters = subject === "Science" ? SCIENCE_CHAPTERS : [];
  const sel = chapters.find((c) => c.number === chapter);
  const runnable = subject === "Science" && chapter === 5;

  return (
    <div className="page wide">
      <button className="linkbtn" onClick={onBack} style={{ paddingLeft: 0 }}>← All subjects</button>
      <div className="chhead">
        <span className="chbadge" style={{ background: meta.color, color: meta.ink }}>{meta.hi}</span>
        <div>
          <div className="eyebrow">{profile.klass} · {profile.board} · {meta.books}</div>
          <h1 className="h2" style={{ fontSize: 48, margin: "4px 0 0" }}>
            {subject}: which <em>chapter?</em>
          </h1>
        </div>
      </div>

      {chapters.length > 0 ? (
        <>
          <div style={{ maxWidth: 460, marginTop: 18 }}>
            <label className="f">Chapter</label>
            <select className="sel" value={chapter} onChange={(e) => setChapter(Number(e.target.value))}>
              {chapters.map((c) => <option key={c.number} value={c.number}>{c.number}. {c.title}</option>)}
            </select>
          </div>
          <div className="chlist" style={{ marginTop: 22 }}>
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
          <div style={{ marginTop: 24, display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn" disabled={!runnable} onClick={() => onOpen(chapter)}>
              Open {sel?.title ?? "chapter"}
            </button>
            {!runnable && <span className="muted small">In this mock only Life Processes runs. The full build prepares every chapter.</span>}
          </div>
        </>
      ) : (
        <div className="card" style={{ marginTop: 26, maxWidth: 760 }}>
          <b>{subject} chapters load from the content database in the full build.</b>
          <p className="muted" style={{ margin: "6px 0 0" }}>This mock runs Science, Chapter 5, Life Processes. Go back and pick Science to try it.</p>
        </div>
      )}
    </div>
  );
}
