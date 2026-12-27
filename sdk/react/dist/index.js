"use client";

// src/index.tsx
import { createContext, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  AirHailClient,
  Registrar
} from "@airhail/web";
import { jsx } from "react/jsx-runtime";
var Context = createContext(null);
function AirHailProvider({ options, children }) {
  const [registrar] = useState(() => new Registrar());
  const latest = useRef(options);
  latest.current = options;
  useEffect(() => {
    const client = new AirHailClient(latest.current);
    registrar.attach(client);
    return () => {
      registrar.detach();
      client.destroy();
    };
  }, [registrar, options.server, options.key, options.user]);
  return /* @__PURE__ */ jsx(Context.Provider, { value: registrar, children });
}
function useRegistrar() {
  const r = useContext(Context);
  if (!r) throw new Error("AirHail: wrap your app in <AirHailProvider>");
  return r;
}
function useAirHail() {
  const r = useRegistrar();
  return useSyncExternalStore((fn) => r.watch(fn), () => r.client, () => void 0);
}
function useAirHailState() {
  const client = useAirHail();
  return useSyncExternalStore(
    (fn) => client ? client.on("state", fn) : () => {
    },
    () => client?.state,
    () => void 0
  );
}
function useAirHailEvent(event, fn) {
  const client = useAirHail();
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => client?.on(event, (d) => latest.current(d)), [client, event]);
}
var CALLBACKS = ["open", "isActive", "handler"];
function useRegister(kind, id, options) {
  const registrar = useRegistrar();
  const latest = useRef(options);
  latest.current = options;
  const shape = JSON.stringify(options, (_k, v) => typeof v === "function" ? "fn" : v);
  useEffect(() => {
    const wrapped = { ...latest.current };
    for (const name of CALLBACKS) {
      if (typeof wrapped[name] === "function") wrapped[name] = (...a) => latest.current[name](...a);
    }
    return registrar.add(kind, id, wrapped);
  }, [registrar, kind, id, shape]);
}
function useAirHailScreen(id, options) {
  useRegister("screen", id, options);
}
function useAirHailScreens(screens) {
  const registrar = useRegistrar();
  const latest = useRef(screens);
  latest.current = screens;
  const shape = JSON.stringify(screens, (_k, v) => typeof v === "function" ? "fn" : v);
  useEffect(() => {
    const undo = Object.keys(latest.current).map((id) => {
      const wrapped = { ...latest.current[id] };
      for (const name of CALLBACKS) {
        if (typeof wrapped[name] === "function") wrapped[name] = (...a) => latest.current[id][name](...a);
      }
      return registrar.add("screen", id, wrapped);
    });
    return () => undo.forEach((f) => f());
  }, [registrar, shape]);
}
function useAirHailSearch(type, options) {
  useRegister("search", type, options);
}
function useAirHailQuery(id, options) {
  useRegister("query", id, options);
}
function useAirHailAction(id, options) {
  useRegister("action", id, options);
}
function useAirHailTask(id, options) {
  useRegister("task", id, options);
}
function useAirHailCurrentScreen(id) {
  const client = useAirHail();
  useEffect(() => {
    client?.setScreen(id);
  }, [client, id]);
}
export {
  AirHailProvider,
  useAirHail,
  useAirHailAction,
  useAirHailCurrentScreen,
  useAirHailEvent,
  useAirHailQuery,
  useAirHailScreen,
  useAirHailScreens,
  useAirHailSearch,
  useAirHailState,
  useAirHailTask
};
//# sourceMappingURL=index.js.map
