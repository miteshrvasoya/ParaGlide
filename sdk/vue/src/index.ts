/**
 * AirHail for Vue 3.
 *
 *   app.use(AirHailPlugin, { server: "https://voice.example.com", key: "pk_..." });
 *
 *   // in the root component (always mounted), so "open invoices" works from any page:
 *   useAirHailScreens({ invoices: { title: "Invoices", open: (p) => router.push({ name: "invoices", query: p }) } });
 *
 *   // in a page: known only while the page is showing
 *   useAirHailQuery("totalDue", { title: "Total due", handler: () => ({ say: `${total.value} due` }) });
 *
 * Handlers are plain closures, so they see the latest refs without any extra work.
 */

import { getCurrentScope, inject, onScopeDispose, shallowRef, type App, type InjectionKey, type ShallowRef } from "vue";
import { AirHailClient, Registrar, type ActionOptions, type EventName, type InitOptions, type Kind,
         type QueryOptions, type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";

interface Bag { registrar: Registrar; client: ShallowRef<AirHailClient | undefined>; state: ShallowRef<State | undefined> }
const KEY: InjectionKey<Bag> = Symbol("airhail");

export const AirHailPlugin = {
  install(app: App, options: InitOptions) {
    const registrar = new Registrar();
    const client = shallowRef<AirHailClient>();
    const state = shallowRef<State>();
    if (typeof window !== "undefined") {            // not while rendering on the server
      const c = new AirHailClient(options);
      registrar.attach(c);
      client.value = c;
      state.value = c.state;
      c.on("state", (s) => { state.value = s; });
      const stop = () => { registrar.detach(); c.destroy(); client.value = undefined; };
      (app as any).onUnmount?.(stop);
    }
    app.provide(KEY, { registrar, client, state });
  },
};

function bag(): Bag {
  const b = inject(KEY, null);
  if (!b) throw new Error("AirHail: install the plugin first: app.use(AirHailPlugin, { server, key })");
  return b;
}

/** The client (`run`, `open`, `cancel`, `setMode` ...) as a ref; empty until it has started. */
export function useAirHail(): ShallowRef<AirHailClient | undefined> { return bag().client; }
/** "connecting", "idle", "listening", "thinking", "offline" ... as a ref. */
export function useAirHailState(): ShallowRef<State | undefined> { return bag().state; }

/** Listen to an event while the component lives. */
export function useAirHailEvent(event: EventName, fn: (data: any) => void): void {
  const { client } = bag();
  const c = client.value;
  if (!c) return;
  const off = c.on(event, fn);
  if (getCurrentScope()) onScopeDispose(off);
}

function register<K extends Kind>(kind: K, id: string, options: any): void {
  const off = bag().registrar.add(kind, id, options);
  if (getCurrentScope()) onScopeDispose(off);
}

/** Several screens at once. Call it in the root component: screens must not depend on the current page. */
export function useAirHailScreens(screens: Record<string, ScreenOptions>): void {
  for (const [id, o] of Object.entries(screens)) register("screen", id, o);
}
export function useAirHailScreen(id: string, options: ScreenOptions): void { register("screen", id, options); }
export function useAirHailSearch(type: string, options: SearchOptions): void { register("search", type, options); }
export function useAirHailQuery(id: string, options: QueryOptions): void { register("query", id, options); }
/** Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export function useAirHailAction(id: string, options: ActionOptions): void { register("action", id, options); }
export function useAirHailTask(id: string, options: TaskOptions): void { register("task", id, options); }

export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
