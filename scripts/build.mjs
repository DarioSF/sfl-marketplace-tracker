import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild-wasm";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const distDir = path.join(rootDir, "dist");
const assetsDir = path.join(distDir, "assets");
const publicDir = path.join(rootDir, "public");

fs.rmSync(distDir, { recursive: true, force: true });
fs.mkdirSync(assetsDir, { recursive: true });

const result = await esbuild.build({
  entryPoints: [path.join(rootDir, "src", "main.tsx")],
  bundle: true,
  minify: true,
  format: "esm",
  target: ["es2020"],
  jsx: "automatic",
  outdir: assetsDir,
  entryNames: "app-[hash]",
  assetNames: "[name]-[hash]",
  metafile: true,
  define: {
    "process.env.NODE_ENV": '"production"',
  },
});

const outputs = Object.keys(result.metafile.outputs).map((p) =>
  path.relative(distDir, path.resolve(rootDir, p)).replace(/\\/g, "/")
);
const jsFile = outputs.find((f) => f.endsWith(".js"));
const cssFile = outputs.find((f) => f.endsWith(".css"));

if (!jsFile) {
  throw new Error("Build did not emit a JS bundle");
}

let html = fs.readFileSync(path.join(rootDir, "index.html"), "utf-8");
const cssTag = cssFile ? `    <link rel="stylesheet" href="./${cssFile}" />\n` : "";
html = html.replace(
  /<script type="module" src="\/src\/main\.tsx"><\/script>/,
  `${cssTag}    <script type="module" src="./${jsFile}"></script>`
);
fs.writeFileSync(path.join(distDir, "index.html"), html, "utf-8");

// Copy static data & assets from public/ into dist/
if (fs.existsSync(publicDir)) {
  fs.cpSync(publicDir, distDir, { recursive: true });
}

console.log(`[build] Success -> dist/index.html (${jsFile}${cssFile ? `, ${cssFile}` : ""})`);
process.exit(0);
