/**
 * pcm-worklet.js
 * Runs on Web Audio's dedicated real-time audio thread.
 * Downsamples browser hardware sampleRate (e.g. 48000 Hz or 44100 Hz) to 16000 Hz
 * using box-averaging (anti-aliasing low-pass filter) and emits exact 512-sample
 * (32 ms, 1024-byte) signed 16-bit little-endian PCM frames for Silero VAD + Whisper.
 */
class JarvisPCMWorklet extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this.targetRate = opts.targetRate || 16000;
    this.frameSamples = opts.frameSamples || 512; // 32 ms @ 16 kHz

    this.ratio = sampleRate / this.targetRate;
    this.outBuf = new Int16Array(this.frameSamples);
    this.outIdx = 0;

    // Fractional accumulator for non-integer ratios (e.g. 44100 / 16000 = 2.75625)
    this.accSum = 0.0;
    this.accCount = 0.0;
    this.nextBoundary = this.ratio;
    this.muted = false;

    this.port.onmessage = (ev) => {
      if (ev.data && typeof ev.data.muted === "boolean") {
        this.muted = ev.data.muted;
      }
    };
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || this.muted) {
      return true;
    }

    const ch = input[0];
    for (let i = 0; i < ch.length; i++) {
      this.accSum += ch[i];
      this.accCount += 1.0;

      if (this.accCount >= this.nextBoundary) {
        const avg = this.accSum / this.accCount;
        const clamped = avg > 1.0 ? 1.0 : avg < -1.0 ? -1.0 : avg;
        this.outBuf[this.outIdx++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;

        this.accSum = 0.0;
        this.nextBoundary = this.ratio - (this.accCount - this.nextBoundary);
        if (this.nextBoundary <= 0.5) {
          this.nextBoundary = this.ratio;
        }
        this.accCount = 0.0;

        if (this.outIdx >= this.frameSamples) {
          const sendArr = this.outBuf;
          this.port.postMessage(sendArr.buffer, [sendArr.buffer]);
          this.outBuf = new Int16Array(this.frameSamples);
          this.outIdx = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("jarvis-pcm-worklet", JarvisPCMWorklet);
