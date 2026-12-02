/* Nikon Picture Control TLV layout shared with retouch_pipeline/nikon_np3.py. */
"use strict";
const NikonPC = (() => {
  const colors = ["red", "orange", "yellow", "green", "cyan", "blue", "purple", "magenta"];
  const zones = ["highlight", "midtone", "shadow"];
  const classic = {
    sharpening: 6,
    clarity: 7,
    contrast: 8,
    brightness: 9,
    saturation: 10,
    hue: 11,
    mid_sharpening: 22,
  };
  const tones = ["contrast", "highlights", "shadows", "whites", "blacks", "saturation"];
  const bytes = (data) => (data instanceof Uint8Array ? data : new Uint8Array(data));
  const view = (b) => new DataView(b.buffer, b.byteOffset, b.byteLength);
  const string = (b) => new TextDecoder().decode(b).split("\0")[0];
  const number = (n, k = 1) => ([0, 1, 255].includes(n) ? 0 : (n - 128) / k);
  const limit = 1024 * 1024;
  function check(ok, message = "配方记录损坏或版本不受支持") {
    if (!ok) throw Error(message);
  }
  function parse(data) {
    const b = bytes(data),
      v = view(b),
      records = new Map();
    check(b.length <= limit && ["NCP", "NP3"].includes(string(b.slice(0, 4))) && b[3] === 0);
    let pos = 4;
    while (pos + 4 < b.length) {
      check(pos + 8 <= b.length);
      const tag = v.getUint32(pos),
        size = v.getUint32(pos + 4);
      pos += 8;
      check(tag && !records.has(tag) && pos + size <= b.length);
      records.set(tag, b.subarray(pos, pos + size));
      pos += size;
    }
    check(pos + 4 === b.length && v.getUint32(pos) === 0);
    const field = (tag, n) => {
      const f = records.get(tag);
      check(f?.length === n);
      return f;
    };
    const s = {
      blender: {},
      grading: {},
      blending: 50,
      balance: 0,
      curve_points: [],
      curve_raw: [],
      comment: string(records.get(0x10100) || new Uint8Array()),
    };
    for (const k of [...Object.keys(classic), ...tones]) s[k] = 0;
    if (records.has(1)) {
      const f = field(1, 36);
      s.version = string(f.slice(0, 4));
      check(s.version === "0100");
      s.name = string(f.slice(4, 24));
      s.base = view(f).getUint16(24);
      ["sharpening", "contrast", "brightness", "saturation", "hue"].forEach(
        (k, i) => (s[k] = number(f[28 + i])),
      );
    } else {
      s.version = string(field(256, 4));
      check(["0300", "0310"].includes(s.version));
      s.name = string(field(512, 20));
      s.base = view(field(768, 2)).getUint16(0);
      for (const [key, id] of Object.entries(classic))
        if (records.has(id << 8)) {
          const [n, unit] = field(id << 8, 2);
          s[key] = number(n, unit === 4 ? 4 : 1);
        }
      if (s.version === "0310" && s.base === 32) {
        tones.forEach((k, i) => (s[k] = number(field((25 + i) << 8, 2)[0])));
        const mixer = field(31 << 8, 28),
          wheels = field(32 << 8, 20);
        colors.forEach((c, i) => (s.blender[c] = Array.from(mixer.slice(i * 3, i * 3 + 3), (v) => v - 128)));
        zones.forEach(
          (z, i) =>
            (s.grading[z] = [
              (view(wheels).getUint16(i * 4) & 4095) % 360,
              wheels[i * 4 + 2] - 128,
              wheels[i * 4 + 3] - 128,
            ]),
        );
        s.blending = wheels[16] - 128;
        s.balance = wheels[18] - 128;
      }
    }
    s.flexible = s.version === "0310" && s.base === 32;
    if (records.has(2)) {
      const c = field(2, 578);
      check(c[8] <= 27);
      for (let i = 0; i < c[8]; i++) s.curve_points.push([c[9 + 2 * i], c[10 + 2 * i]]);
      s.curve_raw = Array.from({ length: 257 }, (_, i) => view(c).getUint16(64 + 2 * i));
      check(Math.max(...s.curve_raw) <= 32767);
    }
    return s;
  }
  function encode0300(s, name = s.name || "PicTune") {
    const parts = [Uint8Array.of(78, 67, 80, 0)];
    function record(tag, data) {
      const header = new Uint8Array(8);
      view(header).setUint32(0, tag);
      view(header).setUint32(4, data.length);
      parts.push(header, Uint8Array.from(data));
    }
    const title = new Uint8Array(20);
    title.set(
      Array.from(name)
        .slice(0, 19)
        .map((c) => (/^[ -~]$/.test(c) ? c.charCodeAt(0) : 63)),
    );
    const base = s.flexible ? 1 : (s.base ?? 1);
    const tags = {
      1: [48, 51, 48, 48],
      2: title,
      3: [base >> 8, base & 255],
      4: [0, 0],
      5: [255, 1],
      12: [255, 0],
      13: [255, 0],
      14: [255, 4],
      21: [255, 10],
    };
    for (let i = 15; i <= 20; i++) tags[i] = [255, 1];
    const curve = s.curve_raw || [],
      points = s.curve_points || [];
    for (const [key, id] of Object.entries(classic)) {
      const [lo, hi] = {
        sharpening: [-3, 9],
        mid_sharpening: [-5, 5],
        clarity: [-5, 5],
        brightness: [-1.5, 1.5],
      }[key] || [-3, 3];
      tags[id] = [
        (curve.length || points.length) && (id === 8 || id === 9)
          ? 1
          : 128 + Math.round(4 * Math.max(lo, Math.min(hi, s[key] || 0))),
        4,
      ];
    }
    for (const [id, b] of Object.entries(tags)) record(Number(id) << 8, b);
    if (s.comment) {
      const text = new TextEncoder().encode(s.comment.slice(0, 256));
      const padded = new Uint8Array(Math.ceil((text.length + 1) / 2) * 2);
      padded.set(text);
      record(0x10100, padded);
    }
    if (curve.length || points.length) {
      const b = new Uint8Array(578);
      b.set([73, 48, 0, 255, 0, 255, 1, 0]);
      b[8] = Math.min(points.length, 20);
      for (let i = 0; i < b[8]; i++)
        b.set(points[points.length <= 20 ? i : Math.floor((i * (points.length - 1)) / 19)], 9 + 2 * i);
      for (let i = 0; i <= 256; i++)
        view(b).setUint16(
          64 + i * 2,
          curve[i] ?? Math.round((interpolate(points, (i * 255) / 256) * 32767) / 255),
        );
      record(2, b);
    }
    parts.push(new Uint8Array(4));
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let pos = 0;
    for (const part of parts) {
      out.set(part, pos);
      pos += part.length;
    }
    return out;
  }
  function interpolate(points, x) {
    if (!points.length) return x;
    let i = 0;
    while (i < points.length - 1 && x > points[i][0]) i++;
    if (i === 0 || x >= points[i][0]) return points[i][1];
    const [a, b] = points[i - 1],
      [c, d] = points[i];
    return b + ((d - b) * (x - a)) / (c - a);
  }
  async function unpack(file, includeCubes = false) {
    check(file.size <= 32 * limit, "配方包超过 32 MB");
    const b = new Uint8Array(await file.arrayBuffer());
    if (!/\.zip$/i.test(file.name)) return [{ name: file.name, data: b }];
    const v = view(b),
      u16 = (i) => v.getUint16(i, true),
      u32 = (i) => v.getUint32(i, true);
    let end = b.length - 22;
    while (
      end >= Math.max(0, b.length - 65557) &&
      !(u32(end) === 0x06054b50 && end + 22 + u16(end + 20) === b.length)
    )
      end--;
    check(end >= 0 && end >= b.length - 65557, "ZIP 目录损坏");
    let pos = u32(end + 16),
      total = 0;
    const result = [];
    for (let i = 0; i < u16(end + 10); i++) {
      check(pos + 46 <= end && u32(pos) === 0x02014b50);
      const flag = u16(pos + 8),
        method = u16(pos + 10),
        compressed = u32(pos + 20),
        size = u32(pos + 24);
      const offset = u32(pos + 42),
        n = u16(pos + 28),
        name = string(b.slice(pos + 46, pos + 46 + n));
      pos += 46 + n + u16(pos + 30) + u16(pos + 32);
      const cube = includeCubes && /\.cube$/i.test(name);
      if (!cube && !/\.(np3|ncp)$/i.test(name)) continue;
      total += size;
      check(result.length < 1024 && size <= (cube ? 32 * limit : limit) && total <= 32 * limit, "配方包过大");
      check(!(flag & 1) && [0, 8].includes(method), "请选择未加密的 Store 或 Deflate ZIP 包");
      check(offset + 30 <= end && u32(offset) === 0x04034b50);
      const start = offset + 30 + u16(offset + 26) + u16(offset + 28);
      check(start + compressed <= end);
      let data = b.slice(start, start + compressed);
      if (method === 8) {
        const reader = new Blob([data])
          .stream()
          .pipeThrough(new DecompressionStream("deflate-raw"))
          .getReader();
        data = new Uint8Array(size);
        let used = 0;
        try {
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            check(used + value.length <= size);
            data.set(value, used);
            used += value.length;
          }
          check(used === size);
        } finally {
          await reader.cancel();
        }
      }
      check(data.length === size);
      result.push({ name: name.split(/[\\/]/).pop(), data });
    }
    check(result.length, includeCubes ? "包中没有 NP3、NCP 或 cube" : "压缩包中没有 NP3 或 NCP 配方");
    return result;
  }
  return { parse, encode0300, unpack, interpolate, colors, zones };
})();
