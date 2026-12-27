/** Taking the last command back: the page it moved from, the fields it changed, and what the app's
 *  actions say how to undo. If any part can't be taken back, nothing is offered: half an undo is worse. */
export declare class Undo {
    private keep;
    private recall;
    private navigate?;
    private steps;
    /** The starting point is kept by the client, so it survives the page loading again. */
    constructor(keep: (value?: string) => void, recall: () => string | undefined, navigate?: ((href: string) => void) | undefined);
    begin(): void;
    private from;
    /** Something was done that can't be taken back. */
    never(): void;
    /** How to take one change back, such as an action's own `undo`. */
    add(step: () => unknown): void;
    /** Call before a field is filled in. */
    field(el: HTMLElement, enter: boolean): void;
    /** After the command: what would take it back, or nothing. */
    finish(): (() => Promise<void>) | undefined;
}
