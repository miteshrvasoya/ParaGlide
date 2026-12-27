// src/index.ts
import {
  DestroyRef,
  ENVIRONMENT_INITIALIZER,
  InjectionToken,
  NgZone,
  inject,
  makeEnvironmentProviders,
  signal
} from "@angular/core";
import {
  AirHailClient,
  Registrar
} from "@airhail/web";
var AIRHAIL_OPTIONS = new InjectionToken("AirHail options");
var AirHailService = class {
  constructor(zone, options) {
    this.zone = zone;
    this.registrar = new Registrar();
    this._client = signal(void 0);
    this._state = signal(void 0);
    this.client = this._client.asReadonly();
    this.state = this._state.asReadonly();
    if (typeof window === "undefined") return;
    const c = this.zone.runOutsideAngular(() => new AirHailClient(options));
    this.registrar.attach(c);
    this._client.set(c);
    this._state.set(c.state);
    c.on("state", (s) => this.zone.run(() => this._state.set(s)));
  }
  /** Run something of the app's in Angular's zone. */
  inZone(fn) {
    return ((...args) => this.zone.run(() => fn(...args)));
  }
  destroy() {
    this.registrar.detach();
    this._client()?.destroy();
    this._client.set(void 0);
  }
};
function provideAirHail(options) {
  return makeEnvironmentProviders([
    { provide: AIRHAIL_OPTIONS, useValue: options },
    { provide: AirHailService, useFactory: () => {
      const service = new AirHailService(inject(NgZone), inject(AIRHAIL_OPTIONS));
      inject(DestroyRef).onDestroy(() => service.destroy());
      return service;
    } },
    // Start at once, not when the first component asks.
    { provide: ENVIRONMENT_INITIALIZER, multi: true, useValue: () => {
      inject(AirHailService);
    } }
  ]);
}
function injectAirHail() {
  const service = inject(AirHailService, { optional: true });
  if (!service) throw new Error("AirHail: add provideAirHail({ server, key }) to your providers");
  return service;
}
function airhailState() {
  return injectAirHail().state;
}
var CALLBACKS = ["open", "isActive", "handler"];
function register(kind, id, options) {
  const service = injectAirHail();
  const wrapped = { ...options };
  for (const name of CALLBACKS) if (typeof wrapped[name] === "function") wrapped[name] = service.inZone(wrapped[name]);
  const off = service.registrar.add(kind, id, wrapped);
  inject(DestroyRef).onDestroy(off);
}
function airhailScreen(id, options) {
  register("screen", id, options);
}
function airhailSearch(type, options) {
  register("search", type, options);
}
function airhailQuery(id, options) {
  register("query", id, options);
}
function airhailAction(id, options) {
  register("action", id, options);
}
function airhailTask(id, options) {
  register("task", id, options);
}
export {
  AIRHAIL_OPTIONS,
  AirHailService,
  airhailAction,
  airhailQuery,
  airhailScreen,
  airhailSearch,
  airhailState,
  airhailTask,
  injectAirHail,
  provideAirHail
};
//# sourceMappingURL=index.js.map
