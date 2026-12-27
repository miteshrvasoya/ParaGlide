"use strict";
(() => {
  // sdk/web/src/audio.ts
  var WORKLET = `
class PgCapture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("pg-capture", PgCapture);
`;
  var MicStopped = class extends Error {
    constructor() {
      super(...arguments);
      this.name = "MicStopped";
    }
  };
  var Mic = class {
    /** `worklet`: address of the capture script, where pages may not run one made on the spot. */
    constructor(onChunk, worklet) {
      this.onChunk = onChunk;
      this.worklet = worklet;
      this.buffer = [];
      this.stops = 0;
      this.pos = 0;
      // resampling position
      this.muted = false;
      // e.g. while our own reply is being spoken
      this.level = 0;
    }
    get running() {
      return !!this.stream;
    }
    async start() {
      const stops = this.stops;
      while (this.opening) await this.opening.catch(() => {
      });
      if (stops !== this.stops) throw new MicStopped();
      if (this.stream) return;
      this.opening = this.open(stops).finally(() => {
        this.opening = void 0;
      });
      return this.opening;
    }
    /** `stops`: how often stop() was called before. Once more, and this recording isn't wanted. */
    async open(stops) {
      const load = async (ctx2) => {
        const url = this.worklet || URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
        try {
          await ctx2.audioWorklet.addModule(url);
        } finally {
          if (!this.worklet) URL.revokeObjectURL(url);
        }
        return ctx2;
      };
      let ctx = new AudioContext({ sampleRate: 16e3 });
      let stream, src;
      try {
        await load(ctx);
        stream = await navigator.mediaDevices.getUserMedia({ audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1
        } });
        try {
          src = ctx.createMediaStreamSource(stream);
        } catch {
          ctx.close().catch(() => {
          });
          ctx = await load(new AudioContext());
          src = ctx.createMediaStreamSource(stream);
        }
        if (ctx.state === "suspended") {
          await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, 1e3))]);
          if (ctx.state !== "running") {
            const c = ctx, go = () => {
              if (c.state !== "closed") c.resume().catch(() => {
              });
            };
            for (const e of ["pointerdown", "keydown"]) window.addEventListener(e, go, { once: true });
          }
        }
        if (stops !== this.stops) throw new MicStopped();
      } catch (e) {
        stream?.getTracks().forEach((t) => t.stop());
        ctx.close().catch(() => {
        });
        throw e;
      }
      this.ctx = ctx;
      this.stream = stream;
      this.node = new AudioWorkletNode(this.ctx, "pg-capture");
      const ratio = this.ctx.sampleRate / 16e3;
      this.node.port.onmessage = (e) => {
        const input = e.data;
        let peak = 0;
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
        if (this.buffer.length >= 1600) {
          const pcm = new Int16Array(this.buffer.length);
          for (let i = 0; i < pcm.length; i++) {
            const s = this.muted ? 0 : Math.max(-1, Math.min(1, this.buffer[i]));
            pcm[i] = s < 0 ? s * 32768 : s * 32767;
          }
          this.buffer = [];
          this.onChunk(pcm.buffer);
        }
      };
      src.connect(this.node);
    }
    stop() {
      this.stops++;
      this.node?.disconnect();
      this.stream?.getTracks().forEach((t) => t.stop());
      this.ctx?.close().catch(() => {
      });
      this.stream = void 0;
      this.ctx = void 0;
      this.node = void 0;
      this.buffer = [];
      this.pos = 0;
      this.level = 0;
    }
  };

  // connectors/extension/src/shared.ts
  function toBase64(data) {
    let s = "";
    for (const b of new Uint8Array(data)) s += String.fromCharCode(b);
    return btoa(s);
  }

  // connectors/extension/src/mic.ts
  var port = chrome.runtime.connect({ name: "mic" });
  var mic = new Mic((pcm) => port.postMessage({ t: "sound", d: toBase64(pcm) }), chrome.runtime.getURL("worklet.js"));
  var wanted = false;
  port.onMessage.addListener(async (m) => {
    wanted = m.on;
    if (!m.on) return mic.stop();
    try {
      await mic.start();
      if (!wanted) return mic.stop();
      port.postMessage({ t: "mic", ok: true });
    } catch (e) {
      if (e?.name === "MicStopped") return;
      mic.stop();
      const ask = e?.name === "NotAllowedError";
      port.postMessage({ t: "mic", ok: false, ask, why: ask ? "Allow the microphone in the AirHail tab that just opened. You can still type." : e?.name === "NotFoundError" ? "No microphone was found. You can still type." : "The microphone couldn't start. You can still type." });
    }
  });
  port.onDisconnect.addListener(() => {
    mic.stop();
    window.close();
  });
})();
