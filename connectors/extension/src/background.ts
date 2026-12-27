/**
 * The extension's service worker: which sites are on, and everything a page must not reach.
 * It holds the connection to the voice server for each tab, passes on the microphone, and
 * keeps what is remembered. The script in the page only sees messages.
 */
import { fromBase64, pattern, readSettings, siteOf, socketUrl } from "./shared";
declare const chrome: any;

interface Page { port: any; tab: number; site: string; ws?: WebSocket; state: string }
const pages = new Set<Page>();
let mic: any;                          // port of the page that records
let speaker: Page | undefined;         // the tab that gets the sound

// -- sites ----------------------------------------------------------------------
async function sites(): Promise<string[]> {
  return (await chrome.storage.local.get("sites")).sites || [];
}

// One change at a time, or two quick clicks could lose one.
let queue: Promise<unknown> = Promise.resolve();
function inTurn<T>(work: () => Promise<T>): Promise<T> {
  const next = queue.then(work, work);
  queue = next.catch(() => {});
  return next;
}

/** Make the browser run our script on exactly the sites that are on. */
async function register(on: string[]): Promise<void> {
  await chrome.scripting.unregisterContentScripts().catch(() => {});
  if (!on.length) return;
  await chrome.scripting.registerContentScripts([{ id: "sites", matches: on.map(pattern), js: ["content.js"],
    runAt: "document_idle", allFrames: false, persistAcrossSessions: true }]);
}

const enable = (site: string) => inTurn(async () => {
  if (siteOf(site) !== site) throw new Error("AirHail can't work on this page");
  if (!(await chrome.permissions.contains({ origins: [pattern(site)] }))) throw new Error("The browser didn't allow it");
  const on = await sites();
  if (!on.includes(site)) {
    await chrome.storage.local.set({ sites: [...on, site] });
    await register([...on, site]);
  }
  for (const t of await chrome.tabs.query({ url: pattern(site) })) {
    chrome.scripting.executeScript({ target: { tabId: t.id }, files: ["content.js"] }).catch(() => {});
  }
});

const disable = (site: string) => inTurn(async () => {
  const on = (await sites()).filter((s) => s !== site);
  await chrome.storage.local.set({ sites: on });
  await chrome.storage.local.remove(`kept|${site}`);
  await register(on);
  for (const p of [...pages]) if (p.site === site) { p.port.postMessage({ t: "off" }); drop(p); }
  const all = await chrome.storage.session.get(null);
  await chrome.storage.session.remove(Object.keys(all).filter((k) => k.endsWith(`|${site}`)));
  await chrome.permissions.remove({ origins: [pattern(site)] }).catch(() => {});
});

// Browsers forget registered scripts when the extension is updated.
chrome.runtime.onInstalled.addListener(() => { inTurn(async () => register(await sites())); });
// Taken away in the browser's own settings.
chrome.permissions.onRemoved.addListener(async () => {
  for (const s of await sites()) {
    if (!(await chrome.permissions.contains({ origins: [pattern(s)] }))) await disable(s);
  }
});
// The popup closes when the browser asks for permission, so the answer arrives here.
chrome.permissions.onAdded.addListener(async () => {
  const { wanted } = await chrome.storage.session.get("wanted");
  if (wanted) { await chrome.storage.session.remove("wanted"); await enable(wanted).catch(() => {}); }
});

// -- pages ----------------------------------------------------------------------
chrome.runtime.onConnect.addListener((port: any) => {
  if (port.sender?.id !== chrome.runtime.id) return port.disconnect();
  if (port.name === "mic") return onMicPage(port);
  if (port.name === "page") onPage(port);
});

async function onPage(port: any): Promise<void> {
  const site = siteOf(port.sender.origin || port.sender.url);
  const waiting: any[] = [];
  let page: Page | undefined;
  port.onMessage.addListener((m: any) => { page ? onMessage(page, m) : waiting.push(m); });
  let gone = false;
  port.onDisconnect.addListener(() => { gone = true; if (page) drop(page); });
  if (!site || !port.sender.tab || port.sender.frameId !== 0 || !(await sites()).includes(site)) {
    if (!gone) { port.postMessage({ t: "off" }); port.disconnect(); }
    return;
  }
  const { speak, always, wake, followUp } = await readSettings();
  const tabKey = `kept|${port.sender.tab.id}|${site}`, siteKey = `kept|${site}`;
  const tab = (await chrome.storage.session.get(tabKey))[tabKey] || {};
  const lasting = (await chrome.storage.local.get(siteKey))[siteKey] || {};
  if (gone) return;
  page = { port, tab: port.sender.tab.id, site, state: "connecting" };
  pages.add(page);
  port.postMessage({ t: "setup", speak, always, wake, followUp, tab, lasting });
  waiting.forEach((m) => onMessage(page!, m));
}

function drop(p: Page): void {
  pages.delete(p);
  if (speaker === p) stopMic();
  p.ws?.close();
}

