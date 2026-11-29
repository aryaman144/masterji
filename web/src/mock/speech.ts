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

function pickVoice(): SpeechSynthesisVoice | null {
  if (cachedVoice) return cachedVoice;
  const voices = window.speechSynthesis?.getVoices() ?? [];
  const prefs = [
    (v: SpeechSynthesisVoice) => /google/i.test(v.name) && v.lang === "hi-IN",
    (v: SpeechSynthesisVoice) => /lekha|kiyara|veena|neerja|swara/i.test(v.name),
    (v: SpeechSynthesisVoice) => v.lang === "hi-IN",
    (v: SpeechSynthesisVoice) => v.lang === "en-IN" && /female|veena|neerja|heera/i.test(v.name),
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
}

export function speak(text: string, opts: { muted?: boolean } = {}): { done: Promise<void>; cancel: () => void } {
  const synth = window.speechSynthesis;
  if (!synth || opts.muted) {
    // Approximate reading time so the flow still paces naturally.
    let timer = 0;
    const done = new Promise<void>((res) => {
      timer = window.setTimeout(res, Math.min(6000, 600 + text.length * 45));
    });
    return { done, cancel: () => clearTimeout(timer) };
  }
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const v = pickVoice();
  if (v) {
    u.voice = v;
    u.lang = v.lang;
  }
  u.rate = 1.0;
  u.pitch = 1.05;
  let resolve!: () => void;
  const done = new Promise<void>((res) => (resolve = res));
  u.onend = () => resolve();
  u.onerror = () => resolve();
  // Chrome sometimes never fires onend for long text; guard with a timeout.
  const guard = window.setTimeout(resolve, 2500 + text.length * 90);
  done.finally(() => clearTimeout(guard));
  synth.speak(u);
  return {
    done,
    cancel: () => {
      synth.cancel();
      resolve();
    },
  };
}
