"use strict";
// Everything from the server is put on the page as text, never as HTML.
const $ = (id) => document.getElementById(id);
const REFRESH = 30000;
let days = 7, last = null, timer = 0, viewing = "", role = "";

// What each reason means, and what the admin can do about it.
const WHY = {
  not_understood: ["Not understood", "No screen or report matched, and no language model is set up to work it out."],
  unable: ["Nothing in your app for it", "AirHail told the person it can't do that. If people ask for it often, add a screen or action."],
  app_error: ["Your app couldn't do it", "The app answered with an error, or didn't have what was asked for."],
  model_down: ["Language model unavailable", "It was busy, over its limit, or unreachable. A backup model or a paid plan helps."],
  confused: ["Unusable answer from the model", "If this happens often, try another model."],
  gave_up: ["Took too many steps", "Describe that screen or action to AirHail, so it needs fewer steps."],
  server_error: ["Error in the voice server", "The server's log has the details."],
  too_many: ["Too many commands at once", "One person went over the limit per minute."],
  too_long: ["Command too long", "More than 1,000 characters."],
  speech_busy: ["Speech recognition was full", "Too many people spoke at once. A faster server helps."],
  misheard: ["Misheard", "AirHail asked “Did you say…?” and the person said no. Giving it your customers' and products' names helps."],
  speech_failed: ["Speech couldn't be turned into text", "The server's log has the details."],
  paused: ["Voice was switched off", "Someone switched voice off for your app, so commands were refused."],
  over_limit: ["Monthly limit reached", "Your app used all the voice commands in its plan for the month."],
};
const KINDS = { screen: "Screen", query: "Question", action: "Action", task: "Task", search: "Search", page: "Working on a page" };
const PATHS = { fast: ["Instant", "matched without a language model"], model: ["Language model", "worked out by the model"] };

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === "class" ? node.className = v : node.setAttribute(k, v);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const svg = (tag, props) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) node.setAttribute(k, v);
  return node;
};
const number = (n) => n.toLocaleString();
const percent = (x) => (x === null ? "–" : `${x === 1 ? 100 : Math.min(99.9, x * 100).toFixed(x > 0.995 ? 1 : 0)}%`);
const time = (ms) => (ms === null || ms === undefined ? "–" : ms < 950 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
const times = (n, one, many = one + "s") => `${number(n)} ${n === 1 ? one : many}`;
const date = (at, how) => new Date(at * 1000).toLocaleString(undefined, how);
const slotName = (d, b) => (d.step === 3600 ? date(b.at, { hour: "numeric", minute: "2-digit" })
  : date(b.at, { weekday: "short", day: "numeric", month: "short" }));
const thing = (x) => (x.target ? x.target
  : { screen: "Other screens, found in the menu", search: "Searches", page: "Filling in and pressing things on a page" }[x.kind] || KINDS[x.kind] || "–");
const none = (text) => el("p", { class: "empty" }, text);

function table(heads, rows) {
  const cell = (tag, c, i) => el(tag, heads[i].startsWith("#") ? { class: "num" } : {}, c);
  return el("table", {}, el("thead", {}, el("tr", {}, ...heads.map((h, i) => cell("th", h.replace("#", ""), i)))),
    el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c, i) => cell("td", c, i))))));
}

/** "▲ 3 points, better (yesterday by this time: 88%)" */
function change(now, before, unit, betterUp, show) {
  if (now === null || before === null || before === undefined || (unit === "%" && !before)) return "";
  const d = Math.round((unit === "%" ? now / before - 1 : now - before) * 100);
  const judged = d && betterUp !== null ? ((d > 0) === betterUp ? ", better" : ", worse") : "";
  const moved = d ? `${d > 0 ? "▲" : "▼"} ${unit === "%" ? `${Math.abs(d)}%` : times(Math.abs(d), "point")}${judged}` : "No change";
  return `${moved} (${days === 1 ? "yesterday by this time" : `${days} days before`}: ${show(before)})`;
}

