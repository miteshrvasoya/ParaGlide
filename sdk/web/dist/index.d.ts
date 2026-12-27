/**
 * AirHail web SDK: let people use your app by voice (or typed plain language)
 * instead of clicking through menus.
 *
 *   const pg = AirHail.init({ server: "https://voice.example.com", key: "pk_..." });
 *   pg.screen("purchaseInvoices", { title: "Purchase invoices", group: "Purchases",
 *     params: { supplier: "string", from: "date", to: "date" },
 *     open: (p) => router.push({ path: "/purchases/invoices", query: p }) });
 *
 * Screens in your menus are found automatically; register them (and searches,
 * queries, actions and background tasks) for faster, exact results.
 */
import { AirHailClient } from "./client";
import type { InitOptions } from "./types";
import { Registrar } from "./registrar";
export type * from "./types";
export { AirHailClient, Registrar };
export type { Kind } from "./registrar";
export declare const version = "0.2.0";
/** The client made by the last `init`, or by the script tag itself. */
export declare let instance: AirHailClient | undefined;
export declare function init(options: InitOptions): AirHailClient;
