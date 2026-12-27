// Adding AirHail to Acme Books. This is the whole integration.
//
// Menus are discovered automatically (try "open company profile": it isn't
// registered below). Registering screens, searches, questions, actions and tasks
// makes commands exact and instant.

(function () {
  const D = window.ACME;

  // Loose name match for spoken input: "a4 paper reams" finds "A4 paper ream".
  function findByName(list, said) {
    const words = (t) => String(t || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean)
      .map((w) => (w.length > 3 && w.endsWith("s") ? w.slice(0, -1) : w));
    const want = words(said);
    if (!want.length) return undefined;
    let best, bestScore = 0;
    for (const item of list) {
      const have = words(item.name);
      const hits = want.filter((w) => have.includes(w)).length;
      const score = hits / Math.max(want.length, have.length);
      if (hits === want.length && score > bestScore) { best = item; bestScore = score; }
    }
    return best;
  }
  const app = window.AcmeApp;
  const dates = { from: "date", to: "date" };
  const status = { type: "enum", enum: ["paid", "unpaid", "overdue"] };
  const inRange = (d, p) => (!p.from || d >= p.from) && (!p.to || d <= p.to);
  const sum = (rows) => rows.reduce((a, r) => a + r.amount, 0);
  const period = (p) => (p.from || p.to ? `from ${p.from || "the start"} to ${p.to || "today"}` : "so far");

  const pg = AirHail.init({
    server: location.origin,               // the AirHail server also serves this demo
    key: "pk_local_dev",
    app: { name: "Acme Books", description: "accounting, sales, purchases and inventory" },
    listen: "push",
    wakeWord: ["Acme", "Hey Acme"],
    // Names people say, so they are heard right. A real app would fetch these.
    vocabulary: () => [...ACME.suppliers, ...ACME.customers, ...ACME.products].map((x) => x.name),
    examples: [
      "Open purchase invoices from Apex Traders for last month",
      "What were total sales this month?",
      "Find invoice 1042",
      "Generate the GST report for last month",
    ],
  });
  window.pg = pg;

  // -- screens: where people want to go, and the filters they say ----------
  pg.screen("dashboard", { title: "Dashboard", keywords: ["home"], path: "#/dashboard",
    open: () => app.go("/dashboard") });
  pg.screen("salesInvoices", { title: "Sales invoices", group: "Sales", path: "#/sales/invoices",
    params: { customer: "string", ...dates, status },
    open: (p) => app.go("/sales/invoices", p) });
  pg.screen("customers", { title: "Customers", group: "Sales", path: "#/sales/customers",
    params: { city: "string" }, open: (p) => app.go("/sales/customers", p) });
  pg.screen("purchaseInvoices", { title: "Purchase invoices", group: "Purchases", keywords: ["bills"],
    path: "#/purchases/invoices", params: { supplier: "string", ...dates, status },
    open: (p) => app.go("/purchases/invoices", p) });
  pg.screen("suppliers", { title: "Suppliers", group: "Purchases", keywords: ["vendors"],
    path: "#/purchases/suppliers", open: () => app.go("/purchases/suppliers") });
  pg.screen("purchaseOrders", { title: "Purchase orders", group: "Purchases", path: "#/purchases/orders",
    open: () => app.go("/purchases/orders") });
  pg.screen("products", { title: "Products", group: "Inventory", keywords: ["items"],
    path: "#/inventory/products", params: { name: "string", category: "string" },
    open: (p) => app.go("/inventory/products", p) });
  pg.screen("stock", { title: "Stock levels", group: "Inventory", keywords: ["stock"], path: "#/inventory/stock",
    params: { low: "boolean" }, open: (p) => app.go("/inventory/stock", { low: p.low ? "1" : "" }) });
  pg.screen("gstSummary", { title: "GST summary", group: "Reports", keywords: ["tax"], path: "#/reports/gst",
    params: dates, open: (p) => app.go("/reports/gst", p) });
  pg.screen("reportCenter", { title: "Report center", group: "Reports", keywords: ["downloads"],
    path: "#/reports/center", open: () => app.go("/reports/center") });
  pg.screen("users", { title: "Users", group: "Settings", path: "#/settings/users",
    open: () => app.go("/settings/users") });
  pg.screen("invoice", { title: "Invoice details", path: "#/sales/invoice", params: { number: "id" },
    open: (p) => app.go("/sales/invoice", { number: p.number }) });

  // -- search: look records up through the app's own data ----------------------
  pg.search("invoice", { keywords: ["bill"], description: "sales or purchase invoice by number or party",
    handler: (q) => {
      const n = q.replace(/^(inv|pi)?-?/i, "");
      const all = [...D.sales, ...D.purchases];
      const exact = all.filter((s) => s.number.endsWith("-" + n));
      const rows = exact.length ? exact : all.filter((s) => (s.customer || s.supplier).toLowerCase().includes(q.toLowerCase()));
      return rows.slice(0, 10).map((s) => ({ title: `Invoice ${s.number}`, subtitle: `${s.customer || s.supplier} · ${s.date} · ${app.inr(s.amount)}`,
        screen: "invoice", params: { number: s.number } }));
    } });
  pg.search("customer", { handler: (q) => D.customers.filter((c) => c.name.toLowerCase().includes(q.toLowerCase()))
    .map((c) => ({ title: c.name, subtitle: `${c.city} · ${c.phone}`, screen: "salesInvoices", params: { customer: c.name } })) });
  pg.search("product", { keywords: ["item"], handler: (q) => D.products.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()))
    .map((p) => ({ title: p.name, subtitle: `${p.category} · ${p.stock} in stock`, screen: "products", params: { name: p.name } })) });

  // -- questions: answered out loud, without leaving the current screen ----------
  pg.query("salesSummary", { title: "Sales", keywords: ["revenue", "sold", "sale", "turnover"], params: dates,
    handler: (p) => {
      const rows = D.sales.filter((s) => inRange(s.date, p));
      return { total: sum(rows), invoices: rows.length,
        say: `Sales ${period(p)}: ${app.inr(sum(rows))} from ${rows.length} invoices.` };
    } });
  pg.query("purchaseSummary", { title: "Purchases", keywords: ["bought", "spent", "purchase"], params: dates,
    handler: (p) => {
      const rows = D.purchases.filter((s) => inRange(s.date, p));
      return { total: sum(rows), bills: rows.length, say: `Purchases ${period(p)}: ${app.inr(sum(rows))} in ${rows.length} bills.` };
    } });
  pg.query("outstanding", { title: "Outstanding payments", keywords: ["unpaid", "due", "pending", "receivable", "owe"],
    handler: () => {
      const due = D.sales.filter((s) => s.status !== "paid");
      const late = due.filter((s) => s.status === "overdue");
      return { amount: sum(due), invoices: due.length, overdue: late.length,
        say: `${app.inr(sum(due))} is outstanding across ${due.length} invoices; ${late.length} are overdue.` };
    } });
  pg.query("lowStock", { title: "Low stock items", keywords: ["low", "reorder", "running out"],
    handler: () => {
      const low = D.products.filter((p) => p.stock <= p.reorder).sort((a, b) => a.stock - b.stock);
      return { count: low.length, items: low.slice(0, 10).map((p) => ({ name: p.name, stock: p.stock })),
        say: `${low.length} items are low on stock, lowest: ${low.slice(0, 3).map((p) => `${p.name} (${p.stock})`).join(", ")}.` };
    } });
  pg.query("topCustomers", { title: "Top customers", keywords: ["best", "biggest"], params: dates,
    handler: (p) => {
      const by = {};
      D.sales.filter((s) => inRange(s.date, p)).forEach((s) => { by[s.customer] = (by[s.customer] || 0) + s.amount; });
      const top = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 5);
      return { top: top.map(([name, amount]) => ({ name, amount })),
        say: `Top customers ${period(p)}: ${top.slice(0, 3).map(([n, a]) => `${n} ${app.inr(a)}`).join(", ")}.` };
    } });

  // -- actions: change things, after the user says yes ---------------------
  pg.action("createPurchaseOrder", {
    title: "Create purchase order", risk: "confirm",
    params: { supplier: { type: "string", required: true }, product: { type: "string", required: true },
      quantity: { type: "number", required: true } },
    handler: async (p) => {
      const supplier = findByName(D.suppliers, p.supplier);
      const product = findByName(D.products, p.product);
      if (!supplier) throw new Error(`no supplier like "${p.supplier}"`);
      if (!product) throw new Error(`no product like "${p.product}"`);
      const po = app.savePurchaseOrder(supplier.name, product.name, Number(p.quantity));
      app.go("/purchases/orders");
      app.toast(`Purchase order ${po.number} saved.`);
      return { number: po.number, supplier: supplier.name, product: product.name, quantity: po.quantity };
    },
  });

  // -- background tasks: run while the user keeps working ------------------
  pg.task("generateReport", {
    title: "Generate report",
    params: { report: { type: "enum", enum: ["sales", "purchases", "gst", "outstanding"], required: true }, ...dates },
    handler: async (p, { progress }) => {
      progress("Collecting data...");
      await new Promise((r) => setTimeout(r, 1500));
      let rows;
      if (p.report === "purchases") rows = D.purchases.filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.supplier, s.amount, s.gst, s.status]);
      else if (p.report === "outstanding") rows = D.sales.filter((s) => s.status !== "paid").map((s) => [s.number, s.date, s.customer, s.amount, s.status]);
      else if (p.report === "gst") rows = [...D.sales, ...D.purchases].filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.customer ? "output" : "input", s.gst]);
      else rows = D.sales.filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.customer, s.amount, s.gst, s.status]);
      progress(`Writing ${rows.length} rows...`);
      await new Promise((r) => setTimeout(r, 1000));
      const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const title = `${p.report[0].toUpperCase()}${p.report.slice(1)} report ${p.from ? `${p.from} to ${p.to || "today"}` : ""}`.trim();
      const filename = `${p.report}-report${p.from ? "-" + p.from : ""}.csv`;
      D.reports.unshift({ title, created: new Date().toLocaleString(), rows: rows.length, url, filename });
      return { say: `Your ${p.report} report is ready, ${rows.length} rows.`, url, filename };
    },
  });

  // -- demo only: count the clicks voice saved ------------------------------
  const savedEl = document.getElementById("saved");
  let saved = 0;
  pg.on("call", (c) => {
    const n = { navigate: 2 + Object.keys(c.args.params || {}).length * 2, search: 3, query: 4,
      action: 8, task: 6, fill: 1, click: 0, show_results: 0 }[c.tool] || 0;
    saved += n;
    savedEl.textContent = saved;
  });
})();
