// 확장 묶음 생성. --test: 시험 코드 포함
import { build } from "esbuild";
import { write } from "./manifest.mjs";
write();
const base = { bundle: true, platform: "node", target: "node20", format: "cjs", external: ["vscode"], logLevel: "warning" };
await build({ ...base, entryPoints: ["src/extension.ts"], outfile: "dist/extension.js", minify: false });
if (process.argv.includes("--test"))
  await build({ ...base, entryPoints: ["test/unit.ts", "test/suite.ts"], outdir: "dist/test", external: ["vscode", "typescript"] });
