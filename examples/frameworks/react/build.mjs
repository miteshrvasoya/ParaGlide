import { build } from "esbuild";
// "file:" links bring their own copy of the peers; an app has one copy of each, so every
// import of them is resolved from this folder.
const oneCopy = { name: "one-copy", setup(b) {
  b.onResolve({ filter: /^(react|react-dom|vue|@airhail\/web)(\/|$)/ }, (args) => {
    if (args.pluginData === "again") return;
    return b.resolve(args.path, { resolveDir: process.cwd(), kind: args.kind, pluginData: "again" });
  });
} };
await build({ entryPoints: ["app.jsx"], bundle: true, minify: true, outfile: "dist/app.js", jsx: "automatic",
  plugins: [oneCopy], define: { "process.env.NODE_ENV": '"production"' } });
console.log("built dist/app.js");
