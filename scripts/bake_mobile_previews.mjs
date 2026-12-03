// Compile preview accelerators with the same JS codec used for full-resolution export.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const [
  pack,
  destination = path.join(root, "server/static/mobile/nikon_preview.gz"),
] = process.argv.slice(2);
const code = ["np3_browser.js", "offline_engine.js"]
  .map((name) => fs.readFileSync(path.join(root, "server/static", name), "utf8"))
  .join("\n");
const { NikonPC, Offline } = Function(code + ";return {NikonPC,Offline}")();
const chunks = [Buffer.from("PT11")];
const packs = pack ? [pack] : ["nikon_cloud_pack", "nikon_gr_pack"]
  .map((folder) => path.join(root, "retouch_pipeline/assets", folder));
const catalog = packs.flatMap((folder) =>
  JSON.parse(fs.readFileSync(path.join(folder, "catalog.json"), "utf8"))
    .map((row) => ({ ...row, input: path.join(folder, row.file) })),
);
for (const row of catalog) {
  const spec = NikonPC.parse(fs.readFileSync(row.input));
  const table = await Offline.compile({ ...Offline.defaults, nikon: spec, strength: 100 }, { styles: {} });
  const id = Buffer.from(row.id);
  const n = table.length;
  const bytes = Buffer.alloc(2 * n);
  // Adjacent blue planes correlate more strongly for this collection. Encode
  // signed deltas in two byte planes without changing the 10-bit samples.
  const plane = 33 * 33 * 3;
  const levels = Uint16Array.from(table, (v) => Math.round(v * 1023 / 255));
  for (let i = 0; i < n; i++) {
    const delta = levels[i] - (i < plane ? 0 : levels[i - plane]);
    const code = delta >= 0 ? 2 * delta : -2 * delta - 1;
    bytes[i] = code & 255;
    bytes[n + i] = code >> 8;
  }
  chunks.push(Buffer.from([id.length]), id, bytes);
}
const compressed = gzipSync(Buffer.concat(chunks), { level: 9 });
if (!fs.existsSync(destination) || !fs.readFileSync(destination).equals(compressed))
  fs.writeFileSync(destination, compressed);
console.log("Compiled", catalog.length, "preview grids:", compressed.length, "bytes");
