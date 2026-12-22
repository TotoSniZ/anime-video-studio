// The microphone: cuts the sound into sentences and sends them to the recognition of this computer.
import { app, post } from "./core.js";

const RATE = 16000;

function wav(parts) {
  const length = parts.reduce((sum, part) => sum + part.length, 0);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const text = (at, value) => [...value].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + length * 2, true); text(8, "WAVEfmt "); view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); view.setUint16(22, 1, true); view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, "data"); view.setUint32(40, length * 2, true);
  let at = 44;
  for (const part of parts) for (const value of part) { view.setInt16(at, Math.max(-1, Math.min(1, value)) * 32767, true); at += 2; }
  return new Blob([view], { type: "audio/wav" });
}

/**
 * onstart(): somebody begins to speak. onsentence({ text, command, film, delay_ms }): what was said.
 * playing(): true while the film plays; then only commands are listened to.
 */
export class Microphone {
  constructor({ onstart = () => {}, onsentence, playing = () => false, once = false }) {
    Object.assign(this, { onstart, onsentence, playing, once, before: [], parts: null, floor: 0.004, loud: 0, silent: 0 });
  }

  async open() {
    if (!await post("/api/speech/prepare")) throw new Error("dictation");
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.context = new AudioContext({ sampleRate: RATE });
    await this.context.audioWorklet.addModule("/web/mic-worklet.js");
    const tap = new AudioWorkletNode(this.context, "tap");
    tap.port.onmessage = ({ data }) => this.hear(data);
    this.context.createMediaStreamSource(this.stream).connect(tap);
  }

  close() {
    this.stream?.getTracks().forEach((track) => track.stop());
    this.context?.close();
    this.stream = this.context = null;
  }

  hear(block) {
    const level = Math.sqrt(block.reduce((sum, value) => sum + value * value, 0) / block.length);
    const step = (block.length / RATE) * 1000;
    const limit = Math.max(this.playing() ? 0.02 : 0.01, this.floor * 3.5);
    if (!this.parts) {
      this.floor = this.floor * 0.995 + Math.min(level, 0.05) * 0.005;
      this.before.push(block);
      if (this.before.length > 45) this.before.shift();
      this.loud = level > limit ? this.loud + step : 0;
      if (this.loud > 60) { this.parts = [...this.before]; this.length = 0; this.silent = 0; this.onstart(); }
      return;
    }
    this.parts.push(block);
    this.length += step;
    this.silent = level > limit * 0.7 ? 0 : this.silent + step;
    // Short words are commands: answer quickly. Longer sentences may contain a pause.
    if (this.silent > (this.length < 1500 ? 350 : 800) || this.length > 20000) this.finish();
  }

  async finish() {
    const parts = this.parts, ended = performance.now() - this.silent;
    this.parts = null;
    this.loud = 0;
    this.before = [];
    if (this.length - this.silent < 120) return;
    if (this.once) this.close();
    const project = app.data?.project?.id ?? "";
    const query = new URLSearchParams({ language: app.language, project, playing: this.playing() ? "1" : "" });
    const response = await fetch(`/api/speech?${query}`, { method: "POST", body: wav(parts) }).catch(() => null);
    if (!response?.ok) return;
    const result = await response.json();
    this.onsentence({ ...result, delay_ms: Math.round(performance.now() - ended) });
  }
}
