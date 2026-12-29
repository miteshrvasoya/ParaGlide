"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card, Empty } from "./ui";

interface Routine { id: number; phrase: string; steps: string[] }
const BLANK = { id: null as number | null, phrase: "", steps: "" };

/** A phrase that stands for a list of commands. */
export function Routines({ team }: { team?: boolean }) {
  const [rows, setRows] = useState<Routine[] | null>(null);
  const [form, setForm] = useState(BLANK);
  const [error, setError] = useState("");
  const load = useCallback(() => api<{ rows: Routine[] }>("GET", "/routines").then((d) => setRows(d.rows)).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  async function send(path: string, body: unknown) {
    setError("");
    try { await api("POST", path, body); setForm(BLANK); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
  }

  return (
    <>
      <Card title={team ? "Commands for everyone using your app" : "Your commands"}>
        {rows === null ? <Empty>Loading…</Empty> : !rows.length ? <Empty>None yet. Add one below.</Empty> : (
          <ul className="facts">
            {rows.map((r) => (
              <li key={r.id}>
                <b>“{r.phrase}”</b>
                <ol style={{ paddingLeft: 20 }}>{r.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
                <button type="button" onClick={() => { setError(""); setForm({ id: r.id, phrase: r.phrase, steps: r.steps.join("\n") }); }}>Edit</button>{" "}
                <button type="button" onClick={() => send("/routines/delete", { id: r.id })}>Delete</button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title={form.id === null ? "Add a command" : "Change a command"}>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); send("/routines", { id: form.id, phrase: form.phrase, steps: form.steps.split("\n") }); }}>
          <label>What you say
            <input value={form.phrase} maxLength={80} required placeholder="chase up {customer}" onChange={(e) => setForm({ ...form, phrase: e.target.value })} />
          </label>
          <label>What it does, one command on each line
            <textarea rows={5} required value={form.steps} placeholder={"show unpaid invoices for {customer}\nopen the customers screen"} onChange={(e) => setForm({ ...form, steps: e.target.value })} />
          </label>
          <p className="small">Write each line as you would say it. A word in braces, like {"{customer}"}, takes whatever you say in that place.
            The lines run in order and stop at the first that doesn&apos;t work. Deleting, sending and submitting still ask first, and payments, transfers and trades are never run.
            Each line counts as one command.</p>
          <p className="error" role="alert">{error}</p>
          <div className="row">
            <button type="submit" className="primary">{form.id === null ? "Add" : "Save"}</button>
            {form.id !== null && <button type="button" onClick={() => { setError(""); setForm(BLANK); }}>Cancel</button>}
          </div>
        </form>
      </Card>
    </>
  );
}