async function onMessage(p: Page, m: any): Promise<void> {
  switch (m?.t) {
    case "open": return open(p);
    case "text": if (p.ws?.readyState === WebSocket.OPEN) p.ws.send(String(m.d)); return;
    case "sound": if (p.ws?.readyState === WebSocket.OPEN) p.ws.send(fromBase64(String(m.d))); return;
    case "close": p.ws?.close(); return;
    case "mic": return m.on ? startMic(p) : speaker === p ? stopMic() : undefined;
    case "state": p.state = String(m.d); return;
    case "keep": return inTurn(async () => {
      if (!(await sites()).includes(p.site)) return;
      const store = m.lasting ? chrome.storage.local : chrome.storage.session;
      const at = m.lasting ? `kept|${p.site}` : `kept|${p.tab}|${p.site}`;
      const kept = (await store.get(at))[at] || {};
      if (typeof m.d === "string" && m.d.length < 500_000) kept[String(m.name)] = m.d; else delete kept[String(m.name)];
      await store.set({ [at]: kept });
    });
  }                                                  // "ping" only keeps this worker awake
}

/** The page asks for a connection; where to is decided here. */
async function open(p: Page): Promise<void> {
  p.ws?.close();
  const closed = (code: number, reason = "") => { if (pages.has(p)) p.port.postMessage({ t: "closed", code, reason }); };
  let ws: WebSocket;
  try { ws = new WebSocket(socketUrl(await readSettings())); } catch { return closed(1006); }
  if (!pages.has(p)) return ws.close();
  p.ws = ws;
  const mine = () => p.ws === ws && pages.has(p);
  ws.onopen = () => { if (mine()) p.port.postMessage({ t: "opened" }); };
  ws.onmessage = (e) => { if (mine() && typeof e.data === "string") p.port.postMessage({ t: "text", d: e.data }); };
  ws.onclose = (e) => { if (mine()) { p.ws = undefined; closed(e.code, e.reason); } };
}

chrome.tabs.onRemoved.addListener(async (id: number) => {
  const all = await chrome.storage.session.get(null);
  await chrome.storage.session.remove(Object.keys(all).filter((k) => k.startsWith(`kept|${id}|`)));
});

// -- microphone -----------------------------------------------------------------
// Pages never get it: a hidden page of the extension records, for one tab at a time.
async function startMic(p: Page): Promise<void> {
  if (speaker && speaker !== p) speaker.port.postMessage({ t: "mic", ok: false, why: "Another tab is listening now." });
  speaker = p;
  if (mic) return mic.postMessage({ on: true });
  try {
    if (!(await chrome.offscreen.hasDocument())) {
      await chrome.offscreen.createDocument({ url: "mic.html", reasons: ["USER_MEDIA"], justification: "Hears your spoken commands" });
    }
  } catch { /* another tab made it at the same moment; it connects by itself */ }
}

function stopMic(): void {
  speaker = undefined;
  mic?.postMessage({ on: false });
}

/** Once is enough: always-listening tries again on every page. */
async function askForMic(): Promise<void> {
  const open = await chrome.runtime.getContexts({ contextTypes: ["TAB"] });
  if (!open.some((c: any) => String(c.documentUrl).includes("options.html#microphone"))) {
    chrome.tabs.create({ url: chrome.runtime.getURL("options.html#microphone") });
  }
}

function onMicPage(port: any): void {
  if (port.sender.tab || !String(port.sender.url).startsWith(chrome.runtime.getURL("mic.html"))) return port.disconnect();
  mic = port;
  port.onDisconnect.addListener(() => { if (mic === port) mic = undefined; });
  port.onMessage.addListener((m: any) => {
    if (!speaker) return;
    speaker.port.postMessage(m);
    if (m.t === "mic" && !m.ok) {
      speaker = undefined;
      if (m.ask) askForMic();
    }
  });
  port.postMessage({ on: !!speaker });
}

// -- the popup and the settings page --------------------------------------------
chrome.runtime.onMessage.addListener((m: any, sender: any, reply: (r: any) => void) => {
  // Not from the script in a page: those have the page's address.
  if (sender.id !== chrome.runtime.id || !String(sender.url).startsWith(chrome.runtime.getURL(""))) return;
  const work = async (): Promise<any> => {
    const page = [...pages].find((p) => p.tab === m.tab);
    switch (m.t) {
      case "sites": return { sites: await sites(), state: page?.state };
      case "want": await chrome.storage.session.set({ wanted: m.site }); return {};
      case "enable": await chrome.storage.session.remove("wanted"); await enable(String(m.site)); return {};
      case "disable": await disable(String(m.site)); return {};
      case "show": page?.port.postMessage({ t: "show" }); return { ok: !!page };
      case "restart":                                 // the settings changed
        for (const p of [...pages]) { p.port.postMessage({ t: "restart" }); drop(p); }
        return {};
    }
  };
  work().then(reply, (e) => reply({ error: String(e?.message || e) }));
  return true;
});
