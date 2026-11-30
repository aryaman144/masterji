import { useCallback, useMemo, useState } from "react";
import { LIFE_PROCESSES, type Chapter } from "./content/lifeProcesses";
import { getChapter } from "./data/api";
import type { LiveOptions } from "./voice/liveViva";
import type { EngineOptions, VivaState } from "./mock/engine";
import { warmVoices } from "./mock/speech";
import { load, resetAll, save, type Profile, type Store } from "./store";
import { Onboarding } from "./screens/Onboarding";
import { Landing } from "./screens/Landing";
import { Home } from "./screens/Home";
import { ChapterPicker } from "./screens/ChapterPicker";
import { Subjects } from "./screens/Subjects";
import { Cover } from "./screens/Cover";
import { Viva } from "./screens/Viva";
import { fmt } from "./components/Mic";
import { Wordmark } from "./components/MjMark";

type Screen = "landing" | "onboarding" | "home" | "subjects" | "picker" | "cover" | "viva";
const PER_SESSION = 3;
const QUICK_SESSION = 1;
const SAMPLE_PROFILE: Profile = { id: "sample", name: "Aarav", klass: "Class 10", board: "CBSE", medium: "English", talk: "hinglish" };

warmVoices();

export default function App() {
  const [store, setStore] = useState<Store>(load);
  const active = store.profiles.find((p) => p.id === store.activeId) ?? null;
  const [screen, setScreenRaw] = useState<Screen>(active && !window.location.hash.includes("landing") ? "home" : "landing");
  const [trail, setTrail] = useState<Screen[]>([]);
  const setScreen = (next: Screen) => {
    setTrail((t) => (next === "home" || next === "landing" ? [] : [...t, screen]));
    setScreenRaw(next);
  };
  const goBack = () => {
    const prev = trail[trail.length - 1] ?? (store.profiles.length ? "home" : "landing");
    setTrail((t) => t.slice(0, -1));
    if (screen === "viva") setMeter(null);
    if (prev === "home" || prev === "landing") { setSample(false); setQuick(false); }
    setScreenRaw(prev === "viva" ? "cover" : prev);
  };
  const [sample, setSample] = useState(false);
  const [quick, setQuick] = useState(false);
  const [subject, setSubject] = useState("Science");
  const [meter, setMeter] = useState<number | null>(null);
  const [runKey, setRunKey] = useState(0);
  // The chapter picked in the picker (D71); the sample and quick runs always use the scripted demo.
  const [chapter, setChapter] = useState<Chapter>(LIFE_PROCESSES);

  const update = (s: Store) => {
    setStore(s);
    save(s);
  };
  const profile = sample ? SAMPLE_PROFILE : active;
  const progress = active ? store.progress[active.id] : undefined;
  const live = !sample; // every real viva runs on the server, the whole chapter (D67, D69)
  const shown = live ? chapter : LIFE_PROCESSES;
  const startTopic = live
    ? shown.topics[0]?.id ?? ""
    : sample ? "5.3" : progress?.nextTopic && progress.nextTopic !== "done" ? progress.nextTopic : "5.3";

  const opts: EngineOptions | LiveOptions | null = useMemo(() => {
    if (screen !== "viva" || !profile) return null;
    const base: EngineOptions = {
      chapter: shown,
      startTopic,
      topicsPerSession: live ? shown.topics.length : quick ? QUICK_SESSION : PER_SESSION,
      name: profile.name,
      talk: profile.talk,
      sample,
      quick,
      confirmEnabled: store.confirmEnabled,
      muted: store.muted,
    };
    return live ? { ...base, chapterId: shown.id, studentId: profile.id } : base;
    // runKey forces a fresh engine per viva
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, runKey]);

  const onFinished = useCallback(
    (s: VivaState) => {
      if (sample || !active) return;
      const next = "done"; // the live viva covers the whole chapter in one session (D67)
      const gaps = Object.values(s.ideas).filter((r) => r.state === "not_shown").map((r) => r.idea.label);
      const prev = store.progress[active.id];
      const today = new Date().toDateString();
      const days = prev ? (prev.lastDate === today ? prev.days : prev.days + 1) : 1;
      update({ ...store, progress: { ...store.progress, [active.id]: { chapterId: chapter.id, nextTopic: next, gaps, days, lastDate: today } } });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sample, active, store, chapter],
  );

  const goHome = () => {
    setSample(false);
    setQuick(false);
    setScreen(store.profiles.length ? "home" : "landing");
  };

  if (screen === "landing")
    return <Landing onStart={() => setScreen(store.profiles.length ? "home" : "onboarding")} onSample={() => { setSample(true); setScreen("cover"); }} />;

  return (
    <div className="shell">
      {sample && <div className="samplebar">{quick ? "Quick 30-second test · recorded answers, no microphone" : "Sample viva · a recorded example, no microphone used"}</div>}
      <header className="topbar">
        <span className="tb-left">
          {screen !== "home" && (
            <button className="backbtn" onClick={goBack} aria-label="Go back">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6" /></svg>
              Back
            </button>
          )}
          <span className="wordmark" onClick={() => (screen === "home" ? setScreen("landing") : goHome())} title="Masterji"><Wordmark size={26} /></span>
        </span>
        <span className="crumb">{screen === "viva" || screen === "cover" ? `${shown.subject} · ${shown.title}` : ""}</span>
        <div className="tb-right">
          {meter !== null && <span className="meter"><i />{fmt(meter)}</span>}
          {profile && screen !== "onboarding" && (
            <>
              {store.profiles.filter((p) => !sample).map((p) => (
                <span key={p.id} className={`pf ${p.id === store.activeId ? "on" : ""}`} onClick={() => { update({ ...store, activeId: p.id }); setScreen("home"); }}>
                  <i>{p.name[0]?.toUpperCase()}</i>{p.name}
                </span>
              ))}
              {!sample && screen === "home" && (
                <span className="pf" onClick={() => setScreen("onboarding")}>+ Add</span>
              )}
            </>
          )}
          {screen === "home" && !sample && (
            <button className="linkbtn" onClick={() => { resetAll(); setStore(load()); setScreen("landing"); }}>Reset</button>
          )}
        </div>
      </header>

      {screen === "onboarding" && (
        <Onboarding store={store} onDone={(p, consent) => { update({ ...store, consent, profiles: [...store.profiles, p], activeId: p.id }); setScreen("home"); }} />
      )}
      {screen === "home" && active && (
        <Home
          profile={active}
          progress={progress}
          onStart={() => setScreen(progress && progress.nextTopic !== "done" ? "cover" : "subjects")}
          onPick={() => setScreen("subjects")}
          onSample={() => { setSample(true); setScreen("cover"); }}
          onQuick={() => { setSample(true); setQuick(true); setRunKey((k) => k + 1); setScreen("viva"); }}
        />
      )}
      {screen === "subjects" && profile && <Subjects profile={profile} onPick={(sub) => { setSubject(sub); setScreen("picker"); }} />}
      {screen === "picker" && profile && <ChapterPicker profile={profile} subject={subject} onBack={() => setScreen("subjects")} onOpen={(id) => { void getChapter(id).then((c) => { if (c) { setChapter(c); setScreen("cover"); } }); }} />}
      {screen === "cover" && profile && (
        <Cover
          chapter={shown}
          profile={profile}
          startTopic={startTopic}
          perSession={live ? shown.topics.length : PER_SESSION}
          live={live}
          muted={store.muted}
          confirmEnabled={store.confirmEnabled}
          onToggleMute={() => update({ ...store, muted: !store.muted })}
          onToggleConfirm={() => update({ ...store, confirmEnabled: !store.confirmEnabled })}
          onBegin={() => { setRunKey((k) => k + 1); setScreen("viva"); }}
        />
      )}
      {screen === "viva" && opts && (
        <Viva key={runKey} opts={opts} chapter={shown} onFinished={onFinished} onExit={goHome} setMeter={setMeter} />
      )}
    </div>
  );
}
