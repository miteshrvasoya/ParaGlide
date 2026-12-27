import { build } from "esbuild";
// Components are compiled in the browser (JIT) so this sample needs no Angular CLI.
// "file:" links bring their own copy of the peers; an app has one copy of each, so every
// import of them is resolved from this folder.
const oneCopy = { name: "one-copy", setup(b) {
  b.onResolve({ filter: /^(@angular\/|@airhail\/web|rxjs|tslib)/ }, (args) => {
    if (args.pluginData === "again") return;
    return b.resolve(args.path, { resolveDir: process.cwd(), kind: args.kind, pluginData: "again" });
  });
} };
await build({ entryPoints: ["main.ts"], bundle: true, outfile: "dist/app.js", tsconfig: "tsconfig.json",
  plugins: [oneCopy], define: { ngDevMode: "false" } });
console.log("built dist/app.js");
