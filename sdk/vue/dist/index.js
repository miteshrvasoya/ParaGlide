// src/index.ts
import { getCurrentScope, inject, onScopeDispose, shallowRef } from "vue";
import {
  AirHailClient,
  Registrar
} from "@airhail/web";
var KEY = Symbol("airhail");
var AirHailPlugin = {
  install(app, options) {
    const registrar = new Registrar();
    const client = shallowRef();
    const state = shallowRef();
    if (typeof window !== "undefined") {
      const c = new AirHailClient(options);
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
  const b = inject(KEY, null);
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
  if (getCurrentScope()) onScopeDispose(off);
}
function register(kind, id, options) {
  const off = bag().registrar.add(kind, id, options);
  if (getCurrentScope()) onScopeDispose(off);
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
export {
  AirHailPlugin,
  useAirHail,
  useAirHailAction,
  useAirHailEvent,
  useAirHailQuery,
  useAirHailScreen,
  useAirHailScreens,
  useAirHailSearch,
  useAirHailState,
  useAirHailTask
};
//# sourceMappingURL=index.js.map
