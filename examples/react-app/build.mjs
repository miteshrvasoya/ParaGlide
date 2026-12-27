// Uses the esbuild that the SDK already has: run "npm install" in sdk/web first.
import { build } from "../../sdk/web/node_modules/esbuild/lib/main.js";

await build({ entryPoints: ["app.jsx"], bundle: true, minify: true, outfile: "dist/app.js", jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' } });
console.log("built dist/app.js");
