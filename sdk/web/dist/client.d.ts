/** The SDK's core: what the app registered, the server connection, and running calls. */
import { ScreenContext } from "./read";
import type { ActionOptions, EventName, InitOptions, LearnedScreen, ListenMode, Outcome, QueryOptions, ScreenOptions, SearchOptions, State, TaskOptions } from "./types";
export declare const VERSION = "0.2.0";
type Msg = Record<string, any>;
export declare class AirHailClient {
    private opts;
    private undoer;
    readonly version = "0.2.0";
    private screens;
    private searches;
    private queries;
    private actions;
    private tasks;
    private found;
    private ws?;
    private retry;
    private closed;
    private resyncTimer?;
    private listeners;
    private waiting;
    private current?;
    private streaming;
    private fromVoice;
    private autoListen;
    private cancelled;
    private taskCount;
    private mic;
    private voice;
    private widget?;
    private ready;
    private token?;
    private renewTimer?;
    private leaving;
    private pageId;
    private learnedAt;
    private initial;
    private warned;
    private names;
    private spoken;
    private configured;
    private held;
    private claims;
    private release?;
    state: State;
    mode: ListenMode;
    constructor(opts: InitOptions);
    /** Fill in what the file describes; the page's own registrations and options win. */
    private configure;
    private onLeaving;
    private onGone;
    private known;
    /** The filters learned so far. Check them, then pass them to `init({ filters })`. */
    learned(): LearnedScreen[];
    /** Forget the learned filters of one screen (by path), or of all. */
    forget(path?: string): void;
    private foundHere;
    private learnHere;
    /** The person moved to another screen, or opened a dropdown whose choices we don't know. */
    private onClick;
    /** Open a discovered screen with these filters. The page may be replaced on the way, so
     *  what is still to do is kept for the next one. */
    private filterFound;
    private pending;
    /** What AirHail sees on this screen: useful to check how well a page can be read. */
    look(): ScreenContext;
    /** The screen after something was done on it. If a new page is on its way, wait for it:
     *  this one's fields and buttons are about to go. */
    private after;
    screen(id: string, o: ScreenOptions): this;
    search(type: string, o: SearchOptions): this;
    query(id: string, o: QueryOptions): this;
    action(id: string, o: ActionOptions): this;
    task(id: string, o: TaskOptions): this;
    /** Take back a registration, for a component that went away. */
    unregister(kind: "screen" | "search" | "query" | "action" | "task", id: string): void;
    /** Tell AirHail which registered screen is showing (if it can't tell from the URL). */
    setScreen(id: string | undefined): void;
    /** Read the menus again (after the app changed them). */
    refresh(): void;
    on(event: EventName, fn: (data: any) => void): () => void;
    private emit;
    /** Fetch the app's names again, for example after customers were added. */
    loadNames(): Promise<void>;
    manifest(): Msg;
    private slot;
    /** `lasting`: for the next visits too, not only this tab. */
    private recall;
    private keep;
    private connect;
    private hello;
    private resync;
    private send;
    private setState;
    /** Run a typed (or otherwise obtained) command. */
    run(text: string): Promise<Outcome>;
    private command;
    private begin;
    /** What was asked in this tab, newest first. */
    history(): string[];
    /** What can be said, in the panel: first what fits the screen that is showing. */
    private routines;
    showHelp(): void;
    private chosen;
    private settings;
    private change;
    private hint;
    private speak;
    /** Tell the dashboard that this reply wasn't what was meant. */
    private wrong;
    private undoLast;
    /** Open the panel, ready to type. */
    open(): void;
    /** Stop whatever is happening: listening, working, a question on screen. */
    cancel(): void;
    /** The microphone stays on between commands. */
    private staysOn;
    setMode(m: ListenMode): void;
    /** What starts a command in "always" mode: chosen here, or by the app. */
    wakeWords(): string[];
    /** The person's own wake words, kept in this browser. None: back to the app's. */
    setWakeWords(words: string[]): void;
    toggleListening(): void;
    private listen;
    /** The server isn't sure what it heard. Better one question than the wrong thing done. */
    private onUnsure;
    /**
     * Only one tab listens for the wake word, or a command would be done in each of them: the one
     * looked at last. It goes on when the person looks at something else.
     */
    private claim;
    /** Another tab listens now. This one takes over again when the person looks at it. */
    pause(): void;
    private onLook;
    private startWake;
    private stopMic;
    private afterSilence;
    private onAnswer;
    private handle;
    private finish;
    activeScreen(): string | undefined;
    private ask;
    private navigate;
    private openResult;
    private execute;
    private startTask;
    private onKey;
    /** Disconnect, forget the conversation and remove the widget. Call this on sign-out. */
    destroy(): void;
}
export {};
