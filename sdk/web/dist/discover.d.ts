/**
 * Finding an app's screens without any code: read its navigation menus.
 *
 * Every link inside <nav>, <aside>, [role=navigation] or [data-pg-nav] becomes a
 * screen ("Purchases > Invoices"). Links can be tuned with attributes:
 *   data-pg-screen="purchaseInvoices"    the id to use
 *   data-pg-keywords="bills, vendor bills"
 *   data-pg-ignore                       leave this link out
 */
export interface FoundScreen {
    id: string;
    title: string;
    group: string;
    keywords: string[];
    href: string;
    link: HTMLAnchorElement;
}
export declare const DEFAULT_SELECTOR: string;
export declare function discoverScreens(selector?: string): FoundScreen[];
