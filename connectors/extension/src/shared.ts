/** Shared by the extension's parts. */
declare const chrome: any;

export interface Settings { server: string; key: string; speak: boolean; mode: "push" | "after-task" | "continuous" | "always"; wake: string; followUp: boolean; learn: boolean }
export const DEFAULTS: Settings = { server: "http://127.0.0.1:8780", key: "pk_local_dev", speak: true,
  mode: "push", wake: "Hey AirHail", followUp: false, learn: false };

export async function readSettings(): Promise<Settings> {
  const kept = (await chrome.storage.local.get("settings")).settings || {};
  return { ...DEFAULTS, ...(kept.always && !kept.mode ? { mode: "always" } : {}), ...kept };
}

/** The server's address, or why it can't be used. */
export function checkServer(text: string): string {
  let u: URL;
  try { u = new URL(text.trim()); } catch { throw new Error("That isn't an address. It looks like https://voice.example.com"); }
  const here = ["localhost", "127.0.0.1", "[::1]"].includes(u.hostname);
  if (u.protocol !== "https:" && !(u.protocol === "http:" && here)) {
    throw new Error("Use https://, so nobody on the way can read what you say. Only a server on this computer may use http://.");
  }
  return u.origin + u.pathname.replace(/\/$/, "");
}

/** Wake words as a list, or why they can't be used. */
export function checkWake(text: string): string[] {
  const words = text.split(",").map((w) => w.replace(/[^\p{L}\p{M}\p{N}' ]/gu, " ").replace(/\s+/g, " ").trim()).filter(Boolean);
  if (!words.length) throw new Error("Type at least one wake word, such as Hey RX.");
  if (words.length > 5) throw new Error("Use at most 5 wake words.");
  const plain = words.find((w) => /^(hey|hi|ok|okay|hello|hay)$|^.$/i.test(w));
  if (plain) throw new Error(`"${plain}" alone comes up in every conversation. Add a name, such as Hey RX.`);
  return words;
}

export function socketUrl(s: Settings): string {
  return `${checkServer(s.server).replace(/^http/, "ws")}/v1/session?key=${encodeURIComponent(s.key)}`;
}

/** The site of a page, or undefined where extensions can't work. */
export function siteOf(url: string | undefined): string | undefined {
  try {
    const u = new URL(url || "");
    return u.protocol === "https:" || u.protocol === "http:" ? u.origin : undefined;
  } catch { return undefined; }
}

export const pattern = (site: string) => `${site}/*`;

export function toBase64(data: ArrayBuffer): string {
  let s = "";
  for (const b of new Uint8Array(data)) s += String.fromCharCode(b);
  return btoa(s);
}
export function fromBase64(text: string): ArrayBuffer {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0)).buffer;
}
