# @airhail/react

AirHail voice control for React apps. See "React, Angular, Vue and other frameworks" in the
[integration guide](../../docs/integration-guide.md).

```powershell
npm install @airhail/web @airhail/react
```

## Build and try

```powershell
cd ..\web; npm install; npm run build      # the core first
cd ..\react; npm install; npm run build; npm run typecheck
```
A working sample is in `examples/frameworks/react`.

## Rules that matter

- Register **screens** in a component that is always mounted (root or layout).
- Register **questions, actions, searches** in the page that owns the data; they go when the page does.
- Payments, transfers and trades are never run by voice, whatever you register.
