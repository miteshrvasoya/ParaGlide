// A small app wired to AirHail with @airhail/vue. Made-up data, kept in memory.
import { computed, createApp, defineComponent, onMounted, ref, watchEffect } from "vue";
import { AirHailPlugin, useAirHail, useAirHailAction, useAirHailQuery, useAirHailScreens, useAirHailState } from "@airhail/vue";

const INVOICES = [
  { no: "INV-1", customer: "Apex Traders", amount: 1200, status: "unpaid" },
  { no: "INV-2", customer: "Apex Traders", amount: 800, status: "paid" },
  { no: "INV-3", customer: "Birch & Co", amount: 450, status: "unpaid" },
  { no: "INV-4", customer: "Cedar Labs", amount: 2300, status: "unpaid" },
];
const route = ref({ path: "/", params: {} });
const read = () => { const [path, q = ""] = location.hash.slice(1).split("?"); route.value = { path: path || "/", params: Object.fromEntries(new URLSearchParams(q)) }; };
addEventListener("hashchange", read); read();
const go = (path, params = {}) => { const q = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v))).toString(); location.hash = path + (q ? "?" + q : ""); };

const Invoices = defineComponent({
  template: `<h1>Invoices</h1><p id="count">{{ rows.length }} invoices</p>
    <table><thead><tr><th>No.</th><th>Customer</th><th>Amount</th><th>Status</th></tr></thead>
    <tbody><tr v-for="r in rows" :key="r.no"><td>{{ r.no }}</td><td>{{ r.customer }}</td><td>{{ r.amount }}</td><td>{{ r.status }}{{ flagged.includes(r.no) ? " (flagged)" : "" }}</td></tr></tbody></table>`,
  setup() {
    const flagged = ref([]);
    const rows = computed(() => { const p = route.value.params; return INVOICES.filter((i) => (!p.customer || i.customer.toLowerCase().includes(p.customer.toLowerCase())) && (!p.status || i.status === p.status)); });
    useAirHailQuery("totalDue", { title: "Total due", keywords: ["outstanding", "owed"],
      handler: () => ({ say: `Total due on this page is ${rows.value.filter((r) => r.status === "unpaid").reduce((a, r) => a + r.amount, 0)} rupees.` }) });
    useAirHailAction("flagInvoice", { title: "Flag an invoice", params: { number: { type: "string", required: true } }, risk: "confirm",
      handler: ({ number }) => { flagged.value.push(number); return { say: `Flagged ${number}.` }; } });
    useAirHailAction("payInvoice", { title: "Pay invoice", params: { number: "string" }, handler: () => { window.PAID = true; } });
    return { rows, flagged };
  },
});

const App = defineComponent({
  components: { Invoices },
  template: `<nav><a :class="{ on: route.path === '/' }" href="#/">Home</a><a :class="{ on: route.path === '/invoices' }" href="#/invoices">Invoices</a>
    <a :class="{ on: route.path === '/notes' }" href="#/notes">Notes</a><span style="color:#94a3b8;margin-left:auto" id="voice-state">{{ state }}</span></nav>
    <main><Invoices v-if="route.path === '/invoices'" /><template v-else-if="route.path === '/notes'"><h1>Notes</h1><p>Nothing here.</p></template><h1 v-else>Home</h1></main>`,
  setup() {
    useAirHailScreens({
      invoices: { title: "Invoices", params: { customer: "string", status: { type: "enum", enum: ["paid", "unpaid"] } }, open: (p) => go("/invoices", p) },
      notes: { title: "Notes", open: () => go("/notes") },
    });
    const client = useAirHail();
    watchEffect(() => { window.pg = client.value; });
    return { route, state: useAirHailState() };
  },
});

createApp(App).use(AirHailPlugin, { server: location.origin, key: new URLSearchParams(location.search).get("key") || "pk_local_dev" }).mount("#app");
