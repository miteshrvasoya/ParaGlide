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
import type { ReactNode } from "react";
import { AirHailClient, type ActionOptions, type EventName, type InitOptions, type QueryOptions, type ScreenOptions, type SearchOptions, type State, type TaskOptions } from "@airhail/web";
export interface AirHailProviderProps {
    /** Where the voice server is and which app this is. Read when the provider starts, and again
     *  if `server`, `key` or `user` change; change `user` when someone signs in or out. */
    options: InitOptions;
    children?: ReactNode;
}
export declare function AirHailProvider({ options, children }: AirHailProviderProps): import("react").JSX.Element;
/** The AirHail client, for `run`, `open`, `cancel`, `setMode` and so on. `undefined` until it has started. */
export declare function useAirHail(): AirHailClient | undefined;
/** "connecting", "idle", "listening", "thinking", "offline" ... */
export declare function useAirHailState(): State | undefined;
/** Listen to an AirHail event ("heard", "say", "done", "error" ...) while mounted. */
export declare function useAirHailEvent(event: EventName, fn: (data: any) => void): void;
/** A screen people can ask for: "open invoices from Apex for last month". */
export declare function useAirHailScreen(id: string, options: ScreenOptions): void;
/**
 * Several screens at once, for the whole app. Put this where it is always mounted (the layout
 * or root), not inside a page: "open reports" must work while another page is showing.
 */
export declare function useAirHailScreens(screens: Record<string, ScreenOptions>): void;
/** Something people can look up by name or number: "find invoice 4521". */
export declare function useAirHailSearch(type: string, options: SearchOptions): void;
/** A question the app can answer: "what were sales this month?" */
export declare function useAirHailQuery(id: string, options: QueryOptions): void;
/** Something that changes data. Asks first unless `risk: "safe"`; payments and trades are never run by voice. */
export declare function useAirHailAction(id: string, options: ActionOptions): void;
/** A long job that runs in the background: a report, an export. */
export declare function useAirHailTask(id: string, options: TaskOptions): void;
/** Tell AirHail which of your screens is showing, if it can't tell from the address. */
export declare function useAirHailCurrentScreen(id: string | undefined): void;
export type { AirHailClient, InitOptions, ScreenOptions, SearchOptions, QueryOptions, ActionOptions, TaskOptions, State };
