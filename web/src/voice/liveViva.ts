// Live viva over the server's WebSocket, with the same public shape as MockViva so screens don't
// change (web/README.md). Owner: Aryaman. Mic -> 16 kHz PCM up; examiner PCM (24 kHz) down.
import type { Idea, Topic } from "../content/lifeProcesses";
import type { EngineOptions, Floor, IdeaResult, IdeaState, Line, Phase, VivaState } from "../mock/engine";
import type { ServerEvent } from "./events";
import { groupTopics } from "../viva/groupTopics";

// Worklets are plain files in web/public/voice/ (copied as is). Vite would inline them as data:
// URLs, which Safari rejects for audio worklets.
const captureUrl = "/voice/capture-worklet.js";
const playbackUrl = "/voice/playback-worklet.js";
const TURN_CAP = 90; // shown until the first state event gives the server's limit (#15)
const TALK = { hinglish: "hi", hindi: "hi", english: "en" } as const;
const STATE: Record<string, IdeaState> = {
  shown_unaided: "explained_alone", shown_after_prompt: "after_hint",
  not_shown_yet: "not_shown", not_assessed: "not_assessed",
};
const PHASE: Record<string, Phase> = {
  idle: "intro", warm_up: "intro", explain: "topic", followup: "topic", check: "check", done: "check",
};
const QUESTION_KINDS = new Set(["explain", "followup", "reteach"]); // the reteach line ends with the check question
const NOTICE: Record<string, string> = {
  chapter_not_ready: "This chapter isn't ready yet.",
  stt_unavailable: "Masterji can't hear right now. Type your answer.",
  session_moved: "This viva is open in another tab.",
};

export interface LiveOptions extends EngineOptions {
  chapterId: string;
  studentId: string;
}

export function topicFromUnit(id: string, number: string, title: string): Topic {
  const none = { hi: "", en: "" };
  const idea: Idea = { id, label: title, weight: 1, keywords: [], followup: none };
  return {
    id: number || id, title, opening: none, starterCue: none, ideas: [idea], closing: none,
    reteach: { text: none, highlights: [], check: none, checkKeywords: [] },
  };
}

type Listener = (s: VivaState) => void;

export class LiveViva {
  s: VivaState;
  private o: LiveOptions;
  private listeners = new Set<Listener>();
  private ws: WebSocket | null = null;
  private capCtx: AudioContext | null = null;
  private playCtx: AudioContext | null = null;
  private player: AudioWorkletNode | null = null;
  private mic: MediaStream | null = null;
  private lastGen = 0; // newest generation_id seen on an audio frame
  private meterTick = 0;
  private listening = false;
  private speaking = false;
  private started = false;
  private turnCap: number | null = TURN_CAP;
  private moved = false;
  private topicOf: number[] = []; // server section index -> topic index (#6) // N1: another tab took this viva over
  private tapFinishAt: number | null = null;
  private turnStartedAt = 0;
  private clock = 0;
  private seq = 0;

  constructor(o: LiveOptions) {
    this.o = o;
    this.s = {
      phase: "intro", floor: "examiner_thinking", topicIndex: 0, topics: [], lines: [], ideas: {},
      question: "", turnSecondsLeft: TURN_CAP, sessionSeconds: 0, level: 0, micDenied: false,
      speechUnsupported: typeof AudioWorkletNode === "undefined", confirm: null, notice: "",
      reteach: null, gapFixed: null, sample: false,
    };
  }

  subscribe(fn: Listener) {
    this.listeners.add(fn);
    fn(this.s);
    return () => this.listeners.delete(fn);
  }

  private set(p: Partial<VivaState>) {
    this.s = { ...this.s, ...p };
    this.listeners.forEach((f) => f(this.s));
  }

