/** The button in the toolbar: switch AirHail on or off for this site. */
import { pattern, readSettings, siteOf } from "./shared";
declare const chrome: any;

const $ = (id: string) => document.getElementById(id) as HTMLElement;
const send = (m: any) => chrome.runtime.sendMessage(m);
const STATES: Record<string, string> = { idle: "Ready", connecting: "Connecting to your voice server...",
  offline: "Can't reach your voice server. Is it running?", listening: "Listening...", standby: "Waiting for your wake word", thinking: "Working..." };

let tab: any, site: string | undefined, on = false, timer = 0, agreed = false;

async function show(): Promise<void> {
  clearTimeout(timer);
  const r = await send({ t: "sites", tab: tab?.id });
  on = !!site && r.sites.includes(site);
  $("site").textContent = site ? new URL(site).host : "This page";
  $("off").hidden = on || !site;
  $("on").hidden = !on;
  $("never").hidden = !!site;
  agreed = !!r.consent;
  $("consent").hidden = agreed;
  ($("enable") as HTMLButtonElement).disabled = !agreed && !($("agree") as HTMLInputElement).checked;
  $("state").textContent = STATES[r.state] || r.state || "Reload the page if the button doesn't appear";
  ($("open") as HTMLButtonElement).disabled = !["idle", "listening", "standby", "thinking"].includes(r.state);
  $("guide").hidden = !r.learning;
  $("teach").hidden = !!r.learning;
  if (on) timer = window.setTimeout(show, 700);
}

$("agree").onchange = () => { ($("enable") as HTMLButtonElement).disabled = !($("agree") as HTMLInputElement).checked; };
$("enable").onclick = async () => {
  $("problem").textContent = "";
  if (!agreed) send({ t: "agree" });                 // the button works only once the box is ticked
  send({ t: "want", site });                         // no waiting: the browser's question needs this click
  const ok = await chrome.permissions.request({ origins: [pattern(site!)] });
  const r = ok ? await send({ t: "enable", site }) : { error: "The browser wasn't allowed to, so it stays off." };
  $("problem").textContent = r.error || "";
  show();
};
$("disable").onclick = async () => { await send({ t: "disable", site }); show(); };
$("open").onclick = async () => { await send({ t: "show", tab: tab.id }); window.close(); };
$("guide").onclick = async () => { await send({ t: "guide", tab: tab.id }); window.close(); };
$("settings").onclick = () => chrome.runtime.openOptionsPage();

(async () => {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  site = siteOf(tab?.url);
  const server = (await readSettings()).server;
  $("server").textContent = new URL(server).host;
  ($("privacy") as HTMLAnchorElement).href = `${server}/portal/privacy/`;
  show();
})();
