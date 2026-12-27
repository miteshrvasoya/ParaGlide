import { build } from "esbuild";
// "file:" links bring their own copy of the peers; an app has one copy of each, so every
// import of them is resolved from this folder.
const oneCopy = { name: "one-copy", setup(b) {
  b.onResolve({ filter: /^(react|react-dom|vue|@airhail\/web)(\/|$)/ }, (args) => {
    if (args.pluginData === "again") return;
    return b.resolve(args.path, { resolveDir: process.cwd(), kind: args.kind, pluginData: "again" });
  });
} };
// Templates are compiled in the browser by the full build of Vue, so no .vue loader is needed here.
await build({ entryPoints: ["app.js"], bundle: true, minify: true, outfile: "dist/app.js", plugins: [oneCopy],
  alias: { vue: "vue/dist/vue.esm-bundler.js" },
  define: { "process.env.NODE_ENV": '"production"', __VUE_OPTIONS_API__: "true", __VUE_PROD_DEVTOOLS__: "false",
            __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: "false" } });
console.log("built dist/app.js");
