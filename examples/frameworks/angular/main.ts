// A small app wired to AirHail with @airhail/angular. Made-up data, kept in memory.
import "zone.js";
import "@angular/compiler";
import { Component, computed, inject, signal } from "@angular/core";
import { bootstrapApplication } from "@angular/platform-browser";
import { airhailAction, airhailQuery, airhailScreen, airhailState, injectAirHail, provideAirHail } from "@airhail/angular";

const INVOICES = [
  { no: "INV-1", customer: "Apex Traders", amount: 1200, status: "unpaid" },
  { no: "INV-2", customer: "Apex Traders", amount: 800, status: "paid" },
  { no: "INV-3", customer: "Birch & Co", amount: 450, status: "unpaid" },
  { no: "INV-4", customer: "Cedar Labs", amount: 2300, status: "unpaid" },
];

const route = signal<{ path: string; params: Record<string, string> }>({ path: "/", params: {} });
const read = () => { const [path, q = ""] = location.hash.slice(1).split("?"); route.set({ path: path || "/", params: Object.fromEntries(new URLSearchParams(q)) }); };
addEventListener("hashchange", read); read();
const go = (path: string, params: Record<string, string> = {}) => {
  const q = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v))).toString();
  location.hash = path + (q ? "?" + q : "");
};

@Component({
  selector: "app-invoices",
  standalone: true,
  template: `<h1>Invoices</h1><p id="count">{{ rows().length }} invoices</p>
    <table><thead><tr><th>No.</th><th>Customer</th><th>Amount</th><th>Status</th></tr></thead>
    <tbody>@for (r of rows(); track r.no) { <tr><td>{{ r.no }}</td><td>{{ r.customer }}</td><td>{{ r.amount }}</td><td>{{ r.status }}{{ flagged().includes(r.no) ? " (flagged)" : "" }}</td></tr> }</tbody></table>`,
})
class Invoices {
  flagged = signal<string[]>([]);
  rows = computed(() => { const p = route().params; return INVOICES.filter((i) => (!p["customer"] || i.customer.toLowerCase().includes(p["customer"].toLowerCase())) && (!p["status"] || i.status === p["status"])); });
  constructor() {
    airhailQuery("totalDue", { title: "Total due", keywords: ["outstanding", "owed"],
      handler: () => ({ say: `Total due on this page is ${this.rows().filter((r) => r.status === "unpaid").reduce((a, r) => a + r.amount, 0)} rupees.` }) });
    airhailAction("flagInvoice", { title: "Flag an invoice", params: { number: { type: "string", required: true } }, risk: "confirm",
      handler: ({ number }) => { this.flagged.update((f) => [...f, number]); return { say: `Flagged ${number}.` }; } });
    airhailAction("payInvoice", { title: "Pay invoice", params: { number: "string" }, handler: () => { (window as any).PAID = true; } });
  }
}

@Component({
  selector: "app-root",
  standalone: true,
  imports: [Invoices],
  template: `<nav><a [class.on]="route().path === '/'" href="#/">Home</a><a [class.on]="route().path === '/invoices'" href="#/invoices">Invoices</a>
    <a [class.on]="route().path === '/notes'" href="#/notes">Notes</a><span style="color:#94a3b8;margin-left:auto" id="voice-state">{{ state() }}</span></nav>
    <main>@switch (route().path) { @case ("/invoices") { <app-invoices /> } @case ("/notes") { <h1>Notes</h1><p>Nothing here.</p> } @default { <h1>Home</h1> } }</main>`,
})
class App {
  route = route;
  state = airhailState();
  constructor() {
    // Always mounted, so "open notes" works from any page.
    airhailScreen("invoices", { title: "Invoices", params: { customer: "string", status: { type: "enum", enum: ["paid", "unpaid"] } }, open: (p) => go("/invoices", p) });
    airhailScreen("notes", { title: "Notes", open: () => go("/notes") });
    const service = injectAirHail();
    queueMicrotask(() => { (window as any).pg = service.client(); });
  }
}

bootstrapApplication(App, {
  providers: [provideAirHail({ server: location.origin, key: new URLSearchParams(location.search).get("key") || "pk_local_dev" })],
}).catch((e) => console.error(e));
