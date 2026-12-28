/** Microphone in (16 kHz PCM for the server), speech out, and optional browser speech-to-text. */

export const WORKLET = `
class PgCapture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("pg-capture", PgCapture);
`;

/** stop() was called while the microphone was still opening. */
export class MicStopped extends Error {
  name = "MicStopped";
}

export class Mic {
  private ctx?: AudioContext;
  private stream?: MediaStream;
  private node?: AudioWorkletNode;
  private buffer: number[] = [];
  private opening?: Promise<void>;
  private stops = 0;
  private pos = 0;               // resampling position
  muted = false;                 // e.g. while our own reply is being spoken
  level = 0;

  /** `worklet`: address of the capture script, where pages may not run one made on the spot. */
  constructor(private onChunk: (pcm: ArrayBuffer) => void, private worklet?: string) {}

  get running(): boolean {
    return !!this.stream;
  }

  async start(): Promise<void> {
    const stops = this.stops;
    while (this.opening) await this.opening.catch(() => {});       // one at a time
    if (stops !== this.stops) throw new MicStopped();
    if (this.stream) return;
    this.opening = this.open(stops).finally(() => { this.opening = undefined; });
    return this.opening;
  }

  /** `stops`: how often stop() was called before. Once more, and this recording isn't wanted. */
  private async open(stops: number): Promise<void> {
    // Everything is ready before the microphone opens, or the first word is lost. The browser
    // resamples better than we do, but Firefox can't mix rates.
    const load = async (ctx: AudioContext) => {
      const url = this.worklet || URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      try { await ctx.audioWorklet.addModule(url); } finally { if (!this.worklet) URL.revokeObjectURL(url); }
      return ctx;
    };
    let ctx = new AudioContext({ sampleRate: 16000 });
    let stream: MediaStream | undefined, src: MediaStreamAudioSourceNode;
    try {
      await load(ctx);
      stream = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
      try {
        src = ctx.createMediaStreamSource(stream);
      } catch {
        ctx.close().catch(() => {});
        ctx = await load(new AudioContext());
        src = ctx.createMediaStreamSource(stream);
      }
      if (ctx.state === "suspended") {                     // nobody clicked on this page yet
        await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, 1000))]);
        if ((ctx.state as string) !== "running") {         // this browser insists on a click
          const c = ctx, go = () => { if (c.state !== "closed") c.resume().catch(() => {}); };
          for (const e of ["pointerdown", "keydown"]) window.addEventListener(e, go, { once: true });
        }
      }
      if (stops !== this.stops) throw new MicStopped();
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());        // never leave the microphone on
      ctx.close().catch(() => {});
      throw e;
    }
    this.ctx = ctx;
    this.stream = stream;
    this.node = new AudioWorkletNode(this.ctx, "pg-capture");
    const ratio = this.ctx.sampleRate / 16000;
    this.node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      const input = e.data;
      let peak = 0;
      // Resample to 16 kHz by averaging each window of input samples.
      while (this.pos + ratio <= input.length) {
        const a = Math.floor(this.pos), b = Math.floor(this.pos + ratio);
        let sum = 0;
        for (let i = a; i < b; i++) sum += input[i];
        const v = sum / Math.max(1, b - a);
        peak = Math.max(peak, Math.abs(v));
        this.buffer.push(v);
        this.pos += ratio;
      }
      this.pos -= input.length;
      this.level = Math.min(1, peak * 4);
      if (this.buffer.length >= 1600) {                // send every 100 ms
        const pcm = new Int16Array(this.buffer.length);
        for (let i = 0; i < pcm.length; i++) {
          const s = this.muted ? 0 : Math.max(-1, Math.min(1, this.buffer[i]));
          pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
        }
        this.buffer = [];
        this.onChunk(pcm.buffer);
      }
    };
    src.connect(this.node);
  }

  stop(): void {
    this.stops++;
    this.node?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    this.stream = undefined;
    this.ctx = undefined;
    this.node = undefined;
    this.buffer = [];
    this.pos = 0;
    this.level = 0;
  }
}

export class Voice {
  constructor(private lang?: string) {}

  get available(): boolean {
    return typeof speechSynthesis !== "undefined";
  }

  get speaking(): boolean {
    return this.available && (speechSynthesis.speaking || speechSynthesis.pending);
  }

  say(text: string, rate = 1.05): Promise<void> {
    if (!this.available || !text) return Promise.resolve();
    return new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(text.slice(0, 300));
      if (this.lang) u.lang = this.lang;
      u.rate = rate;
      u.onend = u.onerror = () => resolve();
      speechSynthesis.cancel();
      speechSynthesis.speak(u);
      setTimeout(resolve, 15000);          // never wait forever on a stuck voice
    });
  }

  stop(): void {
    if (this.available) speechSynthesis.cancel();
  }
}

/** The browser's own recognizer (Chrome/Edge): no server speech model needed. */
export function browserRecognizer(lang: string | undefined, onPartial: (t: string) => void):
    Promise<string> {
  const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
  if (!SR) return Promise.reject(new Error("this browser has no speech recognition"));
  return new Promise((resolve, reject) => {
    const rec = new SR();
    rec.lang = lang || navigator.language || "en-US";
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    let final = "";
    rec.onresult = (e: any) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) final += e.results[i][0].transcript;
        else interim += e.results[i][0].transcript;
      }
      onPartial((final + interim).trim());
    };
    rec.onerror = (e: any) => (e.error === "no-speech" ? resolve("") : reject(new Error(e.error)));
    rec.onend = () => resolve(final.trim());
    rec.start();
  });
}
