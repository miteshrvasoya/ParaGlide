/** Using the controls of a page the way a person would, so any framework notices. */
/** Press with the full series of events; some menus open on the first, some on the last. */
export declare function press(el: HTMLElement): void;
/** The choices of home-made dropdowns that have been open. */
export declare const seenOptions: WeakMap<Element, string[]>;
/** Remember an open dropdown's choices. Not for text boxes: those show only what fits. */
export declare function noteOptions(el: HTMLElement): boolean;
/** Set a field's value. `enter` presses Enter afterwards, for search boxes. */
export declare function fill(el: HTMLElement, value: string, enter?: boolean): Promise<void>;
/** Close the popup in the way that agrees to nothing: its ×, a "No thanks", or Escape. */
export declare function closeDialog(): Promise<void>;
export declare function scroll(to?: string, target?: string, little?: boolean): Promise<void>;
