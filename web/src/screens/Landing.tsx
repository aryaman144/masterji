import { useEffect, useRef, useState } from "react";
import "../styles/landing.css";

interface Props {
  onStart: () => void;
  onSample: () => void;
}

const RAW =
  "तो basically glucose टूटता है… और फिर energy मिलती है, शायद oxygen के साथ? हाँ, और पहले pyruvate बनता है cytoplasm में, फिर… ";
const ASKED = "Masterji asks · दौड़ते वक़्त muscles को oxygen कम मिले तो क्या होगा? · ";

const MIC = (
  <svg viewBox="0 0 24 24" fill="none" stroke="#FFFFEB" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3M8.5 21h7" />
  </svg>
);

function useInView<T extends Element>(threshold = 0.35) {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setSeen(true), { threshold });
    io.observe(el);
    return () => io.disconnect();
  }, [threshold]);
  return [ref, seen] as const;
}

/* Signature: the student's raw explanation flows into the mic; Masterji's sharper question flows out. */
function SpeechRibbon({ onMic }: { onMic: () => void }) {
  const inRef = useRef<SVGTextPathElement>(null);
  const outRef = useRef<SVGTextPathElement>(null);
  const [pop, setPop] = useState(0);
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let t = 0;
    const tick = () => {
      t += 0.6;
      inRef.current?.setAttribute("startOffset", `${-(t % 1400)}`);
      outRef.current?.setAttribute("startOffset", `${(t % 1100) - 1100}`);
      raf = requestAnimationFrame(tick);
    };
    if (!reduce) tick();
    const first = window.setTimeout(() => setPop((p) => p + 1), 1400);
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(first);
    };
  }, []);
  const press = () => {
    setPop((p) => p + 1);
    onMic();
  };
  return (
    <div className="ribbon-wrap">
      <svg className="ribbon" viewBox="0 0 1440 420" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
        <defs>
          <path id="mj-in" d="M -90 270 C 120 268 250 40 380 90 C 520 145 430 400 285 330 C 160 270 300 110 470 200 C 570 255 630 300 720 300" />
          <path id="mj-out" d="M 720 300 C 900 300 1080 250 1260 190 C 1350 160 1420 140 1520 120" />
        </defs>
        <text className="ribbon-in">
          <textPath ref={inRef} href="#mj-in">{RAW.repeat(4)}</textPath>
        </text>
        <use href="#mj-out" className="ribbon-band" />
        <text className="ribbon-out" dy="7">
          <textPath ref={outRef} href="#mj-out">{ASKED.repeat(5)}</textPath>
        </text>
      </svg>
      <div className="ribbon-mic" style={{ left: "50%", top: `${(300 / 420) * 100}%` }}>
        <span key={`r${pop}`} className="ripple" />
        <span key={`q${pop}`} className="ripple r2" />
        <button key={`m${pop}`} className="lp-mic pop" onClick={press} aria-label="Hear a sample viva">
          {MIC}
        </button>
      </div>
    </div>
  );
}

const BEATS = [
  { k: "explain", t: "You explain", d: "Tap the mic and explain the section in your own words, in Hindi, English or both." },
  { k: "ask", t: "Masterji asks back", d: "It listens for what you missed and asks one sharper question about it." },
  { k: "teach", t: "It re-teaches the gap", d: "At the end it re-teaches what was missing, then checks with a fresh question." },
];

