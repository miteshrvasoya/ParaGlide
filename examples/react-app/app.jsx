// Pulse Projects: a sample single-page app with client-side routing and home-made controls.
// Nothing is registered with AirHail. Made-up data, kept in memory.
import { useEffect, useId, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { createPortal } from "react-dom";

const BASE = "/react";
const PEOPLE = ["Maya Lin", "Omar Haddad", "Priya Nair", "Tom Becker"];
const STATUS = ["To do", "In progress", "Blocked", "Done"];
const WORDS = ["Login page", "Billing export", "Search speed", "Email templates", "Audit log", "Dark mode"];
const start = Array.from({ length: 18 }, (_, i) => ({ id: `T-${101 + i}`, title: `${WORDS[i % 6]} ${1 + Math.floor(i / 6)}`,
  owner: PEOPLE[(i * 3) % 4], status: STATUS[(i * 5) % 4] }));

// A web component with a shadow root, as design systems ship them.
customElements.define("pulse-rating", class extends HTMLElement {
  connectedCallback() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<fieldset><legend>Team mood</legend>${[1, 2, 3].map((n) =>
      `<button type="button">${["Low", "Fine", "Great"][n - 1]}</button>`).join("")} <output>not set</output></fieldset>`;
    root.querySelectorAll("button").forEach((b) => { b.onclick = () => { root.querySelector("output").textContent = `Mood is ${b.textContent}`; }; });
  }
});

function usePath() {
  const [path, set] = useState(location.pathname);
  useEffect(() => { const f = () => set(location.pathname); addEventListener("popstate", f); return () => removeEventListener("popstate", f); }, []);
  return [path, (to) => { history.pushState({}, "", to); set(to); }];
}

// Opens on mousedown and draws its list at the end of the page, like many UI libraries.
function Select({ label, value, options, onChange }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const ref = useRef();
  const r = open && ref.current.getBoundingClientRect();
  return <>
    <span id={id}>{label}</span>
    <div ref={ref} role="combobox" tabIndex={0} aria-labelledby={id} aria-expanded={open} aria-controls={open ? `${id}l` : undefined}
      style={{ border: "1px solid #99a", background: "#fff", padding: "6px 10px", minWidth: 110, cursor: "pointer" }}
      onMouseDown={() => setOpen(!open)} onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>{value || "Any"}</div>
    {open && createPortal(<ul role="listbox" id={`${id}l`} style={{ left: r.left, top: r.bottom + scrollY }}>
      {options.map((o) => <li key={o} role="option" aria-selected={o === value} onClick={() => { onChange(o === "Any" ? "" : o); setOpen(false); }}>{o}</li>)}
    </ul>, document.body)}
  </>;
}

// Suggestions arrive a little later, as if from a server.
function Suggest({ label, value, onChange }) {
  const [list, setList] = useState([]);
  const [text, setText] = useState(value);
  const typed = (t) => { setText(t); onChange(""); setTimeout(() => setList(PEOPLE.filter((p) => t && p.toLowerCase().includes(t.toLowerCase()))), 250); };
  return <label>{label} <input role="combobox" aria-expanded={list.length > 0} value={text} onChange={(e) => typed(e.target.value)} />
    {list.length > 0 && <ul role="listbox">{list.map((p) => <li key={p} role="option" onClick={() => { setText(p); onChange(p); setList([]); }}>{p}</li>)}</ul>}</label>;
}

function NewTask({ onSave, onClose }) {
  const [t, set] = useState({ title: "", owner: "", status: "To do", urgent: false });
  return <div className="shade"><form className="box" role="dialog" aria-modal="true" aria-label="New task"
    onSubmit={(e) => { e.preventDefault(); if (t.title && t.owner) onSave(t); }}>
    <h2>New task</h2>
    <label>Title <input value={t.title} onChange={(e) => set({ ...t, title: e.target.value })} /></label>
    <Suggest label="Owner" value={t.owner} onChange={(owner) => set((x) => ({ ...x, owner }))} />
    <div><Select label="Status" value={t.status} options={STATUS} onChange={(status) => set({ ...t, status })} /></div>
    <label><input type="checkbox" checked={t.urgent} onChange={(e) => set({ ...t, urgent: e.target.checked })} /> Urgent</label>
    <div className="bar"><button>Save task</button><button type="button" onClick={onClose}>Cancel</button></div>
  </form></div>;
}

function Tasks({ tasks, setTasks }) {
  const [status, setStatus] = useState("");
  const [find, setFind] = useState("");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState();
  const [ready, setReady] = useState(false);
  useEffect(() => { const t = setTimeout(() => setReady(true), 500); return () => clearTimeout(t); }, []);
  const rows = tasks.filter((t) => (!status || t.status === status) && t.title.toLowerCase().includes(find.toLowerCase()));
  if (!ready) return <><h1>Tasks</h1><p aria-busy="true">Loading...</p></>;
  return <><h1>Tasks</h1>
    <div className="bar"><input type="search" placeholder="Find a task" value={find} onChange={(e) => setFind(e.target.value)} />
      <Select label="Status" value={status} options={["Any", ...STATUS]} onChange={setStatus} />
      <button onClick={() => setAdding(true)}>New task</button></div>
    <p>{rows.length} tasks{open ? `. Opened ${open.id}: ${open.title}` : ""}</p>
    <div role="table" aria-label="Task list" className="grid">
      <div role="row" className="row head">{["ID", "Title", "Owner", "Status", ""].map((h) => <span role="columnheader" key={h}>{h}</span>)}</div>
      {rows.map((t) => <div role="row" className="row open" key={t.id} onClick={() => setOpen(t)}>
        <span role="cell">{t.id}</span><span role="cell">{t.title}</span><span role="cell">{t.owner}</span><span role="cell">{t.status}</span>
        <span role="cell"><button aria-label="Delete" onClick={(e) => { e.stopPropagation(); setTasks(tasks.filter((x) => x !== t)); }}>🗑</button></span></div>)}
    </div>
    {adding && <NewTask onClose={() => setAdding(false)} onSave={(t) => { setTasks([{ ...t, id: `T-${101 + tasks.length}` }, ...tasks]); setAdding(false); }} />}
  </>;
}

function Settings() {
  const [tab, setTab] = useState("Profile");
  const [mail, setMail] = useState(false);
  return <><h1>Settings</h1>
    <div role="tablist" className="bar">{["Profile", "Notifications", "Team"].map((t) =>
      <button role="tab" key={t} aria-selected={t === tab} onMouseDown={() => setTab(t)}>{t}</button>)}</div>
    {tab === "Profile" && <div role="tabpanel"><label>Display name <input defaultValue="Maya" /></label> <label>Password <input type="password" defaultValue="hunter2" /></label>
      <p data-pg-private>Home address: 12 Hidden Lane</p></div>}
    {tab === "Notifications" && <div role="tabpanel" className="bar"><span id="m">Email me every day</span>
      <button role="switch" aria-labelledby="m" aria-checked={mail} onClick={() => setMail(!mail)} /></div>}
    {tab === "Team" && <div role="tabpanel"><pulse-rating /></div>}
  </>;
}

function App() {
  const [path, go] = usePath();
  const [tasks, setTasks] = useState(start);
  const pages = { "/": "Overview", "/tasks": "Tasks", "/settings": "Settings" };
  const here = path.replace(BASE, "") || "/";
  return <><aside>{Object.entries(pages).map(([to, name]) => <a key={to} href={BASE + to} aria-current={here === to ? "page" : undefined}
    onClick={(e) => { e.preventDefault(); go(BASE + to); }}>{name}</a>)}</aside>
    <main>{here === "/tasks" ? <Tasks tasks={tasks} setTasks={setTasks} /> : here === "/settings" ? <Settings />
      : <><h1>Overview</h1><p>{tasks.length} tasks, {tasks.filter((t) => t.status === "Blocked").length} blocked.</p></>}</main></>;
}

createRoot(document.getElementById("root")).render(<App />);
