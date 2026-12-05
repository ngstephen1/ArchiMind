import { build } from "esbuild";
import { copyFile, cp, mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const source = new URL("./", import.meta.url);
const output = new URL("../../../dist/portfolio/", source);
await mkdir(output, { recursive: true });
await build({
  entryPoints: {
    portfolio: fileURLToPath(new URL("portfolio.js", source)),
    christmas: fileURLToPath(new URL("christmas_studio.js", source)),
  },
  outdir: fileURLToPath(output),
  bundle: true,
  format: "esm",
  splitting: true,
  minify: true,
  target: "es2022",
  legalComments: "linked",
});

await Promise.all([
  ...["index.html", "studio.html"].map((name) =>
    copyFile(new URL("portfolio.html", source), new URL(name, output)),
  ),
  ...[
    "christmas.html",
    "christmas.css",
    "portfolio.css",
    "guest_studio.css",
  ].map((name) => copyFile(new URL(name, source), new URL(name, output))),
  ...["christmas", "examples"].map((name) =>
    cp(new URL(name + "/", source), new URL(name + "/", output), {
      recursive: true,
    }),
  ),
]);
