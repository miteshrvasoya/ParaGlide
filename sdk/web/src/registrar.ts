/**
 * For framework adapters (React, Angular, Vue ...). Components register screens, questions and
 * actions as they appear and take them back as they go, often before the client exists (child
 * components start before their parent) and again after a hot reload or React's double start.
 * The registrar remembers what is registered and hands it to whichever client it is given.
 */

import type { AirHailClient } from "./client";
import type { ActionOptions, QueryOptions, ScreenOptions, SearchOptions, TaskOptions } from "./types";

export type Kind = "screen" | "search" | "query" | "action" | "task";
type Options = { screen: ScreenOptions; search: SearchOptions; query: QueryOptions;
                 action: ActionOptions; task: TaskOptions };
interface Entry { kind: Kind; id: string; options: unknown }

export class Registrar {
  private items = new Map<string, Entry>();
  private watchers = new Set<(client: AirHailClient | undefined) => void>();
  client?: AirHailClient;

  /** The client is ready: give it everything registered so far. */
  attach(client: AirHailClient): void {
    this.client = client;
    for (const e of this.items.values()) (client as any)[e.kind](e.id, e.options);
    this.watchers.forEach((w) => w(client));
  }

  /** The client is gone (sign-out, unmount). Registrations stay for the next one. */
  detach(): void {
    this.client = undefined;
    this.watchers.forEach((w) => w(undefined));
  }

  /** Called with the client when it appears or goes. Returns how to stop. */
  watch(fn: (client: AirHailClient | undefined) => void): () => void {
    this.watchers.add(fn);
    return () => this.watchers.delete(fn);
  }

  /** Register one thing. Returns the function that takes it back. */
  add<K extends Kind>(kind: K, id: string, options: Options[K]): () => void {
    const key = `${kind}:${id}`;
    const entry: Entry = { kind, id, options };
    this.items.set(key, entry);
    if (this.client) (this.client as any)[kind](id, options);
    return () => {
      if (this.items.get(key) !== entry) return;       // replaced by a newer one: leave that
      this.items.delete(key);
      this.client?.unregister(kind, id);
    };
  }

  /** What is registered, for tests. */
  get size(): number { return this.items.size; }
}

/** Keep a function's latest version without re-registering: components re-render all the time. */
export function latest<F extends (...a: any[]) => any>(get: () => F): F {
  return ((...args: any[]) => get()(...args)) as F;
}