function tiles(d) {
  const t = d.totals, b = d.before || {};
  const tile = (name, value, ...under) => el("div", {}, el("div", { class: "soft" }, name), el("div", { class: "value" }, value),
    ...under.filter(Boolean).map((u) => el("div", { class: "small" }, u)));
  $("tiles").replaceChildren(
    tile("Success rate", percent(t.rate), t.rate === null ? "" : `${number(t.worked)} of ${number(t.worked + t.failed)} tried`,
      change(t.rate, b.rate, "points", true, percent)),
    tile("Commands", number(t.commands), t.cancelled ? `${number(t.cancelled)} cancelled by the person` : "",
      change(t.commands, b.commands, "%", null, number)),
    tile("Typical time", time(t.typical_ms), t.slow_ms === null ? "" : `1 in 20 takes ${time(t.slow_ms)} or more`,
      change(t.typical_ms, b.typical_ms, "%", false, time)),
    tile(d.signed ? "People" : "Computers", number(t.people), d.signed ? "who gave a command"
      : "People aren't signed in to the voice server, so network addresses are counted"));
}

function chart(d) {
  const box = $("chart"), W = Math.max(280, box.clientWidth), H = 240, left = 40, bottom = 24, top = 8;
  const most = Math.max(...d.buckets.map((b) => b.worked + b.failed + b.cancelled));
  $("chart-title").textContent = d.step === 3600 ? "Commands per hour" : "Commands per day";
  if (!most) return box.replaceChildren(none("No commands in this period."));
  const unit = [1, 2, 5].flatMap((m) => [0, 1, 2, 3, 4, 5].map((p) => m * 10 ** p)).sort((a, b) => a - b).find((s) => most / s <= 4);
  const max = Math.ceil(most / unit) * unit, y = (v) => top + (H - bottom - top) * (1 - v / max);
  const slot = (W - left) / d.buckets.length, width = Math.max(2, Math.min(24, slot * 0.7));
  const pic = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": $("chart-title").textContent });
  for (let v = 0; v <= max; v += unit) {
    pic.append(svg("line", { class: "grid", x1: left, x2: W, y1: y(v), y2: y(v) }));
    const label = svg("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" });
    label.textContent = number(v);
    pic.append(label);
  }
  const every = Math.ceil((d.step === 3600 ? 62 : 58) / slot);
  d.buckets.forEach((b, i) => {
    const x = left + slot * i + (slot - width) / 2;
    const parts = ["worked", "cancelled", "failed"].filter((p) => b[p]);
    let sum = 0;
    parts.forEach((p, n) => {
      const low = y(sum) - (n ? 2 : 0);                 // a gap between the parts
      sum += b[p];
      const high = Math.min(y(sum), low - 1), r = n === parts.length - 1 ? Math.min(4, width / 2, low - high) : 0;
      pic.append(svg("path", { class: p, d: `M${x} ${low}V${high + r}Q${x} ${high} ${x + r} ${high}H${x + width - r}Q${x + width} ${high} ${x + width} ${high + r}V${low}Z` }));
    });
    if (i % every === 0) {
      const wide = i === 0 && slot < 58;                // the first label would hang over the axis
      const label = svg("text", { x: wide ? left : left + slot * (i + 0.5), y: H - 6, "text-anchor": wide ? "start" : "middle" });
      label.textContent = d.step === 3600 ? date(b.at, { hour: "numeric" }) : date(b.at, { day: "numeric", month: "short" });
      if (left + slot * (i + 0.5) + 24 < W || slot >= 58) pic.append(label);
    }
    const words = `${slotName(d, b)}: ${number(b.worked)} worked, ${number(b.failed)} failed, ${number(b.cancelled)} cancelled`;
    const spot = svg("rect", { class: "slot", x: left + slot * i, y: top, width: slot, height: H - bottom - top, tabindex: 0, role: "img", "aria-label": words });
    const show = () => tip(spot, d, b);
    spot.addEventListener("pointerenter", show); spot.addEventListener("focus", show);
    spot.addEventListener("pointerleave", hideTip); spot.addEventListener("blur", hideTip);
    pic.append(spot);
  });
  box.replaceChildren(pic);
}

function tip(spot, d, b) {
  const box = $("tip"), at = spot.getBoundingClientRect(), tried = b.worked + b.failed;
  const line = (p, name) => el("div", {}, el("i", { class: p }), `${name}: ${number(b[p])}`);
  box.replaceChildren(el("strong", {}, slotName(d, b)), line("failed", "Failed"), line("cancelled", "Cancelled"), line("worked", "Worked"),
    tried ? el("div", { class: "small" }, `Success rate ${percent(b.worked / tried)}`) : "");
  box.hidden = false;
  const x = at.left + at.width / 2 + 14;
  box.style.left = `${x + box.offsetWidth > innerWidth ? at.left + at.width / 2 - 14 - box.offsetWidth : x}px`;
  box.style.top = `${Math.max(8, at.top)}px`;
}
const hideTip = () => { $("tip").hidden = true; };

