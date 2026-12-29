/**
 * Runs in the pages of sites that are on, apart from the page's own scripts. It reads and
 * operates the page; the connection, the microphone and the memory are in background.ts.
 */
import { AirHailClient } from "../../../sdk/web/src/client";
import { WIDGET_ATTR } from "../../../sdk/web/src/dom";
import type { Host, Microphone } from "../../../sdk/web/src/types";
import { fingerprint, observe } from "./capture";
import { runner } from "./execute";
import { guide } from "./guide";
import { fromBase64, toBase64 } from "./shared";
declare const chrome: any;

const PANEL = `[${WIDGET_ATTR}="panel"]`;

/** Looks like a WebSocket to the client. */
class Line {
  readyState: number = WebSocket.CONNECTING;
  binaryType = "arraybuffer";
  onopen?: () => void;
  onmessage?: (e: { data: string }) => void;
  onclose?: (e: { code: number; reason: string }) => void;
  constructor(private post: (m: any) => void) {}
  send(d: string | ArrayBuffer): void {
    if (this.readyState !== WebSocket.OPEN) return;
    this.post(typeof d === "string" ? { t: "text", d } : { t: "sound", d: toBase64(d) });
  }
  close(): void {
    if (this.readyState >= WebSocket.CLOSING) return;
    this.post({ t: "close" });
    this.ended(1000);
  }
  opened(): void { this.readyState = WebSocket.OPEN; this.onopen?.(); }
  ended(code: number, reason = ""): void {
    if (this.readyState === WebSocket.CLOSED) return;
    this.readyState = WebSocket.CLOSED;
    this.onclose?.({ code, reason });
  }
}

class RemoteMic implements Microphone {
  muted = false;
  level = 0;
  private on = false;
  private starting?: { ok: () => void; fail: (e: Error) => void };
  constructor(private post: (m: any) => void, private onChunk: (pcm: ArrayBuffer) => void, private lost: () => void) {}
  start(): Promise<void> {
    if (this.on) return Promise.resolve();
    this.starting?.fail(new Error("Started again"));
    return new Promise((ok, fail) => { this.starting = { ok, fail }; this.post({ t: "mic", on: true }); });
  }
  stop(): void {
    if (this.on || this.starting) this.post({ t: "mic", on: false });
    this.starting?.fail(new Error("Stopped"));
    this.starting = undefined;
    this.on = false;
    this.level = 0;
  }
  answered(ok: boolean, why: string): void {
    const s = this.starting, was = this.on;
    this.starting = undefined;
    this.on = ok && !!s;
    if (s) ok ? s.ok() : s.fail(new Error(why));
    else if (!ok && was) this.lost();
  }
  /** The worker is gone; the client connects again and carries on. */
  cut(): void {
    this.starting?.fail(new Error("Try again"));
    this.starting = undefined;
    this.on = false;
  }
  heard(pcm: ArrayBuffer): void {
    if (!this.on) return;
    const v = new Int16Array(pcm);
    if (this.muted) v.fill(0);
    let peak = 0;
    for (const x of v) peak = Math.max(peak, Math.abs(x));
    this.level = Math.min(1, (peak / 0x7fff) * 4);
    this.onChunk(pcm);
  }
}

