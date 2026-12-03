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

  const FRAME_STYLES = ["none", "classic", "blur", "polaroid", "film"];
  const FRAME_LABELS = { none: "无边框", classic: "经典白框", blur: "光影", polaroid: "拍立得", film: "胶片" };
  const SANS = 'system-ui,Roboto,"Noto Sans CJK SC",sans-serif';
  const MONO = 'ui-monospace,"Roboto Mono","Droid Sans Mono",monospace';
  const SERIF = 'Georgia,"Noto Serif","Noto Serif CJK SC",serif';
  const HAND = '"Segoe Print","Bradley Hand",cursive';

  function normalizeStyle(style) {
    if (style === "" || style == null) return "none";
    if (style === "gallery") return "blur";
    return FRAME_STYLES.includes(style) ? style : "none";
  }
  function clean(value) {
    if (value == null) return "";
    const out = String(value).trim();
    return out && out !== "undefined" && out !== "NaN" ? out : "";
  }
  function surface(width, height) {
    width = Math.max(1, Math.ceil(width || 1));
    height = Math.max(1, Math.ceil(height || 1));
    try {
      if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(width, height);
      if (typeof document !== "undefined") {
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        return canvas;
      }
    } catch {}
    return null;
  }
  function rr(ctx, x, y, width, height, radius) {
    const r = Math.max(0, Math.min(radius || 0, width / 2, height / 2));
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + width - r, y);
    if (r) ctx.arcTo(x + width, y, x + width, y + r, r);
    ctx.lineTo(x + width, y + height - r);
    if (r) ctx.arcTo(x + width, y + height, x + width - r, y + height, r);
    ctx.lineTo(x + r, y + height);
    if (r) ctx.arcTo(x, y + height, x, y + height - r, r);
    ctx.lineTo(x, y + r);
    if (r) ctx.arcTo(x, y, x + r, y, r);
    ctx.closePath();
  }
  function fontSize(ctx) {
    const match = /([0-9.]+)px/.exec(ctx.font || "");
    return match ? Number(match[1]) : 16;
  }
  function measure(ctx, value) {
    value = String(value || "");
    try {
      const result = ctx.measureText?.(value);
      if (result && Number.isFinite(result.width)) return result.width;
    } catch {}
    return value.length * fontSize(ctx) * 0.56;
  }
  function fit(ctx, value, maxWidth) {
    value = clean(value);
    if (!value || measure(ctx, value) <= maxWidth) return value;
    let out = value;
    while (out.length > 1 && measure(ctx, out + "…") > maxWidth) out = out.slice(0, -1);
    return out.length > 1 ? out + "…" : "";
  }
  function spacedWidth(ctx, value, em) {
    const chars = [...String(value || "")];
    if (!chars.length) return 0;
    return chars.reduce((sum, ch) => sum + measure(ctx, ch), 0) + (chars.length - 1) * em * fontSize(ctx);
  }
  function spaced(ctx, value, x, y, em, align = "left") {
    const chars = [...clean(value)];
    if (!chars.length) return 0;
    const gap = em * fontSize(ctx);
    const widths = chars.map((ch) => measure(ctx, ch));
    const total = widths.reduce((a, b) => a + b, 0) + gap * (chars.length - 1);
    let at = align === "center" ? x - total / 2 : align === "right" ? x - total : x;
    const oldAlign = ctx.textAlign;
    ctx.textAlign = "left";
    for (const [index, ch] of chars.entries()) {
      ctx.fillText(ch, at, y);
      at += widths[index] + gap;
    }
    ctx.textAlign = oldAlign;
    return total;
  }
  function mulberry32(seed) {
    return function random() {
      seed |= 0;
      seed = (seed + 0x6D2B79F5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function noiseTile(seed = 0x5A30, size = 128) {
    const tile = surface(size, size);
    if (!tile) return null;
    const ctx = tile.getContext("2d");
    if (!ctx?.createImageData) return null;
    const image = ctx.createImageData(size, size);
    const random = mulberry32(seed);
    for (let i = 0; i < image.data.length; i += 4) {
      const v = Math.floor(random() * 255);
      image.data[i] = image.data[i + 1] = image.data[i + 2] = v;
      image.data[i + 3] = 255;
    }
    ctx.putImageData(image, 0, 0);
    return tile;
  }
  function fillNoise(ctx, x, y, width, height, alpha, scale, scratch) {
    const tile = scratch?.noiseTile || noiseTile();
    if (!tile) return;
    if (scratch && !scratch.noiseTile) {
      scratch.noiseTile = tile;
      scratch.canvases.push(tile);
    }
    let pattern;
    try { pattern = ctx.createPattern?.(tile, "repeat"); } catch {}
    if (!pattern) return;
    try {
      if (pattern.setTransform && typeof DOMMatrix !== "undefined")
        pattern.setTransform(new DOMMatrix().scale(Math.max(1, scale || 1)));
    } catch {}
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = pattern;
    ctx.fillRect(x, y, width, height);
    ctx.restore();
  }
  function linear(ctx, x0, y0, x1, y1, stops, fallback) {
    try {
      const gradient = ctx.createLinearGradient(x0, y0, x1, y1);
      if (gradient?.addColorStop) {
        for (const [at, color] of stops) gradient.addColorStop(at, color);
        return gradient;
      }
    } catch {}
    return fallback || stops[0]?.[1] || "#000";
  }
  function radial(ctx, x0, y0, r0, x1, y1, r1, stops, fallback) {
    try {
      const gradient = ctx.createRadialGradient(x0, y0, r0, x1, y1, r1);
      if (gradient?.addColorStop) {
        for (const [at, color] of stops) gradient.addColorStop(at, color);
        return gradient;
      }
    } catch {}
    return fallback || stops[0]?.[1] || "#000";
  }
  function brandParts(meta) {
    const model = clean(meta.model) || clean(meta.make);
    if (!model) return null;
    const nikon = /^nikon\s+(.+)/i.exec(model);
    if (nikon) {
      const body = nikon[1].trim();
      return { short: "Nikon " + body, upper: "NIKON " + body.toUpperCase(), model: body.toUpperCase() };
    }
    return { short: model, upper: model.toUpperCase(), model: model.toUpperCase() };
  }
  function exposureLine(meta) {
    const parts = [];
    if (number(meta.focalLength)) parts.push(`${digits(meta.focalLength)}mm`);
    if (number(meta.fNumber)) parts.push(`ƒ/${digits(meta.fNumber)}`);
    if (number(meta.exposureTime)) parts.push(meta.exposureTime < 1 ? `1/${digits(1 / meta.exposureTime)}s` : `${digits(meta.exposureTime)}s`);
    if (number(meta.iso)) parts.push(`ISO ${meta.iso}`);
    return parts.join("  ");
  }
  function shortLens(value) {
    return clean(value).replace(/^NIKKOR\s+/i, "").replace(/\s+VR\b/gi, "").trim();
  }
  function dateParts(value) {
    const match = /^(\d{4})[:-](\d{2})[:-](\d{2})/.exec(clean(value));
    if (!match) return null;
    const [, year, month, day] = match;
    const date = new Date(`${year}-${month}-${day}T00:00:00Z`);
    if (date.getUTCDate() !== Number(day)) return null;
    return { display: `${year}.${month}.${day}`, lcd: `'${year.slice(2)} ${month} ${day}` };
  }
  function makePerfs(length, height, u) {
    const holeW = 2.8 * u, holeH = 2 * u, pitch = 4.75 * u;
    const count = Math.max(1, Math.floor((length - holeW) / pitch) + 1);
    const start = (length - ((count - 1) * pitch + holeW)) / 2;
    const perfs = [];
    for (let i = 0; i < count; i++) {
      const x = start + i * pitch;
      perfs.push({ x, y: 1.9 * u, w: holeW, h: holeH, side: "top" });
      perfs.push({ x, y: height - 3.9 * u, w: holeW, h: holeH, side: "bottom" });
    }
    return perfs;
  }
  function layout(width, height, inputStyle, meta = {}, opt = {}) {
    width = Math.max(1, Math.round(width || 1));
    height = Math.max(1, Math.round(height || 1));
    const style = normalizeStyle(inputStyle);
    const S = Math.min(width, height);
    const portrait = height > width;
    const identity = { style: "none", S, portrait, width, height, x: 0, y: 0, footer: 0, radius: 0,
      left: [], right: [], title: "", lcd: "", perfs: [], compact: false, block: 0 };
    if (style === "none") return identity;
    const brand = brandParts(meta);
    const lens = clean(meta.lensModel);
    const exposureText = exposureLine(meta);
    const date = dateParts(meta.dateTimeOriginal);
    const filter = typeof opt.filter === "string" ? clean(opt.filter) : "";
    const extra = [opt.date && date?.display, filter].filter(Boolean).join(" · ");
    const left = [brand?.short, lens].filter(Boolean);
    const right = [exposureText, extra].filter(Boolean);
    const title = clean(opt.title).slice(0, 24);
    const lcd = opt.lcd && date ? date.lcd : "";
    const info = { brandShort: brand?.short || "", brandUpper: brand?.upper || "", lens,
      shortLens: shortLens(lens), exposure: exposureText, date: (opt.date && date?.display) || "", filter, extra };
    const baseText = Boolean(left.length || right.length);
    let x = 0, y = 0, footer = 0, radius = 0, block = 0, canonical = null, perfs = [];
    const compact = width < height * 0.8;
    if (style === "classic") {
      x = y = Math.max(1, Math.round(0.030 * S));
      if (baseText) {
        if (compact) {
          const sizes = [brand && 0.034 * S, exposureText && 0.030 * S, (lens || extra) && 0.021 * S].filter(Boolean).map((size) => size * 1.3);
          block = sizes.reduce((a, b) => a + b, 0) + Math.max(0, sizes.length - 1) * 0.008 * S;
        } else {
          const leftH = (brand ? 0.034 * S * 1.3 : 0) + (brand && lens ? 0.006 * S : 0) + (lens ? 0.021 * S * 1.3 : 0);
          const rightH = (exposureText ? 0.030 * S * 1.3 : 0) + (exposureText && extra ? 0.006 * S : 0) + (extra ? 0.021 * S * 1.3 : 0);
          block = Math.max(leftH, rightH);
        }
        footer = x + Math.ceil(block + 0.035 * S);
      } else footer = x;
    } else if (style === "blur") {
      x = y = Math.max(1, Math.round((portrait ? 0.080 : 0.070) * S));
      radius = Math.max(1, Math.round(0.020 * S));
      if (baseText) {
        const sizes = [brand && 0.044 * S, lens && 0.023 * S, exposureText && 0.025 * S, extra && 0.019 * S].filter(Boolean).map((size) => size * 1.3);
        block = sizes.reduce((a, b) => a + b, 0) + Math.max(0, sizes.length - 1) * 0.010 * S + (brand && sizes.length > 1 ? 0.006 * S : 0);
        footer = Math.ceil(1.5 * x + block);
      } else footer = x;
    } else if (style === "polaroid") {
      x = y = Math.max(1, Math.round(0.060 * S));
      footer = Math.max(1, Math.round(0.27 * S));
    } else if (style === "film") {
      const u = S / 24, E = 1.6 * u, R = 5.2 * u;
      radius = Math.max(1, 0.35 * u);
      if (portrait) {
        x = Math.max(1, Math.round(R));
        y = footer = Math.max(1, Math.round(E));
      } else {
        x = Math.max(1, Math.round(E));
        y = footer = Math.max(1, Math.round(R));
      }
      const long = Math.max(width, height), short = Math.min(width, height);
      const end = portrait ? y : x, rebate = portrait ? x : y;
      canonical = { width: long + 2 * end, height: short + 2 * rebate, u, E, R };
      perfs = makePerfs(canonical.width, canonical.height, u);
    }
    x = Math.round(x); y = Math.round(y); footer = Math.round(footer);
    return { style, S, portrait, width: width + 2 * x, height: height + y + footer, x, y, footer,
      radius, left, right, title, lcd, perfs, compact, block, info, canonical };
  }

  function makeScratch() {
    return {
      canvases: [],
      dispose() {
        for (const canvas of this.canvases) {
          try { canvas.width = canvas.height = 1; } catch {}
        }
        this.canvases.length = 0;
      },
    };
  }
  function remember(scratch, canvas) {
    if (canvas) scratch.canvases.push(canvas);
    return canvas;
  }
  function drawCover(ctx, source, width, height, overscan = 1) {
    const sw = source?.width || 0, sh = source?.height || 0;
    if (!sw || !sh) return;
    const scale = Math.max(width / sw, height / sh) * overscan;
    const dw = sw * scale, dh = sh * scale;
    ctx.drawImage(source, (width - dw) / 2, (height - dh) / 2, dw, dh);
  }
  function prepareBlur(scratch, frame, backdrop) {
    const bw = 96, bh = Math.max(1, Math.round(96 * frame.height / frame.width));
    const bd = remember(scratch, surface(bw, bh));
    if (!bd) return;
    const bc = bd.getContext("2d");
    if (!bc) return;
    let filtered = false;
    try {
      bc.filter = "blur(3.5px) saturate(1.25) brightness(.92)";
      filtered = bc.filter === "blur(3.5px) saturate(1.25) brightness(.92)";
    } catch {}
    if (filtered) drawCover(bc, backdrop, bw, bh, 1.12);
    else {
      const tw = 12, th = Math.max(1, Math.round(12 * bh / bw));
      const tiny = remember(scratch, surface(tw, th));
      const tc = tiny?.getContext("2d");
      if (tc) {
        drawCover(tc, backdrop, tw, th, 1.12);
        bc.imageSmoothingEnabled = true;
        bc.imageSmoothingQuality = "high";
        bc.drawImage(tiny, 0, 0, tw, th, 0, 0, bw, bh);
      } else drawCover(bc, backdrop, bw, bh, 1.12);
    }
    try { bc.filter = "none"; } catch {}
    scratch.blurBd = bd;
    const mw = Math.min(768, frame.width, Math.max(1, Math.floor(768 * frame.width / frame.height)));
    const mh = Math.max(1, Math.round(mw * frame.height / frame.width));
    const mid = remember(scratch, surface(mw, mh));
    scratch.blurMid = mid;
    const mc = mid?.getContext("2d");
    if (!mc) return;
    mc.imageSmoothingEnabled = true;
    mc.imageSmoothingQuality = "high";
    mc.drawImage(bd, bd.width * .1, bd.height * .1, bd.width * .8, bd.height * .8, 0, 0, mid.width, mid.height);
  }
  function upscaleBlur(ctx, scratch, frame) {
    const mid = scratch.blurMid;
    if (!mid) return;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(mid, 0, 0, mid.width, mid.height, 0, 0, frame.width, frame.height);
  }
  function blurOverlays(ctx, frame, scratch, imageH) {
    const W = frame.width, H = frame.height;
    ctx.fillStyle = "rgba(6,7,8,.28)";
    ctx.fillRect(0, 0, W, H);
    const horizon = frame.y + imageH;
    ctx.fillStyle = linear(ctx, 0, horizon, 0, H, [[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,.38)"]], "rgba(0,0,0,.18)");
    ctx.fillRect(0, horizon, W, Math.max(0, H - horizon));
    const radius = Math.max(W, H);
    ctx.fillStyle = radial(ctx, W / 2, H / 2, radius * .35, W / 2, H / 2, radius * .75,
      [[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,.30)"]], "rgba(0,0,0,.08)");
    ctx.fillRect(0, 0, W, H);
    fillNoise(ctx, 0, 0, W, H, .035, Math.max(1, frame.S / 1400), scratch);
  }
  function prepareShadow(scratch, frame, imageW, imageH) {
    const scale = 8;
    const sprite = remember(scratch, surface(Math.ceil(frame.width / scale), Math.ceil(frame.height / scale)));
    if (!sprite) return;
    const ctx = sprite.getContext("2d");
    if (!ctx) return;
    const sx = frame.x / scale, sy = frame.y / scale, sw = imageW / scale, sh = imageH / scale, radius = frame.radius / scale;
    for (const [blur, offset, alpha] of [[.06, .02, .5], [.012, .004, .35]]) {
      ctx.save();
      ctx.globalAlpha = alpha;
      try {
        ctx.filter = `blur(${Math.max(1, blur * frame.S / scale)}px)`;
        if (!String(ctx.filter).includes("blur")) ctx.filter = "none";
      } catch {}
      ctx.fillStyle = "#000";
      ctx.beginPath();
      rr(ctx, sx, sy + offset * frame.S / scale, sw, sh, radius);
      ctx.fill();
      ctx.restore();
    }
    scratch.shadow = sprite;
  }
  function paintBlurScene(ctx, imageW, imageH, frame, scratch, backdrop) {
    ctx.fillStyle = "#070808";
    ctx.fillRect(0, 0, frame.width, frame.height);
    if (!scratch.blurBd && backdrop) prepareBlur(scratch, frame, backdrop);
    upscaleBlur(ctx, scratch, frame);
    blurOverlays(ctx, frame, scratch, imageH);
    if (!scratch.shadow) prepareShadow(scratch, frame, imageW, imageH);
    if (scratch.shadow) ctx.drawImage(scratch.shadow, 0, 0, scratch.shadow.width, scratch.shadow.height, 0, 0, frame.width, frame.height);
  }
  function paintBackground(ctx, imageW, imageH, inputStyle, frame, options = {}) {
    const scratch = options.scratch || makeScratch();
    const style = normalizeStyle(inputStyle || frame?.style);
    if (!ctx || style === "none" || !frame) return scratch;
    frame.photoW = imageW;
    frame.photoH = imageH;
    if (style === "classic") {
      ctx.fillStyle = "#FAF9F6";
      ctx.fillRect(0, 0, frame.width, frame.height);
    } else if (style === "blur") {
      paintBlurScene(ctx, imageW, imageH, frame, scratch, options.backdrop);
    } else if (style === "polaroid") {
      ctx.fillStyle = "#F3EFE4";
      ctx.fillRect(0, 0, frame.width, frame.height);
      ctx.fillStyle = linear(ctx, 0, 0, frame.width, frame.height, [[0, "#F8F5EE"], [1, "#ECE6D8"]], "#F3EFE4");
      ctx.fillRect(0, 0, frame.width, frame.height);
      fillNoise(ctx, 0, 0, frame.width, frame.height, .07, Math.max(1, frame.S / 1400), scratch);
      ctx.fillStyle = "rgba(0,0,0,.06)";
      const edge = Math.max(1, .01 * frame.S);
      ctx.fillRect(0, 0, frame.width, edge);
      ctx.fillRect(0, frame.height - edge, frame.width, edge);
      ctx.fillRect(0, 0, edge, frame.height);
      ctx.fillRect(frame.width - edge, 0, edge, frame.height);
    } else if (style === "film") paintFilmRebate(ctx, frame, scratch);
    return scratch;
  }

  function paintFilmRebate(ctx, frame, scratch) {
    const x = frame.portrait ? frame.width : 0, y = frame.portrait ? 0 : frame.height;
    ctx.fillStyle = linear(ctx, 0, 0, x, y, [[0, "#0D0C0B"], [.5, "#16140F"], [1, "#0D0C0B"]], "#100F0E");
    ctx.fillRect(0, 0, frame.width, frame.height);
    fillNoise(ctx, 0, 0, frame.width, frame.height, .06, Math.max(1, frame.S / 1400), scratch);
  }

  function drawClassic(ctx, imageW, imageH, frame) {
    if (!frame.left.length && !frame.right.length) return;
    const { width, x, y, footer, S, info, compact, block } = frame;
    const bottom = y + imageH;
    const pad = x + .012 * S;
    const top = bottom + Math.max(0, (footer - block) / 2);
    const maxWidth = width - 2 * pad;
    ctx.textBaseline = "top";
    if (compact) {
      ctx.textAlign = "center";
      let cursor = top;
      const rows = [
        info.brandShort && [info.brandShort, 650, .034 * S, "#1B1A18"],
        info.exposure && [info.exposure, 600, .030 * S, "#1B1A18"],
        (info.lens || info.extra) && [[info.lens, info.extra].filter(Boolean).join(" · "), 400, .021 * S, "#8C877E"],
      ].filter(Boolean);
      for (const [value, weight, size, color] of rows) {
        ctx.font = `${weight} ${Math.max(1, size)}px ${SANS}`;
        ctx.fillStyle = color;
        ctx.fillText(fit(ctx, value, maxWidth), width / 2, cursor, maxWidth);
        cursor += size * 1.3 + .008 * S;
      }
      return;
    }
    ctx.font = `600 ${Math.max(1, .030 * S)}px ${SANS}`;
    const rightWidth = Math.min(maxWidth * .57, Math.max(info.exposure ? measure(ctx, info.exposure) : 0,
      info.extra ? measure(ctx, info.extra) : 0, .18 * width));
    const leftWidth = Math.max(1, maxWidth - rightWidth - .028 * S);
    let cursor = top;
    ctx.textAlign = "left";
    if (info.brandShort) {
      ctx.font = `650 ${Math.max(1, .034 * S)}px ${SANS}`;
      ctx.fillStyle = "#1B1A18";
      ctx.fillText(fit(ctx, info.brandShort, leftWidth), pad, cursor, leftWidth);
      cursor += .034 * S * 1.3 + .006 * S;
    }
    if (info.lens) {
      ctx.font = `400 ${Math.max(1, .021 * S)}px ${SANS}`;
      ctx.fillStyle = "#8C877E";
      ctx.fillText(fit(ctx, info.lens, leftWidth), pad, cursor, leftWidth);
    }
    cursor = top;
    ctx.textAlign = "right";
    const rightX = width - pad;
    if (info.exposure) {
      ctx.font = `600 ${Math.max(1, .030 * S)}px ${SANS}`;
      ctx.fillStyle = "#1B1A18";
      ctx.fillText(info.exposure, rightX, cursor, rightWidth);
      cursor += .030 * S * 1.3 + .006 * S;
    }
    if (info.extra) {
      ctx.font = `400 ${Math.max(1, .021 * S)}px ${SANS}`;
      ctx.fillStyle = "#8C877E";
      ctx.fillText(fit(ctx, info.extra, rightWidth), rightX, cursor, rightWidth);
    }
    if ((info.brandShort || info.lens) && (info.exposure || info.extra)) {
      ctx.fillStyle = "#DCD8CF";
      ctx.fillRect(width - pad - rightWidth - .028 * S, top, Math.max(1, S / 1500), block);
    }
  }

  function cornerClip(ctx, x, y, width, height, radius, draw) {
    ctx.save();
    try {
      ctx.beginPath();
      ctx.rect(x, y, width, height);
      rr(ctx, x, y, width, height, radius);
      ctx.clip("evenodd");
      draw();
    } catch {}
    ctx.restore();
  }
  function wordmark(ctx, frame, cx, y) {
    const info = frame.info;
    if (!info.brandUpper) return;
    const em = .22;
    const nikon = /^NIKON\s+(.+)$/.exec(info.brandUpper);
    ctx.textBaseline = "top";
    if (!nikon) {
      ctx.font = `700 ${Math.max(1, .044 * frame.S)}px ${SANS}`;
      spaced(ctx, info.brandUpper, cx, y, em, "center");
      return;
    }
    const first = "NIKON", rest = nikon[1], size = Math.max(1, .044 * frame.S);
    ctx.font = `700 ${size}px ${SANS}`;
    const w1 = spacedWidth(ctx, first, em);
    ctx.font = `300 ${size}px ${SANS}`;
    const w2 = spacedWidth(ctx, rest, em);
    const gap = measure(ctx, " ") + size * em;
    const at = cx - (w1 + gap + w2) / 2;
    ctx.font = `700 ${size}px ${SANS}`;
    spaced(ctx, first, at, y, em);
    ctx.font = `300 ${size}px ${SANS}`;
    spaced(ctx, rest, at + w1 + gap, y, em);
  }
  function drawBlur(ctx, imageW, imageH, frame, scratch, backdrop) {
    cornerClip(ctx, frame.x, frame.y, imageW, imageH, frame.radius, () => {
      paintBlurScene(ctx, imageW, imageH, frame, scratch || makeScratch(), backdrop);
    });
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,.12)";
    ctx.lineWidth = Math.max(1, frame.S / 1000);
    ctx.beginPath();
    rr(ctx, frame.x, frame.y, imageW, imageH, frame.radius);
    ctx.stroke();
    ctx.restore();
    if (!frame.left.length && !frame.right.length) return;
    const cx = frame.width / 2;
    const bottom = frame.y + imageH;
    let cursor = bottom + Math.max(0, (frame.footer - frame.block) * .45);
    ctx.save();
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.shadowColor = "rgba(0,0,0,.35)";
    ctx.shadowBlur = .012 * frame.S;
    if (frame.info.brandUpper) {
      ctx.fillStyle = "rgba(255,255,255,.96)";
      wordmark(ctx, frame, cx, cursor);
      cursor += (.044 * 1.3 + .016) * frame.S;
    }
    for (const [value, weight, size, color] of [
      frame.info.lens && [frame.info.lens, 400, .023 * frame.S, "rgba(255,255,255,.72)"],
      frame.info.exposure && [frame.info.exposure, 500, .025 * frame.S, "rgba(255,255,255,.90)"],
      frame.info.extra && [frame.info.extra, 400, .019 * frame.S, "rgba(255,255,255,.55)"],
    ].filter(Boolean)) {
      ctx.font = `${weight} ${Math.max(1, size)}px ${SANS}`;
      ctx.fillStyle = color;
      ctx.fillText(fit(ctx, value, frame.width - 2 * frame.x), cx, cursor, frame.width - 2 * frame.x);
      cursor += size * 1.3 + .010 * frame.S;
    }
    ctx.restore();
  }

  function drawPolaroid(ctx, imageW, imageH, frame) {
    const x = frame.x, y = frame.y, S = frame.S;
    const bottom = y + imageH, right = x + imageW;
    ctx.save();
    ctx.fillStyle = linear(ctx, 0, y, 0, y + .014 * S, [[0, "rgba(0,0,0,.26)"], [1, "rgba(0,0,0,0)"]], "rgba(0,0,0,.08)");
    ctx.fillRect(x, y, imageW, Math.min(imageH, .014 * S));
    ctx.fillStyle = linear(ctx, x, 0, x + .010 * S, 0, [[0, "rgba(0,0,0,.16)"], [1, "rgba(0,0,0,0)"]], "rgba(0,0,0,.05)");
    ctx.fillRect(x, y, Math.min(imageW, .010 * S), imageH);
    ctx.fillStyle = linear(ctx, right, 0, right - .010 * S, 0, [[0, "rgba(0,0,0,.16)"], [1, "rgba(0,0,0,0)"]], "rgba(0,0,0,.05)");
    ctx.fillRect(right - Math.min(imageW, .010 * S), y, Math.min(imageW, .010 * S), imageH);
    ctx.fillStyle = linear(ctx, 0, bottom, 0, bottom - .008 * S, [[0, "rgba(0,0,0,.10)"], [1, "rgba(0,0,0,0)"]], "rgba(0,0,0,.04)");
    ctx.fillRect(x, bottom - Math.min(imageH, .008 * S), imageW, Math.min(imageH, .008 * S));
    ctx.strokeStyle = "rgba(0,0,0,.18)";
    ctx.lineWidth = Math.max(1, S / 1400);
    ctx.strokeRect(x, y, imageW, imageH);
    ctx.strokeStyle = "rgba(255,255,255,.5)";
    ctx.beginPath();
    ctx.moveTo(x, bottom + ctx.lineWidth);
    ctx.lineTo(right, bottom + ctx.lineWidth);
    ctx.stroke();
    ctx.restore();

    const info = frame.info;
    const hasTitle = Boolean(frame.title);
    const hasDate = Boolean(info.date);
    const metaLine = [hasTitle && hasDate ? info.date : "", info.shortLens, info.filter].filter(Boolean).join(" · ");
    if (!hasTitle && !hasDate && !metaLine && !info.exposure) return;
    const chin = frame.footer, chinTop = bottom;
    const x0 = x + .012 * S;
    const rightX = frame.width - x - .012 * S;
    ctx.save();
    ctx.textBaseline = "alphabetic";
    let upperShown = false;
    if (hasTitle || hasDate) {
      const caption = hasTitle ? frame.title : info.date;
      ctx.font = `400 ${Math.max(1, (hasTitle ? .052 : .046) * S)}px ${HAND}`;
      ctx.fillStyle = "#2B2E3A";
      ctx.save();
      ctx.translate(x0, chinTop + .42 * chin);
      ctx.rotate(-1.2 * Math.PI / 180);
      ctx.fillText(fit(ctx, caption, imageW * .62), 0, 0);
      ctx.restore();
      upperShown = true;
    }
    const metaBaseline = chinTop + (upperShown ? .70 : .62) * chin;
    ctx.font = `italic 400 ${Math.max(1, .022 * S)}px ${SERIF}`;
    const metaWidth = metaLine ? measure(ctx, metaLine) : 0;
    ctx.font = `400 ${Math.max(1, .019 * S)}px ${SANS}`;
    const exposureWidth = info.exposure ? measure(ctx, info.exposure) : 0;
    const ownLine = metaLine && info.exposure && x0 + metaWidth + .03 * S + exposureWidth > rightX;
    if (metaLine) {
      ctx.font = `italic 400 ${Math.max(1, .022 * S)}px ${SERIF}`;
      ctx.fillStyle = "#7A7366";
      ctx.textAlign = "left";
      ctx.fillText(fit(ctx, metaLine, rightX - x0 - (ownLine ? 0 : exposureWidth + .03 * S)), x0, metaBaseline);
    }
    if (info.exposure) {
      ctx.font = `400 ${Math.max(1, .019 * S)}px ${SANS}`;
      ctx.fillStyle = "#9A9386";
      ctx.textAlign = "right";
      ctx.fillText(fit(ctx, info.exposure, imageW * .48), rightX, ownLine ? chinTop + .84 * chin : metaBaseline);
    }
    ctx.restore();
  }

  function withFilmCanonical(ctx, frame, draw) {
    ctx.save();
    if (frame.portrait) {
      ctx.translate(frame.width, 0);
      ctx.rotate(Math.PI / 2);
    }
    draw();
    ctx.restore();
  }
  function drawPerf(ctx, perf, u) {
    const cx = perf.x + perf.w / 2, cy = perf.y + perf.h / 2;
    ctx.save();
    ctx.fillStyle = radial(ctx, cx, cy, .1 * u, cx, cy, perf.w * .65, [[0, "#F4F0E6"], [1, "#E9E4D8"]], "#E9E4D8");
    ctx.beginPath();
    rr(ctx, perf.x, perf.y, perf.w, perf.h, .45 * u);
    ctx.fill();
    ctx.strokeStyle = "rgba(0,0,0,.35)";
    ctx.lineWidth = Math.max(1, .08 * u);
    ctx.stroke();
    ctx.restore();
  }
  function drawFilmBarcode(ctx, canonical, seed = 0x5A30) {
    const u = canonical.u, module = .32 * u;
    const width = module * 12;
    const x = canonical.width - width - 1.1 * u;
    const y = .45 * u;
    const random = mulberry32(seed);
    ctx.save();
    ctx.fillStyle = "rgba(233,228,216,.72)";
    for (let row = 0; row < 2; row++) {
      for (let i = 0; i < 12; i++) {
        const wide = random() > .75;
        if (random() > .35) ctx.fillRect(x + i * module, y + row * .55 * u, module * (wide ? 1.8 : .72), .34 * u);
      }
    }
    ctx.restore();
  }
  function lcdWidth(text, height) {
    const digit = .56 * height, spacing = .22 * height;
    let width = 0;
    for (const ch of String(text)) width += (ch === " " ? .55 * digit : digit) + spacing;
    return Math.max(0, width - spacing);
  }
  function seg7(ctx, text, x, y, height) {
    const masks = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F];
    const digit = .56 * height, spacing = .22 * height, thick = .12 * height;
    let cursor = 0;
    ctx.save();
    ctx.translate(x, y);
    ctx.transform(1, 0, -.12, 1, 0, 0);
    for (const ch of String(text)) {
      if (ch === " ") {
        cursor += .55 * digit + spacing;
        continue;
      }
      if (ch === "'") {
        ctx.beginPath();
        ctx.moveTo(cursor + digit * .25, -height * .08);
        ctx.lineTo(cursor + digit * .52, height * .20);
        ctx.lineTo(cursor + digit * .38, height * .24);
        ctx.lineTo(cursor + digit * .12, height * .02);
        ctx.closePath();
        ctx.fill();
        cursor += digit * .52 + spacing;
        continue;
      }
      const mask = masks[Number(ch)] || 0;
      const x0 = cursor;
      if (mask & 0x01) ctx.fillRect(x0 + thick * .5, 0, digit - thick, thick);
      if (mask & 0x02) ctx.fillRect(x0 + digit - thick, thick * .45, thick, height / 2 - thick);
      if (mask & 0x04) ctx.fillRect(x0 + digit - thick, height / 2 + thick * .35, thick, height / 2 - thick);
      if (mask & 0x08) ctx.fillRect(x0 + thick * .5, height - thick, digit - thick, thick);
      if (mask & 0x10) ctx.fillRect(x0, height / 2 + thick * .35, thick, height / 2 - thick);
      if (mask & 0x20) ctx.fillRect(x0, thick * .45, thick, height / 2 - thick);
      if (mask & 0x40) ctx.fillRect(x0 + thick * .5, height / 2 - thick / 2, digit - thick, thick);
      cursor += digit + spacing;
    }
    ctx.restore();
    return cursor - spacing;
  }
  function drawLcd(ctx, imageW, imageH, frame) {
    const height = Math.max(2, .045 * frame.S);
    const width = lcdWidth(frame.lcd, height);
    const inset = .05 * frame.S;
    const x = frame.x + imageW - inset - width;
    const y = frame.y + imageH - inset - height;
    const pad = Math.max(1, Math.ceil(.15 * height));
    const stamp = surface(width + 2 * pad, height + 2 * pad);
    const ink = stamp?.getContext("2d");
    if (!ink) return;
    ctx.save();
    ctx.globalCompositeOperation = "screen";
    ink.fillStyle = "rgba(255,110,40,.85)";
    seg7(ink, frame.lcd, pad, pad, height);
    ctx.shadowColor = "rgba(255,72,0,.75)";
    ctx.shadowBlur = .35 * height;
    ctx.drawImage(stamp, x - pad, y - pad);
    ctx.shadowBlur = 0;
    ink.clearRect(0, 0, stamp.width, stamp.height);
    ink.fillStyle = "rgba(255,178,122,.9)";
    seg7(ink, frame.lcd, pad, pad, height);
    ctx.drawImage(stamp, x - pad, y - pad);
    ctx.restore();
    stamp.width = stamp.height = 1;
  }
  function drawFilm(ctx, imageW, imageH, frame, scratch) {
    cornerClip(ctx, frame.x, frame.y, imageW, imageH, frame.radius,
      () => paintFilmRebate(ctx, frame, scratch));
    const canonical = frame.canonical;
    if (!canonical) return;
    const u = canonical.u;
    withFilmCanonical(ctx, frame, () => {
      for (const perf of frame.perfs) drawPerf(ctx, perf, u);
      drawFilmBarcode(ctx, canonical);
      if (!frame.left.length && !frame.right.length) return;
      const info = frame.info;
      ctx.save();
      ctx.textBaseline = "middle";
      ctx.fillStyle = "rgba(242,154,56,.9)";
      ctx.shadowColor = "rgba(255,140,40,.45)";
      ctx.shadowBlur = .25 * u;
      ctx.font = `600 ${Math.max(1, 1.0 * u)}px ${MONO}`;
      const capY = .95 * u;
      const start = canonical.E + 2 * u;
      const center = canonical.width / 2;
      if (info.exposure) {
        ctx.textAlign = "left";
        const end = info.date ? center - measure(ctx, info.date) / 2 - .7 * u : canonical.width * .65;
        ctx.fillText(info.exposure, start, capY, Math.max(1, end - start));
      }
      if (info.date) {
        ctx.textAlign = "center";
        ctx.fillText(info.date, center, capY);
      }
      const bottomY = canonical.height - .95 * u;
      const filter = fit(ctx, info.filter.toUpperCase(), canonical.width * .24);
      if (info.brandUpper) {
        ctx.textAlign = "left";
        const brand = fit(ctx, info.brandUpper.replace(/^NIKON\s+Z\s+/i, "NIKON Z"), canonical.width * .17);
        const brandWidth = spaced(ctx, brand, start, bottomY, .16);
        const suffixX = start + brandWidth + .5 * u;
        const end = filter ? center - measure(ctx, filter) / 2 - .7 * u : center;
        if (end > suffixX) ctx.fillText("· 24A · FILM", suffixX, bottomY, end - suffixX);
      }
      if (filter) {
        ctx.textAlign = "center";
        ctx.fillText(filter, center, bottomY);
      }
      ctx.textAlign = "right";
      ctx.fillText("24  ▶  24A", canonical.width - canonical.E - 2 * u, bottomY);
      ctx.restore();
    });
    if (frame.lcd) drawLcd(ctx, imageW, imageH, frame);
  }

  function paint(ctx, imageW, imageH, inputStyle, frame, scratch, options = {}) {
    const style = normalizeStyle(inputStyle || frame?.style);
    if (!ctx || style === "none" || !frame) return;
    frame.photoW = imageW;
    frame.photoH = imageH;
    const layers = scratch || makeScratch();
    try {
      if (style === "classic") drawClassic(ctx, imageW, imageH, frame);
      else if (style === "blur") drawBlur(ctx, imageW, imageH, frame, layers, options.backdrop);
      else if (style === "polaroid") drawPolaroid(ctx, imageW, imageH, frame);
      else if (style === "film") drawFilm(ctx, imageW, imageH, frame, layers);
    } finally {
      if (!scratch) layers.dispose();
    }
  }

  return {
    parse, read, exposure, layout, paintBackground, paint,
    styles: FRAME_STYLES.slice(), labels: { ...FRAME_LABELS },
  };
})();

if (typeof module !== "undefined") module.exports = ExifFrame;