function VivaShowcase() {
  const [i, setI] = useState(0);
  const [ref, seen] = useInView<HTMLDivElement>(0.3);
  useEffect(() => {
    if (!seen) return;
    const id = window.setInterval(() => setI((x) => (x + 1) % BEATS.length), 4200);
    return () => clearInterval(id);
  }, [seen]);
  const beat = BEATS[i].k;
  return (
    <section className="lp-sec" id="how">
      <div className="lp-head">
        <h2>
          One chapter, <em>one section at a time.</em>
        </h2>
        <p>Masterji walks the chapter in book order, the way a teacher holds a viva.</p>
      </div>
      <div className="show" ref={ref}>
        <ol className="beats">
          {BEATS.map((b, n) => (
            <li key={b.k} className={n === i ? "on" : ""}>
              <button onClick={() => setI(n)}>
                <span className="bt">{b.t}</span>
                <span className="bd">{b.d}</span>
                {n === i && <span className="bar" />}
              </button>
            </li>
          ))}
        </ol>
        <div className="stage3d">
          <div className={`screen s-${beat}`}>
            <div className="sc-top">
              <span>Section 2 of 5 · 5.3 Respiration</span>
              <span className="sc-meter">
                <i />
                03:42
              </span>
            </div>
            <div className="sc-dots">
              <b className="g" />
              <b className="now" />
              <b />
              <b />
              <b />
            </div>
            {beat !== "teach" ? (
              <>
                <div className="sc-q">{beat === "ask" ? "दौड़ते वक़्त muscles को oxygen कम मिले तो क्या होगा?" : "खाने से हमारे शरीर को energy कैसे मिलती है?"}</div>
                <div className="sc-note">
                  <div className="who">Your words</div>
                  <div className="said">
                    Glucose oxygen के साथ टूटता है और <u>energy मिलती है</u>
                    {beat === "explain" && <span className="caret" />}
                  </div>
                  {beat === "ask" && (
                    <>
                      <div className="who">Masterji asks</div>
                      <div className="mj">दौड़ते वक़्त muscles को oxygen कम मिले तो क्या होगा?</div>
                    </>
                  )}
                </div>
              </>
            ) : (
              <div className="sc-teach">
                <div className="who">One idea to revisit</div>
                <p>
                  जब muscles को पूरी oxygen नहीं मिलती, तो glucose <mark>बिना oxygen</mark> के टूटता है। Pyruvate, <mark>lactic acid</mark> में बदल जाता है, और इससे <mark>cramps</mark> आते हैं।
                </p>
                <div className="sc-check">Check: Yeast में oxygen न हो तो glucose से क्या बनता है?</div>
              </div>
            )}
            <div className="sc-dock">
              <span className={`sc-mic m-${beat}`}>
                {beat === "explain" ? (
                  <span className="bars">
                    <i /><i /><i /><i /><i />
                  </span>
                ) : beat === "ask" ? (
                  <span className="wave">
                    <i /><i /><i /><i /><i /><i />
                  </span>
                ) : (
                  <span className="dots3">
                    <i /><i /><i />
                  </span>
                )}
              </span>
              <span className="sc-state">{beat === "explain" ? "Listening… tap when you are done" : beat === "ask" ? "Masterji is asking · tap to interrupt" : "Re-teaching"}</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const SOURCES = [
  { t: "NCERT Science", s: "Class 6 to 12 · English and Hindi", c: "#034F46" },
  { t: "NCERT Mathematics", s: "Split by exercise sets", c: "#FF6C4C" },
  { t: "NCERT Social Science", s: "History, Geography, Civics", c: "#B07CD8" },
  { t: "हिंदी medium books", s: "Old typewriter fonts converted", c: "#FFA946" },
  { t: "CBSE and UP Board", s: "Boards that use NCERT books", c: "#1A1A1A" },
];
const SUBJECTS = [
  { t: "Science", dots: ["g", "g", "h", "x", "", ""] },
  { t: "Mathematics", dots: ["g", "h", "", "", "", ""] },
  { t: "Social Science", dots: ["g", "g", "g", "x", ""] },
  { t: "English", dots: ["g", "h", "", ""] },
  { t: "हिंदी", dots: ["h", "", "", ""] },
  { t: "Sanskrit", dots: ["", "", ""] },
];

function Hub() {
  const ys = [56, 162, 268, 374, 480];
  return (
    <section className="lp-sec" id="chapters">
      <div className="lp-head">
        <h2>
          Every chapter you study, <em>ready to explain.</em>
        </h2>
        <p>1,736 official NCERT chapters in Hindi and English, split into the sections your teacher follows.</p>
      </div>
      <div className="hub">
        <svg className="hub-lines" viewBox="0 0 1200 540" preserveAspectRatio="none" aria-hidden="true">
          {ys.map((y, n) => (
            <g key={n}>
              <path id={`hl${n}`} d={`M 430 ${y} C 500 ${y} 520 270 600 270`} className="hl" />
              <circle r="4" className="hd" style={{ fill: SOURCES[n].c }}>
                <animateMotion dur={`${2.6 + n * 0.35}s`} repeatCount="indefinite" rotate="auto">
                  <mpath href={`#hl${n}`} />
                </animateMotion>
              </circle>
            </g>
          ))}
          {[90, 270, 450].map((y, n) => (
            <g key={`o${n}`}>
              <path id={`ho${n}`} d={`M 600 270 C 680 270 700 ${y} 760 ${y}`} className="hl" />
              <circle r="4" className="hd" style={{ fill: "#034F46" }}>
                <animateMotion dur={`${2.2 + n * 0.4}s`} repeatCount="indefinite">
                  <mpath href={`#ho${n}`} />
                </animateMotion>
              </circle>
            </g>
          ))}
        </svg>
        <div className="hub-src">
          {SOURCES.map((s) => (
            <div key={s.t} className="src">
              <span className="spine" style={{ background: s.c }} />
              <span>
                <b>{s.t}</b>
                <small>{s.s}</small>
              </span>
              <span className="ok">✓</span>
            </div>
          ))}
        </div>
        <div className="hub-core">
          <span className="core-mic">{MIC}</span>
        </div>
        <div className="hub-out">
          <div className="out-title">Your classroom</div>
          <div className="subj">
            {SUBJECTS.map((s) => (
              <div key={s.t}>
                <b>{s.t}</b>
                <span className="sd">
                  {s.dots.map((d, n) => (
                    <i key={n} className={d} />
                  ))}
                </span>
              </div>
            ))}
          </div>
          <div className="legend2">
            <span><i className="g" />explained alone</span>
            <span><i className="h" />after a hint</span>
            <span><i className="x" />to revisit</span>
          </div>
        </div>
      </div>
    </section>
  );
}

function OwnWords() {
  const [ref, seen] = useInView<HTMLDivElement>(0.5);
  return (
    <section className="lp-sec two" id="words">
      <div className="lp-head left">
        <h2>
          Credit only for <em>your own words.</em>
        </h2>
        <p>Masterji only marks an idea as explained when it can point to the exact words you said. Reading out the book doesn't count, and a misheard word never counts against you.</p>
        <div className="states">
          <span><i className="g" />Explained alone</span>
          <span><i className="h" />After a hint</span>
          <span><i className="x" />Not shown yet</span>
        </div>
      </div>
      <div className={`quote-card ${seen ? "on" : ""}`} ref={ref}>
        <div className="who">Your words · 5.3 Respiration</div>
        <p className="q">
          “फिर muscles में <span className="hl-under">lactic acid बनता है</span>, इसलिए cramp आता है।”
        </p>
        <div className="stamp">✓ Explained after a hint</div>
      </div>
    </section>
  );
}

function Confetti() {
  const [ref, seen] = useInView<HTMLDivElement>(0.4);
  const bits = useRef(
    Array.from({ length: 46 }, (_, n) => ({
      x: Math.random() * 100,
      y: Math.random() * 100,
      r: Math.random() * 180,
      d: Math.random() * 0.6,
      c: ["#FF6C4C", "#FFA946", "#F0D7FF", "#D9433B", "#FFFFEB"][n % 5],
      dot: n % 3 === 0,
    })),
  ).current;
  return (
    <section className={`fixed-band ${seen ? "on" : ""}`} ref={ref}>
      {bits.map((b, n) => (
        <span
          key={n}
          className={`cf ${b.dot ? "dot" : ""}`}
          style={{ left: `${b.x}%`, top: `${b.y}%`, background: b.c, ["--r" as string]: `${b.r}deg`, animationDelay: `${b.d}s` }}
        />
      ))}
      <div className="fb-inner">
        <span className="fb-pill">Fixed today</span>
        <h2>
          Gap found. <em>Gap fixed.</em>
        </h2>
        <p>Masterji re-teaches the missing idea in under 40 seconds, then checks it with a fresh question.</p>
      </div>
    </section>
  );
}

export function Landing({ onStart, onSample }: Props) {
  const showRef = useRef<HTMLDivElement>(null);
  return (
    <div className="lp">
      <nav className="lp-nav">
        <span className="lp-word">Masterji</span>
        <span className="lp-links">
          <a href="#how">How it works</a>
          <a href="#chapters">Every chapter</a>
          <a href="#parents">For parents</a>
        </span>
        <button className="lp-cta sm" onClick={onStart}>Start your classroom</button>
      </nav>

      <header className="lp-hero">
        <div className="eyebrow">The teacher that listens</div>
        <h1>
          Close the book,
          <br />
          <em>say it out loud.</em>
        </h1>
        <p>Explain any chapter in Hindi, English or both. Masterji listens, asks back on what you missed, and re-teaches the gap.</p>
        <div className="hero-ctas">
          <button className="lp-cta" onClick={onStart}>Start your classroom</button>
          <button className="lp-link" onClick={onSample}>Watch a sample viva →</button>
        </div>
        <div className="hero-fine">Free for students · Classes 6 to 12 · Works in your browser</div>
      </header>

      <SpeechRibbon onMic={() => showRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })} />

      <div ref={showRef}>
        <VivaShowcase />
      </div>
      <Hub />
      <OwnWords />
      <Confetti />

      <section className="lp-sec two" id="parents">
        <div className="parent-card">
          <div className="pc-top">For Aarav's parents</div>
          <p>Aarav ने आज Life Processes के 5 sections समझाए। सबसे अच्छा Respiration रहा। Transportation में थोड़ा practise बाक़ी है।</p>
          <span className="pc-play">▶ Play note · 0:24</span>
        </div>
        <div className="lp-head left">
          <h2>
            A note your parents <em>can actually read.</em>
          </h2>
          <p>After every viva, Masterji writes a short note in the language you chose: what was explained, and what to practise next. No marks, no jargon.</p>
        </div>
      </section>

      <section className="lp-sec" id="india">
        <div className="lp-head">
          <h2>
            Built for how <em>India studies.</em>
          </h2>
        </div>
        <div className="tiles">
          <div className="tile">
            <b>हिंदी, English, या दोनों</b>
            <p>Speak the way you think. Hindi shows in Devanagari, science terms stay as you said them.</p>
          </div>
          <div className="tile">
            <b>Any shared phone or laptop</b>
            <p>Opens in the browser. A profile for each child, no login.</p>
          </div>
          <div className="tile">
            <b>Parents approve the mic</b>
            <p>Audio is deleted once it is written down. Only your words are kept.</p>
          </div>
        </div>
        <div className="pilot">First pilot: the NSS school run by BITS Pilani students, for children from nearby villages.</div>
      </section>

      <section className="lp-final">
        <button className="lp-mic big" onClick={onStart} aria-label="Start your classroom">
          {MIC}
        </button>
        <h2>
          Ready when <em>you are.</em>
        </h2>
        <button className="lp-cta" onClick={onStart}>Start your classroom</button>
      </section>

      <footer className="lp-foot">
        <span className="lp-word">Masterji</span>
        <span>Team StratWise, BITS Pilani · Built for India Runs on Voice, Scaler × Wispr Flow</span>
      </footer>
    </div>
  );
}
