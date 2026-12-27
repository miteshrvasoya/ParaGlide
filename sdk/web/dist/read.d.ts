/** Reading the current screen: fields, buttons, tables and text. Never screenshots,
 *  never secrets, never what is hidden. */
export interface Field {
    ref: string;
    label: string;
    type: string;
    value?: string;
    options?: string[];
    group?: string;
    row?: string;
    at?: [number, number];
}
export interface Button {
    ref: string;
    label: string;
    kind?: string;
    state?: string;
    row?: string;
    at?: [number, number];
    /** Pressing it sends a form that isn't a search: ask the person first. */
    changes?: boolean;
}
export interface Table {
    title?: string;
    columns: string[];
    rows: string[][];
    total: number;
}
export interface ScreenContext {
    screen?: string;
    title?: string;
    url?: string;
    dialog?: string;
    fields?: Field[];
    buttons?: Button[];
    tables?: Table[];
    text?: string;
}
/** Does sending this form only look something up? */
export declare function onlyLooks(el: Element): boolean;
export declare function radiosOf(el: Element): HTMLElement[];
export declare function isOn(el: Element): boolean;
export declare function readContext(screen?: string): ScreenContext;
