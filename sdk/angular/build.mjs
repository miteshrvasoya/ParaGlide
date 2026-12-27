import { build } from "esbuild";
import { execSync } from "node:child_process";

await build({ entryPoints: ["src/index.ts"], bundle: true, target: "es2020", sourcemap: true, format: "esm",
  external: ["@angular/core", "@airhail/web", "rxjs"], outfile: "dist/index.js" });
execSync("npx tsc", { stdio: "inherit" });
console.log("built @airhail/angular");