function bars(rows, kind) {
  const most = Math.max(...rows.map((r) => r.count));
  return el("ul", { class: `bars ${kind}` }, ...rows.map((r) => {
    const bar = el("div", { class: "bar" });
    bar.style.width = `${(r.count / most) * 100}%`;
    return el("li", {}, el("div", { class: "top" }, el("span", {}, r.name), el("b", {}, number(r.count))), bar,
      r.note ? el("div", { class: "small" }, r.note) : null);
  }));
}

function draw(d) {
  last = d;
  $("app").textContent = d.key;
  const notice = !d.on ? "This server isn't keeping any numbers (AIRHAIL_STATS_DAYS is 0)."
    : d.sample ? "Sample numbers. These commands were invented to show what the dashboard looks like." : "";
  $("notice").textContent = notice;
  $("notice").hidden = !notice;
  for (const b of $("ranges").children) b.setAttribute("aria-pressed", String(Number(b.dataset.days) === d.days));
  tiles(d);
  chart(d);
  $("chart-table").replaceChildren(table([d.step === 3600 ? "Hour" : "Day", "#Worked", "#Failed", "#Cancelled", "#Success rate"],
    d.buckets.map((b) => [slotName(d, b), number(b.worked), number(b.failed), number(b.cancelled),
      percent(b.worked + b.failed ? b.worked / (b.worked + b.failed) : null)]).reverse()));

  const why = d.reasons.filter((r) => r.result === "failed").map((r) => ({ count: r.count, name: (WHY[r.reason] || ["Other"])[0], note: (WHY[r.reason] || [])[1] }));
  $("reasons").replaceChildren(why.length ? bars(why, "why") : none(d.totals.commands ? "Nothing failed in this period." : "No commands in this period."));
  $("used").replaceChildren(d.used.length ? bars(d.used.map((u) => ({ count: u.count, name: thing(u),
    note: [u.target ? KINDS[u.kind] : "", u.failed ? `${number(u.failed)} failed` : ""].filter(Boolean).join(" · ") })), "")
    : none("No commands in this period."));

  const total = d.speed.reduce((n, s) => n + s.count, 0);
  $("speed").replaceChildren(total ? table(["How it was done", "#Share", "#Typical", "#Slowest 5%"], d.speed.map((s) => {
    const [name, note] = PATHS[s.path] || ["Other", ""];
    return [el("div", {}, name, el("div", { class: "small" }, note)), percent(s.count / total), time(s.typical_ms), time(s.slow_ms)];
  })) : none("No commands in this period."),
  total ? el("p", { class: "small" }, "For commands that worked, after the person stops talking. Waiting for their “yes” isn't counted.") : "");

  const t = d.totals, ends = Object.fromEntries(d.reasons.map((r) => [r.reason, r.count])), facts = [];
  if (t.commands) facts.push(`${percent(t.voice / t.commands)} of commands were spoken, the rest typed.`);
  const asked = (ends.unable || 0) + (ends.not_understood || 0);
  if (asked) facts.push(`${times(asked, "request")} asked for something your app can't do, or that AirHail couldn't match to anything in it. If people ask often, add a screen or action for it.`);
  if (t.words_only) facts.push(`${times(t.words_only, "command")} got an answer in words only, with nothing opened or done. Counted as worked. The model marks its refusals as failed, but may miss some.`);
  if (t.nothing_found) facts.push(`${times(t.nothing_found, "search", "searches")} found nothing. Counted as worked.`);
  if (t.unheard) facts.push(`${times(t.unheard, "recording")} had no speech in ${t.unheard === 1 ? "it" : "them"}. Not counted as commands. Many of these can mean microphone trouble.`);
  if (ends.declined) facts.push(`${times(ends.declined, "time")} the person answered No when asked to confirm.`);
  if (ends.stopped) facts.push(`${times(ends.stopped, "time")} the person pressed stop.`);
  if (ends.unanswered) facts.push(`${times(ends.unanswered, "confirmation")} got no answer.`);
  if (ends.page_closed) facts.push(`${times(ends.page_closed, "time")} the page was closed before the command finished.`);
  $("notes").replaceChildren(facts.length ? el("ul", { class: "facts" }, ...facts.map((f) => el("li", {}, f))) : none("No commands in this period."));

  $("recent").replaceChildren(d.recent.length ? table(["When", "What went wrong", "About", "Given by", ...(d.keeps_text ? ["What was said"] : [])],
    d.recent.map((r) => [date(r.at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }), (WHY[r.reason] || ["Other"])[0],
      r.kind ? thing(r) : "–", r.voice ? "Voice" : "Typing", ...(d.keeps_text ? [r.text || "–"] : [])])) : none("Nothing failed in this period."));
  $("kept").textContent = `Numbers are kept for ${times(d.keep_days, "day")}. `
    + (d.keeps_text ? `The words of failed commands are kept for ${Math.min(d.text_days, d.keep_days)} days.` : "What people say isn't kept.");
  $("fresh").textContent = `Updated ${new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
}

function door() {
  clearTimeout(timer);
  hideTip();
  last = null;
  viewing = "";
  $("manage").hidden = true;
  $("board").hidden = true;
  $("door").hidden = false;
  $("key").focus();
}

async function load() {
  clearTimeout(timer);
  const wanted = days;
  try {
    const r = await fetch(`/admin/api/summary?days=${wanted}&tz=${-new Date().getTimezoneOffset()}${viewing ? `&app=${encodeURIComponent(viewing)}` : ""}`);
    if (r.status === 401) return door();
    if (!r.ok) throw new Error(r.status);
    const d = await r.json();
    if (wanted !== days) return;                        // another period was picked meanwhile
    $("door").hidden = true;
    $("manage").hidden = true;
    $("board").hidden = false;
    $("back").hidden = !viewing;
    draw(d);
    setup();
  } catch (e) {
    if (last) $("fresh").textContent = "Can't reach the voice server. Trying again…";
    else { door(); $("refused").textContent = "Can't reach the voice server."; }
  }
  if (!$("board").hidden) timer = setTimeout(load, REFRESH);
}

$("sign-in").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("refused").textContent = "";
  let status = 0;
  try {
    status = (await fetch("/admin/api/sign-in", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: $("key").value, password: $("password").value }) })).status;
  } catch { /* unreachable */ }
  if (status === 200) { $("password").value = ""; return start(); }
  $("refused").textContent = { 0: "Can't reach the voice server.", 403: "That key and password don't match.", 429: "Too many tries. Wait a minute and try again.",
    503: "No admin has been set up on this server yet. See “Admin dashboard” in the integration guide." }[status] || "That didn't work. Please try again.";
});
const signOut = async () => { try { await fetch("/admin/api/sign-out", { method: "POST" }); } finally { door(); } };
$("out").addEventListener("click", signOut);
$("out-manage").addEventListener("click", signOut);
$("back").addEventListener("click", () => { viewing = ""; clearTimeout(timer); $("board").hidden = true; manage(); });
$("ranges").addEventListener("click", (e) => { if (e.target.dataset.days) { days = Number(e.target.dataset.days); load(); } });
$("as-table").addEventListener("click", () => {
  const on = $("chart").hidden = !$("chart").hidden;
  $("chart-table").hidden = !on;
  $("as-table").setAttribute("aria-pressed", String(on));
  $("as-table").textContent = on ? "Show as chart" : "Show as table";
  if (!on && last) chart(last);
});
let resizing = 0;
addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(() => { hideTip(); if (last && !$("chart").hidden) chart(last); }, 100); });

// -- apps and keys (the operator) ---------------------------------------------------
const send = (method, url, body) => fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
async function problem(r) {
  if (r.status === 401) { door(); return "Your sign-in ended. Please sign in again."; }
  try { return (await r.json()).detail || "That didn't work."; } catch { return "That didn't work."; }
}
const lines = (text) => text.split("\n").map((x) => x.trim()).filter(Boolean);

function reveal(title, values, note, box = $("made")) {
  box.replaceChildren(el("h2", {}, title), el("p", { class: "small" }, note),
    ...values.map(([name, value, why]) => el("div", {}, el("div", { class: "soft" }, name + (why ? ` · ${why}` : "")),
      el("div", { class: "value" }, el("code", {}, value),
        (() => { const b = el("button", { type: "button" }, "Copy"); b.onclick = async () => { try { await navigator.clipboard.writeText(value); b.textContent = "Copied"; } catch { b.textContent = "Select and copy it"; } }; return b; })()))),
    (() => { const b = el("button", { type: "button", class: "main" }, "I have saved these"); b.onclick = () => { box.hidden = true; box.replaceChildren(); }; return b; })());
  box.hidden = false;
  box.scrollIntoView({ block: "nearest" });
}

function appCard(a) {
  const act = (label, fn, cls = "") => { const b = el("button", { type: "button", ...(cls ? { class: cls } : {}) }, label); b.onclick = () => fn(b); return b; };
  const mine = a.source === "dashboard";
  const edit = el("textarea", { rows: String(Math.max(2, a.origins.length)), spellcheck: "false", "aria-label": `Allowed addresses of ${a.name}` });
  edit.value = a.origins.join("\n");
  edit.hidden = true;
  const note = el("p", { class: "refused", role: "alert" });
  const run = async (what, fn) => { note.textContent = ""; const r = await fn(); if (!r.ok) note.textContent = await problem(r); else await what(r); };
  const save = act("Save addresses", () => run(() => manage(), () => send("PATCH", `/admin/api/apps/${a.key}`, { origins: lines(edit.value) })));
  save.hidden = true;
  const buttons = [act("View numbers", () => { viewing = a.key; load(); })];
  if (mine) {
    buttons.push(act("Change addresses", (b) => { edit.hidden = save.hidden = !edit.hidden; b.textContent = edit.hidden ? "Change addresses" : "Cancel"; }),
      act(a.disabled ? "Turn on" : "Turn off", () => run(() => manage(), () => send("PATCH", `/admin/api/apps/${a.key}`, { disabled: !a.disabled }))),
      act("Monthly limit", () => {
        const answer = prompt(`Most voice commands ${a.name} may give per month (0 = no limit)`, String(a.monthly_limit || 0));
        if (answer === null) return;
        const n = Number(answer);
        if (!Number.isInteger(n) || n < 0) { note.textContent = "Give a whole number, 0 or more."; return; }
        return run(() => manage(), () => send("PATCH", `/admin/api/apps/${a.key}`, { monthly_limit: n }));
      }));
    if (a.signed) buttons.push(act("New secret", () => confirm(`Make a new secret for ${a.name}? Sign-in tokens made with the old one stop working at once, until your backend uses the new one.`)
      && run(async (r) => { reveal(`New secret for ${a.name}`, [["Secret", (await r.json()).secret, "only for your app's backend"]], "It isn't shown again."); manage(true); }, () => send("POST", `/admin/api/apps/${a.key}/rotate-secret`))));
    buttons.push(act("New dashboard password", () => confirm(`Make a new dashboard password for ${a.name}? The old one stops working.`)
      && run(async (r) => { reveal(`New dashboard password for ${a.name}`, [["App key", a.key], ["Password", (await r.json()).password]], "It isn't shown again."); manage(true); }, () => send("POST", `/admin/api/apps/${a.key}/reset-password`))),
      act("Delete", () => confirm(`Delete ${a.name}? Its key stops working at once and it can't be undone. Its numbers are kept until they expire.`)
        && run(() => manage(), () => send("DELETE", `/admin/api/apps/${a.key}`)), "danger"));
  }
  return el("div", { class: "appcard" + (a.disabled ? " off" : "") },
    el("div", { class: "top" }, el("b", {}, a.name), el("code", {}, a.key),
      el("span", { class: "badge" }, mine ? "made here" : "from .env"),
      el("span", { class: "badge" }, a.signed ? "signed tokens" : "no secret"),
      a.disabled ? el("span", { class: "badge" }, "turned off") : null,
      a.paused ? el("span", { class: "badge" }, "voice paused by the customer") : null,
      a.monthly_limit ? el("span", { class: "badge" }, `${number(a.monthly_limit)} commands a month`) : null),
    el("div", { class: "small" }, "Allowed from: ", ...a.origins.flatMap((o, i) => [i ? " · " : "", el("code", {}, o)])),
    mine ? el("div", { class: "small" }, `Made ${date(a.created, { day: "numeric", month: "short", year: "numeric" })}`
      + (a.has_admin ? "" : " · no dashboard password")) : el("div", { class: "small" }, "Set in the server's .env. Change it there."),
    edit, el("div", { class: "row" }, ...buttons, save), note);
}

