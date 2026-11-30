// Scripted mock of the viva engine. Same turn rules as Aryaman's engine (tap start/finish, 3 s silence
// after speech, 90 s cap, 6 s nudge, control words as whole short turns, repairs never become gaps),
// topic-by-topic per the PRD. Questions and verdicts are pre-written for Life Processes.

import type { Chapter, Idea, L, Topic } from "../content/lifeProcesses";
import { SAMPLE_ANSWERS } from "../content/lifeProcesses";
import { LINES } from "./lines";
import { MicMeter, Recognizer, recognitionLang, speak, speechSupported, type TalkLanguage } from "./speech";

export type Floor = "examiner_thinking" | "examiner_speaking" | "student_ready" | "student_listening" | "done";
export type IdeaState = "not_assessed" | "explained_alone" | "after_hint" | "not_shown";
export type Phase = "intro" | "topic" | "reteach" | "check" | "report";

export interface Line {
  id: string;
  role: "student" | "examiner";
  text: string;
  kind?: string;
  topicId: string;
  final: boolean;
}

export interface IdeaResult {
  topicId: string;
  idea: Idea;
  state: IdeaState;
  quote: string;
}

export interface ConfirmAsk {
  heard: string;
  term: string;
  wrong: string;
}

export interface VivaState {
  phase: Phase;
  floor: Floor;
  topicIndex: number; // index into session topics
  topics: Topic[];
  lines: Line[];
  ideas: Record<string, IdeaResult>; // by idea id
  question: string;
  turnSecondsLeft: number;
  sessionSeconds: number;
  level: number;
  micDenied: boolean;
  speechUnsupported: boolean;
  confirm: ConfirmAsk | null;
  notice: string; // short status text under the mic
  reteach: { topic: Topic; idea: Idea } | null;
  gapFixed: boolean | null;
  sample: boolean;
}

export interface EngineOptions {
  chapter: Chapter;
  startTopic: string; // e.g. "5.3"
  topicsPerSession: number;
  name: string;
  talk: TalkLanguage;
  sample: boolean;
  confirmEnabled: boolean;
  muted: boolean;
  quick?: boolean; // 30-second test: one section, one follow-up, faster pacing, short re-teach
}

