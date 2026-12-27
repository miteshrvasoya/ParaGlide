/**
 * AirHail for Angular 16 and later (standalone or NgModule apps).
 *
 *   // main.ts
 *   bootstrapApplication(AppComponent, { providers: [
 *     provideRouter(routes),
 *     provideAirHail({ server: "https://voice.example.com", key: "pk_..." }),
 *   ]});
 *
 *   // a component that is always there (the root), so "open invoices" works from any page:
 *   export class AppComponent {
 *     router = inject(Router);
 *     constructor() {
 *       airhailScreen("invoices", { title: "Invoices", params: { customer: "string" },
 *         open: (p) => this.router.navigate(["/invoices"], { queryParams: p }) });
 *     }
 *   }
 *
 *   // a page: known only while it is showing
 *   constructor() { airhailQuery("totalDue", { title: "Total due", handler: () => ({ say: `${this.total()} due` }) }); }
 *
 * The helpers work in any injection context (constructors and field initialisers) and take
 * their registration back when the component is destroyed. Handlers run inside Angular's
 * zone, so a router call or a signal update from a voice command refreshes the screen.
 */

import { DestroyRef, ENVIRONMENT_INITIALIZER, InjectionToken, NgZone, inject, makeEnvironmentProviders,
         signal, type EnvironmentProviders, type Signal } from "@angular/core";
import { AirHailClient, Registrar, type ActionOptions, type InitOptions, type Kind, type QueryOptions,
         type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";

export const AIRHAIL_OPTIONS = new InjectionToken<InitOptions>("AirHail options");

/** What provideAirHail sets up: the client, its state, and the registrations. */
export class AirHailService {
  readonly registrar = new Registrar();
  private readonly _client = signal<AirHailClient | undefined>(undefined);
  private readonly _state = signal<State | undefined>(undefined);
  readonly client: Signal<AirHailClient | undefined> = this._client.asReadonly();
  readonly state: Signal<State | undefined> = this._state.asReadonly();

  constructor(private readonly zone: NgZone, options: InitOptions) {
    if (typeof window === "undefined") return;              // server-side rendering: nothing to start
    // Outside Angular's zone: the connection and microphone must not trigger a refresh each time.
    const c = this.zone.runOutsideAngular(() => new AirHailClient(options));
    this.registrar.attach(c);
    this._client.set(c);
    this._state.set(c.state);
    c.on("state", (s: State) => this.zone.run(() => this._state.set(s)));
  }

  /** Run something of the app's in Angular's zone. */
  inZone<F extends (...a: any[]) => any>(fn: F): F {
    return ((...args: any[]) => this.zone.run(() => fn(...args))) as F;
  }

  destroy(): void {
    this.registrar.detach();
    this._client()?.destroy();
    this._client.set(undefined);
  }
}

/** Add to `providers` (bootstrapApplication or an NgModule). */
export function provideAirHail(options: InitOptions): EnvironmentProviders {
  return makeEnvironmentProviders([
    { provide: AIRHAIL_OPTIONS, useValue: options },
    { provide: AirHailService, useFactory: () => {
      const service = new AirHailService(inject(NgZone), inject(AIRHAIL_OPTIONS));
      inject(DestroyRef).onDestroy(() => service.destroy());
      return service;
    } },
    // Start at once, not when the first component asks.
    { provide: ENVIRONMENT_INITIALIZER, multi: true, useValue: () => { inject(AirHailService); } },
  ]);
}

/** The service, for `client()`, `state()` and so on. */
export function injectAirHail(): AirHailService {
  const service = inject(AirHailService, { optional: true });
  if (!service) throw new Error("AirHail: add provideAirHail({ server, key }) to your providers");
  return service;
}

/** The voice state as a signal: "idle", "listening", "thinking", "offline" ... */
export function airhailState(): Signal<State | undefined> { return injectAirHail().state; }

const CALLBACKS = ["open", "isActive", "handler"] as const;

function register<K extends Kind>(kind: K, id: string, options: any): void {
  const service = injectAirHail();
  const wrapped: any = { ...options };
  for (const name of CALLBACKS) if (typeof wrapped[name] === "function") wrapped[name] = service.inZone(wrapped[name]);
  const off = service.registrar.add(kind, id, wrapped);
  inject(DestroyRef).onDestroy(off);
}

/** A screen people can ask for. Register it in the root component, not in a page. */
export function airhailScreen(id: string, options: ScreenOptions): void { register("screen", id, options); }
/** Something people can look up by name or number: "find invoice 4521". */
export function airhailSearch(type: string, options: SearchOptions): void { register("search", type, options); }
/** A question the app can answer: "what were sales this month?" */
export function airhailQuery(id: string, options: QueryOptions): void { register("query", id, options); }
/** Something that changes data. Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export function airhailAction(id: string, options: ActionOptions): void { register("action", id, options); }
/** A long job in the background: a report, an export. */
export function airhailTask(id: string, options: TaskOptions): void { register("task", id, options); }

export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
