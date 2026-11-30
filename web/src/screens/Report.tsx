import { useState } from "react";
import type { IdeaResult, VivaState } from "../mock/engine";
import type { Chapter } from "../content/lifeProcesses";
import { speak, type TalkLanguage } from "../mock/speech";
import { fmt } from "../components/Mic";
import { MjMark } from "../components/MjMark";

interface Props {
  s: VivaState;
  chapter: Chapter;
  name: string;
  talk: TalkLanguage;
  muted: boolean;
  onHome: () => void;
}

const STATE_LABEL: Record<string, string> = {
  explained_alone: "Explained alone",
  after_hint: "After a hint",
  not_shown: "To revisit",
  not_assessed: "Not asked",
};

export function Report({ s, chapter, name, talk, onHome }: Props) {
  const [feedback, setFeedback] = useState<"yes" | "no" | null>(null);
  const all = Object.values(s.ideas);
  const alone = all.filter((r) => r.state === "explained_alone").length;
  const hint = all.filter((r) => r.state === "after_hint").length;
  const gaps = all.filter((r) => r.state === "not_shown");
  const fixedId = s.gapFixed && s.reteach ? s.reteach.idea.id : null;
  const shown = alone + hint;
  const total = all.length;
  const ratio = total ? shown / total : 0;
  const stamp = ratio >= 0.85 ? "शाबाश!" : ratio >= 0.5 ? "Good work" : "Keep going";
  const headline = ratio === 1 ? "every idea" : `${shown} of ${total} ideas`;
  const scoreOf = (tid: string) => {
    const rs = all.filter((r) => r.topicId === tid);
    return rs.filter((r) => r.state === "explained_alone").length * 2 + rs.filter((r) => r.state === "after_hint").length;
  };
  const best = [...s.topics].sort((a, b) => scoreOf(b.id) - scoreOf(a.id))[0];
  const gapTopics = [...new Set(gaps.map((g) => s.topics.find((t) => t.id === g.topicId)?.title ?? ""))].filter(Boolean);
  const n = s.topics.length;
  const note =
    talk === "english"
      ? `${name} explained ${n} ${n === 1 ? "topic" : "topics"} of ${chapter.title} today. Strongest: ${best.title}. ${gapTopics.length ? `A little practice is left in ${gapTopics.join(" and ")}.` : "Nothing left to practise today."}`
      : `${name} ने आज ${chapter.title} के ${n} ${n === 1 ? "topic" : "topics"} समझाए। सबसे अच्छा ${best.title} रहा। ${gapTopics.length ? `${gapTopics.join(" और ")} में थोड़ा practise बाक़ी है।` : "आज सब समझ आ गया।"}`;
  const remark =
    ratio >= 0.85
      ? `${name}, you explained this chapter in your own words. Next time, try it without any hints.`
      : ratio >= 0.5
        ? `${name}, most of the ideas were there. Revisit the ones marked below and say them out loud once more.`
        : `${name}, a good start. Read the marked ideas again tonight, then explain them to Masterji tomorrow.`;
  const date = new Date().toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  const rowsFor = (tid: string): IdeaResult[] => all.filter((r) => r.topicId === tid);

  return (
    <div className="rc-page">
      <div className="rc">
        <header className="rc-head">
          <span className="rc-crest"><MjMark size="50%" color="#FFFFEB" /></span>
          <div className="rc-title">
            <small>Masterji · Classroom at home</small>
            <b>Report card</b>
          </div>
          <div className="rc-meta">
            <span><small>Student</small>{name}</span>
            <span><small>Chapter</small>{chapter.number}. {chapter.title}</span>
            <span><small>Date</small>{date}</span>
            <span><small>Time</small>{fmt(s.sessionSeconds)}</span>
          </div>
        </header>

        <div className="rc-body">
          <section className="rc-sheet">
            <div className="rc-row rc-th">
              <span>Topic and idea</span>
              <span>Your words</span>
              <span>Result</span>
            </div>
            <div className="rc-rows">
              {s.topics.map((t) => (
                <div key={t.id} className="rc-topic">
                  <div className="rc-tname">{t.id} {t.title}</div>
                  {rowsFor(t.id).map((r) => (
                    <div key={r.idea.id} className={`rc-row ${r.state}`}>
                      <span className="rc-idea" title={r.idea.label}>{r.idea.label}</span>
                      <span className="rc-quote" title={r.quote || ""}>{r.quote ? <q>{r.quote}</q> : <i>Not explained yet</i>}</span>
                      <span className="rc-res">
                        {r.idea.id === fixedId ? <em className="fixed">Fixed today</em> : <em>{STATE_LABEL[r.state]}</em>}
                        <b className="tick">{r.state === "explained_alone" || r.state === "after_hint" ? "✓" : ""}</b>
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </section>

          <section className="rc-right">
            <div className="rc-summary">
              <h1>
                You explained <em>{headline}</em> in your own words.
              </h1>
              <div className="rc-stamp" aria-label={stamp}>
                <span>{stamp}</span>
              </div>
            </div>
            <div className="rc-grades">
              <div className="g-alone"><b>{alone}</b>Explained alone</div>
              <div className="g-hint"><b>{hint}</b>After a hint</div>
              <div className="g-gap"><b>{gaps.length}</b>To revisit</div>
            </div>
            <div className="rc-remarks">
              <div className="rc-label">Masterji's remarks</div>
              <p>{remark}</p>
              <div className="rc-signrow">
                <span className="rc-sign">
                  <MjMark size={16} color="#034F46" />
                  <span>Masterji</span>
                </span>
                {fixedId && s.reteach && (
                  <span className="rc-sticky">
                    <b>Re-taught today</b>
                    <span>{s.reteach.idea.label} ✓</span>
                  </span>
                )}
              </div>
            </div>
            <div className="rc-slip">
              <div className="rc-cut">✂ For {name}'s parents</div>
              <p>{note}</p>
              <button className="play" onClick={() => speak(note)}>▶ Play note</button>
            </div>
          </section>
        </div>
      </div>

      <div className="rc-actions">
        <button className="btn" onClick={onHome}>Back to home</button>
        <div className="rc-fb">
          <span>Did Masterji get this right?</span>
          {feedback ? (
            <span className="muted">{feedback === "yes" ? "Thanks. That helps Masterji learn what works." : "Thanks for telling us. We'll use it to improve how Masterji listens."}</span>
          ) : (
            <>
              <button className="btn sm ghost" onClick={() => setFeedback("yes")}>Yes</button>
              <button className="btn sm ghost" onClick={() => setFeedback("no")}>No</button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
