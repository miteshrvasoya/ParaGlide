/**
 * Learning a screen's filters by looking at it, so "only blocked tasks" works at once.
 *
 * A field counts as a filter only with evidence: it is in a form that looks things up, or it
 * stands above a table it clearly belongs to. Anything that might change data (edit fields,
 * bulk actions, settings) is left to the language model, which asks first. The same check
 * runs again right before a filter is used.
 */
import { ScreenContext } from "./read";
import type { LearnedFilter, LearnedScreen, ParamSpec, Values } from "./types";
interface Found {
    filter: LearnedFilter;
    el: HTMLElement;
    value: string;
}
/** What tells one screen from another: the path, or the route after "#". */
export declare function pathKey(href: string): string;
/** The filters on the screen now, with the button that applies them if there is one. */
export declare function findFilters(ctx?: ScreenContext): {
    found: Found[];
    button?: HTMLElement;
};
export declare function paramsOf(s: LearnedScreen): Record<string, ParamSpec>;
/** Keep the choices of a home-made dropdown that were seen earlier: now it's closed. */
export declare function merge(old: LearnedScreen | undefined, now: LearnedScreen): LearnedScreen;
/** Set the screen's filters to exactly these; the others go back to how the screen opened. */
export declare function applyFilters(screen: LearnedScreen, params: Values, initial: Map<string, string>): Promise<void>;
/** What a screen shows about its filters now, to remember. */
export declare function learnScreen(path: string, title: string): {
    screen?: LearnedScreen;
    values: Map<string, string>;
};
export {};