async function manage(keepReveal) {
  clearTimeout(timer);
  const r = await fetch("/admin/api/apps");
  if (r.status === 401) return door();
  const d = await r.json();
  $("door").hidden = true;
  $("board").hidden = true;
  $("manage").hidden = false;
  if (!keepReveal) { $("made").hidden = true; $("made").replaceChildren(); }
  $("apps").replaceChildren(...d.apps.map(appCard));
  $("changes").replaceChildren(d.changes.length ? table(["When", "What", "App", "Details"], d.changes.map((c) => [
    date(c.at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }), c.action, c.key, c.note || "–"])) : none("Nothing yet."));
}

$("new-app").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("n-error").textContent = "";
  const r = await send("POST", "/admin/api/apps", { name: $("n-name").value, origins: lines($("n-origins").value), signed: $("n-signed").checked });
  if (!r.ok) { $("n-error").textContent = await problem(r); return; }
  const a = await r.json();
  $("new-app").reset();
  reveal(`${a.name} is ready`, [["App key", a.key, "goes in your web page"], ...(a.secret ? [["Secret", a.secret, "only for your app's backend, never in a page or in Git"]] : []),
    ["Dashboard password", a.password, `to see its numbers, sign in with the app key`]], "Save these now. The secret and the password are not shown again.");
  manage(true);
});

