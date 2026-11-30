// Examiner audio: 24 kHz s16le ring buffer with a jitter buffer. Owner: Aryaman.
// Starts after 240 ms is buffered; after an underrun the target rises to 320 ms.
// Audio from an older generation_id (before a tap_interrupt) is dropped.
class Playback extends AudioWorkletProcessor {
  constructor() {
    super();
    this.gen = 0;
    this.jitter = Math.round(0.24 * sampleRate);
    this.reset();
    this.port.onmessage = (e) => {
      const m = e.data;
      if (m.type === "push") {
        if (m.gen < this.gen) return;
        if (m.gen > this.gen) {
          this.reset();
          this.gen = m.gen;
        }
        const i16 = new Int16Array(m.pcm);
        const f = new Float32Array(i16.length);
        for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 0x8000;
        this.q.push(f);
        this.buffered += f.length;
      } else if (m.type === "end") {
        if (m.gen === this.gen) this.ended = true;
      } else if (m.type === "flush") {
        this.reset();
        this.gen = m.gen;
      }
    };
  }
  reset() {
    this.q = [];
    this.off = 0;
    this.buffered = 0;
    this.playing = false;
    this.ended = false;
  }
  process(_inputs, outputs) {
    const out = outputs[0][0];
    if (!this.playing && this.buffered > 0 && (this.buffered >= this.jitter || this.ended)) {
      this.playing = true;
      this.port.postMessage({ type: "started", gen: this.gen });
    }
    let i = 0;
    while (this.playing && i < out.length && this.q.length) {
      const head = this.q[0];
      const n = Math.min(out.length - i, head.length - this.off);
      out.set(head.subarray(this.off, this.off + n), i);
      i += n;
      this.off += n;
      this.buffered -= n;
      if (this.off === head.length) {
        this.q.shift();
        this.off = 0;
      }
    }
    if (this.playing && this.q.length === 0) {
      this.playing = false;
      if (this.ended) {
        this.ended = false;
        this.port.postMessage({ type: "drained", gen: this.gen });
      } else {
        this.jitter = Math.round(0.32 * sampleRate);
        this.port.postMessage({ type: "underrun", gen: this.gen });
      }
    }
    for (; i < out.length; i++) out[i] = 0;
    return true;
  }
}
registerProcessor("masterji-playback", Playback);
