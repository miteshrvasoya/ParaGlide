/**
 * airhail.json: an app described in a file instead of JavaScript.
 *
 * Screens are addresses, and searches, questions, actions and tasks are requests to the
 * app's own API, sent by this browser with the user's own login. See docs/config-file.md;
 * `python -m airhail_core check` finds mistakes in a file.
 */
import type { ActionOptions, LearnedScreen, ParamSpec, QueryOptions, ScreenOptions, SearchOptions, TaskOptions } from "./types";
type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
export interface RequestSpec {
    method?: Method;
    /** Relative to `api.base`; `{name}` is filled in from the params. */
    path: string;
    /** A POST that only reads, such as a search: no confirmation needed. */
    readOnly?: boolean;
}
/** `as`: the name the app uses for it ("customer.id" goes inside "customer"). `in`: where it
 *  goes. `send`: "number" for ids the API wants as numbers. `values`: the app's own code for each choice, as { "Unpaid": "0" }. */
export type ConfigParam = ParamSpec["type"] | (ParamSpec & {
    as?: string;
    in?: "path" | "query" | "body";
    values?: Record<string, string | number | boolean>;
    send?: "number";
});
type ConfigParams = Record<string, ConfigParam>;
interface Named {
    title?: string;
    description?: string;
    keywords?: string[];
    params?: ConfigParams;
}
export interface AppConfig {
    version?: number;
    app?: {
        name: string;
        description?: string;
    };
    examples?: string[];
    wakeWord?: string[];
    /** How to open screens: "page" loads the address, "history" is for client-side routers. */
    routing?: "page" | "history";
    api?: {
        base?: string;
        headers?: Record<string, string>;
        credentials?: RequestCredentials;
    };
    screens?: Record<string, Named & {
        group?: string;
        path: string;
    }>;
    search?: Record<string, {
        description?: string;
        keywords?: string[];
        request: RequestSpec;
        param?: string;
        items?: string;
        title: string;
        subtitle?: string;
        screen?: string;
        params?: Record<string, string>;
    }>;
    queries?: Record<string, Named & {
        request: RequestSpec;
        pick?: string;
        say?: string;
    }>;
    actions?: Record<string, Named & {
        request: RequestSpec;
        risk?: "safe" | "confirm" | "blocked";
        pick?: string;
        say?: string;
    }>;
    tasks?: Record<string, Named & {
        request: RequestSpec;
        risk?: "safe" | "confirm" | "blocked";
        pick?: string;
        say?: string;
        url?: string;
    }>;
    filters?: LearnedScreen[];
}
/** The parts of the client that a file can fill in. */
export interface Target {
    screen(id: string, o: ScreenOptions): unknown;
    search(type: string, o: SearchOptions): unknown;
    query(id: string, o: QueryOptions): unknown;
    action(id: string, o: ActionOptions): unknown;
    task(id: string, o: TaskOptions): unknown;
}
export declare function fetchConfig(url: string): Promise<AppConfig>;
/** "customer.name" inside an object or list. */
export declare function dig(data: any, path?: string): any;
/** Fill "{a.b}" from data. */
export declare function template(text: string, data: any): string;
/** Headers may take a value from the page: "{meta:csrf-token}", "{cookie:XSRF-TOKEN}",
 *  "{localStorage:token}", "{sessionStorage:token}". */
export declare function headerValue(text: string): string | undefined;
/** Register everything in the file. `has` skips what the page registered itself. */
export declare function applyConfig(cfg: AppConfig, pg: Target, has: (kind: string, id: string) => boolean, opts: {
    navigate?: (path: string) => void;
    headers?: () => Record<string, string> | Promise<Record<string, string>>;
}): void;
export {};
