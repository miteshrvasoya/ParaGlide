// Builds dist/airhail.js (script tag, window.AirHail), dist/airhail.mjs (import)
// and the TypeScript declarations.
import { build } from "esbuild";
import { copyFileSync } from "node:fs";
import { execSync } from "node:child_process";

const common = { entryPoints: ["src/index.ts"], bundle: true, target: "es2020", sourcemap: true };
await build({ ...common, format: "iife", globalName: "AirHail", outfile: "dist/airhail.js" });
await build({ ...common, format: "esm", outfile: "dist/airhail.mjs" });
copyFileSync("../../core/airhail_core/config.schema.json", "dist/airhail.schema.json");
execSync("npx tsc", { stdio: "inherit" });
console.log("built dist/airhail.js, dist/airhail.mjs and types");
