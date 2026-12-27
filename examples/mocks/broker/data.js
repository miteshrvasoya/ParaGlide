// Made-up market data for the broking pilot mock. Every company, ticker and price is fictional.
(function () {
  const rand = Kit.random(20261228);
  const pick = (a) => a[Math.floor(rand() * a.length)];
  const day = 86400000;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const ago = (n) => iso(new Date(today.getTime() - n * day));
  const ahead = (n) => iso(new Date(today.getTime() + n * day));

  const stocks = [
    ["ORIS", "Orion Steel Works", "Metals"], ["ZNBK", "Zenith Bank Ltd", "Banking"], ["HLXP", "Helix Power Corp", "Energy"],
    ["NVTL", "Novatel Communications", "Telecom"], ["VEDA", "Veda Pharma Ltd", "Pharma"], ["KAVR", "Kaveri Motors", "Auto"],
    ["LUMO", "Lumos Software", "IT"], ["ARGO", "Argo Foods", "Consumer"], ["TRDX", "Tridex Infra", "Infrastructure"],
    ["SUNL", "Sunline Cement", "Cement"], ["BLUM", "Bluemoon Finance", "Banking"], ["PRTN", "Proton Systems", "IT"],
    ["GRFN", "Greenfield Agro", "Consumer"], ["AXLE", "Axle Components", "Auto"], ["MNDR", "Mandar Pharma", "Pharma"],
    ["ECHO", "Echo Telecom", "Telecom"], ["FRGE", "Forge Metals", "Metals"], ["NMBS", "Nimbus Cloud", "IT"],
    ["PLNT", "Planet Energy", "Energy"], ["QUAD", "Quadrant Homes", "Real estate"]].map(([symbol, name, sector]) => {
    const price = Math.round((80 + rand() * 3200) * 100) / 100;
    const change = Math.round((rand() * 6 - 3) * 100) / 100;         // percent today
    return { symbol, name, sector, price, change, prev: Math.round(price / (1 + change / 100) * 100) / 100, high52: Math.round(price * (1.1 + rand() * 0.4)), low52: Math.round(price * (0.55 + rand() * 0.3)) };
  });
  const bySym = Object.fromEntries(stocks.map((s) => [s.symbol, s]));

  const holdings = ["ORIS", "ZNBK", "HLXP", "VEDA", "LUMO", "ARGO", "BLUM", "NVTL", "KAVR", "PRTN"].map((symbol) => {
    const s = bySym[symbol], qty = 5 + Math.floor(rand() * 120);
    return { symbol, qty, avg: Math.round(s.price * (0.6 + rand() * 0.7) * 100) / 100 };
  });
  const positions = [{ symbol: "NVTL", qty: 50, avg: bySym.NVTL.price * 0.99, type: "Intraday" }, { symbol: "ECHO", qty: -20, avg: bySym.ECHO.price * 1.01, type: "Intraday" }];

  const orders = [];
  for (let i = 0; i < 24; i++) {
    const s = pick(stocks), side = rand() < 0.6 ? "Buy" : "Sell";
    const st = i < 3 ? "pending" : i % 7 === 0 ? "cancelled" : "executed";
    orders.push({ id: `ORD${48100 + i}`, date: ago(Math.floor(i * 1.5)), symbol: s.symbol, side, qty: 1 + Math.floor(rand() * 60),
      price: Math.round(s.price * (0.97 + rand() * 0.06) * 100) / 100, status: st });
  }
  const watchlist = ["ARGO", "LUMO", "TRDX", "SUNL", "NMBS", "PLNT"];
  const sips = [{ fund: "Index 50 Fund", amount: 5000, next: ahead(6), status: "active" }, { fund: "Flexi Cap Fund", amount: 3000, next: ahead(13), status: "active" },
    { fund: "Pharma Fund", amount: 2000, next: ahead(20), status: "active" }, { fund: "Gold Fund", amount: 1000, next: ahead(2), status: "paused" }];
  const indices = [{ name: "MARKET50", value: 22418.6, change: 0.42 }, { name: "BANKIDX", value: 48120.3, change: -0.31 }, { name: "MIDCAP100", value: 51203.9, change: 0.88 }];
  window.TRADE = { today, iso, ago, ahead, stocks, bySym, holdings, positions, orders, watchlist, sips, indices, reports: [],
    funds: { available: 84250.5, used: 15749.5, withdrawable: 61000 }, user: { name: "Demo Investor", client: "DEMO1234", email: "investor@tradefolio.example" } };
})();
