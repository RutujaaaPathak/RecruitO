// Deliver mono PCM in small blocks without playing microphone audio to speakers.
class InterviewAudio extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(4096);
    this.offset = 0;
    this.port.onmessage = () => {
      this.port.postMessage(this.block.slice(0, this.offset));
      this.port.postMessage(null);
    };
  }
  process(inputs) {
    const samples = inputs[0]?.[0];
    if (samples) {
      for (const sample of samples) {
        this.block[this.offset++] = sample;
        if (this.offset === this.block.length) {
          this.port.postMessage(this.block);
          this.offset = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("interview-audio", InterviewAudio);
