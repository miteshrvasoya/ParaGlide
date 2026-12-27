// Builds dist/, the folder to load in the browser. Uses the SDK's esbuild and TypeScript.
import { cpSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const here = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(new URL("../../sdk/web/package.json", import.meta.url));
const { build } = require("esbuild");
execFileSync(process.execPath, [require.resolve("typescript/bin/tsc"), "-p", here], { stdio: "inherit" });
rmSync(here + "dist", { recursive: true, force: true });
cpSync(here + "static", here + "dist", { recursive: true });
await build({ entryPoints: ["background", "content", "mic", "popup", "options"].map((n) => `${here}src/${n}.ts`),
  bundle: true, target: "chrome116", format: "iife", outdir: here + "dist", legalComments: "none", charset: "ascii" });
const { outputFiles } = await build({ stdin: { contents: 'export { WORKLET } from "./audio"', resolveDir: here + "../../sdk/web/src" },
  bundle: true, format: "esm", write: false });
const { WORKLET } = await import("data:text/javascript;base64," + Buffer.from(outputFiles[0].contents).toString("base64"));
writeFileSync(here + "dist/worklet.js", WORKLET);
console.log("built connectors/extension/dist");
