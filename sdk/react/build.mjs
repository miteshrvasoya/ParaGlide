import { build } from "esbuild";
import { execSync } from "node:child_process";

const common = { entryPoints: ["src/index.tsx"], bundle: true, target: "es2020", sourcemap: true,
  jsx: "automatic", external: ["react", "react/jsx-runtime", "@airhail/web"], banner: { js: '"use client";' } };
await build({ ...common, format: "esm", outfile: "dist/index.js" });
await build({ ...common, format: "cjs", outfile: "dist/index.cjs" });
execSync("npx tsc", { stdio: "inherit" });
console.log("built @airhail/react");
