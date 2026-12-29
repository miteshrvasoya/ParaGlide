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
  function siteOf(url) {
    try {
      const u = new URL(url || "");
      return u.protocol === "https:" || u.protocol === "http:" ? u.origin : void 0;
    } catch {
      return void 0;
    }
  }
  var pattern = (site2) => `${site2}/*`;

  // connectors/extension/src/popup.ts
  var $ = (id) => document.getElementById(id);
  var send = (m) => chrome.runtime.sendMessage(m);
  var STATES = {
    idle: "Ready",
    connecting: "Connecting to your voice server...",
    offline: "Can't reach your voice server. Is it running?",
    listening: "Listening...",
    standby: "Waiting for your wake word",
    thinking: "Working..."
  };
  var tab;
  var site;
  var on = false;
  var timer = 0;
  var agreed = false;
  async function show() {
    clearTimeout(timer);
    const r = await send({ t: "sites", tab: tab?.id });
    on = !!site && r.sites.includes(site);
    $("site").textContent = site ? new URL(site).host : "This page";
    $("off").hidden = on || !site;
    $("on").hidden = !on;
    $("never").hidden = !!site;
    agreed = !!r.consent;
    $("consent").hidden = agreed;
    $("enable").disabled = !agreed && !$("agree").checked;
    $("state").textContent = STATES[r.state] || r.state || "Reload the page if the button doesn't appear";
    $("open").disabled = !["idle", "listening", "standby", "thinking"].includes(r.state);
    $("guide").hidden = !r.learning;
    $("teach").hidden = !!r.learning;
    if (on) timer = window.setTimeout(show, 700);
  }
  $("agree").onchange = () => {
    $("enable").disabled = !$("agree").checked;
  };
  $("enable").onclick = async () => {
    $("problem").textContent = "";
    if (!agreed) send({ t: "agree" });
    send({ t: "want", site });
    const ok = await chrome.permissions.request({ origins: [pattern(site)] });
    const r = ok ? await send({ t: "enable", site }) : { error: "The browser wasn't allowed to, so it stays off." };
    $("problem").textContent = r.error || "";
    show();
  };
  $("disable").onclick = async () => {
    await send({ t: "disable", site });
    show();
  };
  $("open").onclick = async () => {
    await send({ t: "show", tab: tab.id });
    window.close();
  };
  $("guide").onclick = async () => {
    await send({ t: "guide", tab: tab.id });
    window.close();
  };
  $("settings").onclick = () => chrome.runtime.openOptionsPage();
  (async () => {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    site = siteOf(tab?.url);
    const server = (await readSettings()).server;
    $("server").textContent = new URL(server).host;
    $("privacy").href = `${server}/portal/privacy/`;
    show();
  })();
})();
