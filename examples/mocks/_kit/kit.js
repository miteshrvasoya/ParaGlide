// A few helpers shared by the pilot mock apps: hash routing, filter forms, tables, toasts.
// The mock apps know nothing about AirHail; each one's airhail-setup.js adds voice on top.
(function () {
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const inr = (n) => "₹" + Math.round(n).toLocaleString("en-IN");
  const has = (s, part) => !part || String(s).toLowerCase().includes(String(part).toLowerCase());
  const inRange = (d, q) => (!q.from || d >= q.from) && (!q.to || d <= q.to);
  const sum = (rows, f) => rows.reduce((a, r) => a + (typeof f === "function" ? f(r) : r[f]), 0);
  const tag = (s, cls = s) => `<span class="tag ${esc(cls)}">${esc(s)}</span>`;

  /** Seeded numbers: the same data on every load. */
  function random(seed) {
    return () => {
      seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function create({ name, home, pages }) {
    const view = $("#view");
    const parse = () => {
      const [path, qs] = (location.hash.slice(1) || home).split("?");
      return { path, q: Object.fromEntries(new URLSearchParams(qs || "")) };
    };
    function go(path, query = {}) {
      const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== "" && v !== false && v !== null)).toString();
      const target = "#" + path + (qs ? "?" + qs : "");
      if (location.hash === target) render(); else location.hash = target;
    }
    function page(title, body, crumbs) {
      view.innerHTML = `<div class="crumbs">${esc(crumbs || "")}</div><h1>${esc(title)}</h1>${body}`;
      document.title = `${title} · ${name}`;
      document.querySelectorAll(".sidebar a").forEach((a) => {
        const on = location.hash.split("?")[0] === a.getAttribute("href");
        a.classList.toggle("active", on);
        if (on) a.closest(".group")?.classList.add("open");
      });
    }
    function filters(fields, q) {
      return `<form class="filters" data-filters>${fields.map((f) => {
        if (f.options) return `<label>${f.label}<select name="${f.name}"><option value="">Any</option>${f.options.map((o) => `<option ${q[f.name] === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>`;
        if (f.type === "checkbox") return `<label class="check"><input type="checkbox" name="${f.name}" ${q[f.name] ? "checked" : ""}> ${f.label}</label>`;
        return `<label>${f.label}<input name="${f.name}" type="${f.type || "text"}" value="${esc(q[f.name] || "")}" ${f.list ? `list="${f.list}"` : ""}></label>`;
      }).join("")}<button type="submit" class="btn">Apply</button> <a class="btn ghost" href="${location.hash.split("?")[0]}">Clear</a></form>`;
    }
    function wireFilters(path) {
      const form = $("[data-filters]");
      if (!form) return;
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const q = {};
        new FormData(form).forEach((v, k) => { if (v) q[k] = v === "on" ? "1" : v; });
        go(path, q);
      });
    }
    function table(cols, rows, limit = 50) {
      const shown = rows.slice(0, limit);
      return `<div class="meta">${rows.length} record${rows.length === 1 ? "" : "s"}${rows.length > limit ? `, showing ${limit}` : ""}</div>
        <table><thead><tr>${cols.map((c) => `<th class="${c.num ? "num" : ""}">${c.label}</th>`).join("")}</tr></thead>
        <tbody>${shown.map((r) => `<tr>${cols.map((c) => `<td class="${c.num ? "num" : ""}">${c.html ? c.html(r) : esc(c.get(r))}</td>`).join("")}</tr>`).join("")
          || `<tr><td colspan="${cols.length}" class="empty">Nothing matches these filters.</td></tr>`}</tbody></table>`;
    }
    function toast(text) {
      const t = document.createElement("div");
      t.className = "app-toast";
      t.textContent = text;
      document.body.appendChild(t);
      setTimeout(() => t.remove(), 3500);
    }
    function render() {
      const { path, q } = parse();
      (pages[path] || pages[home])(q);
      view.scrollTop = 0;
    }
    addEventListener("hashchange", render);
    document.querySelectorAll(".group-head").forEach((b) => b.addEventListener("click", () => b.parentElement.classList.toggle("open")));
    let clicks = 0;
    document.addEventListener("click", (e) => {
      if (e.target.closest("[data-airhail-widget]")) return;
      clicks++;
      const c = $("#clicks");
      if (c) c.textContent = clicks;
    }, true);
    return { go, page, filters, wireFilters, table, toast, render };
  }

  window.Kit = { $, esc, inr, has, inRange, sum, tag, random, create };
})();
