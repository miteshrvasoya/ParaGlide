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

// src/index.ts
var index_exports = {};
__export(index_exports, {
  AirHailPlugin: () => AirHailPlugin,
  useAirHail: () => useAirHail,
  useAirHailAction: () => useAirHailAction,
  useAirHailEvent: () => useAirHailEvent,
  useAirHailQuery: () => useAirHailQuery,
  useAirHailScreen: () => useAirHailScreen,
  useAirHailScreens: () => useAirHailScreens,
  useAirHailSearch: () => useAirHailSearch,
  useAirHailState: () => useAirHailState,
  useAirHailTask: () => useAirHailTask
});
module.exports = __toCommonJS(index_exports);
var import_vue = require("vue");
var import_web = require("@airhail/web");
var KEY = Symbol("airhail");
var AirHailPlugin = {
  install(app, options) {
    const registrar = new import_web.Registrar();
    const client = (0, import_vue.shallowRef)();
    const state = (0, import_vue.shallowRef)();
    if (typeof window !== "undefined") {
      const c = new import_web.AirHailClient(options);
      registrar.attach(c);
      client.value = c;
      state.value = c.state;
      c.on("state", (s) => {
        state.value = s;
      });
      const stop = () => {
        registrar.detach();
        c.destroy();
        client.value = void 0;
      };
      app.onUnmount?.(stop);
    }
    app.provide(KEY, { registrar, client, state });
  }
};
function bag() {
  const b = (0, import_vue.inject)(KEY, null);
  if (!b) throw new Error("AirHail: install the plugin first: app.use(AirHailPlugin, { server, key })");
  return b;
}
function useAirHail() {
  return bag().client;
}
function useAirHailState() {
  return bag().state;
}
function useAirHailEvent(event, fn) {
  const { client } = bag();
  const c = client.value;
  if (!c) return;
  const off = c.on(event, fn);
  if ((0, import_vue.getCurrentScope)()) (0, import_vue.onScopeDispose)(off);
}
function register(kind, id, options) {
  const off = bag().registrar.add(kind, id, options);
  if ((0, import_vue.getCurrentScope)()) (0, import_vue.onScopeDispose)(off);
}
function useAirHailScreens(screens) {
  for (const [id, o] of Object.entries(screens)) register("screen", id, o);
}
function useAirHailScreen(id, options) {
  register("screen", id, options);
}
function useAirHailSearch(type, options) {
  register("search", type, options);
}
function useAirHailQuery(id, options) {
  register("query", id, options);
}
function useAirHailAction(id, options) {
  register("action", id, options);
}
function useAirHailTask(id, options) {
  register("task", id, options);
}
//# sourceMappingURL=index.cjs.map
