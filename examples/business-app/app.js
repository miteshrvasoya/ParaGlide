// "Acme Books": a small made-up business app with deep menus and filters, built
// without any knowledge of AirHail. airhail-setup.js adds voice on top.

(function () {
  const D = window.ACME;
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const inr = (n) => "₹" + Math.round(n).toLocaleString("en-IN");
  const view = $("#view");

  // -- routing: #/path?query ------------------------------------------------
  function parse() {
    const [path, qs] = (location.hash.slice(1) || "/dashboard").split("?");
    return { path, q: Object.fromEntries(new URLSearchParams(qs || "")) };
  }
  function go(path, query = {}) {
    const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== "" && v !== false)).toString();
    const target = "#" + path + (qs ? "?" + qs : "");
    if (location.hash === target) render(); else location.hash = target;
  }
  window.addEventListener("hashchange", render);

  // -- shared bits ------------------------------------------------------------
  function page(title, body, crumbs) {
    view.innerHTML = `<div class="crumbs">${esc(crumbs || "")}</div><h1>${esc(title)}</h1>${body}`;
    document.title = `${title} · Acme Books`;
    document.querySelectorAll(".sidebar a").forEach((a) => {
      const on = location.hash.split("?")[0] === a.getAttribute("href");
      a.classList.toggle("active", on);
      if (on) a.closest(".group")?.classList.add("open");
    });
  }
  function filters(fields, q) {
    return `<form class="filters" data-filters>${fields.map((f) => {
      const v = esc(q[f.name] || "");
      if (f.options) return `<label>${f.label}<select name="${f.name}"><option value="">Any</option>${f.options.map((o) => `<option ${q[f.name] === o ? "selected" : ""}>${o}</option>`).join("")}</select></label>`;
      if (f.type === "checkbox") return `<label class="check"><input type="checkbox" name="${f.name}" ${q[f.name] ? "checked" : ""}> ${f.label}</label>`;
      return `<label>${f.label}<input name="${f.name}" type="${f.type || "text"}" value="${v}" ${f.list ? `list="${f.list}"` : ""}></label>`;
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
  const inRange = (d, q) => (!q.from || d >= q.from) && (!q.to || d <= q.to);
  const has = (s, part) => !part || String(s).toLowerCase().includes(String(part).toLowerCase());
  function table(cols, rows, limit = 50) {
    const shown = rows.slice(0, limit);
    return `<div class="meta">${rows.length} record${rows.length === 1 ? "" : "s"}${rows.length > limit ? `, showing ${limit}` : ""}</div>
      <table><thead><tr>${cols.map((c) => `<th class="${c.num ? "num" : ""}">${c.label}</th>`).join("")}</tr></thead>
      <tbody>${shown.map((r) => `<tr>${cols.map((c) => `<td class="${c.num ? "num" : ""}">${c.html ? c.html(r) : esc(c.get(r))}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${cols.length}" class="empty">Nothing matches these filters.</td></tr>`}</tbody></table>`;
  }
  const status = (s) => `<span class="tag ${s}">${s}</span>`;
  const sum = (rows, f) => rows.reduce((a, r) => a + r[f], 0);

  // -- pages --------------------------------------------------------------------
  const pages = {
    "/dashboard"() {
      const m = D.iso(new Date(D.today.getFullYear(), D.today.getMonth(), 1));
      const salesMonth = D.sales.filter((s) => s.date >= m);
      const due = D.sales.filter((s) => s.status !== "paid");
      const buys = D.purchases.filter((s) => s.date >= m);
      const low = D.products.filter((p) => p.stock <= p.reorder);
      page("Dashboard", `
        <div class="cards">
          <div class="card"><div>Sales this month</div><b>${inr(sum(salesMonth, "amount"))}</b><small>${salesMonth.length} invoices</small></div>
          <div class="card"><div>Outstanding</div><b>${inr(sum(due, "amount"))}</b><small>${due.length} unpaid invoices</small></div>
          <div class="card"><div>Purchases this month</div><b>${inr(sum(buys, "amount"))}</b><small>${buys.length} bills</small></div>
          <div class="card warn"><div>Low stock</div><b>${low.length}</b><small>items at or below reorder level</small></div>
        </div>
        <h2>Latest sales invoices</h2>
        ${table(salesCols, D.sales, 8)}`, "Home");
    },
    "/sales/invoices"(q) {
      const rows = D.sales.filter((s) => has(s.customer, q.customer) && inRange(s.date, q) && (!q.status || s.status === q.status));
      page("Sales invoices", filters([{ name: "customer", label: "Customer", list: "customer-names" }, { name: "from", label: "From", type: "date" },
        { name: "to", label: "To", type: "date" }, { name: "status", label: "Status", options: ["paid", "unpaid", "overdue"] }], q)
        + `<div class="totals">Total ${inr(sum(rows, "amount"))} · GST ${inr(sum(rows, "gst"))}</div>` + table(salesCols, rows), "Sales › Invoices");
      wireFilters("/sales/invoices");
    },
    "/sales/customers"(q) {
      const rows = D.customers.filter((c) => has(c.city, q.city) && has(c.name, q.name));
      page("Customers", filters([{ name: "name", label: "Name" }, { name: "city", label: "City" }], q) + table([
        { label: "Code", get: (r) => r.id }, { label: "Name", get: (r) => r.name }, { label: "Contact", get: (r) => r.contact },
        { label: "City", get: (r) => r.city }, { label: "Phone", get: (r) => r.phone },
        { label: "", html: (r) => `<a href="#/sales/invoices?customer=${encodeURIComponent(r.name)}">Invoices</a>` }], rows), "Sales › Customers");
      wireFilters("/sales/customers");
    },
    "/purchases/invoices"(q) {
      const rows = D.purchases.filter((s) => has(s.supplier, q.supplier) && inRange(s.date, q) && (!q.status || s.status === q.status));
      page("Purchase invoices", filters([{ name: "supplier", label: "Supplier", list: "supplier-names" }, { name: "from", label: "From", type: "date" },
        { name: "to", label: "To", type: "date" }, { name: "status", label: "Status", options: ["paid", "unpaid", "overdue"] }], q)
        + `<div class="totals">Total ${inr(sum(rows, "amount"))} · Input GST ${inr(sum(rows, "gst"))}</div>` + table([
        { label: "Bill no.", get: (r) => r.number }, { label: "Date", get: (r) => r.date }, { label: "Supplier", get: (r) => r.supplier },
        { label: "Amount", num: true, get: (r) => inr(r.amount) }, { label: "Status", html: (r) => status(r.status) }], rows), "Purchases › Invoices");
      wireFilters("/purchases/invoices");
    },
    "/purchases/suppliers"() {
      page("Suppliers", table([{ label: "Code", get: (r) => r.id }, { label: "Name", get: (r) => r.name },
        { label: "City", get: (r) => r.city }, { label: "GSTIN", get: (r) => r.gstin }], D.suppliers), "Purchases › Suppliers");
    },
    "/purchases/orders"() {
      page("Purchase orders", `<p><a class="btn" href="#/purchases/orders/new">+ New purchase order</a></p>` + table([
        { label: "PO no.", get: (r) => r.number }, { label: "Date", get: (r) => r.date }, { label: "Supplier", get: (r) => r.supplier },
        { label: "Product", get: (r) => r.product }, { label: "Qty", num: true, get: (r) => r.quantity }, { label: "Status", html: (r) => status(r.status) }],
      D.orders), "Purchases › Orders");
    },
    "/purchases/orders/new"(q) {
      page("New purchase order", `<form class="form" id="po-form">
        <label for="po-supplier">Supplier</label>
        <select id="po-supplier" name="supplier"><option value="">Choose a supplier</option>${D.suppliers.map((s) => `<option ${q.supplier === s.name ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select>
        <label for="po-product">Product</label>
        <select id="po-product" name="product"><option value="">Choose a product</option>${D.products.map((p) => `<option>${esc(p.name)}</option>`).join("")}</select>
        <label for="po-qty">Quantity</label><input id="po-qty" name="quantity" type="number" min="1" value="${esc(q.quantity || "")}">
        <label for="po-date">Expected delivery</label><input id="po-date" name="expected" type="date">
        <label for="po-notes">Notes</label><textarea id="po-notes" name="notes" rows="2"></textarea>
        <div><button type="submit" class="btn">Save purchase order</button> <a class="btn ghost" href="#/purchases/orders">Cancel</a></div>
      </form>`, "Purchases › Orders › New");
      $("#po-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const f = new FormData(e.target);
        if (!f.get("supplier") || !f.get("product") || !(Number(f.get("quantity")) > 0)) {
          toast("Choose a supplier and product, and enter a quantity.");
          return;
        }
        const po = window.AcmeApp.savePurchaseOrder(f.get("supplier"), f.get("product"), Number(f.get("quantity")));
        toast(`Purchase order ${po.number} saved.`);
        go("/purchases/orders");
      });
    },
    "/inventory/products"(q) {
      const rows = D.products.filter((p) => has(p.category, q.category) && has(p.name, q.name));
      page("Products", filters([{ name: "name", label: "Name" }, { name: "category", label: "Category", options: Object.keys(groupBy(D.products, "category")) }], q) + table([
        { label: "Code", get: (r) => r.id }, { label: "Product", get: (r) => r.name }, { label: "Category", get: (r) => r.category },
        { label: "Price", num: true, get: (r) => inr(r.price) }, { label: "In stock", num: true, get: (r) => r.stock }], rows), "Inventory › Products");
      wireFilters("/inventory/products");
    },
    "/inventory/stock"(q) {
      const rows = D.products.filter((p) => !q.low || p.stock <= p.reorder).sort((a, b) => a.stock - b.stock);
      page("Stock levels", filters([{ name: "low", label: "Only low stock", type: "checkbox" }], q) + table([
        { label: "Product", get: (r) => r.name }, { label: "In stock", num: true, get: (r) => r.stock },
        { label: "Reorder at", num: true, get: (r) => r.reorder }, { label: "", html: (r) => r.stock <= r.reorder ? status("low") : "" }], rows), "Inventory › Stock");
      wireFilters("/inventory/stock");
    },
    "/reports/gst"(q) {
      const months = {};
      for (const s of D.sales) if (inRange(s.date, q)) (months[s.date.slice(0, 7)] ||= { out: 0, inp: 0 }).out += s.gst;
      for (const p of D.purchases) if (inRange(p.date, q)) (months[p.date.slice(0, 7)] ||= { out: 0, inp: 0 }).inp += p.gst;
      const rows = Object.entries(months).sort((a, b) => b[0].localeCompare(a[0])).map(([m, v]) => ({ m, ...v }));
      page("GST summary", filters([{ name: "from", label: "From", type: "date" }, { name: "to", label: "To", type: "date" }], q) + table([
        { label: "Month", get: (r) => r.m }, { label: "Output GST", num: true, get: (r) => inr(r.out) },
        { label: "Input GST", num: true, get: (r) => inr(r.inp) }, { label: "Net payable", num: true, get: (r) => inr(r.out - r.inp) }], rows), "Reports › GST");
      wireFilters("/reports/gst");
    },
    "/reports/center"() {
      page("Report center", D.reports.length ? table([{ label: "Report", get: (r) => r.title }, { label: "Created", get: (r) => r.created },
        { label: "Rows", num: true, get: (r) => r.rows }, { label: "", html: (r) => `<a href="${r.url}" download="${esc(r.filename)}">Download CSV</a>` }], D.reports)
        : `<p class="empty">No reports yet. Try: "generate the sales report for last month".</p>`, "Reports › Report center");
    },
    "/settings/users"() {
      page("Users", table([{ label: "Name", get: (r) => r.name }, { label: "Email", get: (r) => r.email }, { label: "Role", get: (r) => r.role }], D.users), "Settings › Users");
    },
    "/settings/company"() {
      page("Company profile", `<form class="form"><label for="co-name">Company name</label><input id="co-name" value="${esc(D.company.name)}">
        <label for="co-gstin">GSTIN</label><input id="co-gstin" value="${esc(D.company.gstin)}">
        <label for="co-city">City</label><input id="co-city" value="${esc(D.company.city)}"></form>`, "Settings › Company");
    },
  };
  const salesCols = [
    { label: "Invoice", html: (r) => `<a href="#/sales/invoice?number=${r.number}">${r.number}</a>` }, { label: "Date", get: (r) => r.date },
    { label: "Customer", get: (r) => r.customer }, { label: "Amount", num: true, get: (r) => inr(r.amount) }, { label: "Status", html: (r) => status(r.status) }];
  pages["/sales/invoice"] = (q) => {
    const inv = D.sales.find((s) => s.number === q.number) || D.purchases.find((s) => s.number === q.number);
    if (!inv) return page("Invoice not found", `<p>No invoice ${esc(q.number)}.</p>`);
    page(`Invoice ${inv.number}`, `<dl class="detail"><dt>Party</dt><dd>${esc(inv.customer || inv.supplier)}</dd><dt>Date</dt><dd>${inv.date}</dd>
      <dt>Amount</dt><dd>${inr(inv.amount)}</dd><dt>GST</dt><dd>${inr(inv.gst)}</dd><dt>Status</dt><dd>${status(inv.status)}</dd></dl>`,
    inv.customer ? "Sales › Invoices" : "Purchases › Invoices");
  };
  function groupBy(rows, key) { return rows.reduce((a, r) => ((a[r[key]] ||= []).push(r), a), {}); }

  function render() {
    const { path, q } = parse();
    (pages[path] || pages["/dashboard"])(q);
    view.scrollTop = 0;
  }

  function toast(text) {
    const t = document.createElement("div");
    t.className = "app-toast";
    t.textContent = text;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 3500);
  }

  // -- sidebar groups open and close (like most ERPs: more clicks) ----------
  document.querySelectorAll(".group-head").forEach((b) => b.addEventListener("click", () => b.parentElement.classList.toggle("open")));

  // -- how many clicks people make --------------------------------------------
  let clicks = 0;
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-airhail-widget]")) return;
    clicks++;
    $("#clicks").textContent = clicks;
  }, true);

  document.body.insertAdjacentHTML("beforeend",
    `<datalist id="customer-names">${D.customers.map((c) => `<option value="${esc(c.name)}">`).join("")}</datalist>
     <datalist id="supplier-names">${D.suppliers.map((s) => `<option value="${esc(s.name)}">`).join("")}</datalist>`);

  window.AcmeApp = {
    go, toast, inr,
    savePurchaseOrder(supplier, product, quantity) {
      const po = { number: `PO-${7001 + D.orders.length}`, supplier, product, quantity, date: D.iso(D.today), status: "open" };
      D.orders.unshift(po);
      return po;
    },
  };
  render();
})();
