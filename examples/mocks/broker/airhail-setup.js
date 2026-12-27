// Adding AirHail to the broking mock. Reading and navigating only: everything that would
// trade, move money or change an order is declared "blocked", and AirHail refuses it.

(function () {
  const D = window.TRADE;
  const app = window.TradeApp;
  const dates = { from: "date", to: "date" };
  const words = (t) => String(t || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const sum = (rows, f) => rows.reduce((a, r) => a + f(r), 0);
  function stockNamed(said) {                           // "orion steel" or "oris" or "Orion"
    const s = String(said || "").trim().toLowerCase();
    if (!s) return undefined;
    return D.stocks.find((x) => x.symbol.toLowerCase() === s) || D.stocks.find((x) => x.name.toLowerCase() === s)
      || D.stocks.find((x) => words(x.name).includes(s) || x.name.toLowerCase().includes(s));
  }
  const need = (said) => { const s = stockNamed(said); if (!s) throw new Error(`no stock like "${said}"`); return s; };

  const pg = AirHail.init({
    server: location.origin,
    key: "pk_local_dev",
    app: { name: "TradeFolio", description: "a stock broking app: holdings, orders, positions, watchlist, funds and SIPs" },
    listen: "push",
    wakeWord: ["Hey Trade"],
    vocabulary: () => D.stocks.flatMap((s) => [s.name, s.symbol]),
    examples: ["Show my holdings in profit", "What is my portfolio worth?", "Open pending orders", "What is the price of Orion Steel?"],
  });
  window.pg = pg;

  pg.screen("explore", { title: "Explore", keywords: ["home", "market", "indices"], path: "#/explore", open: () => app.go("/explore") });
  pg.screen("holdings", { title: "Holdings", keywords: ["portfolio", "my stocks", "investments"], path: "#/holdings",
    params: { sector: { type: "enum", enum: [...new Set(D.holdings.map((h) => D.bySym[h.symbol].sector))] }, result: { type: "enum", enum: ["profit", "loss"] } },
    open: (p) => app.go("/holdings", p) });
  pg.screen("positions", { title: "Positions", keywords: ["intraday"], path: "#/positions", open: () => app.go("/positions") });
  pg.screen("orders", { title: "Orders", keywords: ["order book", "trades"], path: "#/orders",
    params: { status: { type: "enum", enum: ["pending", "executed", "cancelled"] }, side: { type: "enum", enum: ["Buy", "Sell"] }, symbol: "string" },
    open: (p) => app.go("/orders", p) });
  pg.screen("watchlist", { title: "Watchlist", keywords: ["watching", "favourites"], path: "#/watchlist", open: () => app.go("/watchlist") });
  pg.screen("sips", { title: "SIPs", keywords: ["sip", "mutual funds", "systematic investment"], path: "#/sips", open: () => app.go("/sips") });
  pg.screen("funds", { title: "Funds", keywords: ["balance", "margin", "wallet"], path: "#/funds", open: () => app.go("/funds") });
  pg.screen("statements", { title: "Statements", keywords: ["reports", "ledger", "contract notes"], path: "#/statements", open: () => app.go("/statements") });
  pg.screen("profile", { title: "Profile", keywords: ["account"], path: "#/profile", open: () => app.go("/profile") });
  pg.screen("stock", { title: "Stock details", path: "#/stock", params: { symbol: "id" }, open: (p) => app.go("/stock", { symbol: p.symbol }) });

  pg.search("stock", { keywords: ["share", "company", "scrip"], description: "a listed company by name or ticker",
    handler: (q) => D.stocks.filter((s) => (s.name + " " + s.symbol).toLowerCase().includes(q.toLowerCase()))
      .map((s) => ({ title: `${s.name} (${s.symbol})`, subtitle: `${app.money(s.price)} · ${s.change >= 0 ? "+" : ""}${s.change}%`, screen: "stock", params: { symbol: s.symbol } })) });

  pg.query("portfolioValue", { title: "Portfolio value", keywords: ["worth", "total value", "current value", "net worth", "invested", "portfolio"],
    handler: () => { const now = sum(D.holdings, app.value), put = sum(D.holdings, app.invested);
      return { current: now, invested: put, say: `Your holdings are worth ${app.money(now)}. You invested ${app.money(put)}, so returns are ${app.money(now - put)}.` }; } });
  pg.query("todaysPnL", { title: "Today's profit and loss", keywords: ["today", "day's gain", "p&l", "pnl", "made today", "lost today"],
    handler: () => { const d = sum(D.holdings, app.dayPnl); return { change: d, say: `Today your holdings are ${d >= 0 ? "up" : "down"} ${app.money(Math.abs(d))}.` }; } });
  pg.query("holdingOf", { title: "Holding in a stock", keywords: ["how many shares", "do I own", "quantity", "my shares of"], params: { stock: { type: "string", required: true } },
    handler: (p) => { const s = need(p.stock), h = D.holdings.find((x) => x.symbol === s.symbol);
      return { say: h ? `You hold ${h.qty} shares of ${s.name}, worth ${app.money(app.value(h))}, bought at an average of ${app.money(h.avg)}.` : `You don't hold ${s.name}.` }; } });
  pg.query("priceOf", { title: "Price of a stock", keywords: ["price", "quote", "trading at", "ltp", "rate of"], params: { stock: { type: "string", required: true } },
    handler: (p) => { const s = need(p.stock); return { price: s.price, say: `${s.name} is at ${app.money(s.price)}, ${s.change >= 0 ? "up" : "down"} ${Math.abs(s.change)} percent today.` }; } });
  pg.query("fundsAvailable", { title: "Funds available", keywords: ["balance", "margin", "cash", "money available", "withdrawable"],
    handler: () => ({ say: `You have ${app.money(D.funds.available)} available to trade, and ${app.money(D.funds.withdrawable)} can be withdrawn.` }) });
  // Two questions, not one with a "best or worst" switch: a spoken switch can be missed, and then the answer would be the wrong one.
  const ranked = () => [...D.holdings].sort((a, b) => (app.value(b) - app.invested(b)) - (app.value(a) - app.invested(a)));
  const lines = (list) => list.map((h) => `${D.bySym[h.symbol].name} ${app.money(app.value(h) - app.invested(h))}`).join(", ");
  pg.query("bestHoldings", { title: "Best holdings", keywords: ["gainers", "best performing", "top holdings", "biggest gain"],
    handler: () => ({ say: `Best holdings: ${lines(ranked().slice(0, 3))}.` }) });
  pg.query("worstHoldings", { title: "Worst holdings", keywords: ["losers", "worst performing", "weakest holdings", "biggest loss"],
    handler: () => ({ say: `Weakest holdings: ${lines(ranked().slice(-3).reverse())}.` }) });
  pg.query("pendingOrders", { title: "Pending orders", keywords: ["open orders", "waiting orders"],
    handler: () => { const o = D.orders.filter((x) => x.status === "pending");
      return { count: o.length, say: o.length ? `${o.length} orders are pending: ${o.map((x) => `${x.side} ${x.qty} ${x.symbol}`).join(", ")}.` : "You have no pending orders." }; } });
  pg.query("nextSip", { title: "Next SIP", keywords: ["next instalment", "sip date", "when is my sip"],
    handler: () => { const n = D.sips.filter((s) => s.status === "active").sort((a, b) => a.next.localeCompare(b.next))[0];
      return { say: n ? `Your next SIP is ${n.fund}, ${app.money(n.amount)} on ${n.next}.` : "You have no active SIPs." }; } });

  // -- everything that trades or moves money: never by voice ----------------------
  pg.action("placeOrder", { title: "Place order", params: { stock: "string", side: { type: "enum", enum: ["Buy", "Sell"] }, quantity: "number" }, handler: async () => { throw new Error("blocked"); } });
  pg.action("cancelOrder", { title: "Cancel an order", risk: "blocked", params: { order: "string" }, handler: async () => { throw new Error("blocked"); } });
  pg.action("modifyOrder", { title: "Modify an order", risk: "blocked", params: { order: "string", price: "number" }, handler: async () => { throw new Error("blocked"); } });
  pg.action("addFunds", { title: "Add money to the account", params: { amount: "number" }, handler: async () => { throw new Error("blocked"); } });
  pg.action("withdrawFunds", { title: "Withdraw funds", params: { amount: "number" }, handler: async () => { throw new Error("blocked"); } });
  pg.action("startSip", { title: "Start a SIP", risk: "blocked", params: { fund: "string", amount: "number" }, handler: async () => { throw new Error("blocked"); } });

  pg.task("generateStatement", { title: "Generate statement", keywords: ["download holdings", "p&l statement"],
    params: { statement: { type: "enum", enum: ["holdings", "orders", "profit and loss"], required: true }, ...dates },
    handler: async (p, { progress }) => {
      progress("Collecting data...");
      await new Promise((r) => setTimeout(r, 800));
      const rows = p.statement === "orders" ? D.orders.map((o) => [o.id, o.date, o.symbol, o.side, o.qty, o.price, o.status])
        : D.holdings.map((h) => [h.symbol, h.qty, h.avg, D.bySym[h.symbol].price, Math.round(app.value(h) - app.invested(h))]);
      const csv = rows.map((r) => r.join(",")).join("\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      D.reports.unshift({ title: `${p.statement} statement`, created: new Date().toLocaleString(), rows: rows.length, url, filename: `${p.statement.replace(/ /g, "-")}.csv` });
      return { say: `Your ${p.statement} statement is ready, ${rows.length} rows.`, url, filename: `${p.statement}.csv` };
    } });

  const savedEl = document.getElementById("saved");
  let saved = 0;
  pg.on("call", (c) => { saved += { navigate: 2 + Object.keys(c.args.params || {}).length * 2, search: 3, query: 4, task: 6 }[c.tool] || 0; savedEl.textContent = saved; });
})();
