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
import { InjectionToken, NgZone, type EnvironmentProviders, type Signal } from "@angular/core";
import { AirHailClient, Registrar, type ActionOptions, type InitOptions, type QueryOptions, type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";
export declare const AIRHAIL_OPTIONS: InjectionToken<InitOptions>;
/** What provideAirHail sets up: the client, its state, and the registrations. */
export declare class AirHailService {
    private readonly zone;
    readonly registrar: Registrar;
    private readonly _client;
    private readonly _state;
    readonly client: Signal<AirHailClient | undefined>;
    readonly state: Signal<State | undefined>;
    constructor(zone: NgZone, options: InitOptions);
    /** Run something of the app's in Angular's zone. */
    inZone<F extends (...a: any[]) => any>(fn: F): F;
    destroy(): void;
}
/** Add to `providers` (bootstrapApplication or an NgModule). */
export declare function provideAirHail(options: InitOptions): EnvironmentProviders;
/** The service, for `client()`, `state()` and so on. */
export declare function injectAirHail(): AirHailService;
/** The voice state as a signal: "idle", "listening", "thinking", "offline" ... */
export declare function airhailState(): Signal<State | undefined>;
/** A screen people can ask for. Register it in the root component, not in a page. */
export declare function airhailScreen(id: string, options: ScreenOptions): void;
/** Something people can look up by name or number: "find invoice 4521". */
export declare function airhailSearch(type: string, options: SearchOptions): void;
/** A question the app can answer: "what were sales this month?" */
export declare function airhailQuery(id: string, options: QueryOptions): void;
/** Something that changes data. Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export declare function airhailAction(id: string, options: ActionOptions): void;
/** A long job in the background: a report, an export. */
export declare function airhailTask(id: string, options: TaskOptions): void;
export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
