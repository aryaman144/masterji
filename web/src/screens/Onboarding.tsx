import { useEffect, useState } from "react";
import { getFacets } from "../data/api";
import type { Profile, Store } from "../store";
import type { TalkLanguage } from "../mock/speech";
import { MjMark } from "../components/MjMark";

const CLASSES = ["Class 6", "Class 7", "Class 8", "Class 9", "Class 10", "Class 11", "Class 12"];
const BOARDS = ["CBSE", "ICSE", "Bihar Board (BSEB)", "UP Board (UPMSP)", "Rajasthan Board (RBSE)", "MP Board (MPBSE)", "Maharashtra Board", "Other state board"];
const MEDIUMS = ["English", "Hindi"];
const TALK: { v: TalkLanguage; l: string }[] = [
  { v: "hinglish", l: "Hinglish" },
  { v: "hindi", l: "Hindi" },
  { v: "english", l: "English" },
];

export function Onboarding({ store, onDone }: { store: Store; onDone: (p: Profile, consent: boolean) => void }) {
  const [consent, setConsent] = useState(store.consent);
  const [name, setName] = useState("");
  const [klass, setKlass] = useState("Class 10");
  const [board, setBoard] = useState("CBSE");
  // Board names come from the content DB (Rushil's mapping) so the catalogue can map them (D71).
  const [boards, setBoards] = useState<string[]>(BOARDS);
  useEffect(() => {
    void getFacets().then((f) => f.boards.length && setBoards(f.boards.filter((b) => b !== "NCERT")));
  }, []);
  const [medium, setMedium] = useState("English");
  const [talk, setTalk] = useState<TalkLanguage>("hinglish");
  const ok = consent && name.trim().length > 0;
  const talkLabel = TALK.find((t) => t.v === talk)?.l;

  return (
    <div className="page onb">
      <div className="onb-left">
        <div className="eyebrow">Classroom at home</div>
        <h1 className="h1">
          Set up your <em>classroom.</em>
        </h1>
        <div className={`idcard ${name.trim() ? "filled" : ""}`}>
          <div className="id-top">
            <span className="id-crest"><MjMark size="52%" color="#FFFFEB" /></span>
            <span>
              <b>Masterji</b>
              <small>Classroom at home · Student card</small>
            </span>
          </div>
          <div className="id-body">
            <span className="id-photo">{name.trim() ? name.trim()[0].toUpperCase() : "?"}</span>
            <span className="id-main">
              <span className="id-name">{name.trim() || "Your name"}</span>
              <span className="id-chips">
                <i>{klass}</i>
                <i>{board.replace(/ \(.*\)/, "")}</i>
                <i>{medium} medium</i>
                <i>Speaks {talkLabel}</i>
              </span>
            </span>
          </div>
          <div className="id-foot">
            <span className="id-bars"><MjMark size={22} color="#1A1A1A" /></span>
            <span>{consent ? "✓ Mic approved by a parent" : "Waiting for a parent's OK"}</span>
          </div>
        </div>
        <ol className="nextsteps">
          <li><span><b>Pick a chapter</b> you studied today</span></li>
          <li><span><b>Explain it out loud</b>, one topic at a time</span></li>
          <li><span><b>Get a report card</b> and a note for your parents</span></li>
        </ol>
      </div>

      <div className="card out onb-form">
        <button className={`consent ${consent ? "on" : ""}`} onClick={() => setConsent(!consent)}>
          <span className="box">{consent && <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 6.5l2.5 2.5L10 3" stroke="#FFFFEB" strokeWidth="2" fill="none" strokeLinecap="round" /></svg>}</span>
          <span>
            <b>I am the parent or guardian, and I allow Masterji to use the microphone.</b> Audio is deleted after it is written down; only the student's own words are kept.
          </span>
        </button>
        <label className="f">Student's name</label>
        <input className="inp" placeholder="e.g. Aarav" value={name} onChange={(e) => setName(e.target.value)} maxLength={24} />
        <div className="row2">
          <div>
            <label className="f">Class</label>
            <select className="sel" value={klass} onChange={(e) => setKlass(e.target.value)}>{CLASSES.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <div>
            <label className="f">Board</label>
            <select className="sel" value={board} onChange={(e) => setBoard(e.target.value)}>{boards.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <div>
            <label className="f">Textbook medium</label>
            <select className="sel" value={medium} onChange={(e) => setMedium(e.target.value)}>{MEDIUMS.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <div>
            <label className="f">Masterji speaks in</label>
            <select className="sel" value={talk} onChange={(e) => setTalk(e.target.value as TalkLanguage)}>{TALK.map((t) => <option key={t.v} value={t.v}>{t.l}</option>)}</select>
          </div>
        </div>
        <p className="muted small" style={{ margin: "16px 0 0", lineHeight: 1.5 }}>No login. Each child on this device gets their own card.</p>
        <div style={{ marginTop: 18 }}>
          <button className="btn block" disabled={!ok} onClick={() => onDone({ id: crypto.randomUUID(), name: name.trim(), klass, board, medium, talk }, consent)}>
            Start my classroom
          </button>
        </div>
      </div>
    </div>
  );
}
