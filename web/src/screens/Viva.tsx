import { useEffect, useRef, useState } from "react";
import { Mic, fmt, modeFromFloor } from "../components/Mic";
import type { EngineOptions, IdeaResult, VivaState } from "../mock/engine";
import { useViva } from "../viva/useViva";
import type { Chapter } from "../content/lifeProcesses";
import { Report } from "./Report";

interface Props {
  opts: EngineOptions;
  chapter: Chapter;
  onFinished: (s: VivaState) => void;
  onExit: () => void;
  setMeter: (sec: number | null) => void;
}

const stateClass = (r: IdeaResult) => (r.state === "explained_alone" ? "alone" : r.state === "after_hint" ? "hint" : r.state === "not_shown" ? "gap" : "");

export function Viva({ opts, chapter, onFinished, onExit, setMeter }: Props) {
  const v = useViva(opts);
  const s = v.state;
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [openTopics, setOpenTopics] = useState<Record<string, boolean>>({});
  const logRef = useRef<HTMLDivElement>(null);
  const reported = useRef(false);

  useEffect(() => {
    if (s) setMeter(s.phase === "report" ? null : s.sessionSeconds);
  }, [s?.sessionSeconds, s?.phase, setMeter, s]);
  useEffect(() => () => setMeter(null), [setMeter]);
  useEffect(() => {
    const el = logRef.current;
    if (el) requestAnimationFrame(() => (el.scrollTop = el.scrollHeight));
  }, [s?.lines.length, s?.lines[s?.lines.length - 1]?.text]);
  useEffect(() => {
    if (s?.phase === "report" && !reported.current) {
      reported.current = true;
      onFinished(s);
    }
  }, [s, onFinished]);
  useEffect(() => {
    if (s && (s.micDenied || s.speechUnsupported)) setTyping(true);
  }, [s?.micDenied, s?.speechUnsupported, s]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.code !== "Space" || tag === "TEXTAREA" || tag === "INPUT" || tag === "BUTTON") return;
      e.preventDefault();
      press();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  if (!s) return null;
  if (s.phase === "report") return <Report s={s} chapter={chapter} name={opts.name} talk={opts.talk} muted={opts.muted} onHome={onExit} />;

  const topic = s.topics[s.topicIndex];
  const mode = modeFromFloor(s.floor);
  function press() {
    if (!s) return;
    if (s.floor === "student_listening") v.tapFinish();
    else if (s.floor === "student_ready" || s.floor === "examiner_speaking") v.tapStart();
  }
  const ideasOf = (tid: string) => Object.values(s.ideas).filter((r) => r.topicId === tid);
  const shownOf = (tid: string) => ideasOf(tid).filter((r) => r.state === "explained_alone" || r.state === "after_hint").length;
  const lastStudent = [...s.lines].reverse().find((l) => l.role === "student");
  const lastExaminer = [...s.lines].reverse().find((l) => l.role === "examiner" && l.kind !== "interrupted");
  const hint = lastExaminer && lastExaminer.text !== s.question && ["cue", "nudge", "repair", "closing", "greeting"].includes(lastExaminer.kind ?? "") ? lastExaminer : null;
  const isFollow = lastExaminer?.kind === "followup";
  const reteaching = (s.phase === "reteach" || s.phase === "check") && s.reteach;
  const curIdeas = topic ? ideasOf(topic.id) : [];
  const listening = s.floor === "student_listening";

  return (
    <div className="viva2">
      <aside className="v-outline">
        <div className="minicover">
          <div className="eyebrow">{chapter.subject} · Chapter {chapter.number}</div>
          <h3>{chapter.title}</h3>
        </div>
        <div className="v-topics">
          {s.topics.map((t, i) => {
            const st = s.phase !== "topic" || i < s.topicIndex ? "done" : i === s.topicIndex ? "now" : "locked";
            const rs = ideasOf(t.id);
            const result = st !== "done" ? "" : shownOf(t.id) === rs.length ? "all" : shownOf(t.id) > 0 ? "part" : "none"; // #12
            if (st === "locked")
              return (
                <div key={t.id} className="vt locked" aria-label={`Topic ${i + 1}, locked`}>
                  <div className="vt-head">
                    <span className="vt-lock">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg>
                    </span>
                    <b>Topic {i + 1}</b>
                    <span className="vt-count">Unlocks next</span>
                  </div>
                </div>
              );
            const open = openTopics[t.id] ?? st === "now";
            return (
              <div key={t.id} className={`vt ${st} ${result} ${open ? "open" : ""}`}>
                <button className="vt-head" onClick={() => setOpenTopics({ ...openTopics, [t.id]: !open })} aria-expanded={open}>
                  <span className="vt-dot" />
                  <b>{t.id} {t.title}</b>
                  <span className="vt-count">{shownOf(t.id)}/{rs.length}</span>
                  <span className="vt-chev">▾</span>
                </button>
                {open && (
                  <ul className="vt-subs">
                    {rs.map((r) => (
                      <li key={r.idea.id} className={stateClass(r)}>
                        <i />
                        {r.idea.label}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
        <div className="legend">
          <span><b style={{ background: "var(--fathom)" }} />alone</span>
          <span><b style={{ background: "var(--glow)" }} />after a hint</span>
          <span><b style={{ background: "#F2B8B3" }} />not shown yet</span>
        </div>
      </aside>

      <section className="v-stage">
        <div className="v-eyebrow">
          {reteaching ? "Re-teach · one idea to revisit" : s.phase === "topic" ? `Topic ${s.topicIndex + 1} of ${s.topics.length} · ${topic.id} ${topic.title}` : "Starting"}
        </div>

        {reteaching && s.reteach ? (
          <div className="v-teach">
            <div className="v-teach-tag">{s.reteach.topic.id} · {s.reteach.idea.label}</div>
            <p dangerouslySetInnerHTML={{ __html: highlight(opts.talk === "english" ? s.reteach.topic.reteach.text.en : s.reteach.topic.reteach.text.hi, s.reteach.topic.reteach.highlights) }} />
            {s.phase === "check" && <div className="v-check">{opts.talk === "english" ? s.reteach.topic.reteach.check.en : s.reteach.topic.reteach.check.hi}</div>}
          </div>
        ) : (
          <h1 className={`v-question ${isFollow ? "fu" : ""}`}>
            {isFollow && <span className="v-asks">Masterji asks back</span>}
            {s.question || "…"}
          </h1>
        )}

        {hint && <div className="v-hint">{hint.kind === "cue" ? "Hint · " : ""}{hint.text}</div>}

        <div className={`v-words ${listening ? "live" : ""} ${lastStudent?.text ? "" : "empty"}`}>
          <div className="who">Your words</div>
          <p>
            {listening ? lastStudent?.text || "Speak now…" : lastStudent?.text || "Tap the mic and explain in your own words."}
            {listening && <span className="caret" />}
          </p>
        </div>

        {(s.micDenied || s.speechUnsupported) && (
          <div className="alert">{s.speechUnsupported ? "This browser has no speech recognition. Use Chrome, or type your answers." : "Microphone blocked. Type your answer, or allow the mic and reload."}</div>
        )}

        <div className="v-dock">
          <button className={`iconbtn ${typing ? "on" : ""}`} title="Type instead" aria-label="Type instead" onClick={() => setTyping(!typing)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="#1A1A1A" strokeWidth="1.8"><rect x="3" y="6" width="18" height="12" rx="2" /><path d="M7 10h1M11 10h1M15 10h1M8 14h8" /></svg>
          </button>
          <Mic mode={mode} size={150} level={s.level} secondsLeft={listening && s.turnSecondsLeft >= 0 ? s.turnSecondsLeft : undefined} onPress={press} />
          <button className="iconbtn" title="Repeat the question" aria-label="Repeat the question" onClick={() => v.textAnswer("dobara")}>
            <svg viewBox="0 0 24 24" fill="none" stroke="#1A1A1A" strokeWidth="1.8" strokeLinecap="round"><path d="M4 12a8 8 0 1 0 3-6.2M4 4v4h4" /></svg>
          </button>
        </div>
        <div className="statetext">
          {s.notice}
          {listening && s.turnSecondsLeft >= 0 && ` · ${fmt(s.turnSecondsLeft)} left`}
        </div>

        {typing && (
          <div className="typebox">
            <textarea className="inp" rows={2} placeholder="Type your answer in Hindi, English or Hinglish" value={typed} onChange={(e) => setTyped(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); v.textAnswer(typed); setTyped(""); } }} />
            <button className="btn sm" onClick={() => { v.textAnswer(typed); setTyped(""); }}>Send</button>
          </div>
        )}

      </section>

      <aside className="v-panel">
        <div className="vp-card vp-log">
          <div className="vp-label">Full transcript</div>
          <div className="v-log copy" ref={logRef}>
            {s.lines.map((l) => (
              <div key={l.id} className={`ln ${l.role === "student" ? "st" : "ex"} ${l.kind === "interrupted" ? "small" : ""}`}>
                <span className="who">{l.role === "student" ? "You" : "Masterji"}</span>
                <span className="txt">{l.role === "student" && !l.text ? (l.final ? "(nothing heard)" : "…") : l.text}</span>
              </div>
            ))}
          </div>
        </div>
        {s.topics.length > 0 && (
          <button className="btn sm ghost" onClick={() => v.finishNow()}>Finish and see my report</button>
        )}
        <button className="linkbtn" onClick={onExit}>Save and leave</button>
      </aside>

      {s.confirm && (
        <div className="overlay">
          <div className="sheet">
            <span className="chip" style={{ background: "var(--dawn)", borderColor: "var(--dawn-dk)" }}>Check one word</span>
            <div style={{ fontSize: 24, fontWeight: 600, marginTop: 14 }}>
              Did you say <em style={{ fontFamily: "var(--display)", fontSize: 30 }}>{s.confirm.term}?</em>
            </div>
            <div className="heard">
              <small>Masterji heard</small>
              <span dangerouslySetInnerHTML={{ __html: s.confirm.heard.replace(new RegExp(s.confirm.wrong, "i"), (m) => `<span class="mark">${m}</span>`) }} />
            </div>
            <div style={{ display: "flex", gap: 10 }}>
              <button className="btn sm" style={{ flex: 1 }} onClick={() => v.confirmWord(true)}>Yes, {s.confirm.term}</button>
              <button className="btn sm ghost" style={{ flex: 1 }} onClick={() => v.confirmWord(false)}>Say it again</button>
            </div>
            <p className="muted small" style={{ margin: "14px 0 0" }}>A misheard word never counts against you.</p>
          </div>
        </div>
      )}
    </div>
  );
}

function highlight(text: string, words: string[]) {
  let out = text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!);
  for (const w of words) out = out.replace(new RegExp(`(${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?![^<]*</mark>)`, "i"), "<mark>$1</mark>");
  return out;
}
