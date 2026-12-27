"use client";
"use strict";
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// src/index.tsx
var index_exports = {};
__export(index_exports, {
  AirHailProvider: () => AirHailProvider,
  useAirHail: () => useAirHail,
  useAirHailAction: () => useAirHailAction,
  useAirHailCurrentScreen: () => useAirHailCurrentScreen,
  useAirHailEvent: () => useAirHailEvent,
  useAirHailQuery: () => useAirHailQuery,
  useAirHailScreen: () => useAirHailScreen,
  useAirHailScreens: () => useAirHailScreens,
  useAirHailSearch: () => useAirHailSearch,
  useAirHailState: () => useAirHailState,
  useAirHailTask: () => useAirHailTask
});
module.exports = __toCommonJS(index_exports);
var import_react = require("react");
var import_web = require("@airhail/web");
var import_jsx_runtime = require("react/jsx-runtime");
var Context = (0, import_react.createContext)(null);
function AirHailProvider({ options, children }) {
  const [registrar] = (0, import_react.useState)(() => new import_web.Registrar());
  const latest = (0, import_react.useRef)(options);
  latest.current = options;
  (0, import_react.useEffect)(() => {
    const client = new import_web.AirHailClient(latest.current);
    registrar.attach(client);
    return () => {
      registrar.detach();
      client.destroy();
    };
  }, [registrar, options.server, options.key, options.user]);
  return /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Context.Provider, { value: registrar, children });
}
function useRegistrar() {
  const r = (0, import_react.useContext)(Context);
  if (!r) throw new Error("AirHail: wrap your app in <AirHailProvider>");
  return r;
}
function useAirHail() {
  const r = useRegistrar();
  return (0, import_react.useSyncExternalStore)((fn) => r.watch(fn), () => r.client, () => void 0);
}
function useAirHailState() {
  const client = useAirHail();
  return (0, import_react.useSyncExternalStore)(
    (fn) => client ? client.on("state", fn) : () => {
    },
    () => client?.state,
    () => void 0
  );
}
function useAirHailEvent(event, fn) {
  const client = useAirHail();
  const latest = (0, import_react.useRef)(fn);
  latest.current = fn;
  (0, import_react.useEffect)(() => client?.on(event, (d) => latest.current(d)), [client, event]);
}
var CALLBACKS = ["open", "isActive", "handler"];
function useRegister(kind, id, options) {
  const registrar = useRegistrar();
  const latest = (0, import_react.useRef)(options);
  latest.current = options;
  const shape = JSON.stringify(options, (_k, v) => typeof v === "function" ? "fn" : v);
  (0, import_react.useEffect)(() => {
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
  const latest = (0, import_react.useRef)(screens);
  latest.current = screens;
  const shape = JSON.stringify(screens, (_k, v) => typeof v === "function" ? "fn" : v);
  (0, import_react.useEffect)(() => {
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
  (0, import_react.useEffect)(() => {
    client?.setScreen(id);
  }, [client, id]);
}
//# sourceMappingURL=index.cjs.map
