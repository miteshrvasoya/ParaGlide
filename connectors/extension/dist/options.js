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
  function checkWake(text) {
    const words = text.split(",").map((w) => w.replace(/[^\p{L}\p{M}\p{N}' ]/gu, " ").replace(/\s+/g, " ").trim()).filter(Boolean);
    if (!words.length) throw new Error("Type at least one wake word, such as Hey RX.");
    if (words.length > 5) throw new Error("Use at most 5 wake words.");
    const plain = words.find((w) => /^(hey|hi|ok|okay|hello|hay)$|^.$/i.test(w));
    if (plain) throw new Error(`"${plain}" alone comes up in every conversation. Add a name, such as Hey RX.`);
    return words;
  }
  function socketUrl(s) {
    return `${checkServer(s.server).replace(/^http/, "ws")}/v1/session?key=${encodeURIComponent(s.key)}`;
  }

  // connectors/extension/src/options.ts
  var $ = (id) => document.getElementById(id);
  var send = (m) => chrome.runtime.sendMessage(m);
  var tell = (id, text, ok = true) => {
    $(id).textContent = text;
    $(id).className = ok ? "ok" : "bad";
  };
  function tryServer(s) {
    return new Promise((resolve) => {
      const ws = new WebSocket(socketUrl(s));
      const end = (problem) => {
        clearTimeout(late);
        ws.onclose = null;
        ws.close();
        resolve(problem);
      };
      const late = setTimeout(() => end("The server doesn't answer."), 6e3);
      ws.onopen = () => setTimeout(() => end(), 800);
      ws.onclose = (e) => end(e.code === 4401 ? `The server doesn't allow this key for the extension. Add ${location.origin} to the key's origins.` : "The server doesn't answer. Is it running, and is the address right?");
    });
  }
  $("save").onclick = async () => {
    try {
      const s = {
        server: checkServer($("server").value),
        key: $("key").value.trim(),
        speak: $("speak").checked,
        mode: $("mode").value,
        wake: checkWake($("wake").value).join(", "),
        followUp: $("follow").checked,
        learn: $("learn").checked
      };
      if (s.mode === "always" || s.mode === "continuous") {
        try {
          (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
        } catch {
          throw new Error("Not saved: listening all the time needs the microphone. Allow it below first.");
        }
      }
      await chrome.storage.local.set({ settings: s });
      await send({ t: "restart" });
      tell("saved", "Saved. Checking the server...");
      const problem = await tryServer(s);
      tell("saved", problem ? `Saved, but: ${problem}` : "Saved. The server is ready.", !problem);
    } catch (e) {
      tell("saved", e.message, false);
    }
  };
  $("allow").onclick = async () => {
    try {
      (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
      tell("heard", "The microphone is allowed. Go back to your page and try again.");
    } catch (e) {
      tell("heard", e?.name === "NotFoundError" ? "No microphone was found." : "The browser blocked it. Click the icon left of this page's address to allow the microphone.", false);
    }
  };
  async function list() {
    const { sites } = await send({ t: "sites" });
    $("none").hidden = sites.length > 0;
    $("sites").replaceChildren(...sites.map((s) => {
      const li = document.createElement("li"), b = document.createElement("button");
      b.textContent = "Switch off";
      b.setAttribute("aria-label", `Switch off ${s}`);
      b.onclick = async () => {
        await send({ t: "disable", site: s });
        list();
      };
      li.append(s, b);
      return li;
    }));
  }
  readSettings().then((s) => {
    $("server").value = s.server;
    $("key").value = s.key;
    $("speak").checked = s.speak;
    $("mode").value = s.mode;
    $("wake").value = s.wake;
    $("follow").checked = s.followUp;
    $("learn").checked = s.learn;
    for (const id of ["server", "key", "speak", "mode", "wake", "follow", "learn", "save"]) $(id).disabled = false;
  });
  async function signedIn() {
    const { signedIn: signedIn2 } = await send({ t: "learning" });
    $("signout").hidden = !signedIn2;
    $("connect").hidden = signedIn2;
    $("code").hidden = signedIn2;
    tell("learnstate", signedIn2 ? "This browser is signed in." : "Not signed in: nothing is learned until it is.", signedIn2);
  }
  $("connect").onclick = async () => {
    const r = await send({ t: "connect", code: $("code").value });
    $("code").value = "";
    tell("connected", r?.error ? r.error.replace(/^Error: /, "") : "Signed in.", !r?.error);
    signedIn();
  };
  $("signout").onclick = async () => {
    await send({ t: "signout" });
    tell("connected", "Signed out.", true);
    signedIn();
  };
  list();
  signedIn();
  if (location.hash === "#microphone") $("allow").focus();
})();
