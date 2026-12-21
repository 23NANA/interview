// The audio context resamples the microphone to 16 kHz. Send 128 ms of mono PCM per frame.
class VoicePcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(2048);
    this.offset = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (const value of channel) {
      const sample = Math.max(-1, Math.min(1, value));
      this.frame[this.offset++] = sample * (sample < 0 ? 32768 : 32767);
      if (this.offset === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer]);
        this.frame = new Int16Array(2048);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('voice-pcm', VoicePcmProcessor);