async function start() {
  const r = await fetch("/admin/api/me");
  if (r.status === 401) return door();
  role = (await r.json()).role;
  if (role === "operator" && !viewing) return manage();
  load();
}
start();

// -- an app's own setup (a customer signed in with their app key) -----------------------
const SNIPPETS = {
  "Script tag": (a) => `<script src="https://YOUR-AIRHAIL-SERVER/sdk/airhail.js"\n        data-key="${a.key}"${a.signed ? '\n        data-token="/airhail/token"' : ""}></script>\n<!-- your page then registers screens, questions and actions with AirHail.instance -->`,
  React: (a) => `import { AirHailProvider, useAirHailScreens } from "@airhail/react";\n\n<AirHailProvider options={{ server: "https://YOUR-AIRHAIL-SERVER", key: "${a.key}"${a.signed ? ",\n  getToken: () => fetch(\"/airhail/token\").then((r) => r.text())" : ""} }}>\n  <App />\n</AirHailProvider>\n\n// in a component that is always there:\nuseAirHailScreens({ invoices: { title: "Invoices", open: (p) => navigate("/invoices") } });`,
  Angular: (a) => `// main.ts\nbootstrapApplication(AppComponent, { providers: [\n  provideAirHail({ server: "https://YOUR-AIRHAIL-SERVER", key: "${a.key}"${a.signed ? ",\n    getToken: () => fetch(\"/airhail/token\").then((r) => r.text())" : ""} }),\n]});\n\n// in the root component's constructor:\nairhailScreen("invoices", { title: "Invoices", open: () => this.router.navigate(["/invoices"]) });`,
  Vue: (a) => `app.use(AirHailPlugin, { server: "https://YOUR-AIRHAIL-SERVER", key: "${a.key}"${a.signed ? ",\n  getToken: () => fetch(\"/airhail/token\").then((r) => r.text())" : ""} });\n\n// in the root component's setup():\nuseAirHailScreens({ invoices: { title: "Invoices", open: () => router.push("/invoices") } });`,
};
let snippet = "Script tag";

