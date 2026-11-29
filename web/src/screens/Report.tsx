import { fmt } from "../components/Mic";
import type { VivaState } from "../mock/engine";
import type { Chapter } from "../content/lifeProcesses";
import { speak, type TalkLanguage } from "../mock/speech";

interface Props {
  s: VivaState;
  chapter: Chapter;
  name: string;
  talk: TalkLanguage;
  muted: boolean;
  onHome: () => void;
}

export function Report({ s, chapter, name, talk, onHome }: Props) {
  const all = Object.values(s.ideas);
  const alone = all.filter((r) => r.state === "explained_alone");
  const hint = all.filter((r) => r.state === "after_hint");
  const gaps = all.filter((r) => r.state === "not_shown");
  const fixedId = s.gapFixed && s.reteach ? s.reteach.idea.id : null;
  const gapList = [...(fixedId ? [s.ideas[fixedId]] : []), ...gaps].filter(Boolean);
  const shownTopics = s.topics.filter((t) => all.some((r) => r.topicId === t.id && (r.state === "explained_alone" || r.state === "after_hint")));
  const best = [...s.topics].sort((a, b) => score(b.id) - score(a.id))[0];
  function score(tid: string) {
    const rs = all.filter((r) => r.topicId === tid);
    return rs.filter((r) => r.state === "explained_alone").length * 2 + rs.filter((r) => r.state === "after_hint").length;
  }
  const gapTopics = [...new Set(gaps.map((g) => s.topics.find((t) => t.id === g.topicId)?.title ?? ""))].filter(Boolean);
  const note =
    talk === "english"
      ? `${name} explained ${s.topics.length} topics of ${chapter.title} today. Strongest: ${best.title}. ${gapTopics.length ? `A little practice is left in ${gapTopics.join(" and ")}.` : "Nothing left to practise today."}`
      : `${name} ने आज ${chapter.title} के ${s.topics.length} topics समझाए। सबसे अच्छा ${best.title} रहा। ${gapTopics.length ? `${gapTopics.join(" और ")} में थोड़ा practise बाक़ी है।` : "आज सब समझ आ गया।"}`;

  return (
    <div className="page wide">
      <div className="grid2" style={{ gridTemplateColumns: "1.2fr .8fr" }}>
        <div>
          <div className="eyebrow">{chapter.title} · today's report</div>
          <h1 className="rhead">
            You explained <em>{shownTopics.length === s.topics.length ? "every topic" : `${shownTopics.length} of ${s.topics.length} topics`}</em> in your own words.
          </h1>
          <div className="counts">
            <div><b>{alone.length}</b>explained alone</div>
            <div><b>{hint.length}</b>after a hint</div>
            <div><b>{gaps.length}</b>not shown yet</div>
          </div>

          {gapList.length > 0 && <div className="eyebrow" style={{ margin: "6px 0 10px", color: "#9A4A12" }}>To revisit</div>}
          {gapList.map((g) => (
            <div key={g.idea.id} className="gapcard">
              <div className="tl">{g.idea.id === fixedId ? "Re-taught today" : "Not shown yet"} · {g.topicId}</div>
              <h5>{g.idea.label}</h5>
              <p>{g.idea.id === fixedId ? "Masterji re-taught this and you answered the check question." : "Saved for your next session."}</p>
              {g.idea.id === fixedId && <span className="fixed">Fixed today</span>}
            </div>
          ))}

          <div className="eyebrow" style={{ margin: "22px 0 4px" }}>In your own words</div>
          {[...alone, ...hint].filter((r) => r.idea.id !== fixedId).map((r) => (
            <div key={r.idea.id} className="okrow">
              <span className="pen">✓</span>
              <div>
                <q>{r.quote}</q>
                <small>{r.topicId} · {r.idea.label} · {r.state === "explained_alone" ? "explained alone" : "after a hint"}</small>
              </div>
            </div>
          ))}
          {alone.length + hint.length === 0 && <p className="muted">No ideas were shown this time. That's fine: try one topic again and take your time.</p>}
        </div>

        <div>
          <div className="parent">
            <div className="eyebrow">For {name}'s parents</div>
            <p>{note}</p>
            <button className="play" onClick={() => speak(note)}>▶ Play note</button>
          </div>
          <div className="stats">
            <div><b>{fmt(s.sessionSeconds)}</b>session time</div>
            <div><b>{s.topics.length}</b>topics today</div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 18 }}>
            <button className="btn" onClick={onHome}>Back to home</button>
          </div>
          <div className="card" style={{ marginTop: 18 }}>
            <div style={{ fontWeight: 600 }}>Did Masterji get this right?</div>
            <div style={{ display: "flex", gap: 10, marginTop: 12 }}>
              <button className="btn sm ghost" style={{ flex: 1 }} onClick={(e) => ((e.target as HTMLButtonElement).textContent = "Thanks!")}>Yes</button>
              <button className="btn sm ghost" style={{ flex: 1 }} onClick={(e) => ((e.target as HTMLButtonElement).textContent = "Noted")}>No</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
