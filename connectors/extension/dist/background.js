"use strict";
(() => {
  // connectors/extension/src/shared.ts
  var DEFAULTS = {
    server: "http://127.0.0.1:8780",
    key: "pk_local_dev",
    speak: true,
    mode: "push",
    wake: "Hey AirHail",
    followUp: false,
    learn: false
  };
  async function readSettings() {
    const kept = (await chrome.storage.local.get("settings")).settings || {};
    return { ...DEFAULTS, ...kept.always && !kept.mode ? { mode: "always" } : {}, ...kept };
  }
  function checkServer(text) {
    let u;
    try {
      u = new URL(text.trim());
    } catch {
      throw new Error("That isn't an address. It looks like https://voice.example.com");
    }
    const here = ["localhost", "127.0.0.1", "[::1]"].includes(u.hostname);
    if (u.protocol !== "https:" && !(u.protocol === "http:" && here)) {
      throw new Error("Use https://, so nobody on the way can read what you say. Only a server on this computer may use http://.");
    }
    return u.origin + u.pathname.replace(/\/$/, "");
  }
  function socketUrl(s) {
    return `${checkServer(s.server).replace(/^http/, "ws")}/v1/session?key=${encodeURIComponent(s.key)}`;
  }
  function siteOf(url) {
    try {
      const u = new URL(url || "");
      return u.protocol === "https:" || u.protocol === "http:" ? u.origin : void 0;
    } catch {
      return void 0;
    }
  }
  var pattern = (site) => `${site}/*`;
  function fromBase64(text) {
    return Uint8Array.from(atob(text), (c) => c.charCodeAt(0)).buffer;
  }

  // connectors/extension/src/background.ts
  var pages = /* @__PURE__ */ new Set();
  var mic;
  var speaker;
  async function sites() {
    return (await chrome.storage.local.get("sites")).sites || [];
  }
  var queue = Promise.resolve();
  function inTurn(work) {
    const next = queue.then(work, work);
    queue = next.catch(() => {
    });
    return next;
  }
  async function register(on) {
    await chrome.scripting.unregisterContentScripts().catch(() => {
    });
    if (!on.length) return;
    await chrome.scripting.registerContentScripts([{
      id: "sites",
      matches: on.map(pattern),
      js: ["content.js"],
      runAt: "document_idle",
      allFrames: false,
      persistAcrossSessions: true
    }]);
  }
  var enable = (site) => inTurn(async () => {
    if (siteOf(site) !== site) throw new Error("AirHail can't work on this page");
    if (!(await chrome.storage.local.get("consent")).consent) throw new Error("Agree to what AirHail sends first, in the toolbar button");
    if (!await chrome.permissions.contains({ origins: [pattern(site)] })) throw new Error("The browser didn't allow it");
    const on = await sites();
    if (!on.includes(site)) {
      await chrome.storage.local.set({ sites: [...on, site] });
      await register([...on, site]);
      void tellSites();
    }
    for (const t of await chrome.tabs.query({ url: pattern(site) })) {
      chrome.scripting.executeScript({ target: { tabId: t.id }, files: ["content.js"] }).catch(() => {
      });
    }
  });
  var disable = (site) => inTurn(async () => {
    const on = (await sites()).filter((s) => s !== site);
    await chrome.storage.local.set({ sites: on });
    await chrome.storage.local.remove(`kept|${site}`);
    void tellSites();
    await register(on);
    for (const p of [...pages]) if (p.site === site) {
      p.port.postMessage({ t: "off" });
      drop(p);
    }
    const all = await chrome.storage.session.get(null);
    await chrome.storage.session.remove(Object.keys(all).filter((k) => k.endsWith(`|${site}`)));
    await chrome.permissions.remove({ origins: [pattern(site)] }).catch(() => {
    });
  });
  chrome.runtime.onInstalled.addListener(() => {
    inTurn(async () => register(await sites()));
  });
  chrome.permissions.onRemoved.addListener(async () => {
    for (const s of await sites()) {
      if (!await chrome.permissions.contains({ origins: [pattern(s)] })) await disable(s);
    }
  });
  chrome.permissions.onAdded.addListener(async () => {
    const { wanted } = await chrome.storage.session.get("wanted");
    if (wanted) {
      await chrome.storage.session.remove("wanted");
      await enable(wanted).catch(() => {
      });
    }
  });
  var waiting = [];
  var flushTimer;
  async function account() {
    const { token: token2, key } = await chrome.storage.local.get(["token", "key"]);
    return token2 && key ? { token: token2, key } : void 0;
  }
  var token = async () => (await account())?.token;
  async function tellSites() {
    const t = await token();
    if (!t) return;
    try {
      await fetch(`${checkServer((await readSettings()).server)}/v1/ext/sites`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${t}` },
        body: JSON.stringify({ sites: await sites() })
      });
    } catch {
    }
  }
  var forgetAccount = () => chrome.storage.local.remove(["token", "key"]);
  async function learned(p, o) {
    if (!(await readSettings()).learn || !(await sites()).includes(p.site) || !o || o.host !== new URL(p.site).hostname) return;
    waiting.push(o);
    if (waiting.length >= 20) void flush();
    else flushTimer ||= setTimeout(flush, 5e3);
  }
  async function flush() {
    clearTimeout(flushTimer);
    flushTimer = 0;
    const t = await token();
    if (!t) {
      waiting.length = 0;
      return;
    }
    const batch = waiting.splice(0, 50);
    if (!batch.length) return;
    try {
      const r = await fetch(`${checkServer((await readSettings()).server)}/v1/model/observations`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${t}` },
        body: JSON.stringify({ observations: batch })
      });
      if (r.status === 401) await forgetAccount();
    } catch {
    }
    if (waiting.length) flushTimer = setTimeout(flush, 5e3);
  }
  async function connect(code) {
    const r = await fetch(`${checkServer((await readSettings()).server)}/v1/ext/connect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: code.trim(), label: "Browser extension" })
    });
    if (!r.ok) throw new Error(r.status === 403 ? "That code has expired or was already used. Get a new one in the portal." : "The server refused. Is the address right?");
    const { token: token2, key } = await r.json();
    await chrome.storage.local.set({ token: token2, key });
    await tellSites();
    restart();
  }
  chrome.runtime.onConnect.addListener((port) => {
    if (port.sender?.id !== chrome.runtime.id) return port.disconnect();
    if (port.name === "mic") return onMicPage(port);
    if (port.name === "page") onPage(port);
  });
  async function onPage(port) {
    const site = siteOf(port.sender.origin || port.sender.url);
    const waiting2 = [];
    let page;
    port.onMessage.addListener((m) => {
      page ? onMessage(page, m) : waiting2.push(m);
    });
    let gone = false;
    port.onDisconnect.addListener(() => {
      gone = true;
      if (page) drop(page);
    });
    if (!site || !port.sender.tab || port.sender.frameId !== 0 || !(await sites()).includes(site)) {
      if (!gone) {
        port.postMessage({ t: "off" });
        port.disconnect();
      }
      return;
    }
    const { speak, mode, wake, followUp, learn } = await readSettings();
    const learning = learn && !!await token();
    const tabKey = `kept|${port.sender.tab.id}|${site}`, siteKey = `kept|${site}`;
    const tab = (await chrome.storage.session.get(tabKey))[tabKey] || {};
    const lasting = (await chrome.storage.local.get(siteKey))[siteKey] || {};
    if (gone) return;
    page = { port, tab: port.sender.tab.id, site, state: "connecting" };
    pages.add(page);
    port.postMessage({ t: "setup", speak, mode, wake, followUp, tab, lasting, learn: learning });
    waiting2.forEach((m) => onMessage(page, m));
  }
  function drop(p) {
    pages.delete(p);
    if (speaker === p) stopMic();
    p.ws?.close();
  }
  async function onMessage(p, m) {
    switch (m?.t) {
      case "open":
        return open(p);
      case "text":
        if (p.ws?.readyState === WebSocket.OPEN) p.ws.send(proven(p, String(m.d)));
        return;
      case "sound":
        if (p.ws?.readyState === WebSocket.OPEN) p.ws.send(fromBase64(String(m.d)));
        return;
      case "close":
        p.ws?.close();
        return;
      case "mic":
        return m.on ? startMic(p) : speaker === p ? stopMic() : void 0;
      case "state":
        p.state = String(m.d);
        return;
      case "learn":
        return void learned(p, m.d);
      case "pref":
        return inTurn(async () => {
          const value = String(m.d).slice(0, 200);
          const ok = m.name === "wake" || m.name === "mode" && ["push", "after-task", "continuous", "always"].includes(value);
          if (ok) await chrome.storage.local.set({ settings: { ...await readSettings(), [m.name]: value } });
        });
      case "keep":
        return inTurn(async () => {
          if (!(await sites()).includes(p.site)) return;
          const store = m.lasting ? chrome.storage.local : chrome.storage.session;
          const at = m.lasting ? `kept|${p.site}` : `kept|${p.tab}|${p.site}`;
          const kept = (await store.get(at))[at] || {};
          if (typeof m.d === "string" && m.d.length < 5e5) kept[String(m.name)] = m.d;
          else delete kept[String(m.name)];
          await store.set({ [at]: kept });
        });
    }
  }
  async function open(p) {
    p.ws?.close();
    const closed = (code, reason = "") => {
      if (pages.has(p)) p.port.postMessage({ t: "closed", code, reason });
    };
    let ws;
    try {
      const [settings, mine2] = [await readSettings(), await account()];
      p.proof = mine2?.token;
      ws = new WebSocket(socketUrl(mine2 ? { ...settings, key: mine2.key } : settings));
    } catch {
      return closed(1006);
    }
    if (!pages.has(p)) return ws.close();
    p.ws = ws;
    const mine = () => p.ws === ws && pages.has(p);
    ws.onopen = () => {
      if (mine()) p.port.postMessage({ t: "opened" });
    };
    ws.onmessage = (e) => {
      if (mine() && typeof e.data === "string") p.port.postMessage({ t: "text", d: e.data });
    };
    ws.onclose = (e) => {
      if (mine()) {
        p.ws = void 0;
        closed(e.code, e.reason);
      }
    };
  }
  function proven(p, d) {
    if (!p.proof || !d.startsWith('{"type":"hello"')) return d;
    return JSON.stringify({ ...JSON.parse(d), token: p.proof, site: p.site });
  }
  chrome.tabs.onRemoved.addListener(async (id) => {
    const all = await chrome.storage.session.get(null);
    await chrome.storage.session.remove(Object.keys(all).filter((k) => k.startsWith(`kept|${id}|`)));
  });
  async function startMic(p) {
    if (speaker && speaker !== p) speaker.port.postMessage({ t: "mic", ok: false, why: "Another tab is listening now." });
    speaker = p;
    if (mic) return mic.postMessage({ on: true });
    try {
      if (!await chrome.offscreen.hasDocument()) {
        await chrome.offscreen.createDocument({ url: "mic.html", reasons: ["USER_MEDIA"], justification: "Hears your spoken commands" });
      }
    } catch {
    }
  }
  function stopMic() {
    speaker = void 0;
    mic?.postMessage({ on: false });
  }
  async function askForMic() {
    const open2 = await chrome.runtime.getContexts({ contextTypes: ["TAB"] });
    if (!open2.some((c) => String(c.documentUrl).includes("options.html#microphone"))) {
      chrome.tabs.create({ url: chrome.runtime.getURL("options.html#microphone") });
    }
  }
  function onMicPage(port) {
    if (port.sender.tab || !String(port.sender.url).startsWith(chrome.runtime.getURL("mic.html"))) return port.disconnect();
    mic = port;
    port.onDisconnect.addListener(() => {
      if (mic === port) mic = void 0;
    });
    port.onMessage.addListener((m) => {
      if (!speaker) return;
      speaker.port.postMessage(m);
      if (m.t === "mic" && !m.ok) {
        speaker = void 0;
        if (m.ask) askForMic();
      }
    });
    port.postMessage({ on: !!speaker });
  }
  function restart() {
    for (const p of [...pages]) {
      p.port.postMessage({ t: "restart" });
      drop(p);
    }
  }
  chrome.runtime.onMessage.addListener((m, sender, reply) => {
    if (sender.id !== chrome.runtime.id || !String(sender.url).startsWith(chrome.runtime.getURL(""))) return;
    const work = async () => {
      const page = [...pages].find((p) => p.tab === m.tab);
      switch (m.t) {
        case "sites":
          return {
            sites: await sites(),
            state: page?.state,
            consent: !!(await chrome.storage.local.get("consent")).consent,
            learning: (await readSettings()).learn && !!await token()
          };
        case "agree":
          await inTurn(() => chrome.storage.local.set({ consent: Date.now() }));
          return {};
        case "want":
          await chrome.storage.session.set({ wanted: m.site });
          return {};
        case "enable":
          await chrome.storage.session.remove("wanted");
          await enable(String(m.site));
          return {};
        case "disable":
          await disable(String(m.site));
          return {};
        case "show":
          page?.port.postMessage({ t: "show" });
          return { ok: !!page };
        case "guide":
          page?.port.postMessage({ t: "guide" });
          return { ok: !!page };
        case "connect":
          await connect(String(m.code));
          return {};
        case "signout":
          await forgetAccount();
          waiting.length = 0;
          restart();
          return {};
        case "learning":
          return { signedIn: !!await token() };
        case "restart":
          restart();
          return {};
      }
    };
    work().then(reply, (e) => reply({ error: String(e?.message || e) }));
    return true;
  });
})();