function copyButton(text) {
  const b = el("button", { type: "button" }, "Copy");
  b.onclick = async () => { try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; } catch { b.textContent = "Select and copy it"; } };
  return b;
}

async function setup() {
  if (role !== "app" || viewing) return $("setup").hidden = true;
  const r = await fetch("/admin/api/my/app");
  if (!r.ok) return;
  const a = await r.json(), mine = a.source === "dashboard";
  $("setup").hidden = false;

  // voice on or off, and the plan
  $("s-state").textContent = a.paused ? "voice is off" : "voice is on";
  $("s-voice").textContent = a.paused ? "Switch voice on" : "Switch voice off";
  $("s-voice").hidden = !mine;
  $("s-voice").onclick = async () => {
    $("s-voice-note").textContent = "";
    if (!a.paused && !confirm("Switch voice off for all your users? People already talking get a message that it is off.")) return;
    const res = await send("POST", "/admin/api/my/voice", { on: a.paused });
    if (res.ok) setup(); else $("s-voice-note").textContent = await problem(res);
  };
  const limit = a.monthly_limit, used = a.used_this_month;
  $("s-use").textContent = used === null ? "Usage isn't being counted on this server."
    : limit ? `${number(used)} of ${number(limit)} commands used this month.` : `${number(used)} commands this month. Your plan has no limit.`;
  $("s-bar").hidden = !(limit && used !== null);
  if (limit && used !== null) {
    const share = Math.min(1, used / limit);
    $("s-fill").style.width = `${Math.round(share * 100)}%`;
    $("s-bar").className = "meter" + (share >= 0.9 ? " near" : "");
    $("s-bar").setAttribute("aria-label", `${Math.round(share * 100)}% of the monthly limit used`);
  }

  // is it working?
  const mark = { ok: "✓", wrong: "✕", todo: "○" };
  $("s-checks").replaceChildren(...a.checks.map((c) => el("li", { class: c.state },
    el("span", { class: "mark", "aria-label": { ok: "done", wrong: "problem", todo: "not yet" }[c.state] }, mark[c.state]),
    el("div", {}, el("b", {}, c.title), el("div", { class: "small" }, c.detail)))));

  // setup: key, addresses, secret
  const password = el("input", { type: "password", autocomplete: "current-password", "aria-label": "Your dashboard password, to confirm a change" });
  const note = el("p", { class: "refused", role: "alert" });
  const edit = el("textarea", { rows: String(Math.max(2, a.origins.length)), spellcheck: "false", "aria-label": "Allowed addresses" });
  edit.value = a.origins.join("\n");
  const act = async (fn, after) => { note.textContent = ""; const res = await fn(); if (!res.ok) note.textContent = await problem(res); else await after(res); };
  const save = el("button", { type: "button", class: "main" }, "Save addresses");
  save.onclick = () => act(() => send("PATCH", "/admin/api/my/origins", { origins: lines(edit.value), password: password.value }), () => { password.value = ""; setup(); });
  const rotate = el("button", { type: "button" }, "Make a new secret");
  rotate.onclick = () => confirm("Make a new secret? Sign-in tokens made with the old one stop working at once, until your backend uses the new one.")
    && act(() => send("POST", "/admin/api/my/rotate-secret", { password: password.value }),
      async (res) => { password.value = ""; reveal("Your new secret", [["Secret", (await res.json()).secret, "only for your app's backend"]], "It isn't shown again.", $("made2")); setup(); });
  $("s-setup").replaceChildren(
    el("div", {}, el("div", { class: "soft" }, "App key · goes in your web page"), el("div", { class: "value" }, el("code", {}, a.key), copyButton(a.key))),
    el("div", {}, el("div", { class: "soft" }, "Signing secret · only for your backend, never in a page or in Git"),
      el("div", { class: "small" }, a.signed ? "You have one. It is shown only when it is made; make a new one if it is lost." : "This app doesn't use sign-in tokens.")),
    ...(mine ? [
      el("div", {}, el("label", { for: "x" }, "Addresses where it runs, one per line"), edit),
      el("div", {}, el("div", { class: "soft" }, "Your dashboard password, to confirm a change"), password),
      el("div", { class: "row" }, save, ...(a.signed ? [rotate] : [])), note]
      : [el("p", { class: "small" }, `Allowed from: ${a.origins.join(", ")}. These are set in the server's .env: ask whoever runs the server to change them.`)]));
  edit.id = "x";

  // how to add it
  $("s-tabs").replaceChildren(...Object.keys(SNIPPETS).map((name) => {
    const b = el("button", { type: "button", "aria-pressed": String(name === snippet) }, name);
    b.onclick = () => { snippet = name; setup(); };
    return b;
  }));
  $("s-code").textContent = SNIPPETS[snippet](a);

  $("s-changes").replaceChildren(a.changes.length ? table(["When", "What", "Details"], a.changes.map((c) => [
    date(c.at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }), c.action, c.note || "–"])) : none("No changes yet."));
}
