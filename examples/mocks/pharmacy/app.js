// The pharmacy mock app. It knows nothing about AirHail; airhail-setup.js adds voice on top.
// Nothing here talks to a server: "Pay" and "Record payment" only show a notice.
(function () {
  const D = window.PHARMA;
  const { esc, inr, has, inRange, sum, tag } = Kit;
  const pages = {};                      // filled below; the kit reads it when a page is shown
  const k = Kit.create({ name: "PharmaBill", home: "/dashboard", pages });
  const status = (s) => tag(s);
  const billCols = (who) => [
    { label: "Bill", html: (r) => `<a href="#/bill?number=${r.number}">${r.number}</a>` }, { label: "Date", get: (r) => r.date },
    { label: who === "customer" ? "Customer" : "Distributor", get: (r) => r[who] }, { label: "Amount", num: true, get: (r) => inr(r.amount) },
    { label: "Status", html: (r) => status(r.status) }];
  const daysTo = (d) => Math.round((new Date(d) - D.today) / 86400000);

  Object.assign(pages, {
    "/dashboard"() {
      const m = D.iso(new Date(D.today.getFullYear(), D.today.getMonth(), 1));
      const due = D.sales.filter((s) => s.status !== "paid");
      const low = D.meds.filter((p) => p.stock <= p.reorder), soon = D.meds.filter((p) => daysTo(p.expiry) <= 60);
      k.page("Dashboard", `<div class="cards">
        <div class="card"><div>Sales this month</div><b>${inr(sum(D.sales.filter((s) => s.date >= m), "amount"))}</b><small>${D.sales.filter((s) => s.date >= m).length} bills</small></div>
        <div class="card"><div>Outstanding from customers</div><b>${inr(sum(due, "amount"))}</b><small>${due.length} unpaid bills</small></div>
        <div class="card warn"><div>Low stock</div><b>${low.length}</b><small>medicines at or below reorder level</small></div>
        <div class="card warn"><div>Expiring in 60 days</div><b>${soon.length}</b><small>batches</small></div></div>
        <h2>Latest sales bills</h2>${k.table(billCols("customer"), D.sales, 8)}`, "Home");
    },
    "/sales/bills"(q) {
      const rows = D.sales.filter((s) => has(s.customer, q.customer) && inRange(s.date, q) && (!q.status || s.status === q.status));
      k.page("Sales bills", k.filters([{ name: "customer", label: "Customer", list: "customer-names" }, { name: "from", label: "From", type: "date" },
        { name: "to", label: "To", type: "date" }, { name: "status", label: "Status", options: ["paid", "unpaid", "overdue"] }], q)
        + `<div class="totals">Total ${inr(sum(rows, "amount"))} · GST ${inr(sum(rows, "gst"))}</div>` + k.table(billCols("customer"), rows), "Sales › Bills");
      k.wireFilters("/sales/bills");
    },
    "/sales/customers"(q) {
      const rows = D.customers.filter((c) => has(c.city, q.city) && has(c.name, q.name) && (!q.type || c.type === q.type));
      k.page("Customers", k.filters([{ name: "name", label: "Name" }, { name: "city", label: "City" }, { name: "type", label: "Type", options: ["Retailer", "Clinic", "Patient"] }], q)
        + `<p><a class="btn" href="#/sales/customers/new">+ New customer</a></p>` + k.table([
        { label: "Code", get: (r) => r.id }, { label: "Name", get: (r) => r.name }, { label: "Type", get: (r) => r.type }, { label: "City", get: (r) => r.city },
        { label: "Phone", get: (r) => r.phone }, { label: "", html: (r) => `<a href="#/sales/bills?customer=${encodeURIComponent(r.name)}">Bills</a>` }], rows), "Sales › Customers");
      k.wireFilters("/sales/customers");
    },
    "/sales/customers/new"(q) {
      k.page("New customer", `<form class="form" id="cu-form"><label for="cu-name">Name</label><input id="cu-name" name="name" value="${esc(q.name || "")}">
        <label for="cu-city">City</label><input id="cu-city" name="city" value="${esc(q.city || "")}">
        <label for="cu-phone">Phone</label><input id="cu-phone" name="phone" value="${esc(q.phone || "")}">
        <div><button class="btn" type="submit">Save customer</button> <a class="btn ghost" href="#/sales/customers">Cancel</a></div></form>`, "Sales › Customers › New");
      Kit.$("#cu-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const f = new FormData(e.target);
        if (!f.get("name")) return k.toast("Enter a name.");
        window.PharmaApp.saveCustomer(f.get("name"), f.get("city"), f.get("phone"));
        k.toast("Customer saved.");
        k.go("/sales/customers");
      });
    },
    "/purchases/bills"(q) {
      const rows = D.purchases.filter((s) => has(s.distributor, q.distributor) && inRange(s.date, q) && (!q.status || s.status === q.status));
      k.page("Purchase bills", k.filters([{ name: "distributor", label: "Distributor", list: "distributor-names" }, { name: "from", label: "From", type: "date" },
        { name: "to", label: "To", type: "date" }, { name: "status", label: "Status", options: ["paid", "unpaid", "overdue"] }], q)
        + `<div class="totals">Total ${inr(sum(rows, "amount"))} · Input GST ${inr(sum(rows, "gst"))}</div>` + k.table(billCols("distributor"), rows), "Purchases › Bills");
      k.wireFilters("/purchases/bills");
    },
    "/purchases/distributors"() {
      k.page("Distributors", k.table([{ label: "Code", get: (r) => r.id }, { label: "Name", get: (r) => r.name }, { label: "City", get: (r) => r.city },
        { label: "GSTIN", get: (r) => r.gstin }, { label: "Drug licence", get: (r) => r.license }], D.distributors), "Purchases › Distributors");
    },
    "/purchases/orders"() {
      k.page("Purchase orders", `<p><a class="btn" href="#/purchases/orders/new">+ New purchase order</a></p>` + k.table([
        { label: "PO no.", get: (r) => r.number }, { label: "Date", get: (r) => r.date }, { label: "Distributor", get: (r) => r.distributor },
        { label: "Medicine", get: (r) => r.medicine }, { label: "Qty", num: true, get: (r) => r.quantity }, { label: "Status", html: (r) => status(r.status) }], D.orders), "Purchases › Orders");
    },
    "/purchases/orders/new"(q) {
      k.page("New purchase order", `<form class="form" id="po-form">
        <label for="po-dist">Distributor</label><select id="po-dist" name="distributor"><option value="">Choose a distributor</option>${D.distributors.map((s) => `<option ${q.distributor === s.name ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select>
        <label for="po-med">Medicine</label><select id="po-med" name="medicine"><option value="">Choose a medicine</option>${D.meds.map((p) => `<option>${esc(p.name)}</option>`).join("")}</select>
        <label for="po-qty">Quantity</label><input id="po-qty" name="quantity" type="number" min="1" value="${esc(q.quantity || "")}">
        <div><button type="submit" class="btn">Save purchase order</button> <a class="btn ghost" href="#/purchases/orders">Cancel</a></div></form>`, "Purchases › Orders › New");
      Kit.$("#po-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const f = new FormData(e.target);
        if (!f.get("distributor") || !f.get("medicine") || !(Number(f.get("quantity")) > 0)) return k.toast("Choose a distributor and medicine, and enter a quantity.");
        const po = window.PharmaApp.savePurchaseOrder(f.get("distributor"), f.get("medicine"), Number(f.get("quantity")));
        k.toast(`Purchase order ${po.number} saved.`);
        k.go("/purchases/orders");
      });
    },
    "/inventory/medicines"(q) {
      const rows = D.meds.filter((p) => has(p.name, q.name) && has(p.salt, q.salt) && (!q.schedule || p.schedule === q.schedule));
      k.page("Medicines", k.filters([{ name: "name", label: "Name" }, { name: "salt", label: "Salt" }, { name: "schedule", label: "Schedule", options: ["OTC", "H", "H1"] }], q) + k.table([
        { label: "Code", get: (r) => r.id }, { label: "Medicine", get: (r) => r.name }, { label: "Salt", get: (r) => r.salt }, { label: "Schedule", get: (r) => r.schedule },
        { label: "MRP", num: true, get: (r) => inr(r.mrp) }, { label: "In stock", num: true, get: (r) => r.stock }], rows), "Inventory › Medicines");
      k.wireFilters("/inventory/medicines");
    },
    "/inventory/stock"(q) {
      const days = Number(q.expiring) || 0;
      const rows = D.meds.filter((p) => (!q.low || p.stock <= p.reorder) && (!days || daysTo(p.expiry) <= days)).sort((a, b) => (days ? daysTo(a.expiry) - daysTo(b.expiry) : a.stock - b.stock));
      k.page("Stock and expiry", k.filters([{ name: "low", label: "Only low stock", type: "checkbox" }, { name: "expiring", label: "Expiring within", options: ["30", "60", "90"] }], q) + k.table([
        { label: "Medicine", get: (r) => r.name }, { label: "Batch", get: (r) => r.batch }, { label: "In stock", num: true, get: (r) => r.stock }, { label: "Reorder at", num: true, get: (r) => r.reorder },
        { label: "Expiry", get: (r) => `${r.expiry} (${daysTo(r.expiry)} days)` }, { label: "", html: (r) => (r.stock <= r.reorder ? tag("low") : "") + (daysTo(r.expiry) <= 30 ? tag("expiring", "near") : "") }], rows), "Inventory › Stock");
      k.wireFilters("/inventory/stock");
    },
    "/reports/gst"(q) {
      const months = {};
      for (const s of D.sales) if (inRange(s.date, q)) (months[s.date.slice(0, 7)] ||= { out: 0, inp: 0 }).out += s.gst;
      for (const p of D.purchases) if (inRange(p.date, q)) (months[p.date.slice(0, 7)] ||= { out: 0, inp: 0 }).inp += p.gst;
      const rows = Object.entries(months).sort((a, b) => b[0].localeCompare(a[0])).map(([m, v]) => ({ m, ...v }));
      k.page("GST summary", k.filters([{ name: "from", label: "From", type: "date" }, { name: "to", label: "To", type: "date" }], q) + k.table([
        { label: "Month", get: (r) => r.m }, { label: "Output GST", num: true, get: (r) => inr(r.out) }, { label: "Input GST", num: true, get: (r) => inr(r.inp) },
        { label: "Net payable", num: true, get: (r) => inr(r.out - r.inp) }], rows), "Reports › GST");
      k.wireFilters("/reports/gst");
    },
    "/reports/center"() {
      k.page("Report center", D.reports.length ? k.table([{ label: "Report", get: (r) => r.title }, { label: "Created", get: (r) => r.created }, { label: "Rows", num: true, get: (r) => r.rows },
        { label: "", html: (r) => `<a href="${r.url}" download="${esc(r.filename)}">Download CSV</a>` }], D.reports) : `<p class="empty">No reports yet.</p>`, "Reports › Report center");
    },
    "/settings/users"() { k.page("Users", k.table([{ label: "Name", get: (r) => r.name }, { label: "Email", get: (r) => r.email }, { label: "Role", get: (r) => r.role }], D.users), "Settings › Users"); },
    "/settings/shop"() {
      k.page("Shop profile", `<form class="form"><label for="sh-name">Shop name</label><input id="sh-name" value="${esc(D.shop.name)}">
        <label for="sh-gstin">GSTIN</label><input id="sh-gstin" value="${esc(D.shop.gstin)}"><label for="sh-lic">Drug licence</label><input id="sh-lic" value="${esc(D.shop.license)}"></form>`, "Settings › Shop");
    },
    "/bill"(q) {
      const b = D.sales.find((s) => s.number === q.number) || D.purchases.find((s) => s.number === q.number);
      if (!b) return k.page("Bill not found", `<p>No bill ${esc(q.number)}.</p>`);
      const sale = !!b.customer;
      k.page(`Bill ${b.number}`, `<dl class="detail"><dt>${sale ? "Customer" : "Distributor"}</dt><dd>${esc(b.customer || b.distributor)}</dd><dt>Date</dt><dd>${b.date}</dd>
        <dt>Amount</dt><dd>${inr(b.amount)}</dd><dt>GST</dt><dd>${inr(b.gst)}</dd><dt>Status</dt><dd>${status(b.status)}</dd></dl>
        <div class="row-actions">${b.status === "paid" ? "" : sale ? `<button class="btn" id="b-record" type="button">Record payment</button>` : `<button class="btn" id="b-pay" type="button">Pay now</button>`}
        ${sale ? `<button class="btn ghost" id="b-dup" type="button">Duplicate bill</button><button class="btn ghost" id="b-remind" type="button">Send reminder</button>` : ""}</div>`,
      sale ? "Sales › Bills" : "Purchases › Bills");
      const on = (id, fn) => Kit.$(id)?.addEventListener("click", fn);
      on("#b-record", () => k.toast("Mock: no payment was recorded."));
      on("#b-pay", () => k.toast("Mock: no payment was made."));
      on("#b-dup", () => { const n = window.PharmaApp.duplicateBill(b.number); k.toast(`Bill ${n.number} saved.`); k.go("/bill", { number: n.number }); });
      on("#b-remind", () => k.toast(`Reminder sent to ${b.customer}.`));
    },
  });
  document.body.insertAdjacentHTML("beforeend",
    `<datalist id="customer-names">${D.customers.map((c) => `<option value="${esc(c.name)}">`).join("")}</datalist>
     <datalist id="distributor-names">${D.distributors.map((s) => `<option value="${esc(s.name)}">`).join("")}</datalist>`);

  window.PharmaApp = {
    go: k.go, toast: k.toast, inr, daysTo,
    savePurchaseOrder(distributor, medicine, quantity) {
      const po = { number: `PO-${7001 + D.orders.length}`, distributor, medicine, quantity, date: D.iso(D.today), status: "open" };
      D.orders.unshift(po);
      return po;
    },
    saveCustomer(name, city, phone) {
      const c = { id: `C${101 + D.customers.length}`, name, city: city || "", phone: phone || "", type: "Patient" };
      D.customers.push(c);
      return c;
    },
    duplicateBill(number) {
      const b = D.sales.find((s) => s.number === number);
      const n = { ...b, number: `SB-${1501 + D.sales.filter((s) => s.number >= "SB-1501").length}`, date: D.iso(D.today), status: "unpaid" };
      D.sales.unshift(n);
      return n;
    },
  };
  k.render();
})();