  private send(ev: object) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(ev));
  }

  private get sessionKey() {
    return `masterji.session.${this.o.studentId}.${this.o.chapterId}`;
  }

  async begin() {
    await this.openPlayback();
    this.connect(); // don't wait on the mic permission prompt: the greeting can play meanwhile
    void this.openMic();
    this.clock = window.setInterval(() => {
      const p: Partial<VivaState> = { sessionSeconds: this.s.sessionSeconds + 1 };
      if (this.listening && this.turnCap !== null) {
        p.turnSecondsLeft = Math.max(0, this.turnCap - Math.round((performance.now() - this.turnStartedAt) / 1000));
      }
      this.set(p);
    }, 1000);
  }

  private async openPlayback() {
    this.playCtx = new AudioContext({ sampleRate: 24000 });
    await this.playCtx.audioWorklet.addModule(playbackUrl);
    this.player = new AudioWorkletNode(this.playCtx, "masterji-playback");
    this.player.connect(this.playCtx.destination);
    this.player.port.onmessage = (e) => {
      const m = e.data as { type: string; gen: number };
      if (m.type === "started") {
        this.speaking = true;
        if (this.tapFinishAt !== null) {
          this.send({ type: "client_timing", generation_id: m.gen, ms: Math.round(performance.now() - this.tapFinishAt) });
          this.tapFinishAt = null;
        }
      } else if (m.type === "drained") {
        this.speaking = false;
        this.send({ type: "playback_done", generation_id: m.gen });
      }
    };
  }

  private async openMic() {
    try {
      this.mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      this.capCtx = new AudioContext({ sampleRate: 16000 });
      await this.capCtx.audioWorklet.addModule(captureUrl);
      const cap = new AudioWorkletNode(this.capCtx, "masterji-capture");
      cap.port.onmessage = (e) => {
        const buf = e.data as ArrayBuffer;
        const pcm = new Int16Array(buf);
        let sum = 0;
        for (let i = 0; i < pcm.length; i++) sum += (pcm[i] / 0x8000) ** 2;
        if (++this.meterTick % 5 === 0) this.set({ level: Math.min(1, Math.sqrt(sum / pcm.length) * 4) }); // 10 per second
        if (this.listening && this.ws?.readyState === WebSocket.OPEN) this.ws.send(buf);
      };
      this.capCtx.createMediaStreamSource(this.mic).connect(cap);
    } catch {
      this.set({ micDenied: true }); // the Viva screen switches to typing
    }
  }

  private connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const q = new URLSearchParams({
      chapter_id: this.o.chapterId, talk_language: TALK[this.o.talk], student_id: this.o.studentId,
    });
    try {
      const sid = sessionStorage.getItem(this.sessionKey);
      if (sid) q.set("session_id", sid); // D18 resume after a dropped connection
    } catch { /* private window */ }
    const ws = new WebSocket(`${proto}://${location.host}/api/voice/ws?${q}`);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => this.startWhenAudible();
    ws.onclose = () => { if (this.s.phase !== "report" && !this.moved) this.set({ notice: "Connection lost. Reload to continue." }); };
    ws.onmessage = (e) => {
      if (typeof e.data === "string") return this.onEvent(JSON.parse(e.data) as ServerEvent);
      const g = new DataView(e.data as ArrayBuffer).getUint32(0);
      this.lastGen = Math.max(this.lastGen, g);
      const pcm = (e.data as ArrayBuffer).slice(4);
      this.player?.port.postMessage({ type: "push", gen: g, pcm }, [pcm]);
    };
    this.ws = ws;
  }

  // Browsers keep audio suspended until a tap. If the Cover tap didn't unlock it, the first tap
  // on the viva screen does, and only then does the examiner greet (session_start).
  private startWhenAudible() {
    if (this.started || this.ws?.readyState !== WebSocket.OPEN) return;
    if (this.playCtx?.state !== "running") {
      this.set({ floor: "student_ready", notice: "Tap to start" });
      return;
    }
    this.started = true;
    this.set({ notice: "" });
    this.send({ type: "session_start" });
  }

  private onEvent(ev: ServerEvent) {
    switch (ev.type) {
      case "session_ready": {
        try { sessionStorage.setItem(this.sessionKey, ev.session_id); } catch { /* private window */ }
        const { topics, topicOf } = groupTopics(ev.ideas);
        this.topicOf = topicOf;
        const ideas: Record<string, IdeaResult> = {};
        for (const t of topics) for (const idea of t.ideas) ideas[idea.id] = { topicId: t.id, idea, state: "not_assessed", quote: "" };
        this.set({ topics, ideas });
        break;
      }
      case "state": {
        if (ev.listening && !this.listening) this.turnStartedAt = performance.now();
        this.listening = ev.listening;
        const floor = (ev.floor === "student_finalizing" ? "examiner_thinking" : ev.floor || this.s.floor) as Floor;
        const p: Partial<VivaState> = { floor, phase: this.s.phase === "reteach" && ev.phase === "check" ? "reteach" : PHASE[ev.phase] ?? this.s.phase };
        if (ev.section_index > 0) p.topicIndex = this.topicOf[ev.section_index - 1] ?? this.s.topicIndex;
        this.turnCap = ev.max_secs ?? null;
        if (!ev.listening || this.turnCap === null) p.turnSecondsLeft = this.turnCap ?? -1; // -1: no timer
        this.set(p);
        break;
      }
      case "caption":
        this.onCaption(ev);
        break;
      case "idea_status": {
        const r = this.s.ideas[ev.idea_id];
        if (!r) break;
        const state = STATE[ev.status] ?? r.state;
        const checking = this.s.reteach?.idea.id === ev.idea_id;
        this.set({
          ideas: { ...this.s.ideas, [ev.idea_id]: { ...r, state, quote: ev.quote } },
          gapFixed: checking ? state !== "not_shown" : this.s.gapFixed,
        });
        break;
      }
      case "interrupted":
        this.speaking = false; // audio was already flushed on the tap (interrupt())
        break;
      case "audio_end":
        this.player?.port.postMessage({ type: "end", gen: ev.generation_id });
        break;
      case "report_ready":
        try { sessionStorage.removeItem(this.sessionKey); } catch { /* private window */ }
        this.set({ phase: "report", floor: "done" });
        this.closeAudio();
        break;
      case "error":
        if (ev.code === "session_moved") this.moved = true;
        this.set({ notice: NOTICE[ev.code] ?? "Something went wrong. Reload to try again." });
        break;
    }
  }

  private onCaption(ev: Extract<ServerEvent, { type: "caption" }>) {
    const firstGap = Object.values(this.s.ideas).find((r) => r.state === "not_shown");
    const reteachTopic = ev.kind === "reteach" && firstGap ? this.s.topics.find((t) => t.id === firstGap.topicId) : undefined;
    const topic = reteachTopic ?? this.s.topics[this.s.topicIndex];
    const id = ev.turn_id || `x${this.seq++}`;
    const line: Line = { id, role: ev.role, text: ev.text, kind: ev.kind, topicId: topic?.id ?? "", final: ev.final };
    const lines = [...this.s.lines];
    const at = lines.findIndex((l) => l.id === id && l.role === ev.role);
    if (at >= 0) lines[at] = line;
    else lines.push(line);
    const p: Partial<VivaState> = { lines };
    if (ev.role === "examiner" && ev.final && QUESTION_KINDS.has(ev.kind)) p.question = ev.text;
    if (reteachTopic && ev.final) {
      // The Viva screen draws the re-teach panel from topic.reteach.text: the spoken line is it.
      const said = { hi: ev.text, en: ev.text };
      const topic = { ...reteachTopic, reteach: { ...reteachTopic.reteach, text: said } };
      p.reteach = { topic, idea: topic.ideas[0] };
      p.phase = "reteach";
    }
    this.set(p);
  }

  tapStart() {
    void this.playCtx?.resume().then(() => this.startWhenAudible());
    void this.capCtx?.resume();
    if (!this.started) return; // this tap only unlocked audio
    if (this.speaking) return this.interrupt();
    this.send({ type: "tap_start" });
  }

  tapFinish() {
    this.tapFinishAt = performance.now();
    this.send({ type: "tap_finish" });
  }

  finishNow() {
    // #6: stop Masterji mid-line, then end the viva; the server sends the closing and report_ready
    if (this.speaking) this.interrupt();
    this.send({ type: "finish_now" });
  }

  interrupt() {
    // Drop everything up to the newest generation heard; the server's next line comes with a
    // higher generation_id, which the playback worklet adopts.
    this.player?.port.postMessage({ type: "flush", gen: this.lastGen + 1 });
    this.speaking = false;
    this.send({ type: "tap_interrupt" });
  }

  textAnswer(text: string) {
    this.tapFinishAt = performance.now();
    this.send({ type: "text_answer", text });
  }

  confirmWord(_yes: boolean) {
    // D70: "check the word" is Task 12 (Stage 3); the live client never asks.
  }

  private closeAudio() {
    this.mic?.getTracks().forEach((t) => t.stop());
    void this.capCtx?.close();
    void this.playCtx?.close();
    this.mic = null;
    this.capCtx = null;
    this.playCtx = null;
  }

  destroy() {
    window.clearInterval(this.clock);
    this.ws?.close();
    this.ws = null;
    this.closeAudio();
    this.listeners.clear();
  }
}
