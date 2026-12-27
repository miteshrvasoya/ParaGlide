import { build } from "esbuild";
import { execSync } from "node:child_process";

const common = { entryPoints: ["src/index.ts"], bundle: true, target: "es2020", sourcemap: true,
  external: ["vue", "@airhail/web"] };
await build({ ...common, format: "esm", outfile: "dist/index.js" });
await build({ ...common, format: "cjs", outfile: "dist/index.cjs" });
execSync("npx tsc", { stdio: "inherit" });
console.log("built @airhail/vue");
