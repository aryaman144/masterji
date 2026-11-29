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

export function Viva({ opts, chapter, onFinished, onExit, setMeter }: Props) {
  const v = useViva(opts);
  const s = v.state;
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const noteRef = useRef<HTMLDivElement>(null);
  const reported = useRef(false);

  useEffect(() => {
    if (s) setMeter(s.phase === "report" ? null : s.sessionSeconds);
  }, [s?.sessionSeconds, s?.phase, setMeter, s]);
  useEffect(() => () => setMeter(null), [setMeter]);
  useEffect(() => {
    noteRef.current?.scrollTo({ top: noteRef.current.scrollHeight, behavior: "smooth" });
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
  // keyboard: space toggles the mic
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.code !== "Space" || (e.target as HTMLElement)?.tagName === "TEXTAREA" || (e.target as HTMLElement)?.tagName === "INPUT") return;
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
  const cls = (r: IdeaResult) => (r.state === "explained_alone" ? "alone" : r.state === "after_hint" ? "hint" : r.state === "not_shown" ? "gap" : "");
  const linesNow = s.lines.filter((l) => l.topicId === topic.id || s.phase !== "topic");
  const isFollow = s.lines.length > 0 && [...s.lines].reverse().find((l) => l.role === "examiner" && l.kind !== "interrupted")?.kind === "followup";

  return (
    <div className="page wide">
      <div className="viva">
        <aside className="rail">
          <div className="minicover">
            <div className="eyebrow">{chapter.subject} · Chapter {chapter.number}</div>
            <h3>{chapter.title}</h3>
          </div>
          <div className="rtopics">
            {s.topics.map((t, i) => {
              const rs = ideasOf(t.id);
              const shown = rs.filter((r) => r.state === "explained_alone" || r.state === "after_hint");
              const state = s.phase !== "topic" || i < s.topicIndex ? "done" : i === s.topicIndex ? "now" : "";
              return (
                <div key={t.id} className={`rt ${state}`}>
                  <div className="tt"><span className="dot" />{t.id} {t.title}</div>
                  {(state === "now" || state === "done") && (
                    <>
                      <div className="ideabar">{rs.map((r) => <span key={r.idea.id} className={cls(r)} />)}</div>
                      <div className="ideacount">{shown.length} of {rs.length} ideas shown</div>
                      {state === "now" && shown.length > 0 && (
                        <ul className="ideanames">{shown.map((r) => <li key={r.idea.id}>{r.idea.label}</li>)}</ul>
                      )}
                    </>
                  )}
                </div>
              );
            })}
          </div>
          <div className="legend">
            <span><b style={{ background: "var(--fathom)" }} />explained alone</span>
            <span><b style={{ background: "var(--glow)" }} />after a hint</span>
            <span><b style={{ background: "#F2B8B3" }} />not shown yet</span>
          </div>
          <button className="linkbtn" style={{ marginTop: 14 }} onClick={onExit}>Save and leave</button>
        </aside>

        <section className="stage">
          <div className="qhead">
            <span className="eyebrow">
              {s.phase === "topic" ? `Topic ${s.topicIndex + 1} of ${s.topics.length} · ${topic.id} ${topic.title}` : s.phase === "reteach" ? "Re-teach" : s.phase === "check" ? "Check question" : "Starting"}
            </span>
          </div>

          {(s.phase === "reteach" || s.phase === "check") && s.reteach ? (
            <>
              <h2 className="h2">One idea to <em>revisit.</em></h2>
              <div className="teachcard">
                <div className="eyebrow" style={{ marginBottom: 8 }}>{s.reteach.topic.id} · {s.reteach.idea.label}</div>
                <p className="teach" dangerouslySetInnerHTML={{ __html: highlight(opts.talk === "english" ? s.reteach.topic.reteach.text.en : s.reteach.topic.reteach.text.hi, s.reteach.topic.reteach.highlights) }} />
              </div>
              {s.phase === "check" && <div className="question fu">{opts.talk === "english" ? s.reteach.topic.reteach.check.en : s.reteach.topic.reteach.check.hi}</div>}
            </>
          ) : (
            <div className={`question ${isFollow ? "fu" : ""}`}>{s.question || "…"}</div>
          )}

          {(s.micDenied || s.speechUnsupported) && (
            <div className="alert">{s.speechUnsupported ? "This browser has no speech recognition. Use Chrome, or type your answers below." : "Microphone blocked. Type your answer below, or allow the mic and reload."}</div>
          )}

          <div className="note" ref={noteRef}>
            {linesNow.map((l) => (
              <div key={l.id} className={`ln ${l.role === "student" ? "st" : "ex"} ${l.kind === "interrupted" ? "small" : ""}`}>
                <div className="who">{l.role === "student" ? "Your words" : l.kind === "followup" ? "Masterji asks" : l.kind === "cue" ? "Masterji's hint" : "Masterji"}</div>
                <div className={`txt ${l.role === "student" && !l.final ? "live" : ""} ${l.role === "student" && !l.text ? "empty" : ""}`}>
                  {l.role === "student" && !l.text ? (l.final ? "(nothing heard)" : "Speak now…") : l.text}
                </div>
              </div>
            ))}
          </div>

          <div className="dock">
            <button className={`iconbtn ${typing ? "on" : ""}`} title="Type instead" onClick={() => setTyping(!typing)}>
              <svg viewBox="0 0 24 24" fill="none" stroke="#1A1A1A" strokeWidth="1.8"><rect x="3" y="6" width="18" height="12" rx="2" /><path d="M7 10h1M11 10h1M15 10h1M8 14h8" /></svg>
            </button>
            <Mic mode={mode} size={124} level={s.level} secondsLeft={s.floor === "student_listening" ? s.turnSecondsLeft : undefined} onPress={press} />
            <button className="iconbtn" title="Repeat the question (or say 'dobara')" onClick={() => v.textAnswer("dobara")}>
              <svg viewBox="0 0 24 24" fill="none" stroke="#1A1A1A" strokeWidth="1.8" strokeLinecap="round"><path d="M4 12a8 8 0 1 0 3-6.2M4 4v4h4" /></svg>
            </button>
          </div>
          <div className="statetext">
            {s.notice}
            {s.floor === "student_listening" && ` · ${fmt(Math.max(0, s.turnSecondsLeft))} left`}
          </div>
          {typing && (
            <div className="typebox">
              <textarea className="inp" rows={2} placeholder="Type your answer in Hindi, English or Hinglish" value={typed} onChange={(e) => setTyped(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); v.textAnswer(typed); setTyped(""); } }} />
              <button className="btn sm" onClick={() => { v.textAnswer(typed); setTyped(""); }}>Send</button>
            </div>
          )}
        </section>
      </div>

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
