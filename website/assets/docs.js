{
  const $ = (s) => document.querySelector(s), el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  document.addEventListener("click", async (e) => {
    if (!e.target.matches?.(".copy")) return;
    const pre = e.target.parentElement.querySelector("pre");
    try { await navigator.clipboard.writeText(pre.textContent); e.target.textContent = "Copied"; }
    catch { getSelection().selectAllChildren(pre); e.target.textContent = "Press Ctrl+C"; }
    setTimeout(() => { e.target.textContent = "Copy"; }, 1800);
  });

  // search
  const q = $("#q"), hits = $("#hits"); let at = -1;
  const links = () => [...hits.querySelectorAll("a")];
  function find() {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean); at = -1; hits.hidden = !words.length; if (!words.length) return;
    const found = (window.DOCS || []).map((d) => {
      const h = d.h.toLowerCase(), x = d.x.toLowerCase(); let n = 0;
      for (const w of words) { const s = (h.includes(w) ? 10 : 0) + Math.min(4, x.split(w).length - 1); if (!s) return [0, d]; n += s; }
      return [n, d];
    }).filter((r) => r[0]).sort((a, b) => b[0] - a[0]).slice(0, 9);
    hits.replaceChildren(...found.map(([, d]) => {
      const a = el("a"), i = Math.max(0, d.x.toLowerCase().indexOf(words[0]) - 40); a.href = `${d.p}.html#${d.i}`; a.onclick = () => { hits.hidden = true; };
      a.append(el("b", "", d.h), el("small", "", (d.h === d.t ? "" : d.t + ": ") + (i ? "..." : "") + d.x.slice(i, i + 110))); return a;
    }));
    if (!found.length) hits.append(el("p", "", "Nothing found. Try a single word, such as token or wake."));
  }
  q.oninput = q.onfocus = find;
  q.onkeydown = (e) => {
    const l = links();
    if (e.key === "Escape") hits.hidden = true;
    else if (e.key === "Enter") { e.preventDefault(); (l[Math.max(at, 0)])?.click(); }
    else if (l.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); at = (at + (e.key === "ArrowDown" ? 1 : -1) + l.length) % l.length; l.forEach((a, i) => a.classList.toggle("at", i === at)); l[at].scrollIntoView({ block: "nearest" }); }
  };
  document.addEventListener("click", (e) => { if (!e.target.closest(".find")) hits.hidden = true; });
  document.addEventListener("keydown", (e) => { if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); q.focus(); } });

  // where am I on the page
  const toc = [...document.querySelectorAll(".toc a")], heads = toc.map((a) => document.getElementById(decodeURIComponent(a.hash.slice(1))));
  const mark = () => { let n = -1; heads.forEach((h, i) => { if (h && h.getBoundingClientRect().top < 130) n = i; }); toc.forEach((a, i) => a.classList.toggle("at", i === n)); };
  addEventListener("scroll", mark, { passive: true }); mark();
  $(".side [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });

  // the snippet builder
  if ($("#make")) {
    const list = $("#m-screens"), text = (v) => JSON.stringify(v).replace(/</g, "\\x3c");
    const camel = (t) => t.toLowerCase().replace(/[^a-z0-9]+(.)?/g, (_, c) => (c || "").toUpperCase()).replace(/^\d+/, "") || "screen";
    const path = (t) => "/" + (t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "screen");
    function row(title, on) {
      const r = el("div", "row"), i = el("input"); i.value = title; i.maxLength = 60; i.setAttribute("aria-label", "Screen title"); r.append(i);
      for (const [k, t] of [["name", "Name filter"], ["dates", "Dates"], ["status", "Status"]]) { const l = el("label"), c = el("input"); c.type = "checkbox"; c.dataset.k = k; c.checked = on.includes(k); l.append(c, t); r.append(l); }
      const x = el("button", "", "Remove"); x.type = "button"; x.onclick = () => { r.remove(); write(); }; r.append(x); list.append(r);
    }
    function write() {
      const listen = $("#m-listen").value, app = $("#m-app").value.trim() || "My app", ids = new Set(); $("#m-wakebox").hidden = listen !== "always";
      let s = `<script src="http://127.0.0.1:8780/sdk/airhail.js"><\/script>\n<script>\n  const pg = AirHail.init({\n    server: "http://127.0.0.1:8780",\n    key: "pk_local_dev",\n    app: { name: ${text(app)} },\n`;
      if (listen !== "push") s += `    listen: ${text(listen)},\n`;
      if (listen === "always") s += `    wakeWord: [${text($("#m-wake").value.trim() || "Hey " + app)}],\n`;
      s += "  });\n";
      for (const r of list.children) {
        const t = r.querySelector("input").value.trim(); if (!t) continue;
        const has = (k) => r.querySelector(`[data-k=${k}]`).checked, p = [];
        let id = camel(t); while (ids.has(id)) id += "2"; ids.add(id);
        if (has("name")) p.push('name: "string"'); if (has("dates")) p.push('from: "date", to: "date"');
        if (has("status")) p.push('status: { type: "enum", enum: ["paid", "unpaid"] }');
        s += `\n  pg.screen(${text(id)}, {\n    title: ${text(t)},\n` + (p.length ? `    params: {\n      ${p.join(",\n      ")},\n    },\n` : "")
          + `    open: (p) => { location.href = ${text(path(t))}${p.length ? ' + "?" + new URLSearchParams(p)' : ""}; },   // or your router\n  });\n`;
      }
      $("#m-out").textContent = s + "<\/script>";
    }
    row("Sales invoices", ["name", "dates", "status"]); row("Customers", ["name"]);
    $("#make").addEventListener("input", write); $("#make").onsubmit = (e) => e.preventDefault();
    $("#m-add").onclick = () => { row("New screen", []); write(); list.lastChild.querySelector("input").select(); }; write();
  }
}
