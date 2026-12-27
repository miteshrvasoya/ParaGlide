/**
 * AirHail for React.
 *
 *   <AirHailProvider options={{ server: "https://voice.example.com", key: "pk_..." }}>
 *     <App />
 *   </AirHailProvider>
 *
 *   function Invoices() {
 *     const navigate = useNavigate();
 *     useAirHailScreen("invoices", { title: "Invoices", params: { customer: "string" },
 *       open: (p) => navigate(`/invoices?${new URLSearchParams(p)}`) });
 *     ...
 *   }
 *
 * A screen, question or action is known to AirHail while its component is on screen. Handlers
 * always see the latest props and state, so they never go stale.
 */

import { createContext, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { AirHailClient, Registrar, type ActionOptions, type EventName, type InitOptions, type Kind,
         type QueryOptions, type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";

const Context = createContext<Registrar | null>(null);

export interface AirHailProviderProps {
  /** Where the voice server is and which app this is. Read when the provider starts, and again
   *  if `server`, `key` or `user` change; change `user` when someone signs in or out. */
  options: InitOptions;
  children?: ReactNode;
}

export function AirHailProvider({ options, children }: AirHailProviderProps) {
  const [registrar] = useState(() => new Registrar());
  const latest = useRef(options);
  latest.current = options;
  useEffect(() => {
    // Not made while rendering: the server renders too, and React renders twice in development.
    const client = new AirHailClient(latest.current);
    registrar.attach(client);
    return () => { registrar.detach(); client.destroy(); };
  }, [registrar, options.server, options.key, options.user]);
  return <Context.Provider value={registrar}>{children}</Context.Provider>;
}

function useRegistrar(): Registrar {
  const r = useContext(Context);
  if (!r) throw new Error("AirHail: wrap your app in <AirHailProvider>");
  return r;
}

/** The AirHail client, for `run`, `open`, `cancel`, `setMode` and so on. `undefined` until it has started. */
export function useAirHail(): AirHailClient | undefined {
  const r = useRegistrar();
  return useSyncExternalStore((fn) => r.watch(fn), () => r.client, () => undefined);
}

/** "connecting", "idle", "listening", "thinking", "offline" ... */
export function useAirHailState(): State | undefined {
  const client = useAirHail();
  return useSyncExternalStore(
    (fn) => client ? client.on("state", fn) : () => {},
    () => client?.state, () => undefined);
}

/** Listen to an AirHail event ("heard", "say", "done", "error" ...) while mounted. */
export function useAirHailEvent(event: EventName, fn: (data: any) => void): void {
  const client = useAirHail();
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => client?.on(event, (d) => latest.current(d)), [client, event]);
}

const CALLBACKS = ["open", "isActive", "handler"] as const;

function useRegister<K extends Kind>(kind: K, id: string, options: any): void {
  const registrar = useRegistrar();
  const latest = useRef(options);
  latest.current = options;
  // Re-register only when what AirHail is told changes, not on every render.
  const shape = JSON.stringify(options, (_k, v) => typeof v === "function" ? "fn" : v);
  useEffect(() => {
    const wrapped: any = { ...latest.current };
    for (const name of CALLBACKS) {
      if (typeof wrapped[name] === "function") wrapped[name] = (...a: any[]) => latest.current[name](...a);
    }
    return registrar.add(kind, id, wrapped);
  }, [registrar, kind, id, shape]);
}

/** A screen people can ask for: "open invoices from Apex for last month". */
export function useAirHailScreen(id: string, options: ScreenOptions): void { useRegister("screen", id, options); }
/**
 * Several screens at once, for the whole app. Put this where it is always mounted (the layout
 * or root), not inside a page: "open reports" must work while another page is showing.
 */
export function useAirHailScreens(screens: Record<string, ScreenOptions>): void {
  const registrar = useRegistrar();
  const latest = useRef(screens);
  latest.current = screens;
  const shape = JSON.stringify(screens, (_k, v) => typeof v === "function" ? "fn" : v);
  useEffect(() => {
    const undo = Object.keys(latest.current).map((id) => {
      const wrapped: any = { ...latest.current[id] };
      for (const name of CALLBACKS) {
        if (typeof wrapped[name] === "function") wrapped[name] = (...a: any[]) => (latest.current[id] as any)[name](...a);
      }
      return registrar.add("screen", id, wrapped);
    });
    return () => undo.forEach((f) => f());
  }, [registrar, shape]);
}

/** Something people can look up by name or number: "find invoice 4521". */
export function useAirHailSearch(type: string, options: SearchOptions): void { useRegister("search", type, options); }
/** A question the app can answer: "what were sales this month?" */
export function useAirHailQuery(id: string, options: QueryOptions): void { useRegister("query", id, options); }
/** Something that changes data. Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export function useAirHailAction(id: string, options: ActionOptions): void { useRegister("action", id, options); }
/** A long job that runs in the background: a report, an export. */
export function useAirHailTask(id: string, options: TaskOptions): void { useRegister("task", id, options); }

/** Tell AirHail which of your screens is showing, if it can't tell from the address. */
export function useAirHailCurrentScreen(id: string | undefined): void {
  const client = useAirHail();
  useEffect(() => { client?.setScreen(id); }, [client, id]);
}

export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
