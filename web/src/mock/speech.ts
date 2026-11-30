// Browser speech for the mock: Chrome's speech recognition, a mic level meter and speechSynthesis.
// The real build replaces this with Aryaman's Pipecat pipeline (Sarvam STT/TTS) behind the same hook.

export type TalkLanguage = "hinglish" | "hindi" | "english";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyRec = any;

export function speechSupported(): boolean {
  return typeof window !== "undefined" && ("webkitSpeechRecognition" in window || "SpeechRecognition" in window);
}

export function recognitionLang(t: TalkLanguage): string {
  // Hindi and Hinglish listen in hi-IN, which writes Hindi in Devanagari (closest to Sarvam codemix);
  // English listens in en-IN.
  return t === "english" ? "en-IN" : "hi-IN";
}

export class Recognizer {
  private rec: AnyRec = null;
  private wanted = false;
  finals = "";
  interim = "";
  onText: (text: string, isFinal: boolean) => void = () => {};
  onError: (code: string) => void = () => {};

  constructor(private lang: string) {}

  start() {
    const Ctor = (window as AnyRec).SpeechRecognition || (window as AnyRec).webkitSpeechRecognition;
    if (!Ctor) {
      this.onError("unsupported");
      return;
    }
    this.finals = "";
    this.interim = "";
    this.wanted = true;
    this.spawn(Ctor);
  }

  private spawn(Ctor: AnyRec) {
    const rec = new Ctor();
    rec.lang = this.lang;
    rec.continuous = true;
    rec.interimResults = true;
    rec.onresult = (e: AnyRec) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) this.finals = (this.finals + " " + r[0].transcript).trim();
        else interim += r[0].transcript;
      }
      this.interim = interim.trim();
      this.onText(this.text, interim === "");
    };
    rec.onerror = (e: AnyRec) => {
      if (e.error === "no-speech" || e.error === "aborted") return;
      this.onError(e.error || "error");
    };
    rec.onend = () => {
      // Chrome ends recognition after a pause; restart while the turn is still open.
      if (this.wanted) {
        try {
          this.spawn(Ctor);
        } catch {
          /* ignore */
        }
      }
    };
    this.rec = rec;
    try {
      rec.start();
    } catch {
      /* already started */
    }
  }

  get text() {
    return (this.finals + " " + this.interim).trim();
  }

  stop() {
    this.wanted = false;
    try {
      this.rec?.stop();
    } catch {
      /* ignore */
    }
  }
}

export class MicMeter {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private analyser: AnalyserNode | null = null;
  private raf = 0;
  level = 0;
  onLevel: (l: number) => void = () => {};

  async open(): Promise<boolean> {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      this.ctx = new AudioContext();
      const src = this.ctx.createMediaStreamSource(this.stream);
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 512;
      src.connect(this.analyser);
      return true;
    } catch {
      return false;
    }
  }

  run() {
    if (!this.analyser) return;
    const buf = new Uint8Array(this.analyser.fftSize);
    const tick = () => {
      this.analyser!.getByteTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) {
        const x = (v - 128) / 128;
        sum += x * x;
      }
      const rms = Math.sqrt(sum / buf.length);
      this.level = Math.min(1, rms * 6);
      this.onLevel(this.level);
      this.raf = requestAnimationFrame(tick);
    };
    cancelAnimationFrame(this.raf);
    tick();
  }

  pause() {
    cancelAnimationFrame(this.raf);
    this.level = 0;
    this.onLevel(0);
  }

  close() {
    this.pause();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close();
  }
}

let cachedVoice: SpeechSynthesisVoice | null = null;
let manifest: Record<string, string> = {};

function pickVoice(): SpeechSynthesisVoice | null {
  if (cachedVoice) return cachedVoice;
  const voices = window.speechSynthesis?.getVoices() ?? [];
  // Local (offline) voices first: Chrome's online "Google" voices can wedge the speech queue.
  const prefs = [
    (v: SpeechSynthesisVoice) => v.name === "Lekha",
    (v: SpeechSynthesisVoice) => v.lang === "hi-IN" && v.localService,
    (v: SpeechSynthesisVoice) => v.lang === "hi-IN",
    (v: SpeechSynthesisVoice) => v.lang === "en-IN",
  ];
  for (const p of prefs) {
    const v = voices.find(p);
    if (v) return (cachedVoice = v);
  }
  return voices[0] ?? null;
}

export function warmVoices() {
  window.speechSynthesis?.getVoices();
  window.speechSynthesis?.addEventListener?.("voiceschanged", () => {
    cachedVoice = null;
    pickVoice();
  });
  fetch("/audio/manifest.json")
    .then((r) => (r.ok ? r.json() : {}))
    .then((m) => (manifest = m))
    .catch(() => {});
}

function readingTime(text: string) {
  return Math.min(9000, 700 + text.length * 55);
}

type Handle = { done: Promise<void>; cancel: () => void };

function silent(text: string): Handle {
  let timer = 0;
  let resolve!: () => void;
  const done = new Promise<void>((res) => {
    resolve = res;
    timer = window.setTimeout(res, readingTime(text));
  });
  return { done, cancel: () => { clearTimeout(timer); resolve(); } };
}

// Fixed lines play from pre-rendered audio (public/audio, made by scripts/render-voice.ts).
// Anything else falls back to speechSynthesis, with a guard for Chrome's stuck queue.
export function speak(text: string, opts: { muted?: boolean } = {}): Handle {
  if (opts.muted) return silent(text);
  const file = manifest[text];
  if (file) {
    const audio = new Audio(`/audio/${file}`);
    let resolve!: () => void;
    const done = new Promise<void>((res) => (resolve = res));
    audio.onended = () => resolve();
    audio.onerror = () => resolve();
    audio.play().catch(() => {
      // autoplay blocked or decode error: keep the pacing
      window.setTimeout(resolve, readingTime(text));
    });
    return { done, cancel: () => { audio.pause(); resolve(); } };
  }
  const synth = window.speechSynthesis;
  if (!synth) return silent(text);
  const u = new SpeechSynthesisUtterance(text);
  const v = pickVoice();
  if (v) {
    u.voice = v;
    u.lang = v.lang;
  }
  let resolve!: () => void;
  const done = new Promise<void>((res) => (resolve = res));
  let started = false;
  u.onstart = () => (started = true);
  u.onend = () => resolve();
  u.onerror = () => resolve();
  // If speech never starts (wedged engine), give up quietly and keep the pacing.
  const stuck = window.setTimeout(() => {
    if (!started) {
      synth.cancel();
      window.setTimeout(resolve, readingTime(text));
    }
  }, 1500);
  const guard = window.setTimeout(resolve, 2500 + text.length * 90);
  done.finally(() => { clearTimeout(stuck); clearTimeout(guard); });
  synth.speak(u);
  return { done, cancel: () => { synth.cancel(); resolve(); } };
}
