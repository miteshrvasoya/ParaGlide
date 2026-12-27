// A small app wired to AirHail with @airhail/react. Made-up data, kept in memory.
import { StrictMode, useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { AirHailProvider, useAirHail, useAirHailAction, useAirHailQuery, useAirHailScreens, useAirHailState } from "@airhail/react";

const INVOICES = [
  { no: "INV-1", customer: "Apex Traders", amount: 1200, status: "unpaid" },
  { no: "INV-2", customer: "Apex Traders", amount: 800, status: "paid" },
  { no: "INV-3", customer: "Birch & Co", amount: 450, status: "unpaid" },
  { no: "INV-4", customer: "Cedar Labs", amount: 2300, status: "unpaid" },
];

function useHash() {
  const read = () => { const [path, q = ""] = location.hash.slice(1).split("?"); return [path || "/", Object.fromEntries(new URLSearchParams(q))]; };
  const [v, set] = useState(read);
  useEffect(() => { const f = () => set(read()); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return v;
}
const go = (path, params = {}) => { const q = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v))).toString(); location.hash = path + (q ? "?" + q : ""); };

function Shell({ children }) {
  const [path] = useHash();
  // Always mounted, so "open notes" works from any page.
  useAirHailScreens({
    invoices: { title: "Invoices", params: { customer: "string", status: { type: "enum", enum: ["paid", "unpaid"] } },
      open: (p) => go("/invoices", p) },
    notes: { title: "Notes", open: () => go("/notes") },
  });
  const client = useAirHail();
  useEffect(() => { window.pg = client; }, [client]);
  const state = useAirHailState();
  return <>
    <nav><a className={path === "/" ? "on" : ""} href="#/">Home</a><a className={path === "/invoices" ? "on" : ""} href="#/invoices">Invoices</a>
      <a className={path === "/notes" ? "on" : ""} href="#/notes">Notes</a><span style={{ color: "#94a3b8", marginLeft: "auto" }} id="voice-state">{state}</span></nav>
    <main>{children}</main></>;
}

function Invoices({ params }) {
  const rows = INVOICES.filter((i) => (!params.customer || i.customer.toLowerCase().includes(params.customer.toLowerCase())) && (!params.status || i.status === params.status));
  const [flagged, setFlagged] = useState([]);
  // Only while this page is showing: handlers read the latest state.
  useAirHailQuery("totalDue", { title: "Total due", keywords: ["outstanding", "owed"],
    handler: () => ({ say: `Total due on this page is ${rows.filter((r) => r.status === "unpaid").reduce((a, r) => a + r.amount, 0)} rupees.` }) });
  useAirHailAction("flagInvoice", { title: "Flag an invoice", params: { number: { type: "string", required: true } }, risk: "confirm",
    handler: ({ number }) => { setFlagged((f) => [...f, number]); return { say: `Flagged ${number}.` }; } });
  useAirHailAction("payInvoice", { title: "Pay invoice", params: { number: "string" }, handler: () => { window.PAID = true; } });
  return <><h1>Invoices</h1><p id="count">{rows.length} invoices</p>
    <table><thead><tr><th>No.</th><th>Customer</th><th>Amount</th><th>Status</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.no}><td>{r.no}</td><td>{r.customer}</td><td>{r.amount}</td><td>{r.status}{flagged.includes(r.no) ? " (flagged)" : ""}</td></tr>)}</tbody></table></>;
}

function Notes() { return <><h1>Notes</h1><p>Nothing here.</p></>; }

function App() {
  const [path, params] = useHash();
  return <Shell>{path === "/invoices" ? <Invoices params={params} /> : path === "/notes" ? <Notes /> : <h1>Home</h1>}</Shell>;
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <AirHailProvider options={{ server: location.origin, key: new URLSearchParams(location.search).get("key") || "pk_local_dev", ui: true }}>
      <App />
    </AirHailProvider>
  </StrictMode>);