const TURN_CAP = 90;
const SILENCE_MS = 3000;
const MIDTHOUGHT_EXTRA_MS = 2500;
const NUDGE_MS = 6000;
const MAX_FOLLOWUPS = 2;
const TRAILING = /(\b(aur|lekin|kyunki|toh|to|ki|ke|ka|ko|se|and|because|so|but|the|of|jo|ya)|(और|लेकिन|क्योंकि|तो|कि|के|का|को|से|जो|या))\s*$/i;
const CONTROL: Record<string, "repeat" | "wait" | "skip"> = {
  dobara: "repeat", "phir se": "repeat", repeat: "repeat", "say again": "repeat",
  ruko: "wait", rukiye: "wait", wait: "wait", "ek minute": "wait",
  "baad mein": "skip", skip: "skip", "next": "skip",
  "दोबारा": "repeat", "फिर से": "repeat", "रुको": "wait", "रुकिए": "wait", "एक मिनट": "wait", "बाद में": "skip",
};
const DONT_KNOW = /(pata nahi|nahi pata|maloom nahi|yaad nahi|i don'?t know|no idea|पता नहीं|नहीं पता|याद नहीं)/i;

function norm(s: string) {
  return s.toLowerCase().replace(/[.,!?।"“”']/g, " ").replace(/\s+/g, " ").trim();
}



function quoteAround(text: string, kw: string): string {
  // The few words around the keyword, so each idea quotes its own evidence.
  const words = text.split(/\s+/).filter(Boolean);
  const k = norm(kw).split(" ")[0];
  let i = words.findIndex((w) => norm(w).includes(k));
  if (i < 0) i = 0;
  const from = Math.max(0, i - 3);
  const to = Math.min(words.length, i + Math.max(4, norm(kw).split(" ").length + 3));
  const q = words.slice(from, to).join(" ").replace(/[,।.]+$/, "");
  return (from > 0 ? "…" : "") + q + (to < words.length ? "…" : "");
}

export function firstSentence(t: string): string {
  const m = t.match(/^.*?[.।](\s|$)/);
  return (m ? m[0] : t).trim();
}

type Listener = (s: VivaState) => void;

export class MockViva {
  s: VivaState;
  private o: EngineOptions;
  private listeners = new Set<Listener>();
  private rec: Recognizer | null = null;
  private meter = new MicMeter();
  private meterOpen = false;
  private sessionTimer = 0;
  private turnTimer = 0;
  private silenceTimer = 0;
  private nudgeTimer = 0;
  private nudged = false;
  private extended = false;
  private lastSpeechAt = 0;
  private heardSpeech = false;
  private speaking: { cancel: () => void } | null = null;
  private followupsUsed = 0;
  private cueGiven = false;
  private topicTurn = 0; // student turns within the current topic
  private hintActive = false; // last examiner line was a cue or follow-up
  private sampleIdx: Record<string, number> = {};
  private lineSeq = 0;
  private lastExaminerLine = "";
  private destroyed = false;

  constructor(o: EngineOptions) {
    this.o = o;
    const start = Math.max(0, o.chapter.topics.findIndex((t) => t.id === o.startTopic));
    const topics = o.chapter.topics.slice(start, start + o.topicsPerSession);
    const ideas: Record<string, IdeaResult> = {};
    topics.forEach((t) => t.ideas.forEach((i) => (ideas[i.id] = { topicId: t.id, idea: i, state: "not_assessed", quote: "" })));
    this.s = {
      phase: "intro", floor: "examiner_thinking", topicIndex: 0, topics, lines: [], ideas, question: "",
      turnSecondsLeft: TURN_CAP, sessionSeconds: 0, level: 0, micDenied: false,
      speechUnsupported: !o.sample && !speechSupported(), confirm: null, notice: "", reteach: null, gapFixed: null, sample: o.sample,
    };
  }

  subscribe(fn: Listener) {
    this.listeners.add(fn);
    fn(this.s);
    return () => this.listeners.delete(fn);
  }

  private set(p: Partial<VivaState>) {
    if (this.destroyed) return;
    this.s = { ...this.s, ...p };
    this.listeners.forEach((l) => l(this.s));
  }

  private t(l: L): string {
    return this.o.talk === "english" ? l.en : l.hi;
  }

  private get maxFollowups() {
    return this.o.quick ? 1 : MAX_FOLLOWUPS;
  }

  get topic(): Topic {
    return this.s.topics[this.s.topicIndex];
  }

  // ---------- lifecycle ----------
  async begin() {
    this.sessionTimer = window.setInterval(() => this.set({ sessionSeconds: this.s.sessionSeconds + 1 }), 1000);
    if (!this.o.sample && !this.s.speechUnsupported) {
      this.meterOpen = await this.meter.open();
      if (!this.meterOpen) this.set({ micDenied: true });
      this.meter.onLevel = (l) => this.set({ level: l });
    }
    await this.say(this.t(LINES.greet(this.o.name)), "greeting", false, this.t(LINES.greet("")));
    this.openTopic();
  }

  destroy() {
    this.destroyed = true;
    clearInterval(this.sessionTimer);
    this.clearTurnTimers();
    this.rec?.stop();
    this.speaking?.cancel();
    this.meter.close();
  }

  // ---------- examiner ----------
  private addLine(role: Line["role"], text: string, kind = "", final = true): string {
    const id = `${role[0]}${++this.lineSeq}`;
    this.set({ lines: [...this.s.lines, { id, role, text, kind, topicId: this.topic?.id ?? "", final }] });
    return id;
  }

  private updateLine(id: string, text: string, final: boolean) {
    this.set({ lines: this.s.lines.map((l) => (l.id === id ? { ...l, text, final } : l)) });
  }

  private async think(ms = 900) {
    if (this.o.quick) ms = Math.round(ms * 0.35);
    this.set({ floor: "examiner_thinking", notice: "Masterji is thinking…" });
    await new Promise((r) => setTimeout(r, ms));
  }

  private async say(text: string, kind: string, asQuestion = false, audioText = text) {
    if (this.destroyed) return;
    this.lastExaminerLine = text;
    this.addLine("examiner", text, kind);
    if (asQuestion) this.set({ question: text });
    this.set({ floor: "examiner_speaking", notice: "Masterji is speaking · tap to interrupt" });
    const h = speak(audioText, { muted: this.o.muted });
    this.speaking = h;
    await h.done;
    this.speaking = null;
  }

  private ready(notice = "Tap the mic and explain") {
    if (this.destroyed) return;
    this.set({ floor: "student_ready", notice, turnSecondsLeft: TURN_CAP });
    if (this.o.sample) window.setTimeout(() => this.tapStart(), this.o.quick ? 250 : 700);
  }

  // ---------- topic flow ----------
  private async openTopic() {
    this.followupsUsed = 0;
    this.cueGiven = false;
    this.topicTurn = 0;
    this.hintActive = false;
    this.set({ phase: "topic" });
    await this.think(700);
    await this.say(this.t(this.topic.opening), "explain", true);
    this.ready();
  }

  private topicIdeas(t = this.topic) {
    return t.ideas.map((i) => this.s.ideas[i.id]);
  }

  private async nextStep() {
    const open = this.topicIdeas().filter((r) => r.state === "not_assessed" || r.state === "not_shown");
    if (open.length === 0 || this.followupsUsed >= this.maxFollowups) {
      // close the topic: anything not shown is a gap
      const ideas = { ...this.s.ideas };
      this.topicIdeas().forEach((r) => {
        if (r.state === "not_assessed") ideas[r.idea.id] = { ...r, state: "not_shown" };
      });
      this.set({ ideas });
      await this.think(500);
      const last = this.s.topicIndex === this.s.topics.length - 1;
      await this.say(this.t(last ? LINES.allDone : this.topic.closing), "closing");
      if (!last) {
        this.set({ topicIndex: this.s.topicIndex + 1 });
        this.openTopic();
      } else {
        this.startReteach();
      }
      return;
    }
    const target = [...open].sort((a, b) => b.idea.weight - a.idea.weight)[0];
    this.followupsUsed++;
    this.hintActive = true;
    await this.think();
    await this.say(this.t(target.idea.followup), "followup", true);
    this.ready();
  }

  // ---------- student turn ----------
  tapStart() {
    if (this.s.floor === "examiner_speaking") {
      this.speaking?.cancel();
      this.addLine("examiner", "(you stopped Masterji here)", "interrupted");
    }
    if (this.s.floor !== "student_ready" && this.s.floor !== "examiner_speaking") return;
    if (this.s.micDenied || this.s.speechUnsupported) {
      this.set({ notice: "Mic not available · type your answer below" });
      return;
    }
    this.heardSpeech = false;
    this.nudged = false;
    this.extended = false;
    const lineId = this.addLine("student", "", "answer", false);
    this.set({ floor: "student_listening", notice: "Listening… tap when you are done", turnSecondsLeft: TURN_CAP });
    this.turnTimer = window.setInterval(() => {
      const left = this.s.turnSecondsLeft - 1;
      this.set({ turnSecondsLeft: left });
      if (left <= 0) this.tapFinish();
    }, 1000);
    this.nudgeTimer = window.setTimeout(() => this.nudge(), NUDGE_MS);

    if (this.o.sample) {
      this.playSample(lineId);
      return;
    }
    this.meter.run();
    this.rec = new Recognizer(recognitionLang(this.o.talk));
    this.rec.onText = (text) => {
      if (text) {
        this.heardSpeech = true;
        this.lastSpeechAt = Date.now();
        clearTimeout(this.nudgeTimer);
        this.armSilence();
      }
      this.updateLine(lineId, text, false);
    };
    this.rec.onError = (code) => {
      if (code === "not-allowed" || code === "service-not-allowed") {
        this.set({ micDenied: true });
        this.endTurn(lineId, "");
      }
    };
    this.rec.start();
    (this as unknown as { _line: string })._line = lineId;
  }

  private playSample(lineId: string) {
    const key = this.s.phase === "check" ? `check:${this.s.reteach?.topic.id}` : this.topic.id;
    const list = SAMPLE_ANSWERS[key] ?? ["पता नहीं।"];
    const idx = this.sampleIdx[key] ?? 0;
    this.sampleIdx[key] = idx + 1;
    const full = list[Math.min(idx, list.length - 1)];
    const words = full.split(" ");
    let i = 0;
    clearTimeout(this.nudgeTimer);
    const step = window.setInterval(() => {
      i++;
      this.set({ level: 0.3 + Math.random() * 0.6 });
      this.updateLine(lineId, words.slice(0, i).join(" "), false);
      if (i >= words.length) {
        clearInterval(step);
        this.set({ level: 0 });
        window.setTimeout(() => this.endTurn(lineId, full), this.o.quick ? 250 : 700);
      }
    }, this.o.quick ? 110 : 230);
  }

  private armSilence() {
    clearTimeout(this.silenceTimer);
    this.silenceTimer = window.setTimeout(() => {
      const text = this.rec?.text ?? "";
      if (!this.extended && TRAILING.test(text)) {
        this.extended = true;
        this.silenceTimer = window.setTimeout(() => this.tapFinish(), MIDTHOUGHT_EXTRA_MS);
        return;
      }
      this.tapFinish();
    }, SILENCE_MS);
  }

  private async nudge() {
    if (this.s.floor !== "student_listening" || this.heardSpeech) return;
    if (this.nudged) {
      const id = (this as unknown as { _line: string })._line;
      this.endTurn(id, "");
      return;
    }
    this.nudged = true;
    this.set({ notice: this.t(LINES.nudge) });
    const h = speak(this.t(LINES.nudge), { muted: this.o.muted });
    await h.done;
    this.nudgeTimer = window.setTimeout(() => this.nudge(), NUDGE_MS);
  }

  tapFinish() {
    if (this.s.floor !== "student_listening") return;
    if (this.o.sample) return; // sample turns end themselves
    const id = (this as unknown as { _line: string })._line;
    // 150 ms settle, like the real engine
    window.setTimeout(() => this.endTurn(id, this.rec?.text ?? ""), 150);
  }

  private clearTurnTimers() {
    clearInterval(this.turnTimer);
    clearTimeout(this.silenceTimer);
    clearTimeout(this.nudgeTimer);
  }

  private endTurn(lineId: string, text: string) {
    if (this.s.floor !== "student_listening") return;
    this.clearTurnTimers();
    this.rec?.stop();
    this.meter.pause();
    this.updateLine(lineId, text, true);
    this.handleAnswer(text.trim(), lineId);
  }

  textAnswer(text: string) {
    if (!text.trim()) return;
    if (this.s.floor === "examiner_speaking") this.speaking?.cancel();
    const id = this.addLine("student", text.trim(), "typed", true);
    this.handleAnswer(text.trim(), id);
  }

  finishNow() {
    this.set({ phase: "report", floor: "done" });
  }

  interrupt() {
    if (this.s.floor === "examiner_speaking") {
      this.speaking?.cancel();
    }
  }

  // ---------- judging (scripted) ----------
  private async handleAnswer(text: string, lineId: string) {
    const n = norm(text);
    // empty turn: repair, never a gap
    if (!n) {
      await this.think(400);
      await this.say(this.t(LINES.empty), "repair");
      this.ready();
      return;
    }
    // control words: only as the whole short turn
    if (n.split(" ").length <= 3 && CONTROL[n]) {
      const c = CONTROL[n];
      if (c === "repeat") {
        await this.say(this.lastExaminerLine.startsWith("(") ? this.s.question : this.s.question || this.lastExaminerLine, "repeat");
        this.ready();
      } else if (c === "wait") {
        this.set({ floor: "student_ready", notice: "Paused · tap the mic when you are ready" });
      } else {
        if (this.s.phase === "check") return this.finishCheck(false);
        this.followupsUsed = this.maxFollowups;
        this.nextStep();
      }
      return;
    }
    // misheard key term (behind a switch until the real engine's confirm step ships)
    if (this.o.confirmEnabled && /(\bprivate\b|प्राइवेट)/i.test(text) && this.topic?.id === "5.3" && this.s.phase === "topic") {
      this.set({ floor: "examiner_thinking", confirm: { heard: text, term: "pyruvate", wrong: /प्राइवेट/.test(text) ? "प्राइवेट" : "private" }, notice: "Check one word" });
      (this as unknown as { _pending: { text: string; lineId: string } })._pending = { text, lineId };
      return;
    }
    if (this.s.phase === "check") return this.judgeCheck(n);
    return this.judgeTopic(text, n);
  }

  confirmWord(yes: boolean) {
    const p = (this as unknown as { _pending: { text: string; lineId: string } })._pending;
    this.set({ confirm: null });
    if (!p) return;
    if (yes) {
      const fixed = p.text.replace(/\bprivate\b|प्राइवेट/gi, "pyruvate");
      this.updateLine(p.lineId, fixed, true);
      this.judgeTopic(fixed, norm(fixed));
    } else {
      this.ready("Say it again · tap the mic");
    }
  }

  private async judgeTopic(text: string, n: string) {
    this.topicTurn++;
    await this.think(this.o.sample ? 700 : 1000);
    const ideas = { ...this.s.ideas };
    let credited = 0;
    for (const r of this.topicIdeas()) {
      if (r.state === "explained_alone" || r.state === "after_hint") continue;
      const kw = r.idea.keywords.find((k) => n.includes(norm(k)));
      if (kw) {
        credited++;
        const state: IdeaState = this.topicTurn === 1 && !this.hintActive ? "explained_alone" : "after_hint";
        ideas[r.idea.id] = { ...r, state, quote: quoteAround(text, kw) };
      }
    }
    this.set({ ideas });
    if (credited === 0 && DONT_KNOW.test(text) && !this.cueGiven) {
      this.cueGiven = true;
      this.hintActive = true;
      await this.say(this.t(this.topic.starterCue), "cue", false);
      this.ready();
      return;
    }
    if (credited === 0 && n.split(" ").length < 3) {
      await this.say(this.t(LINES.more), "nudge");
      this.ready();
      return;
    }
    this.nextStep();
  }

  // ---------- re-teach and check ----------
  private async startReteach() {
    const gaps = Object.values(this.s.ideas).filter((r) => r.state === "not_shown");
    if (gaps.length === 0) {
      this.set({ reteach: null, gapFixed: null });
      await this.say(this.t(LINES.perfect(this.o.name)), "closing", false, this.t(LINES.perfect("")));
      return this.finish();
    }
    const top = [...gaps].sort((a, b) => b.idea.weight - a.idea.weight)[0];
    const topic = this.s.topics.find((t) => t.id === top.topicId)!;
    this.set({ phase: "reteach", reteach: { topic, idea: top.idea }, question: "" });
    await this.think(700);
    if (!this.o.quick) await this.say(this.t(LINES.revisit), "reteach");
    await this.say(this.o.quick ? firstSentence(this.t(topic.reteach.text)) : this.t(topic.reteach.text), "reteach");
    this.set({ phase: "check" });
    await this.say(this.t(topic.reteach.check), "check", true);
    this.ready("Tap the mic and answer the check question");
  }

  private async judgeCheck(n: string) {
    const t = this.s.reteach!.topic;
    const ok = t.reteach.checkKeywords.some((k) => n.includes(norm(k)));
    this.finishCheck(ok);
  }

  private async finishCheck(ok: boolean) {
    await this.think(700);
    if (ok && this.s.reteach) {
      const id = this.s.reteach.idea.id;
      const r = this.s.ideas[id];
      const said = [...this.s.lines].reverse().find((l) => l.role === "student" && l.text)?.text ?? "";
      this.set({ ideas: { ...this.s.ideas, [id]: { ...r, state: "after_hint", quote: r.quote || said } }, gapFixed: true });
      await this.say(this.t(LINES.fixed(this.o.name)), "closing", false, this.t(LINES.fixed("")));
    } else {
      this.set({ gapFixed: false });
      await this.say(this.t(LINES.later), "closing");
    }
    this.finish();
  }

  private finish() {
    clearInterval(this.sessionTimer);
    this.meter.close();
    this.set({ phase: "report", floor: "done", notice: "" });
  }
}
