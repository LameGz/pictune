"use strict";

const ExifFrame = (() => {
  const decoder = new TextDecoder();
  const sizes = { 1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8 };
  const text = (bytes) => bytes ? decoder.decode(bytes).split("\0", 1)[0].trim() : "";
  const fields = { make: 0x010f, model: 0x0110, orientation: 0x0112, lensModel: 0xa434,
    focalLength: 0x920a, focalLength35mm: 0xa405, fNumber: 0x829d, exposureTime: 0x829a,
    iso: 0x8827, dateTimeOriginal: 0x9003 };

  function tiff(bytes) {
    if (bytes.length < 8) return null;
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const order = view.getUint16(0), le = order === 0x4949;
    const u16 = (pos) => view.getUint16(pos, le), u32 = (pos) => view.getUint32(pos, le);
    if ((!le && order !== 0x4d4d) || u16(2) !== 42) return null;
    function ifd(offset) {
      const tags = new Map();
      if (!offset || offset > bytes.length - 2) return tags;
      const count = u16(offset);
      if (offset + 2 + count * 12 > bytes.length) return tags;
      for (let p = offset + 2, i = 0; i < count; ++i, p += 12) {
        const type = u16(p + 2), n = u32(p + 4), length = n * (sizes[type] || 0);
        if (!length) continue;
        const start = length <= 4 ? p + 8 : u32(p + 8);
        if (start + length > bytes.length) continue;
        const raw = bytes.subarray(start, start + length);
        const value = (index = 0) => {
          if (index >= n) return undefined;
          const at = start + index * sizes[type];
          if (type === 2) return text(raw);
          if (type === 3) return u16(at);
          if (type === 4) return u32(at);
          if (type === 9) return view.getInt32(at, le);
          if (type === 5 || type === 10) {
            const read = type === 5 ? u32 : (p) => view.getInt32(p, le);
            const divisor = read(at + 4);
            return divisor ? read(at) / divisor : undefined;
          }
          return bytes[at];
        };
        tags.set(u16(p), { raw, type, n, value });
      }
      return tags;
    }
    return { le, root: ifd(u32(4)), ifd };
  }

  function tiffPayload(input) {
    const bytes = input instanceof Uint8Array ? input : new Uint8Array(input);
    if (bytes[0] !== 255 || bytes[1] !== 216) return bytes;
    for (let i = 2; i + 4 <= bytes.length && bytes[i] === 255;) {
      const marker = bytes[++i];
      if (marker === 255) continue;
      if (marker === 0xda || marker === 0xd9) break;
      const length = bytes[i + 1] * 256 + bytes[i + 2], start = i + 3, end = i + 1 + length;
      if (length < 2 || end > bytes.length) break;
      if (marker === 0xe1 && length >= 8 && text(bytes.subarray(start, start + 4)) === "Exif" &&
          bytes[start + 4] === 0 && bytes[start + 5] === 0) {
        return bytes.subarray(start + 6, end);
      }
      i = end;
    }
    return new Uint8Array();
  }

  // Nikon lookup constants from fpexif (MIT), see NikonLensData-MIT.txt.
  const lensKeys = ["c1bf6d0d59c5139d83616b4fc77f3d3d5359e3c7e92f95a7951fdf7f2b29c70d" +
    "df07ef71893d133d3b13fb0d89c1651fb30d6b29e3fbefa36b477f9535a7474f" +
    "c7f1599535112961f13db32b0d4389c19d9d8965f1e9dfbf3d7f5397e5e99517" +
    "1d3d8bfbc7e367a707f171a753b52989e52ba71729e94fc5656d6bef0d89492f" +
    "b34353651d49a3138959ef6bef651d0b5913e34f9db329432b071d95595947fb" +
    "e5e961472f357f177fef7f959571d3a30b71a3ad0b3bb5fba3bf4f831dade92f" +
    "7165a3e507353d0db5e9e5473b9def35a3bfb3df53d397534971073561712f43" +
    "2f11df1797fb953b7f6bd325bfadc7c5c5b58bef2fd3076b25499525496d71c7",
    "a7bcc9ad91df85e5d478d517467c294c4d03e925681186b3bdf76f6122a22634" +
    "2abe1e4614689d4418c240f47e5f1bad0b94b667b40be1ea959c66dce75d6c05" +
    "dad5df7aeff6db1f824cc06847a1bdee3950564adddfa5f8c6daca90ca01429d" +
    "8b0c7343750594de24b38034e52cdc9b3fca3345d0db5ff552c321dae222726b" +
    "3ed05ba8878c065d0fdd091993d0b9fc8b0f8460331c9b45f1f0a3943a127733" +
    "4d4478283c9efd655716946bfb59d0c82236dbd2639843a1048786f7a626bbd6" +
    "594dbf6a2eaa2befe678b64ee02fdc7cbe5719327e2ad0b8ba29003c527da849" +
    "3b2deb2549faa3aa39a7c5a7501136fbc6674af5a512657eb0dfaf4eb3617f2f"].map((hex) => Uint8Array.from(hex.match(/../g), (byte) => parseInt(byte, 16)));
  const lensNames = {
    1: "NIKKOR Z 24-70mm f/4 S",
    2: "NIKKOR Z 14-30mm f/4 S",
    4: "NIKKOR Z 35mm f/1.8 S",
    8: "NIKKOR Z 58mm f/0.95 S Noct",
    9: "NIKKOR Z 50mm f/1.8 S",
    11: "NIKKOR Z DX 16-50mm f/3.5-6.3 VR",
    12: "NIKKOR Z DX 50-250mm f/4.5-6.3 VR",
    13: "NIKKOR Z 24-70mm f/2.8 S",
    14: "NIKKOR Z 85mm f/1.8 S",
    15: "NIKKOR Z 24mm f/1.8 S",
    16: "NIKKOR Z 70-200mm f/2.8 VR S",
    17: "NIKKOR Z 20mm f/1.8 S",
    18: "NIKKOR Z 24-200mm f/4-6.3 VR",
    21: "NIKKOR Z 50mm f/1.2 S",
    22: "NIKKOR Z 24-50mm f/4-6.3",
    23: "NIKKOR Z 14-24mm f/2.8 S",
    24: "NIKKOR Z MC 105mm f/2.8 VR S",
    25: "NIKKOR Z 40mm f/2",
    26: "NIKKOR Z DX 18-140mm f/3.5-6.3 VR",
    27: "NIKKOR Z MC 50mm f/2.8",
    28: "NIKKOR Z 100-400mm f/4.5-5.6 VR S",
    29: "NIKKOR Z 28mm f/2.8",
    30: "NIKKOR Z 400mm f/2.8 TC VR S",
    31: "NIKKOR Z 24-120mm f/4 S",
    32: "NIKKOR Z 800mm f/6.3 VR S",
    35: "NIKKOR Z 28-75mm f/2.8",
    36: "NIKKOR Z 400mm f/4.5 VR S",
    37: "NIKKOR Z 600mm f/4 TC VR S",
    38: "NIKKOR Z 85mm f/1.2 S",
    39: "NIKKOR Z 17-28mm f/2.8",
    40: "NIKKOR Z 26mm f/2.8",
    41: "NIKKOR Z DX 12-28mm f/3.5-5.6 PZ VR",
    42: "NIKKOR Z 180-600mm f/5.6-6.3 VR",
    43: "NIKKOR Z DX 24mm f/1.7",
    44: "NIKKOR Z 70-180mm f/2.8",
    45: "NIKKOR Z 600mm f/6.3 VR S",
    46: "NIKKOR Z 135mm f/1.8 S Plena",
    47: "NIKKOR Z 35mm f/1.2 S",
    48: "NIKKOR Z 28-400mm f/4-8 VR",
    49: "NIKKOR Z 28-135mm f/4 PZ",
    50: "NIKKOR Z 24-70mm f/2.8 S II",
    51: "NIKKOR Z 35mm f/1.4",
    52: "NIKKOR Z 50mm f/1.4",
    54: "NIKKOR Z 70-200mm f/2.8 VR S II",
    57: "NIKKOR Z 24-105mm f/4-7.1",
    2305: "Laowa FFII 10mm F2.8 C&D Dreamer",
    32768: "NIKKOR Z 400mm f/2.8 TC VR S TC-1.4x",
    32769: "NIKKOR Z 600mm f/4 TC VR S TC-1.4x",
  };

  function nikonLensModel(lens, nikon, count) {
    const serial = nikon.root.get(0x001d)?.value();
    if (!lens || lens.length < 50 || count == null || !/^\d{1,12}$/.test(serial || "") ||
        !/^080[012]$/.test(text(lens.subarray(0, 4)))) return "";
    const key = (count ^ (count >>> 8) ^ (count >>> 16) ^ (count >>> 24)) & 255;
    const step = lensKeys[0][Number(serial) & 255];
    let stream = lensKeys[1][key], id = 0;
    for (let at = 4; at <= 49; at++) {
      stream = (stream + step * (0x60 + at - 4)) & 255;
      if (at >= 48) id |= (lens[at] ^ stream) << (8 * (at - 48));
    }
    return lensNames[id] || "";
  }

  function parse(input) {
    const outer = tiff(tiffPayload(input));
    const meta = {};
    if (!outer) return meta;
    const exif = outer.ifd(outer.root.get(0x8769)?.value());
    for (const [name, tag] of Object.entries(fields)) {
      const value = (exif.get(tag) || outer.root.get(tag))?.value();
      if (typeof value === "number" || value) meta[name] = value;
    }
    const note = exif.get(0x927c)?.raw;
    if (!note || text(note.subarray(0, 6)) !== "Nikon" || note[5] !== 0 || note[6] !== 2) return meta;
    const nikon = tiff(note.subarray(10));
    if (!nikon) return meta;
    for (const [name, tag] of [["totalShutterCount", 0x00a7], ["mechanicalShutterCount", 0x0037]]) {
      const entry = nikon.root.get(tag);
      if (entry?.type === 4 && entry.n === 1) meta[name] = entry.value();
    }
    const pc = nikon.root.get(0x0023)?.raw;
    const pcVersion = text(pc?.subarray(0, 4));
    if (/^\d{4}$/.test(pcVersion)) {
      meta.pictureControlVersion = pcVersion;
      const offset = ["0300", "0301"].includes(pcVersion) ? 8 : 4;
      const name = text(pc.subarray(offset, offset + 20));
      if (name) meta.pictureControl = name;
    }
    const lens = nikon.root.get(0x0098)?.raw;
    const lensVersion = text(lens?.subarray(0, 4));
    if (/^\d{4}$/.test(lensVersion)) meta.lensDataVersion = lensVersion;
    if (!meta.lensModel) {
      const fallback = nikonLensModel(lens, nikon, meta.totalShutterCount);
      if (fallback) meta.lensModel = fallback;
    }
    return meta;
  }

  async function read(blob) {
    return parse(await blob.slice(0, 1024 * 1024).arrayBuffer());
  }

  const styles = {
    classic: { edge: 0.035, paper: "#fff", ink: "#201e1b", quiet: "#5d5952", size: 0.025 },
    gallery: { edge: 0.052, paper: "#1b1b1b", ink: "#f1f0eb", quiet: "#b5b2ad", size: 0.024 },
    film: { edge: 0.014, paper: "#fcfaf5", ink: "#292722", quiet: "#58534a", size: 0.021 },
  };

  const number = (value) => Number.isFinite(value) && value > 0;
  const digits = (value) => String(Number(value.toPrecision(4)));
  function exposure(meta) {
    return [
      number(meta.focalLength) && `${digits(meta.focalLength)} mm`,
      number(meta.fNumber) && `ƒ/${digits(meta.fNumber)}`,
      number(meta.exposureTime) && (meta.exposureTime < 1
        ? `1/${digits(1 / meta.exposureTime)} 秒` : `${digits(meta.exposureTime)} 秒`),
      number(meta.iso) && `ISO ${meta.iso}`,
    ].filter(Boolean).join(" · ");
  }

  function layout(width, height, style, meta = {}, options = {}) {
    const theme = styles[style];
    if (!theme) return { width, height, x: 0, y: 0, footer: 0, font: 0, left: [], right: [] };
    const x = Math.max(1, Math.round(Math.min(width, height) * theme.edge));
    const font = Math.max(2, Math.round(width * theme.size));
    const body = meta.model?.replace(/^NIKON\s+/i, "Nikon ");
    const date = options.date && meta.dateTimeOriginal?.slice(0, 10).replaceAll(":", "-");
    const left = [body || meta.make, meta.lensModel].filter(Boolean);
    const right = [exposure(meta), [date, style === "film" && options.filter].filter(Boolean).join(" · ")]
      .filter(Boolean);
    const compact = style === "film" || width < height * 0.8;
    const lines = compact ? left.length + right.length : Math.max(left.length, right.length);
    const footer = x + (lines ? Math.ceil(font * (lines * 1.32 + 0.9)) : 0);
    return { width: width + 2 * x, height: height + x + footer, x, y: x, footer, font, left, right, compact };
  }

  function paint(ctx, imageWidth, imageHeight, style, frame) {
    const theme = styles[style];
    if (!theme) return;
    const { width, height, x, y, font, left, right, compact } = frame;
    const bottom = y + imageHeight;
    ctx.fillStyle = theme.paper;
    ctx.fillRect(0, 0, width, y);
    ctx.fillRect(0, y, x, imageHeight);
    ctx.fillRect(x + imageWidth, y, x, imageHeight);
    ctx.fillRect(0, bottom, width, height - bottom);
    if (!left.length && !right.length) return;
    const pad = x + Math.ceil(font * 0.3), top = bottom + font * 0.6 + x / 2;
    if (style === "gallery") {
      ctx.fillStyle = "#51504e";
      ctx.fillRect(pad, bottom + Math.max(1, x / 4), width - 2 * pad, Math.max(1, width / 1600));
    }
    ctx.textBaseline = "top";
    const max = width - 2 * pad;
    function lines(items, align, line, available) {
      ctx.textAlign = align;
      for (const [index, value] of items.entries()) {
        ctx.font = `${index ? 400 : 600} ${font}px system-ui, sans-serif`;
        ctx.fillStyle = index ? theme.quiet : theme.ink;
        ctx.fillText(value, align === "right" ? width - pad : pad, top + (index + line) * font * 1.32, available);
      }
    }
    const shared = !compact && left.length && right.length;
    lines(left, "left", 0, shared ? max * 0.48 : max);
    lines(right, compact ? "left" : "right", compact ? left.length : 0, shared ? max * 0.48 : max);
  }

  return { parse, read, exposure, layout, paint };
})();

if (typeof module !== "undefined") module.exports = ExifFrame;
