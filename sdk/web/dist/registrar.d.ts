/**
 * For framework adapters (React, Angular, Vue ...). Components register screens, questions and
 * actions as they appear and take them back as they go, often before the client exists (child
 * components start before their parent) and again after a hot reload or React's double start.
 * The registrar remembers what is registered and hands it to whichever client it is given.
 */
import type { AirHailClient } from "./client";
import type { ActionOptions, QueryOptions, ScreenOptions, SearchOptions, TaskOptions } from "./types";
export type Kind = "screen" | "search" | "query" | "action" | "task";
type Options = {
    screen: ScreenOptions;
    search: SearchOptions;
    query: QueryOptions;
    action: ActionOptions;
    task: TaskOptions;
};
export declare class Registrar {
    private items;
    private watchers;
    client?: AirHailClient;
    /** The client is ready: give it everything registered so far. */
    attach(client: AirHailClient): void;
    /** The client is gone (sign-out, unmount). Registrations stay for the next one. */
    detach(): void;
    /** Called with the client when it appears or goes. Returns how to stop. */
    watch(fn: (client: AirHailClient | undefined) => void): () => void;
    /** Register one thing. Returns the function that takes it back. */
    add<K extends Kind>(kind: K, id: string, options: Options[K]): () => void;
    /** What is registered, for tests. */
    get size(): number;
}
/** Keep a function's latest version without re-registering: components re-render all the time. */
export declare function latest<F extends (...a: any[]) => any>(get: () => F): F;
export {};
