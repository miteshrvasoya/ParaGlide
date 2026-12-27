/** The hidden page that records. It ends with the service worker. */
import { Mic } from "../../../sdk/web/src/audio";
import { toBase64 } from "./shared";
declare const chrome: any;

const port = chrome.runtime.connect({ name: "mic" });
const mic = new Mic((pcm) => port.postMessage({ t: "sound", d: toBase64(pcm) }), chrome.runtime.getURL("worklet.js"));
let wanted = false;
port.onMessage.addListener(async (m: { on: boolean }) => {
  wanted = m.on;
  if (!m.on) return mic.stop();
  try {
    await mic.start();
    if (!wanted) return mic.stop();                  // stopped while the browser was starting it
    port.postMessage({ t: "mic", ok: true });
  } catch (e: any) {
    if (e?.name === "MicStopped") return;
    mic.stop();
    const ask = e?.name === "NotAllowedError";
    port.postMessage({ t: "mic", ok: false, ask, why: ask
      ? "Allow the microphone in the AirHail tab that just opened. You can still type."
      : e?.name === "NotFoundError" ? "No microphone was found. You can still type." : "The microphone couldn't start. You can still type." });
  }
});
port.onDisconnect.addListener(() => { mic.stop(); window.close(); });
