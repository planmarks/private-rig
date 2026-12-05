// Runs inside the browser's sound engine: turns the microphone into 16,000 samples a second, 16-bit, the way Whisper
// wants it, and hands them over a quarter of a second at a time with how loud it was.
class Mic16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;  // eslint-disable-line no-undef -- given by the sound engine
    this.acc = 0; this.sum = 0; this.cnt = 0;
    this.buf = new Int16Array(4000); this.n = 0; this.peak = 0;
    this.port.onmessage = (e) => { if (e.data === "flush") { if (this.n) this.send(); this.port.postMessage({ pcm: new ArrayBuffer(0), level: 0, done: true }); } };
  }

  send() {
    const out = this.buf.slice(0, this.n);
    this.port.postMessage({ pcm: out.buffer, level: this.peak }, [out.buffer]);
    this.n = 0; this.peak = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {  // average the samples that make up each new one: a simple low-pass and resample
      this.sum += ch[i]; this.cnt++; this.acc++;
      if (this.acc >= this.ratio) {
        this.acc -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.sum / this.cnt));
        this.sum = 0; this.cnt = 0;
        this.peak = Math.max(this.peak, Math.abs(v));
        this.buf[this.n++] = v < 0 ? v * 32768 : v * 32767;
        if (this.n === this.buf.length) this.send();
      }
    }
    return true;
  }
}
registerProcessor("mic16k", Mic16k);
