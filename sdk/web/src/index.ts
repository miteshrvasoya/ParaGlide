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

import { AirHailClient, VERSION } from "./client";
import type { InitOptions } from "./types";
import { Registrar } from "./registrar";

export type * from "./types";
export { AirHailClient, Registrar };
export type { Kind } from "./registrar";

export const version = VERSION;

/** The client made by the last `init`, or by the script tag itself. */
export let instance: AirHailClient | undefined;

export function init(options: InitOptions): AirHailClient {
  instance = new AirHailClient(options);
  return instance;
}

// No JavaScript needed:
//   <script src="https://voice.example.com/sdk/airhail.js" data-key="pk_..."
//           data-config="/airhail.json"></script>
const tag = typeof document === "undefined" ? null : document.currentScript as HTMLScriptElement | null;
if (tag?.dataset.key) {
  const d = tag.dataset;
  init({
    server: d.server || new URL(tag.src, location.href).origin, key: d.key!, config: d.config, user: d.user, lang: d.lang,
    ...(d.listen ? { listen: d.listen as InitOptions["listen"] } : {}),
    ...(d.stt ? { stt: d.stt as InitOptions["stt"] } : {}),
    ...(d.token ? { getToken: async () => {
      const r = await fetch(d.token!, { credentials: "same-origin" });
      if (!r.ok) throw new Error(`${d.token}: HTTP ${r.status}`);
      return (await r.text()).trim();
    } } : {}),
  });
}
