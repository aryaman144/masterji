import { useState } from "react";
import type { Profile, Store } from "../store";
import type { TalkLanguage } from "../mock/speech";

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
  const [medium, setMedium] = useState("English");
  const [talk, setTalk] = useState<TalkLanguage>("hinglish");
  const ok = consent && name.trim().length > 0;

  return (
    <div className="page">
      <div className="grid2">
        <div>
          <div className="eyebrow">Classroom at home</div>
          <h1 className="h1">
            Set up your <em>classroom.</em>
          </h1>
          <p className="lead">Masterji is a teacher that listens. You close the book and explain each topic out loud. Masterji asks about what you missed and re-teaches it.</p>
          <p className="muted small" style={{ maxWidth: 480, lineHeight: 1.55 }}>
            A parent approves recording once. The audio is deleted after it is written down; only the student's own words are kept. No login: each child on this device gets a profile.
          </p>
        </div>
        <div className="card out">
          <button className={`consent ${consent ? "on" : ""}`} onClick={() => setConsent(!consent)}>
            <span className="box">{consent && <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 6.5l2.5 2.5L10 3" stroke="#FFFFEB" strokeWidth="2" fill="none" strokeLinecap="round" /></svg>}</span>
            <span>
              <b>I am the parent or guardian, and I allow Masterji to use the microphone.</b> Audio is deleted after it is written down.
            </span>
          </button>
          <label className="f">Student's name</label>
          <input className="inp" placeholder="e.g. Aarav" value={name} onChange={(e) => setName(e.target.value)} />
          <div className="row2">
            <div>
              <label className="f">Class</label>
              <select className="sel" value={klass} onChange={(e) => setKlass(e.target.value)}>{CLASSES.map((c) => <option key={c}>{c}</option>)}</select>
            </div>
            <div>
              <label className="f">Board</label>
              <select className="sel" value={board} onChange={(e) => setBoard(e.target.value)}>{BOARDS.map((c) => <option key={c}>{c}</option>)}</select>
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
          <div style={{ marginTop: 24 }}>
            <button className="btn block" disabled={!ok} onClick={() => onDone({ id: crypto.randomUUID(), name: name.trim(), klass, board, medium, talk }, consent)}>
              Start my classroom
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
