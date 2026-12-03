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
const chunks = [Buffer.from("PT10")];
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
  let prior = [0, 0, 0];
  for (let i = 0; i < n; i++) {
    if (i % 99 === 0) prior = [0, 0, 0];
    const value = Math.round((table[i] * 1023) / 255),
      channel = i % 3;
    const delta = (value - prior[channel]) & 1023;
    bytes[i] = delta & 255;
    bytes[n + i] = delta >> 8;
    prior[channel] = value;
  }
  chunks.push(Buffer.from([id.length]), id, bytes);
}
const compressed = gzipSync(Buffer.concat(chunks), { level: 9 });
if (!fs.existsSync(destination) || !fs.readFileSync(destination).equals(compressed))
  fs.writeFileSync(destination, compressed);
console.log("Compiled", catalog.length, "preview grids:", compressed.length, "bytes");
