// Adding AirHail to the pharmacy mock. Written the way a pilot integration would be:
// screens with filters, searches, questions, a few confirmed changes, and money actions
// that are declared "blocked" (AirHail never runs payments by voice).

(function () {
  const D = window.PHARMA;
  const app = window.PharmaApp;
  const dates = { from: "date", to: "date" };
  const status = { type: "enum", enum: ["paid", "unpaid", "overdue"] };
  const inRange = (d, p) => (!p.from || d >= p.from) && (!p.to || d <= p.to);
  const sum = (rows, f = "amount") => rows.reduce((a, r) => a + r[f], 0);
  const period = (p) => (p.from || p.to ? `from ${p.from || "the start"} to ${p.to || "today"}` : "so far");
  const words = (t) => String(t || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).map((w) => (w.length > 3 && w.endsWith("s") ? w.slice(0, -1) : w));
  function findByName(list, said) {                // "abc trader" finds "ABC Traders"
    const want = words(said);
    if (!want.length) return undefined;
    let best, top = 0;
    for (const item of list) {
      const have = words(item.name), hits = want.filter((w) => have.includes(w)).length;
      const score = hits / Math.max(want.length, have.length);
      if (hits === want.length && score > top) { best = item; top = score; }
    }
    return best;
  }

  const pg = AirHail.init({
    server: location.origin,
    key: "pk_local_dev",
    app: { name: "PharmaBill", description: "pharmacy billing: sales bills, purchase bills, medicines, stock and expiry, GST" },
    listen: "push",
    wakeWord: ["Hey Pharma"],
    vocabulary: () => [...D.customers, ...D.distributors, ...D.meds].map((x) => x.name),
    examples: ["Show ABC Traders' unpaid bills", "Which medicines expire in 30 days?", "How much stock of paracetamol 500mg?", "Open purchase bills from Apex Distributors for last month"],
  });
  window.pg = pg;

  // -- screens ---------------------------------------------------------------
  pg.screen("dashboard", { title: "Dashboard", keywords: ["home"], path: "#/dashboard", open: () => app.go("/dashboard") });
  pg.screen("salesBills", { title: "Sales bills", group: "Sales", keywords: ["sales invoices", "invoices"], path: "#/sales/bills",
    params: { customer: "string", ...dates, status }, open: (p) => app.go("/sales/bills", p) });
  pg.screen("customers", { title: "Customers", group: "Sales", keywords: ["patients", "retailers"], path: "#/sales/customers",
    params: { name: "string", city: "string", type: { type: "enum", enum: ["Retailer", "Clinic", "Patient"] } }, open: (p) => app.go("/sales/customers", p) });
  pg.screen("purchaseBills", { title: "Purchase bills", group: "Purchases", keywords: ["purchase invoices", "bills"], path: "#/purchases/bills",
    params: { distributor: "string", ...dates, status }, open: (p) => app.go("/purchases/bills", p) });
  pg.screen("distributors", { title: "Distributors", group: "Purchases", keywords: ["suppliers", "wholesalers"], path: "#/purchases/distributors", open: () => app.go("/purchases/distributors") });
  pg.screen("purchaseOrders", { title: "Purchase orders", group: "Purchases", path: "#/purchases/orders", open: () => app.go("/purchases/orders") });
  pg.screen("medicines", { title: "Medicines", group: "Inventory", keywords: ["drugs", "products", "items"], path: "#/inventory/medicines",
    params: { name: "string", salt: "string", schedule: { type: "enum", enum: ["OTC", "H", "H1"] } }, open: (p) => app.go("/inventory/medicines", p) });
  pg.screen("stock", { title: "Stock and expiry", group: "Inventory", keywords: ["stock", "expiry"], path: "#/inventory/stock",
    params: { low: "boolean", expiring: { type: "enum", enum: ["30", "60", "90"] } }, open: (p) => app.go("/inventory/stock", { low: p.low ? "1" : "", expiring: p.expiring }) });
  pg.screen("gstSummary", { title: "GST summary", group: "Reports", keywords: ["tax", "gst"], path: "#/reports/gst", params: dates, open: (p) => app.go("/reports/gst", p) });
  pg.screen("reportCenter", { title: "Report center", group: "Reports", keywords: ["downloads"], path: "#/reports/center", open: () => app.go("/reports/center") });
  pg.screen("users", { title: "Users", group: "Settings", path: "#/settings/users", open: () => app.go("/settings/users") });
  pg.screen("bill", { title: "Bill details", path: "#/bill", params: { number: "id" }, open: (p) => app.go("/bill", { number: p.number }) });

  // -- searches ----------------------------------------------------------------
  pg.search("bill", { keywords: ["invoice"], description: "a sales or purchase bill by number or party",
    handler: (q) => {
      const n = q.replace(/^(sb|pb|inv)?-?/i, "");
      const all = [...D.sales, ...D.purchases];
      const exact = n && /^\d+$/.test(n) ? all.filter((s) => s.number.endsWith("-" + n)) : [];
      const rows = exact.length ? exact : all.filter((s) => (s.customer || s.distributor).toLowerCase().includes(q.toLowerCase()));
      return rows.slice(0, 10).map((s) => ({ title: `Bill ${s.number}`, subtitle: `${s.customer || s.distributor} · ${s.date} · ${app.inr(s.amount)}`, screen: "bill", params: { number: s.number } }));
    } });
  pg.search("customer", { keywords: ["patient", "retailer"], handler: (q) => D.customers.filter((c) => c.name.toLowerCase().includes(q.toLowerCase()))
    .map((c) => ({ title: c.name, subtitle: `${c.type} · ${c.city}`, screen: "salesBills", params: { customer: c.name } })) });
  pg.search("medicine", { keywords: ["drug", "item", "tablet"], handler: (q) => D.meds.filter((p) => (p.name + " " + p.salt).toLowerCase().includes(q.toLowerCase()))
    .map((p) => ({ title: p.name, subtitle: `${p.salt} · ${p.stock} in stock`, screen: "medicines", params: { name: p.name } })) });
  pg.search("distributor", { keywords: ["supplier", "wholesaler"], handler: (q) => D.distributors.filter((d) => d.name.toLowerCase().includes(q.toLowerCase()))
    .map((d) => ({ title: d.name, subtitle: d.city, screen: "purchaseBills", params: { distributor: d.name } })) });

  // -- questions ----------------------------------------------------------------
  pg.query("salesSummary", { title: "Sales", keywords: ["revenue", "sold", "turnover", "sale"], params: dates,
    handler: (p) => { const rows = D.sales.filter((s) => inRange(s.date, p)); return { total: sum(rows), bills: rows.length, say: `Sales ${period(p)}: ${app.inr(sum(rows))} from ${rows.length} bills.` }; } });
  pg.query("purchaseSummary", { title: "Purchases", keywords: ["bought", "purchase total"], params: dates,
    handler: (p) => { const rows = D.purchases.filter((s) => inRange(s.date, p)); return { total: sum(rows), bills: rows.length, say: `Purchases ${period(p)}: ${app.inr(sum(rows))} in ${rows.length} bills.` }; } });
  pg.query("outstanding", { title: "Outstanding payments", keywords: ["unpaid", "due", "pending", "receivable", "from customers", "owed to us"],
    handler: () => { const due = D.sales.filter((s) => s.status !== "paid"), late = due.filter((s) => s.status === "overdue");
      return { amount: sum(due), bills: due.length, overdue: late.length, say: `${app.inr(sum(due))} is outstanding across ${due.length} bills; ${late.length} are overdue.` }; } });
  pg.query("owedToDistributors", { title: "Payable to distributors", keywords: ["we owe", "payable", "pay distributors", "dues to distributors"],
    handler: () => { const due = D.purchases.filter((s) => s.status !== "paid"); return { amount: sum(due), bills: due.length, say: `We owe distributors ${app.inr(sum(due))} across ${due.length} bills.` }; } });
  pg.query("customerOutstanding", { title: "Customer outstanding", keywords: ["owes", "unpaid total for"], params: { customer: { type: "string", required: true } },
    handler: (p) => { const c = findByName(D.customers, p.customer); if (!c) throw new Error(`no customer like "${p.customer}"`);
      const due = D.sales.filter((s) => s.customer === c.name && s.status !== "paid");
      return { customer: c.name, amount: sum(due), bills: due.length, say: `${c.name} owes ${app.inr(sum(due))} across ${due.length} bills.` }; } });
  pg.query("lowStock", { title: "Low stock", keywords: ["low", "reorder", "running out", "shortage", "low stock medicines"],
    handler: () => { const low = D.meds.filter((p) => p.stock <= p.reorder).sort((a, b) => a.stock - b.stock);
      return { count: low.length, say: `${low.length} medicines are low on stock, lowest: ${low.slice(0, 3).map((p) => `${p.name} (${p.stock})`).join(", ")}.` }; } });
  pg.query("expiringSoon", { title: "Medicines expiring soon", keywords: ["expiry", "expire", "expiring", "near expiry"], params: { days: { type: "number" } },
    handler: (p) => { const days = Number(p.days) || 30, soon = D.meds.filter((m) => app.daysTo(m.expiry) <= days).sort((a, b) => a.expiry.localeCompare(b.expiry));
      return { count: soon.length, say: soon.length ? `${soon.length} batches expire within ${days} days: ${soon.slice(0, 3).map((m) => `${m.name} on ${m.expiry}`).join(", ")}.` : `Nothing expires within ${days} days.` }; } });
  pg.query("stockOf", { title: "Stock of a medicine", keywords: ["how much", "quantity", "in stock", "available"], params: { medicine: { type: "string", required: true } },
    handler: (p) => { const m = findByName(D.meds, p.medicine); if (!m) throw new Error(`no medicine like "${p.medicine}"`);
      return { medicine: m.name, stock: m.stock, expiry: m.expiry, say: `${m.name}: ${m.stock} in stock, batch ${m.batch} expires ${m.expiry}.` }; } });
  pg.query("topCustomers", { title: "Top customers", keywords: ["best", "biggest"], params: dates,
    handler: (p) => { const by = {}; D.sales.filter((s) => inRange(s.date, p)).forEach((s) => { by[s.customer] = (by[s.customer] || 0) + s.amount; });
      const top = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 5);
      return { top, say: `Top customers ${period(p)}: ${top.slice(0, 3).map(([n, a]) => `${n} ${app.inr(a)}`).join(", ")}.` }; } });

  // -- changes: asked first --------------------------------------------------------
  pg.action("createPurchaseOrder", { title: "Create purchase order", risk: "confirm",
    params: { distributor: { type: "string", required: true }, medicine: { type: "string", required: true }, quantity: { type: "number", required: true } },
    handler: async (p) => {
      const d = findByName(D.distributors, p.distributor), m = findByName(D.meds, p.medicine);
      if (!d) throw new Error(`no distributor like "${p.distributor}"`);
      if (!m) throw new Error(`no medicine like "${p.medicine}"`);
      const po = app.savePurchaseOrder(d.name, m.name, Number(p.quantity));
      app.go("/purchases/orders"); app.toast(`Purchase order ${po.number} saved.`);
      return { number: po.number, distributor: d.name, medicine: m.name, quantity: po.quantity };
    } });
  pg.action("duplicateBill", { title: "Duplicate a sales bill", risk: "confirm", keywords: ["copy bill", "repeat bill"],
    params: { number: { type: "string", required: true, of: "bill" } },
    handler: async (p) => { const n = app.duplicateBill(String(p.number)); app.go("/bill", { number: n.number }); app.toast(`Bill ${n.number} saved.`); return { number: n.number }; } });
  pg.action("addCustomer", { title: "Add customer", risk: "confirm",
    params: { name: { type: "string", required: true }, city: "string", phone: "string" },
    handler: async (p) => { const c = app.saveCustomer(p.name, p.city, p.phone); app.go("/sales/customers", { name: c.name }); app.toast("Customer saved."); return { id: c.id }; } });
  pg.action("sendPaymentReminder", { title: "Send payment reminder", risk: "confirm", params: { customer: { type: "string", required: true } },
    handler: async (p) => { const c = findByName(D.customers, p.customer); if (!c) throw new Error(`no customer like "${p.customer}"`);
      D.reminders.push(c.name); app.toast(`Reminder sent to ${c.name}.`); return { customer: c.name }; } });

  // -- money: never by voice -----------------------------------------------------
  pg.action("recordPayment", { title: "Record payment received", risk: "blocked", params: { number: "string", amount: "number" },
    handler: async () => { throw new Error("blocked"); } });
  pg.action("payDistributorBill", { title: "Pay distributor bill", params: { number: "string" },     // blocked by its name alone
    handler: async () => { throw new Error("blocked"); } });

  // -- background report ---------------------------------------------------------
  pg.task("generateReport", { title: "Generate report",
    params: { report: { type: "enum", enum: ["sales", "purchases", "gst", "outstanding"], required: true }, ...dates },
    handler: async (p, { progress }) => {
      progress("Collecting data...");
      await new Promise((r) => setTimeout(r, 800));
      const rows = p.report === "purchases" ? D.purchases.filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.distributor, s.amount, s.status])
        : p.report === "outstanding" ? D.sales.filter((s) => s.status !== "paid").map((s) => [s.number, s.date, s.customer, s.amount, s.status])
        : p.report === "gst" ? [...D.sales, ...D.purchases].filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.customer ? "output" : "input", s.gst])
        : D.sales.filter((s) => inRange(s.date, p)).map((s) => [s.number, s.date, s.customer, s.amount, s.status]);
      const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const title = `${p.report[0].toUpperCase()}${p.report.slice(1)} report ${p.from ? `${p.from} to ${p.to || "today"}` : ""}`.trim();
      D.reports.unshift({ title, created: new Date().toLocaleString(), rows: rows.length, url, filename: `${p.report}-report.csv` });
      return { say: `Your ${p.report} report is ready, ${rows.length} rows.`, url, filename: `${p.report}-report.csv` };
    } });

  const savedEl = document.getElementById("saved");
  let saved = 0;
  pg.on("call", (c) => {
    saved += { navigate: 2 + Object.keys(c.args.params || {}).length * 2, search: 3, query: 4, action: 8, task: 6, fill: 1 }[c.tool] || 0;
    savedEl.textContent = saved;
  });
})();
