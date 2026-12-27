"use client";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, type AppInfo, type Summary } from "@/lib/api";
import { tz } from "@/lib/format";

interface Portal { app: AppInfo; reload: () => Promise<void> }
const Ctx = createContext<Portal | null>(null);
export const usePortal = () => useContext(Ctx)!;

/** Sends the person to the sign-in page when the server says their sign-in ended. */
export function useSignedOut() {
  const router = useRouter();
  return useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) { router.replace("/login/"); return true; }
    return false;
  }, [router]);
}

/** Loads the signed-in app (its setup, checks and changes) and keeps it fresh. */
export function PortalData({ children }: { children: ReactNode }) {
  const [app, setApp] = useState<AppInfo | null>(null);
  const [error, setError] = useState("");
  const signedOut = useSignedOut();
  const load = useCallback(async () => {
    try { setApp(await api<AppInfo>("GET", "/app")); setError(""); }
    catch (e) { if (!signedOut(e)) setError(e instanceof Error ? e.message : "Can't load."); }
  }, [signedOut]);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);
  if (!app) return <div className="door"><p className={error ? "error" : "soft"} role="status">{error || "Loading…"}</p></div>;
  return <Ctx.Provider value={{ app, reload: load }}>{children}</Ctx.Provider>;
}

/** The numbers for a period, refreshed every 30 seconds. */
export function useSummary(days: number) {
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  const signedOut = useSignedOut();
  const wanted = useRef(days);
  wanted.current = days;
  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const d = await api<Summary>("GET", `/summary?days=${days}&tz=${tz()}`);
        if (live && wanted.current === days) { setData(d); setError(""); }
      } catch (e) { if (live && !signedOut(e)) setError(e instanceof Error ? e.message : "Can't load."); }
    };
    load();
    const t = setInterval(load, 30000);
    return () => { live = false; clearInterval(t); };
  }, [days, signedOut]);
  return { data: data && data.days === days ? data : null, error };
}
