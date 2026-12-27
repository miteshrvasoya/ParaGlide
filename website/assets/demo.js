// A small accounting app and a small imitation of AirHail's matcher, all in the page.
{
  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
  const money = (n) => "₹" + n.toLocaleString("en-IN");
  const day = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const nice = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); };
  const now = new Date(), back = (n) => day(new Date(now.getFullYear(), now.getMonth(), now.getDate() - n));

  // -- invented data
  const SUPPLIERS = ["Apex Traders", "Krishna Agencies", "Mehta Stores", "Om Stores"], CUSTOMERS = ["Ravi Sharma", "Asha Verma", "Blue Sky Stores", "Royal Bazaar"];
  const make = (names, from, seed, n) => Array.from({ length: n }, (_, i) => {
    const age = Math.round(i * 66 / n), st = (i * 7 + seed) % 5;
    return { no: String(from - i), date: back(age), party: names[(i * 3 + (i >> 2)) % names.length], amount: 1200 + (i * 7919 + seed * 991) % 21000, status: st < 2 ? "paid" : st < 4 || age < 30 ? "unpaid" : "overdue" };
  });
  const DATA = { sales: make(CUSTOMERS, 1064, 2, 44), purchases: make(SUPPLIERS, 512, 1, 40) };
  const STOCK = [["A4 paper ream", 12, 40], ["Blue pen box", 85, 30], ["Stapler", 9, 10], ["Printer ink", 31, 15], ["Desk lamp", 4, 8]];
  const SCREENS = { dashboard: "Dashboard", sales: "Sales invoices", purchases: "Purchase bills", customers: "Customers", stock: "Stock" };

  // -- the app
  let shown = { screen: "dashboard", params: {} };
  const rows = (screen, p) => DATA[screen].filter((r) => (!p.party || r.party === p.party) && (!p.status || r.status === p.status || p.status === "unpaid" && r.status === "overdue")
    && (!p.from || r.date >= p.from) && (!p.to || r.date <= p.to) && (!p.number || r.no === p.number));
  function table(head, body) {
    const t = el("table"), tr = t.createTHead().insertRow(), b = t.createTBody();
    head.forEach(([h, c]) => { const th = el("th", c, h); th.scope = "col"; tr.append(th); });
    for (const r of body) { const x = b.insertRow(); r.forEach((v, i) => { const td = x.insertCell(); td.className = head[i][1] || ""; td.append(v); }); }
    return t;
  }
  function open(screen, params = {}) {
    shown = { screen, params };
    $("#menu").replaceChildren(...Object.entries(SCREENS).map(([id, name]) => { const b = el("button", "", name); b.type = "button"; if (id === screen) b.setAttribute("aria-current", "page"); b.onclick = () => open(id); return b; }));
    const s = $("#screen"), h = el("h4", "", SCREENS[screen]); s.replaceChildren(h); s.scrollTop = 0;
    if (DATA[screen]) {
      const label = { party: (v) => v, status: (v) => v, number: (v) => "No. " + v };
      const chips = Object.keys(label).filter((k) => params[k]).map((k) => el("span", "", label[k](params[k])));
      if (params.from) chips.push(el("span", "", params.from === params.to ? nice(params.from) : `${nice(params.from)} to ${nice(params.to)}`));
      const list = rows(screen, params), total = list.reduce((a, r) => a + r.amount, 0);
      s.append(el("div", "chips", ...(chips.length ? chips : ["No filters"])), el("p", "", `${list.length} ${list.length === 1 ? "record" : "records"}, ${money(total)}`),
        table([["No."], ["Date", "opt"], [screen === "sales" ? "Customer" : "Supplier"], ["Status"], ["Amount", "n"]], list.slice(0, 30).map((r) => [r.no, nice(r.date), r.party, el("span", "st " + r.status, r.status), money(r.amount)])));
    } else if (screen === "stock") s.append(table([["Item"], ["In stock", "n"], ["Reorder below", "n"]], STOCK.filter((x) => !params.low || x[1] < x[2]).map((r) => r.map(String))));
    else if (screen === "customers") s.append(table([["Customer"], ["Unpaid", "n"]], CUSTOMERS.map((c) => [c, money(rows("sales", { party: c, status: "unpaid" }).reduce((a, r) => a + r.amount, 0))])));
    else {
      const sum = (k, p) => money(rows(k, p).reduce((a, r) => a + r.amount, 0)), [from, to] = PERIODS["this month"]();
      const card = (n, v) => el("div", "", n, el("b", "", v));
      s.append(el("div", "big", card("Sales this month", sum("sales", { from, to })), card("Customers owe you", sum("sales", { status: "unpaid" })), card("You owe suppliers", sum("purchases", { status: "unpaid" }))), el("p", "", "Start with the first lesson above, or type a command below."));
    }
  }

  // -- the matcher
  const month = (n) => { const a = new Date(now.getFullYear(), now.getMonth() + n, 1), b = new Date(now.getFullYear(), now.getMonth() + n + 1, 0); return [day(a), day(b)]; };
  const PERIODS = { "this month": () => month(0), "last month": () => month(-1), today: () => [back(0), back(0)], yesterday: () => [back(1), back(1)] };
  const WORDS = [
    [/\b(pichle mahine|last month)( ke| ki| ka)?\b/, "dates", "last month"], [/\b(is mahine|this month)( ke| ki| ka)?\b/, "dates", "this month"], [/\b(aaj|today)( ke| ki| ka)?\b/, "dates", "today"], [/\byesterday\b/, "dates", "yesterday"],
    [/\b(purchase (bills?|invoices?|orders?)|vendor bills?|bills?|purchases)\b/, "screen", "purchases"], [/\b(sales invoices?|sales bills?|invoices?)\b/, "screen", "sales"],
    [/\b(customers?)\b/, "screen", "customers"], [/\b(stock|inventory|items?)\b/, "screen", "stock"], [/\b(dashboard|home)\b/, "screen", "dashboard"], [/\b(sales|bikri|revenue)\b/, "screen", "sales"],
    [/\b(unpaid|pending|outstanding)\b/, "status", "unpaid"], [/\boverdue\b/, "status", "overdue"], [/\bpaid\b/, "status", "paid"], [/\b(running low|low)\b/, "low", true],
    ...[...SUPPLIERS, ...CUSTOMERS].map((n) => [new RegExp("\\b" + n.toLowerCase() + "\\b"), "party", n]), [/\bapex\b/, "party", "Apex Traders"], [/\bravi\b/, "party", "Ravi Sharma"], [/\basha\b/, "party", "Asha Verma"],
    [/\b\d{3,5}\b/, "number", null],
  ];
  const NAMES = { screen: "screen", party: "name", status: "status", dates: "dates", number: "number", low: "filter" };

  function understand(text) {
    const low = text.toLowerCase(), used = [], got = {};
    for (const [re, role, value] of WORDS) {
      const m = re.exec(low);
      if (!m || got[role] !== undefined || used.some((u) => m.index < u.end && u.at < m.index + m[0].length)) continue;
      got[role] = value === null ? m[0] : value; used.push({ at: m.index, end: m.index + m[0].length, role });
    }
    used.sort((a, b) => a.at - b.at);
    const parts = []; let i = 0;
    for (const u of used) { if (text.slice(i, u.at).trim()) parts.push([text.slice(i, u.at).trim()]); parts.push([text.slice(u.at, u.end), NAMES[u.role]]); i = u.end; }
    if (text.slice(i).trim()) parts.push([text.slice(i).trim()]);
    const params = {};
    for (const k of ["party", "status", "number"]) if (got[k]) params[k] = got[k];
    if (got.dates) [params.from, params.to] = PERIODS[got.dates]();
    if (got.low) params.low = true;
    const plan = (o) => ({ parts, how: "Instant matcher", ...o });
    const order = /\b(?:create|make|raise)\b.*\border\b.*?\b(\d+)\b\s+(.+?)\s+from\s+/.exec(low);
    if (order && got.party) return plan({ kind: "order", call: ["act", { name: "createPurchaseOrder", params: { supplier: got.party, product: order[2], quantity: +order[1] } }] });
    if (/\breport\b/.test(low)) return plan({ kind: "report", call: ["start", { task: "generateReport", params }] });
    if (/\b(only|just|sirf)\b/.test(low) && (got.status || got.party || got.dates) && DATA[shown.screen]) return plan({ kind: "open", how: "Language model (imitated here)", call: ["navigate", { screen: shown.screen, params: { ...shown.params, ...params } }] });
    if (/\b(delete|pay|send|cancel|change|remove)\b/.test(low)) return { parts, kind: "lost" };
    if (/\b(total|how much|how many|kitni|kitna|what (were|was|are|is)|who)\b/.test(low) && (DATA[got.screen] || got.screen === "stock")) return plan({ kind: "ask", call: ["query", { name: got.screen === "stock" ? "lowStock" : got.screen + "Total", params }] });
    const screen = got.screen || (got.party ? (SUPPLIERS.includes(got.party) ? "purchases" : "sales") : null);
    return screen ? plan({ kind: "open", call: ["navigate", { screen, params }] }) : { parts, kind: "lost" };
  }

  // -- what happened
  let answerYes, timer, always = false;
  const wait = (ms) => new Promise((r) => { timer = setTimeout(r, ms); });
  const tell = (t) => { $("#answer").textContent = t; };
  function log(plan, spent) {
    $("#words").replaceChildren(...plan.parts.map(([w, role]) => { const s = el("span", role ? "" : "x", w); if (role) s.append(el("small", "", role)); return s; }));
    $("#facts").replaceChildren(...(plan.how ? ["Understood by", plan.how, "Time to match", spent] : []).map((t, i) => el(i % 2 ? "dd" : "dt", "", t)));
    $("#call").textContent = plan.call ? plan.call[0] + " " + JSON.stringify(plan.call[1], null, 2) : "";
  }
  async function run(text) {
    text = text.trim(); if (!text) return;
    if (answerYes) answerYes(false);
    if (always) {
      const m = /^(hey|hi|ok|okay)[\s,]+acme\b[\s,.:]*/i.exec(text);
      if (!m) { log({ parts: [[text]] }); tell("Ignored. It didn't start with \"Hey Acme\"."); return done("ignored"); }
      text = text.slice(m[0].length); if (!text) { log({ parts: [["Hey Acme"]] }); return tell("Yes? Now say the command after the wake word."); }
    }
    const t = performance.now(), plan = understand(text), ms = performance.now() - t;
    log(plan, plan.how === "Instant matcher" ? (ms < 1 ? "under 1 ms" : Math.round(ms) + " ms") : "2 to 7 s in the real one");
    if (plan.kind === "lost") return tell("This small demo doesn't know that one. The real AirHail would ask its language model.");
    const p = plan.call[1].params;
    if (plan.kind === "open") { open(plan.call[1].screen, p); tell(`Opening ${SCREENS[plan.call[1].screen]}${p.status ? ", " + p.status : ""}.`); }
    if (plan.kind === "ask") {
      if (plan.call[1].name === "lowStock") tell(`${STOCK.filter((x) => x[1] < x[2]).length} items are running low.`);
      else { const k = plan.call[1].name === "salesTotal" ? "sales" : "purchases", l = rows(k, p); tell(`${k === "sales" ? "Sales" : "Purchases"} were ${money(l.reduce((a, r) => a + r.amount, 0))} from ${l.length} ${l.length === 1 ? "record" : "records"}.`); }
    }
    if (plan.kind === "order") {
      tell("Waiting for your yes.");
      $("#askq").textContent = `Create a purchase order: ${p.quantity} ${p.product} from ${p.supplier}?`; $("#ask").hidden = false;
      const yes = await new Promise((r) => { answerYes = r; if (!touring) $("#yes").focus(); });
      answerYes = null; $("#ask").hidden = true;
      if (!yes) return tell("Okay, nothing was created.");
      DATA.purchases.unshift({ no: String(Math.max(...DATA.purchases.map((r) => +r.no)) + 1), date: back(0), party: p.supplier, amount: p.quantity * 260, status: "unpaid" });
      open("purchases", { party: p.supplier }); tell("Created. It's the first row in the list.");
    }
    if (plan.kind === "report") {
      tell("Started. You can keep working."); const job = $("#job"), bar = el("i"); job.replaceChildren("Making the report", bar); job.hidden = false; bar.style.width = "8%";
      let n = 8; const id = setInterval(() => { n += 23; bar.style.width = Math.min(n, 100) + "%"; if (n >= 100) { clearInterval(id); job.replaceChildren("The report is ready."); setTimeout(() => { job.hidden = true; }, 5000); } }, 700);
    }
    done(plan.kind === "open" && plan.how !== "Instant matcher" ? "follow" : plan.kind === "open" && /dikhao|kholo|mahine/i.test(text) ? "hindi" : plan.kind, plan);
  }

  // -- lessons
  const LESSONS = [
    ["Open a screen", "Skip the menu. Say where you want to be:", "Open purchase bills", (k) => k === "open"],
    ["Add filters", "Put the filters in the same sentence. Watch each word find its place:", "Show unpaid bills from Apex Traders last month", (k, p) => k === "open" && !!p.call[1].params.party && !!(p.call[1].params.from || p.call[1].params.status)],
    ["Ask a question", "You don't have to open anything to get a number:", "What were total sales this month?", (k) => k === "ask"],
    ["Use Hinglish", "Mix languages the way people do:", "Pichle mahine ke sales invoices dikhao", (k) => k === "hindi"],
    ["Follow up", "Change what's on screen. This is where the language model helps:", "Only the unpaid ones", (k) => k === "follow"],
    ["Say yes first", "Commands that change data ask before they act:", "Create a purchase order for 50 A4 paper reams from Apex Traders", (k) => k === "order"],
    ["Wake word", "It now hears everything and ignores this sentence. Then put \"Hey Acme\" in front:", "Hey Acme, open stock", (k) => k === "open" || k === "ask"],
  ];
  const passed = new Set(); let lesson = 0, touring = false, next;
  function teach(n) {
    clearTimeout(next); lesson = n; always = n === 6;
    $("#ear").textContent = always ? "Waiting for \"Hey Acme\"" : "";
    $("#lessons").replaceChildren(...LESSONS.map(([name], i) => { const b = el("button", passed.has(i) ? "done" : "", name); b.type = "button"; if (i === n) b.setAttribute("aria-current", "step"); b.onclick = () => { stopTour(); teach(i); }; return el("li", "", b); }));
    const c = $("#coach"); if (n >= LESSONS.length) { c.textContent = "You can fly. Try your own sentences, or add AirHail to your app."; $("#doit").hidden = true; return; }
    $("#doit").hidden = false; c.replaceChildren(LESSONS[n][1] + " ", el("q", "", n === 6 ? "Open stock" : LESSONS[n][2]));
    const list = document.querySelector(".lessons"), b = $("#lessons").children[n]; list.scrollTo({ left: b.offsetLeft - list.offsetLeft - 20 });
  }
  function done(kind, plan) {
    if (lesson < LESSONS.length && kind !== "ignored" && LESSONS[lesson][3](kind, plan)) { passed.add(lesson); if (!touring) { clearTimeout(next); next = setTimeout(teach, 1500, lesson + 1); } }
    if (kind === "ignored" && lesson === 6) $("#coach").replaceChildren("Ignored, as it should be. Now say: ", el("q", "", LESSONS[6][2]));
  }
  const slow = !matchMedia("(prefers-reduced-motion: reduce)").matches; let turn = 0;
  async function type(text) {
    const mine = turn, box = $("#cmd"); box.value = "";
    if (slow) for (const ch of text) { box.value += ch; await wait(32); if (mine !== turn) return false; } else box.value = text;
    await wait(350); if (mine !== turn) return false;
    box.value = ""; run(text); return true;
  }
  function stopTour() { turn++; clearTimeout(timer); touring = false; $("#cmd").value = ""; $("#tour").textContent = "Play the whole tour"; if (answerYes) answerYes(false); }
  async function tour() {
    stopTour(); touring = true; $("#tour").textContent = "Stop the tour"; passed.clear(); open("dashboard");
    const mine = turn;
    for (let i = 0; i < LESSONS.length; i++) {
      teach(i); await wait(1300); if (mine !== turn) return;
      if (i === 6) { if (!(await type("Open stock"))) return; await wait(2300); if (mine !== turn) return; }
      if (!(await type(LESSONS[i][2]))) return;
      if (i === 5) { await wait(2400); if (mine !== turn) return; answerYes?.(true); }
      await wait(3200); if (mine !== turn) return;
    }
    stopTour(); teach(LESSONS.length);
  }
  $("#tour").onclick = () => (touring ? stopTour() : tour());
  $("#doit").onclick = async () => { const n = lesson; stopTour(); if (n === 6 && !/Ignored/.test($("#coach").textContent)) { await type("Open stock"); return; } type(LESSONS[n][2]); };
  $("#form").onsubmit = (e) => { e.preventDefault(); const t = $("#cmd").value; stopTour(); run(t); };
  $("#cmd").addEventListener("pointerdown", () => { if (touring) stopTour(); });
  $("#yes").onclick = () => answerYes?.(true); $("#no").onclick = () => { answerYes?.(false); $("#cmd").focus(); };

  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition, talk = $("#talk");
  if (Speech) {
    talk.hidden = $("#micnote").hidden = false; let ear;
    talk.onclick = () => {
      if (ear) return ear.stop();
      stopTour(); ear = new Speech(); ear.lang = "en-IN"; ear.interimResults = true; talk.classList.add("on"); tell("Listening...");
      let text = "";
      ear.onresult = (e) => { text = [...e.results].map((r) => r[0].transcript).join(""); $("#cmd").value = text; };
      ear.onerror = (e) => tell(e.error === "no-speech" ? "Nothing was heard. Try again." : "Speech recognition isn't available here. You can type instead.");
      ear.onend = () => { ear = null; talk.classList.remove("on"); $("#cmd").value = ""; if (text) run(text); };
      ear.start();
    };
  }
  open("dashboard"); teach(0);
  log({ parts: [["Your"], ["words", "screen"], ["land"], ["here", "filter"]] }); tell("Give a command to see it taken apart.");
}