function start(): void {
  let port: any, line: Line | undefined, mic: RemoteMic | undefined, pg: AirHailClient | undefined;
  let over = false, ping = 0;
  let tab: Record<string, string> = {}, lasting: Record<string, string> = {};

  const post = (m: any) => { try { port?.postMessage(m); } catch { /* the worker is asleep or gone */ } };
  const theirs = () => Array.from(document.querySelectorAll(PANEL)).some((e) => e !== own);
  let own: Element | undefined;
  // The site has AirHail itself (now, or a moment later): one is enough.
  const watch = new MutationObserver(() => { if (pg && theirs()) stop("The site has its own AirHail"); });

  function stop(state?: string): void {
    if (over) return;
    if (state) post({ t: "state", d: state });
    over = true;
    clearInterval(ping);
    watch.disconnect();
    stopLearning();
    guiding?.remove();
    guiding = undefined;
    document.removeEventListener("visibilitychange", onHide);
    pg?.destroy();
    pg = undefined;
    running = false;
    port?.disconnect();
    port = undefined;
  }

  function dial(): void {
    try {
      port = chrome.runtime.connect({ name: "page" });
    } catch {                                        // the extension was updated or removed
      return stop();
    }
    const mine = port;
    port.onMessage.addListener((m: any) => { if (mine === port) got(m); });
    port.onDisconnect.addListener(() => {
      void chrome.runtime?.lastError;
      if (mine !== port) return;
      port = undefined;
      if (over) return;
      if (!chrome.runtime?.id) return stop();
      mic?.cut();
      line?.ended(1006);                             // the client connects again
    });
  }

  const host: Host = {
    run: (call, ask) => runner(host)(call, ask),
    connect: () => {
      if (!port) dial();
      line = new Line(post);
      post({ t: "open" });
      return line as unknown as WebSocket;
    },
    microphone: (onChunk) => (mic = new RemoteMic(post, onChunk, () => pg?.pause())),
    recall: (name, long) => (long ? lasting : tab)[name],
    keep: (name, value, long) => {
      const kept = long ? lasting : tab;
      if (value) kept[name] = value; else delete kept[name];
      // How to talk and the wake words are the person's choice for every site.
      if (name === "mode" || name === "wake") { if (value) post({ t: "pref", name, d: value }); return; }
      post({ t: "keep", name, d: value, lasting: long });
    },
  };

  function got(m: any): void {
    switch (m.t) {
      case "setup":
        if (pg || over) return;                      // the worker only woke up again
        if (theirs()) { post({ t: "state", d: "The site has its own AirHail" }); stop(); return; }
        ({ tab, lasting } = m);
        tab.mode = m.mode;
        delete lasting.wake;
        pg = new AirHailClient({ server: "extension", key: "extension", host, speak: m.speak,
          listen: m.mode, wakeWord: String(m.wake).split(",").map((w) => w.trim()), followUp: m.followUp,
          app: { name: document.title.slice(0, 80) || location.hostname, description: `the website ${location.hostname}` },
          shortcuts: { panel: "alt+k", talk: "alt+l" } });
        setTimeout(() => {                           // the panel appears a moment later
          own = document.querySelector(PANEL) || undefined;
          watch.observe(document.body, { childList: true });
        }, 0);
        pg.on("state", (s: any) => post({ t: "state", d: s }));
        if (m.learn) startLearning();
        if (m.learn && tab.guide) startGuide();      // it goes on across page loads
        return;
      case "opened": return line?.opened();
      case "text": return line?.onmessage?.({ data: m.d });
      case "closed": return line?.ended(m.code, m.reason);
      case "mic": return mic?.answered(m.ok, m.why || "The microphone isn't available");
      case "sound": return mic?.heard(fromBase64(m.d));
      case "show": return pg?.open();
      case "guide": startLearning(); return startGuide();
      case "learn": return m.on ? startLearning() : stopLearning();
      case "off": return stop();
      case "restart": stop(); return void setTimeout(run, 100);
    }
  }

  // Learning the app: when a screen settles and is new, its structure goes to the background to be sent.
  let learning: MutationObserver | undefined, later = 0;
  const sent = new Set<string>();
  let guiding: ReturnType<typeof guide> | undefined;
  function startGuide(): void {
    if (guiding) return;
    guiding = guide((value) => host.keep("guide", value || undefined, false), tab.guide, () => { guiding = undefined; });
    soon();
  }
  function look(): void {
    if (over || document.hidden || theirs()) return;
    const o = observe();
    if (!o) return;
    guiding?.saw();
    if (!o.elements.length && !o.menu.length) return;
    const f = fingerprint(o);
    if (sent.has(f)) return;
    sent.add(f);
    post({ t: "learn", d: o });
  }
  // A page that never stops changing, such as a feed, is looked at anyway after a while.
  let since = 0;
  const soon = () => {
    const now = Date.now();
    since ||= now;
    clearTimeout(later);
    later = window.setTimeout(() => { since = 0; look(); }, Math.max(0, Math.min(1500, since + 6000 - now)));
  };
  function startLearning(): void {
    if (learning) return;
    learning = new MutationObserver(soon);
    learning.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("popstate", soon);
    window.addEventListener("hashchange", soon);
    soon();
  }
  function stopLearning(): void {
    learning?.disconnect();
    learning = undefined;
    clearTimeout(later);
    since = 0;
    window.removeEventListener("popstate", soon);
    window.removeEventListener("hashchange", soon);
  }

  // A tab the person left may wait for the wake word, if they chose that, but nothing else.
  const onHide = () => { if (document.hidden && (pg?.state === "listening" || pg?.state === "standby")) pg.pause(); };
  document.addEventListener("visibilitychange", onHide);
  ping = window.setInterval(() => post({ t: "ping" }), 20000);
  dial();
}

// Switching a site on runs this file again in pages that have it already.
let running = false;
function run(): void {
  if (running) return;
  running = true;
  start();
}
const g = globalThis as any;
if (g.__airhailRun) g.__airhailRun();
else { g.__airhailRun = run; run(); }
