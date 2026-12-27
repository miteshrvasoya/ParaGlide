// The broking mock. It knows nothing about AirHail. Buttons such as Buy, Sell, Add money and
// Cancel only show a notice: the mock cannot place a trade or move money.
(function () {
  const D = window.TRADE;
  const { esc, inr, has, sum, tag } = Kit;
  const pages = {};
  const k = Kit.create({ name: "TradeFolio", home: "/explore", pages });
  const money = (n) => "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const pct = (n) => `<span class="${n >= 0 ? "pos" : "neg"}">${n >= 0 ? "+" : ""}${n.toFixed(2)}%</span>`;
  const signed = (n) => `<span class="${n >= 0 ? "pos" : "neg"}">${n >= 0 ? "+" : "-"}${money(Math.abs(n))}</span>`;
  const value = (h) => h.qty * D.bySym[h.symbol].price;
  const invested = (h) => h.qty * h.avg;
  const dayPnl = (h) => h.qty * (D.bySym[h.symbol].price - D.bySym[h.symbol].prev);
  const stockLink = (s) => `<a href="#/stock?symbol=${s}">${s}</a>`;
  const mock = (what) => () => k.toast(`Mock: ${what}. Nothing was sent.`);

  Object.assign(pages, {
    "/explore"() {
      const sorted = [...D.stocks].sort((a, b) => b.change - a.change);
      k.page("Explore", `<div class="cards">${D.indices.map((i) => `<div class="card"><div>${i.name}</div><b>${i.value.toLocaleString("en-IN")}</b><small>${pct(i.change)}</small></div>`).join("")}</div>
        <h2>Top gainers</h2>${k.table([{ label: "Stock", html: (r) => `${stockLink(r.symbol)} ${esc(r.name)}` }, { label: "Price", num: true, get: (r) => money(r.price) }, { label: "Change", num: true, html: (r) => pct(r.change) }], sorted.slice(0, 5))}
        <h2>Top losers</h2>${k.table([{ label: "Stock", html: (r) => `${stockLink(r.symbol)} ${esc(r.name)}` }, { label: "Price", num: true, get: (r) => money(r.price) }, { label: "Change", num: true, html: (r) => pct(r.change) }], sorted.slice(-5).reverse())}`, "Explore");
    },
    "/holdings"(q) {
      const rows = D.holdings.filter((h) => has(D.bySym[h.symbol].sector, q.sector) && (!q.result || (q.result === "profit" ? value(h) >= invested(h) : value(h) < invested(h))));
      k.page("Holdings", k.filters([{ name: "sector", label: "Sector", options: [...new Set(D.holdings.map((h) => D.bySym[h.symbol].sector))] }, { name: "result", label: "Showing", options: ["profit", "loss"] }], q)
        + `<div class="totals">Current ${money(sum(rows, value))} · Invested ${money(sum(rows, invested))} · Returns ${signed(sum(rows, value) - sum(rows, invested))} · Today ${signed(sum(rows, dayPnl))}</div>`
        + k.table([{ label: "Stock", html: (h) => `${stockLink(h.symbol)} ${esc(D.bySym[h.symbol].name)}` }, { label: "Qty", num: true, get: (h) => h.qty }, { label: "Avg", num: true, get: (h) => money(h.avg) },
          { label: "LTP", num: true, get: (h) => money(D.bySym[h.symbol].price) }, { label: "Current", num: true, get: (h) => money(value(h)) },
          { label: "Returns", num: true, html: (h) => signed(value(h) - invested(h)) }], rows), "Holdings");
      k.wireFilters("/holdings");
    },
    "/positions"() {
      k.page("Positions", k.table([{ label: "Stock", html: (p) => stockLink(p.symbol) }, { label: "Type", get: (p) => p.type }, { label: "Qty", num: true, get: (p) => p.qty },
        { label: "Avg", num: true, get: (p) => money(p.avg) }, { label: "P&L", num: true, html: (p) => signed(p.qty * (D.bySym[p.symbol].price - p.avg)) }], D.positions), "Positions");
    },
    "/orders"(q) {
      const rows = D.orders.filter((o) => (!q.status || o.status === q.status) && (!q.side || o.side === q.side) && has(o.symbol, q.symbol));
      k.page("Orders", k.filters([{ name: "status", label: "Status", options: ["pending", "executed", "cancelled"] }, { name: "side", label: "Side", options: ["Buy", "Sell"] }, { name: "symbol", label: "Stock" }], q)
        + k.table([{ label: "Order", get: (o) => o.id }, { label: "Date", get: (o) => o.date }, { label: "Stock", html: (o) => stockLink(o.symbol) }, { label: "Side", get: (o) => o.side },
          { label: "Qty", num: true, get: (o) => o.qty }, { label: "Price", num: true, get: (o) => money(o.price) }, { label: "Status", html: (o) => tag(o.status) },
          { label: "", html: (o) => o.status === "pending" ? `<button class="btn ghost small" type="button" data-cancel="${o.id}">Cancel order</button>` : "" }], rows), "Orders");
      k.wireFilters("/orders");
      document.querySelectorAll("[data-cancel]").forEach((b) => b.addEventListener("click", mock("order cancelled")));
    },
    "/watchlist"() {
      k.page("Watchlist", k.table([{ label: "Stock", html: (s) => `${stockLink(s.symbol)} ${esc(s.name)}` }, { label: "Price", num: true, get: (s) => money(s.price) }, { label: "Change", num: true, html: (s) => pct(s.change) }],
        D.watchlist.map((x) => D.bySym[x])), "Watchlist");
    },
    "/stock"(q) {
      const s = D.bySym[String(q.symbol || "").toUpperCase()];
      if (!s) return k.page("Stock not found", `<p>No stock ${esc(q.symbol)}.</p>`);
      const h = D.holdings.find((x) => x.symbol === s.symbol);
      k.page(`${s.name} (${s.symbol})`, `<div class="cards"><div class="card"><div>Last price</div><b>${money(s.price)}</b><small>${pct(s.change)} today</small></div>
        <div class="card"><div>52 week range</div><b>${s.low52} – ${s.high52}</b><small>${esc(s.sector)}</small></div>
        <div class="card"><div>You hold</div><b>${h ? h.qty : 0}</b><small>${h ? "avg " + money(h.avg) : "not in holdings"}</small></div></div>
        <div class="row-actions"><button class="btn buy" id="s-buy" type="button">Buy</button><button class="btn sell" id="s-sell" type="button">Sell</button></div>`, "Explore › Stock");
      Kit.$("#s-buy").addEventListener("click", mock("buy order"));
      Kit.$("#s-sell").addEventListener("click", mock("sell order"));
    },
    "/sips"() {
      k.page("SIPs", k.table([{ label: "Fund", get: (s) => s.fund }, { label: "Amount", num: true, get: (s) => money(s.amount) }, { label: "Next instalment", get: (s) => s.next }, { label: "Status", html: (s) => tag(s.status) }], D.sips)
        + `<div class="row-actions"><button class="btn" id="sip-new" type="button">Start a SIP</button></div>`, "SIPs");
      Kit.$("#sip-new").addEventListener("click", mock("SIP started"));
    },
    "/funds"() {
      const f = D.funds;
      k.page("Funds", `<div class="cards"><div class="card"><div>Available to trade</div><b>${money(f.available)}</b></div><div class="card"><div>Used margin</div><b>${money(f.used)}</b></div>
        <div class="card"><div>Withdrawable</div><b>${money(f.withdrawable)}</b></div></div>
        <div class="row-actions"><button class="btn" id="f-add" type="button">Add money</button><button class="btn ghost" id="f-out" type="button">Withdraw</button></div>`, "Funds");
      Kit.$("#f-add").addEventListener("click", mock("money added"));
      Kit.$("#f-out").addEventListener("click", mock("withdrawal requested"));
    },
    "/statements"() {
      k.page("Statements", `<p>Reports are made in the background.</p>` + (D.reports.length ? k.table([{ label: "Statement", get: (r) => r.title }, { label: "Created", get: (r) => r.created },
        { label: "Rows", num: true, get: (r) => r.rows }, { label: "", html: (r) => `<a href="${r.url}" download="${esc(r.filename)}">Download CSV</a>` }], D.reports) : `<p class="empty">No statements yet.</p>`), "Statements");
    },
    "/profile"() {
      k.page("Profile", `<form class="form"><label for="p-name">Name</label><input id="p-name" value="${esc(D.user.name)}"><label for="p-id">Client ID</label><input id="p-id" value="${esc(D.user.client)}">
        <label for="p-mail">Email</label><input id="p-mail" value="${esc(D.user.email)}"></form>`, "Profile");
    },
  });
  window.TradeApp = { go: k.go, toast: k.toast, money, value, invested, dayPnl };
  k.render();
})();
