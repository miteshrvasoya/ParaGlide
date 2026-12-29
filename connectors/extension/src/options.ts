/** Settings: the voice server, the microphone, and the sites that are on. */
import { checkServer, checkWake, readSettings, Settings, socketUrl } from "./shared";
declare const chrome: any;

const $ = <T extends HTMLElement = HTMLInputElement>(id: string) => document.getElementById(id) as T;
const send = (m: any) => chrome.runtime.sendMessage(m);
const tell = (id: string, text: string, ok = true) => { $(id).textContent = text; $(id).className = ok ? "ok" : "bad"; };

/** Does the server answer, and does it accept the key? */
function tryServer(s: Settings): Promise<string | undefined> {
  return new Promise((resolve) => {
    const ws = new WebSocket(socketUrl(s));
    const end = (problem?: string) => { clearTimeout(late); ws.onclose = null; ws.close(); resolve(problem); };
    const late = setTimeout(() => end("The server doesn't answer."), 6000);
    ws.onopen = () => setTimeout(() => end(), 800);    // a refused key closes it at once
    ws.onclose = (e) => end(e.code === 4401
      ? `The server doesn't allow this key for the extension. Add ${location.origin} to the key's origins.`
      : "The server doesn't answer. Is it running, and is the address right?");
  });
}

$("save").onclick = async () => {
  try {
    const s: Settings = { server: checkServer($("server").value), key: $("key").value.trim(), speak: $("speak").checked,
      mode: $<HTMLSelectElement>("mode").value as Settings["mode"], wake: checkWake($("wake").value).join(", "), followUp: $("follow").checked,
      learn: $("learn").checked };
    if (s.mode === "always" || s.mode === "continuous") {                                  // ask now, not in the middle of their work
      try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop()); }
      catch { throw new Error("Not saved: listening all the time needs the microphone. Allow it below first."); }
    }
    await chrome.storage.local.set({ settings: s });
    await send({ t: "restart" });
    tell("saved", "Saved. Checking the server...");
    const problem = await tryServer(s);
    tell("saved", problem ? `Saved, but: ${problem}` : "Saved. The server is ready.", !problem);
  } catch (e: any) { tell("saved", e.message, false); }
};

$("allow").onclick = async () => {
  try {
    (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
    tell("heard", "The microphone is allowed. Go back to your page and try again.");
  } catch (e: any) {
    tell("heard", e?.name === "NotFoundError" ? "No microphone was found."
      : "The browser blocked it. Click the icon left of this page's address to allow the microphone.", false);
  }
};

async function list(): Promise<void> {
  const { sites } = await send({ t: "sites" });
  $("none").hidden = sites.length > 0;
  $("sites").replaceChildren(...sites.map((s: string) => {
    const li = document.createElement("li"), b = document.createElement("button");
    b.textContent = "Switch off";
    b.setAttribute("aria-label", `Switch off ${s}`);
    b.onclick = async () => { await send({ t: "disable", site: s }); list(); };
    li.append(s, b);
    return li;
  }));
}

readSettings().then((s) => { $("server").value = s.server; $("key").value = s.key; $("speak").checked = s.speak;
  $<HTMLSelectElement>("mode").value = s.mode; $("wake").value = s.wake; $("follow").checked = s.followUp; $("learn").checked = s.learn;
  for (const id of ["server", "key", "speak", "mode", "wake", "follow", "learn", "save"]) $(id).disabled = false;      // not before, or typing is lost
});
async function signedIn(): Promise<void> {
  const { signedIn } = await send({ t: "learning" });
  $("signout").hidden = !signedIn;
  $("connect").hidden = signedIn;
  $("code").hidden = signedIn;
  tell("learnstate", signedIn ? "This browser is signed in." : "Not signed in: nothing is learned until it is.", signedIn);
}
$("connect").onclick = async () => {
  const r = await send({ t: "connect", code: $("code").value });
  $("code").value = "";
  tell("connected", r?.error ? r.error.replace(/^Error: /, "") : "Signed in.", !r?.error);
  signedIn();
};
$("signout").onclick = async () => { await send({ t: "signout" }); tell("connected", "Signed out.", true); signedIn(); };
list();
signedIn();
if (location.hash === "#microphone") $("allow").focus();
