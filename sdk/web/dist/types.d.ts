/** Public types of the AirHail web SDK. */
import type { AppConfig } from "./config";
export type { AppConfig };
export type ParamType = "string" | "number" | "date" | "enum" | "boolean" | "id";
export interface ParamSpec {
    type: ParamType;
    description?: string;
    /** Allowed values, for type "enum". */
    enum?: string[];
    required?: boolean;
    /** What an id belongs to ("member"), so confirmations can show its name. Not needed for
     *  params with names like `memberId`. */
    of?: string;
    /** For learned filters: "search" looks anywhere, "model" needs the language model. */
    match?: "search" | "model";
}
/** A filter AirHail found on a screen by itself. */
export interface LearnedFilter {
    param: string;
    /** The field's label on the screen, and its kind. */
    label: string;
    field: string;
    type: ParamType;
    enum?: string[];
    match?: "search" | "model";
}
export interface LearnedScreen {
    path: string;
    title: string;
    filters: LearnedFilter[];
}
export type Params = Record<string, ParamSpec | ParamType>;
export type Values = Record<string, any>;
export interface ScreenOptions {
    title: string;
    /** Menu group, e.g. "Purchases" (helps "open purchase invoices"). */
    group?: string;
    description?: string;
    /** Other words people use for this screen: ["bills", "vendor bills"]. */
    keywords?: string[];
    /** Filters the screen understands; dates as YYYY-MM-DD. */
    params?: Params;
    /** Open the screen with these filters (use your router). */
    open: (params: Values) => void | Promise<void>;
    /** Optional: is this screen showing now? (default: compares `path` with the URL) */
    isActive?: () => boolean;
    /** Optional URL or hash of the screen, used to tell which screen is open. */
    path?: string;
}
export interface SearchResult {
    title: string;
    subtitle?: string;
    /** Screen to open for this result, and its params. */
    screen?: string;
    params?: Values;
    [key: string]: any;
}
export interface SearchOptions {
    description?: string;
    keywords?: string[];
    handler: (query: string) => SearchResult[] | Promise<SearchResult[]>;
}
export interface QueryOptions {
    title: string;
    description?: string;
    keywords?: string[];
    params?: Params;
    /** Return data; include `say` to control the spoken answer. */
    handler: (params: Values) => any | Promise<any>;
}
export interface ActionOptions {
    title: string;
    description?: string;
    keywords?: string[];
    params?: Params;
    /** "confirm": the user is asked (on screen and by voice) before it runs.
     *  "blocked": never run by voice (payments, transfers, trades). Actions whose id or title
     *  names a payment or trade are blocked even if you leave this out. */
    risk?: "safe" | "confirm" | "blocked";
    handler: (params: Values) => any | Promise<any>;
    /** Takes it back again. With this, the reply has an Undo button; without it, it has none. */
    undo?: (params: Values, result: any) => void | Promise<void>;
}
export interface TaskProgress {
    /** Update the line shown under the running task. */
    progress: (text: string) => void;
}
export interface TaskResult {
    /** Spoken and shown when the task finishes. */
    say?: string;
    /** A link to the result (a report, an export). */
    url?: string;
    filename?: string;
    [key: string]: any;
}
export interface TaskOptions {
    title: string;
    description?: string;
    keywords?: string[];
    params?: Params;
    risk?: "safe" | "confirm" | "blocked";
    /** Runs in the background; the user keeps working. */
    handler: (params: Values, ctx: TaskProgress) => TaskResult | void | Promise<TaskResult | void>;
}
export type ListenMode = "push" | "after-task" | "continuous" | "always";
export interface InitOptions {
    /** Your AirHail server, e.g. "https://voice.example.com". */
    server: string;
    /** Publishable key for this app. */
    key: string;
    /**
     * Fetch a sign-in token for the current user from your own backend, which signs it with
     * the app's secret. Needed when the key has a secret. Called again before it runs out.
     */
    getToken?: () => string | Promise<string>;
    app?: {
        name: string;
        description?: string;
    };
    /** A description of the app: its address ("/airhail.json") or the object itself. */
    config?: string | AppConfig;
    /** Extra headers for the requests in the config, such as your own login token. */
    headers?: () => Record<string, string> | Promise<Record<string, string>>;
    /**
     * Any id for the signed-in user. It never leaves the browser: it keeps one user from
     * continuing another's conversation in the same tab.
     */
    user?: string;
    /**
     * How voice works:
     * - "push": listen when the mic button or talk shortcut is pressed (default)
     * - "after-task": also listen again after each command until there's silence
     * - "continuous": the microphone stays on and every sentence is a command, until "stop listening"
     * - "always": keep listening; nothing is done unless a sentence starts with the wake word
     */
    listen?: ListenMode;
    /**
     * What starts a command in "always" mode, e.g. ["Hey Acme"] (up to 5; default: the app's name).
     * Two words work best. People can choose their own in the panel, unless `wakeWordFixed`.
     */
    wakeWord?: string[];
    /** Don't let people change the wake word in the panel. */
    wakeWordFixed?: boolean;
    /** In "always" mode: also listen without the wake word for some seconds after each command. */
    followUp?: boolean;
    /** Read answers aloud (default true). */
    speak?: boolean;
    /** Who turns speech into text: the AirHail server (default) or the browser. */
    stt?: "server" | "browser";
    /** Language for browser speech, e.g. "en-IN", "hi-IN". */
    lang?: string;
    /**
     * Names people say in commands, such as customers and products (up to 500), so they are
     * heard right. They go to the voice server; most important first.
     */
    vocabulary?: string[] | (() => string[] | Promise<string[]>);
    /** Find screens in the app's menus automatically (default true). */
    discover?: boolean | {
        selector?: string;
    };
    /**
     * Remember the filters of discovered screens in this browser, so using them needs no
     * language model (default true).
     */
    learn?: boolean;
    /** Filters you have checked, from `pg.learned()`: they work for every user from the start. */
    filters?: LearnedScreen[];
    /** For discovered screens: how to open a URL in your router. */
    navigate?: (path: string) => void;
    /** Keyboard shortcuts. Defaults: panel "ctrl+k", talk "ctrl+shift+space". */
    shortcuts?: {
        panel?: string | false;
        talk?: string | false;
    };
    /** Show the built-in mic button and panel (default true). */
    ui?: boolean | {
        position?: "bottom-right" | "bottom-left";
        accent?: string;
    };
    /** Shown as examples in the panel. */
    examples?: string[];
    /** Only for AirHail's browser extension. */
    host?: Host;
}
export interface Microphone {
    muted: boolean;
    level: number;
    start(): Promise<void>;
    stop(): void;
}
/**
 * What the browser extension does itself instead of leaving it to the page. On a site that
 * only the user has chosen, the page must not reach the connection, the microphone, what is
 * remembered, or the panel.
 */
export interface Host {
    connect(): WebSocket;
    microphone(onChunk: (pcm: ArrayBuffer) => void): Microphone;
    /** `lasting`: kept after the tab is closed. */
    recall(name: string, lasting: boolean): string | undefined;
    keep(name: string, value: string | undefined, lasting: boolean): void;
    /** Carry out a call itself (undefined: leave it to the client). `ask` shows the yes/no question. */
    run?(call: any, ask: (question: string) => Promise<boolean>): Promise<HostResult | undefined>;
}
export interface HostResult {
    ok: boolean;
    error?: string;
    declined?: boolean;
    /** Which ways of finding an element worked, for the server to learn from. */
    used?: any[];
}
export interface Outcome {
    ok: boolean;
    say: string;
    path?: "fast" | "model" | "memory" | "none";
    timing?: Record<string, number>;
}
export type EventName = "ready" | "state" | "partial" | "heard" | "call" | "say" | "done" | "error" | "task-start" | "task-done";
export type State = "connecting" | "idle" | "listening" | "standby" | "thinking" | "offline";
