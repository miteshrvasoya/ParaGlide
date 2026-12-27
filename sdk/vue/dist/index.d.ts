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
import { type App, type ShallowRef } from "vue";
import { AirHailClient, type ActionOptions, type EventName, type InitOptions, type QueryOptions, type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";
export declare const AirHailPlugin: {
    install(app: App, options: InitOptions): void;
};
/** The client (`run`, `open`, `cancel`, `setMode` ...) as a ref; empty until it has started. */
export declare function useAirHail(): ShallowRef<AirHailClient | undefined>;
/** "connecting", "idle", "listening", "thinking", "offline" ... as a ref. */
export declare function useAirHailState(): ShallowRef<State | undefined>;
/** Listen to an event while the component lives. */
export declare function useAirHailEvent(event: EventName, fn: (data: any) => void): void;
/** Several screens at once. Call it in the root component: screens must not depend on the current page. */
export declare function useAirHailScreens(screens: Record<string, ScreenOptions>): void;
export declare function useAirHailScreen(id: string, options: ScreenOptions): void;
export declare function useAirHailSearch(type: string, options: SearchOptions): void;
export declare function useAirHailQuery(id: string, options: QueryOptions): void;
/** Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export declare function useAirHailAction(id: string, options: ActionOptions): void;
export declare function useAirHailTask(id: string, options: TaskOptions): void;
export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
