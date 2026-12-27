/** The built-in mic button and command panel, isolated from the app's styles. */
import type { ListenMode, SearchResult, State, TaskResult } from "./types";
export interface WidgetHandlers {
    submit: (text: string) => void;
    mic: () => void;
    mode: (m: ListenMode) => void;
    wake: (words: string) => void;
    pick: (item: SearchResult) => void;
}
export declare class Widget {
    private opts;
    private on;
    private host;
    private root;
    private $;
    private confirmResolve?;
    constructor(opts: {
        appName: string;
        position: "bottom-right" | "bottom-left";
        accent: string;
        examples: string[];
        mode: ListenMode;
        voice: boolean;
        shortcutHint: string;
        guarded?: boolean;
        always: boolean; /** wake words people may change */
        wake?: string;
    }, on: WidgetHandlers);
    private due;
    private watch;
    /** A popup that blocks the page must not block the panel: while one is open, live inside it. */
    private rehome;
    open(): void;
    close(): void;
    toggle(): void;
    get isOpen(): boolean;
    /** Open, and the person is typing in it. */
    get inUse(): boolean;
    focusInput(): void;
    setMode(m: ListenMode): void;
    setWake(words: string): void;
    setState(state: State, detail?: string): void;
    setLevel(level: number): void;
    setStatus(text: string): void;
    private addMsg;
    addUser(text: string): void;
    addReply(text: string, ok?: boolean, meta?: string): void;
    private slot;
    confirm(question: string): Promise<boolean>;
    get confirming(): boolean;
    answerConfirm(yes: boolean): void;
    showResults(title: string, items: SearchResult[]): void;
    /** Put text in the box, for the person to correct. */
    suggest(text: string): void;
    clearSlot(): void;
    taskStart(id: string, title: string): void;
    taskProgress(id: string, text: string): void;
    taskDone(id: string, ok: boolean, result?: TaskResult | void, error?: string): void;
    toast(text: string, link?: {
        url: string;
        filename?: string;
    }): void;
    destroy(): void;
}
