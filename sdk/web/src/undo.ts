/** Taking the last command back: the page it moved from, the fields it changed, and what the app's
 *  actions say how to undo. If any part can't be taken back, nothing is offered: half an undo is worse. */

import { fill } from "./act";

interface From { href: string; length: number; final?: boolean }

export class Undo {
  private steps: (() => unknown)[] = [];

  /** The starting point is kept by the client, so it survives the page loading again. */
  constructor(private keep: (value?: string) => void, private recall: () => string | undefined,
    private navigate?: (href: string) => void) {}

  begin(): void {
    this.steps = [];
    this.keep(JSON.stringify({ href: location.href, length: history.length }));
  }

  private from(): From | undefined {
    try { return JSON.parse(this.recall() || ""); } catch { return undefined; }
  }

  /** Something was done that can't be taken back. */
  never(): void {
    const from = this.from();
    if (from) this.keep(JSON.stringify({ ...from, final: true }));
  }

  /** How to take one change back, such as an action's own `undo`. */
  add(step: () => unknown): void { this.steps.push(step); }

  /** Call before a field is filled in. */
  field(el: HTMLElement, enter: boolean): void {
    const input = el as HTMLInputElement;
    if (el instanceof HTMLInputElement && input.type === "checkbox") {
      const was = input.checked;
      this.add(() => { if (input.isConnected && input.checked !== was) input.click(); });
    } else if ((el instanceof HTMLInputElement && !["radio", "password", "file"].includes(input.type))
        || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) {
      const was = input.value;
      this.add(() => (input.isConnected ? fill(el, was, enter) : undefined));
    } else this.never();
  }

  /** After the command: what would take it back, or nothing. */
  finish(): (() => Promise<void>) | undefined {
    const from = this.from(), steps = this.steps.splice(0);
    this.keep();
    if (!from || from.final || (!steps.length && location.href === from.href)) return undefined;
    return async () => {
      for (const step of steps.reverse()) await step();
      if (location.href === from.href) return;
      const back = history.length - from.length;
      const url = new URL(from.href);
      if (back > 0) history.go(-back);
      else if (this.navigate) this.navigate(url.pathname + url.search + url.hash);
      else location.assign(from.href);
    };
  }
}
