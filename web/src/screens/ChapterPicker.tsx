import { useEffect, useState } from "react";
import { SUBJECT_META } from "../content/lifeProcesses";
import { getCatalogue, type CatalogueRow } from "../data/api";
import type { Profile } from "../store";

interface Props {
  profile: Profile;
  subject: string;
  onBack: () => void;
  onOpen: (chapterId: string) => void;
}

const FALLBACK_META = { name: "", hi: "", books: "", color: "#034F46", ink: "#FFFFEB", glyph: "leaf" };

// Chapters come from the content DB (Rushil's /api/data/catalogue, D71). Only `ready` chapters open;
// with no content DB on the server, the built-in demo chapter is the one startable chapter.
export function ChapterPicker({ profile, subject, onOpen }: Props) {
  const [rows, setRows] = useState<CatalogueRow[] | null>(null);
  const [chapter, setChapter] = useState<string>("");
  const meta = SUBJECT_META.find((m) => m.name === subject) ?? { ...FALLBACK_META, name: subject, hi: subject, books: subject };
  const classLevel = parseInt(profile.klass.replace(/\D/g, ""), 10) || 10;

  useEffect(() => {
    let live = true;
    void getCatalogue({ board: profile.board, classLevel, medium: profile.medium, subject }).then((r) => {
      if (!live) return;
      setRows(r);
      setChapter((r.find((c) => c.availability === "ready") ?? r[0])?.chapter_id ?? "");
    });
    return () => {
      live = false;
    };
  }, [profile.board, classLevel, profile.medium, subject]);

  const chapters = rows ?? [];
  const sel = chapters.find((c) => c.chapter_id === chapter);
  const runnable = sel?.availability === "ready";

  return (
    <div className="page wide">
      <div className="chhead">
        <span className="chbadge" style={{ background: meta.color, color: meta.ink }}>{meta.hi}</span>
        <div>
          <div className="eyebrow">{profile.klass} · {profile.board} · {sel?.book_title ?? meta.books}</div>
          <h1 className="h2" style={{ fontSize: 48, margin: "4px 0 0" }}>
            {subject}: which <em>chapter?</em>
          </h1>
        </div>
      </div>

      {rows === null ? (
        <p className="muted" style={{ marginTop: 26 }}>Loading chapters…</p>
      ) : chapters.length > 0 ? (
        <>
          {chapters[0]?.fallback && (
            <p className="picker-note">Your board's own books aren't here yet. These are NCERT chapters, and your syllabus may differ.</p>
          )}
          <div style={{ maxWidth: 460, marginTop: 18 }}>
            <label className="f">Chapter</label>
            <select className="sel" value={chapter} onChange={(e) => setChapter(e.target.value)}>
              {chapters.map((c) => <option key={c.chapter_id} value={c.chapter_id}>{c.chapter_no}. {c.chapter_title}</option>)}
            </select>
          </div>
          <div className="chlist" style={{ marginTop: 22 }}>
            {chapters.map((c) => (
              <button key={c.chapter_id} className={`ch ${c.chapter_id === chapter ? "sel2" : ""}`} onClick={() => setChapter(c.chapter_id)}>
                <span className="n">{c.chapter_no}</span>
                <span>
                  <h5>{c.chapter_title}</h5>
                  <p>{c.sections} topics</p>
                </span>
                <span className={`pill ${c.availability === "ready" ? "ready" : "prep"}`}>{c.availability === "ready" ? "Ready" : "Coming soon"}</span>
              </button>
            ))}
          </div>
          <div style={{ marginTop: 24, display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn" disabled={!runnable} onClick={() => onOpen(chapter)}>
              Open {sel?.chapter_title ?? "chapter"}
            </button>
            {sel && !runnable && <span className="muted small">This chapter is coming soon. Pick one marked Ready.</span>}
          </div>
        </>
      ) : (
        <div className="card" style={{ marginTop: 26, maxWidth: 760 }}>
          <b>No {subject} chapters for {profile.klass} yet.</b>
          <p className="muted" style={{ margin: "6px 0 0" }}>Go back and pick another subject.</p>
        </div>
      )}
    </div>
  );
}
