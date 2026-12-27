/** Small helpers for looking at a page: visibility, labels, secrets and element refs.
 *  They work inside open shadow roots and same-origin frames too. */
export declare const WIDGET_ATTR = "data-airhail-widget";
export declare function clean(text: string | null | undefined, max?: number): string;
export declare function styleOf(el: Element): CSSStyleDeclaration;
/** Left out with everything inside it: hidden, our own widget, or marked to be ignored. */
export declare function skipped(el: Element, style?: CSSStyleDeclaration): boolean;
export declare function hasSize(el: Element): boolean;
/** The element around this one, also out of a shadow root or a frame. */
export declare function parentOf(el: Element): Element | null;
export declare function visible(el: Element): boolean;
/** The open popup that blocks the rest of the page, if any. */
export declare function openDialog(): HTMLElement | undefined;
export declare function disabled(el: Element): boolean;
/** The elements to visit inside this one, including shadow roots, slots and frames. */
export declare function childrenOf(el: Element): Node[];
/** Like querySelectorAll, but also inside shadow roots and frames. */
export declare function findAll(selector: string, root?: Element): HTMLElement[];
/** The text a person can see in an element, without what its controls contain. */
export declare function textOf(el: Element, max?: number, controls?: boolean): string;
/** Words next to an unlabeled field: "Name: [____]", also across table cells. */
export declare function nearby(el: Element): string;
export declare function labelOf(el: Element, column?: string): string;
export declare function isSecretName(name: string): boolean;
export declare function isSecret(el: Element, label?: string): boolean;
export declare function refFor(el: Element, prefix: string): string;
export declare function saveRefs(): void;
/** The element of a ref, if it can still be seen. */
export declare function byRef(ref: string): HTMLElement | null;
/** Does the page say it's still loading? */
export declare function busy(): boolean;
/** Wait until the page stops changing and stops saying it's loading. */
export declare function settle(quietMs?: number, maxMs?: number, near?: Element): Promise<void>;
/** Briefly outline what's about to be used, so the user sees where it acts. */
export declare function flash(el: HTMLElement, ms?: number): Promise<void>;
