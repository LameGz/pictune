"use strict";
const Offline = (() => {
  const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
  const mix = (a, b, t) => a + (b - a) * t;
  const lum = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const defaults = { preset_id: "ai_auto", strength: 80, brightness: 0, warmth: 0, reference_strength: 70 };
  function parseCube(text) {
    let size,
      low = [0, 0, 0],
      high = [1, 1, 1],
      table,
      offset = 0;
    for (let line of text.split(/\r?\n/)) {
      line = line.split("#")[0].trim();
      if (!line || line.startsWith("TITLE")) continue;
      const [a, b, c, d] = line.split(/\s+/);
      if (a === "LUT_3D_SIZE") {
        size = Number(b);
        if (!Number.isInteger(size) || size < 2 || size > 128) throw Error("LUT 尺寸无效");
        table = new Float32Array(size ** 3 * 3);
      } else if (a === "DOMAIN_MIN") low = [+b, +c, +d];
      else if (a === "DOMAIN_MAX") high = [+b, +c, +d];
      else {
        if (!table || ![+a, +b, +c].every(Number.isFinite) || offset + 3 > table.length)
          throw Error("LUT 数据无效");
        table[offset++] = +a;
        table[offset++] = +b;
        table[offset++] = +c;
      }
    }
    if (!table || offset !== table.length || !high.every((h, i) => h > low[i])) throw Error("LUT 数据不完整");
    return { size, table, low, high };
  }
  async function parsePLUT(stream) {
    const raw = new Uint8Array(
      await new Response(stream.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer(),
    );
    const size = 33, count = size ** 3 * 3;
    const predictor = raw[6];
    const header = [80, 76, 85, 84, size, 16, predictor, 12];
    if ((predictor !== 1 && predictor !== 2) || raw.length !== header.length + 2 * count ||
        !header.every((v, i) => raw[i] === v))
      throw Error("无效的 PLUT 33³ 色表");
    const values = new Uint16Array(count);
    for (let i = 0; i < count; i++) {
      const code = raw[8 + i] | (raw[8 + count + i] << 8);
      values[i] = predictor === 2 ? (code >>> 1) ^ -(code & 1) : code;
    }
    const strides = predictor === 2 ? [3, 3 * size, 3 * size * size] : [3];
    for (const stride of strides) {
      const block = size * stride;
      for (let start = 0; start < count; start += block)
        for (let i = start + stride; i < start + block; i++) values[i] += values[i - stride];
    }
    const table = new Float32Array(count);
    for (let i = 0; i < count; i++) table[i] = values[i] / 4095;
    return { size, table, low: [0, 0, 0], high: [1, 1, 1] };
  }
  // .cube order is red-fastest. Each axis has independent input-domain bounds.
  function lookup(cube, rgb) {
    const { size, table, low, high } = cube,
      n = size - 1;
    const scaled = rgb.map((v, i) => clamp((v - low[i]) / (high[i] - low[i])) * n);
    const [r, g, b] = scaled.map((v) => Math.min(n - 1, Math.floor(v)));
    const [x, y, z] = scaled.map((v, i) => v - [r, g, b][i]);
    const start = 3 * (r + size * (g + size * b)),
      row = 3 * size,
      plane = row * size;
    return [0, 1, 2].map((c) => {
      const i = start + c;
      return mix(
        mix(mix(table[i], table[i + 3], x), mix(table[i + row], table[i + row + 3], x), y),
        mix(
          mix(table[i + plane], table[i + plane + 3], x),
          mix(table[i + plane + row], table[i + plane + row + 3], x),
          y,
        ),
        z,
      );
    });
  }
  function hsv([r, g, b]) {
    const v = Math.max(r, g, b),
      d = v - Math.min(r, g, b);
    const h = !d ? 0 : (v === r ? (g - b) / d : v === g ? (b - r) / d + 2 : (r - g) / d + 4) * 60;
    return [(h + 360) % 360, v ? d / v : 0, v];
  }
  function rgb(h, s, v) {
    return [5, 3, 1].map((n) => {
      const k = (n + h / 60) % 6;
      return v - v * s * clamp(Math.min(k, 4 - k));
    });
  }
  const nikonKernels = new WeakMap();
  function nikonKernel(s) {
    if (nikonKernels.has(s)) return nikonKernels.get(s);
    const scale = s.flexible ? 1 : 100 / 3;
    const curve = (x) => {
      if (s.curve_raw.length) {
        const t = clamp(x) * 256,
          i = Math.floor(t);
        return mix(s.curve_raw[i], s.curve_raw[Math.min(256, i + 1)], t - i) / 32767;
      }
      return s.curve_points.length ? NikonPC.interpolate(s.curve_points, x * 255) / 255 : x;
    };
    const gain = 2 ** (s.brightness / 2),
      contrast = 1 + s.contrast * scale * 0.008;
    const channel = (x) => (curve(x * gain) - 0.5) * contrast + 0.5;
    const gridAxis = Array.from({ length: 33 }, (_, i) => channel(i / 32));
    const centers = [0, 30, 60, 120, 180, 240, 270, 315, 360],
      neutral = [0, 0, 0];
    const mixer = NikonPC.colors.map((name) => s.blender[name] || neutral);
    const wheels = NikonPC.zones.map((zone) => {
      const [h, amount, light] = s.grading[zone] || neutral;
      const color = rgb((h + (amount < 0 ? 180 : 0)) % 360, 1, 1),
        gray = lum(color);
      return color.map((v) => (v - gray) * Math.abs(amount) * 0.003 + light * 0.0025);
    });
    const monochrome = [0x64d, 0x0d].includes(s.base),
      exp = 3 - s.blending * 0.02;
    function color(r, g, b, grid) {
      const c = grid ? [gridAxis[r], gridAxis[g], gridAxis[b]] : [channel(r), channel(g), channel(b)];
      const l = clamp(lum(c)),
        dark = 1 - l;
      const lift =
        0.003 *
        (s.blacks * dark ** 5 +
          s.shadows * 4 * l * dark ** 3 +
          s.highlights * 4 * l ** 3 * dark +
          s.whites * l ** 5);
      const [h, sat, v] = hsv(c.map((x) => clamp(x + lift)));
      let i = 0;
      while (h >= centers[i + 1]) i++;
      const a = mixer[i],
        next = mixer[(i + 1) % 8];
      const t = (h - centers[i]) / (centers[i + 1] - centers[i]);
      let out = rgb(
        (h + mix(a[0], next[0], t) * 0.6 + s.hue * 5 + 360) % 360,
        clamp(sat * (1 + (s.saturation * scale + mix(a[1], next[1], t)) * 0.01)),
        clamp(v + mix(a[2], next[2], t) * 0.004 * sat),
      );
      if (monochrome) out.fill(lum(out));
      const level = clamp(l - s.balance * 0.003);
      const weights = [level ** exp, 4 * level * (1 - level), (1 - level) ** exp];
      for (let k = 0; k < 3; k++)
        out[k] = clamp(
          out[k] + weights[0] * wheels[0][k] + weights[1] * wheels[1][k] + weights[2] * wheels[2][k],
        );
      return out;
    }
    nikonKernels.set(s, color);
    return color;
  }
  function nikonColor(s, input) {
    return nikonKernel(s)(input[0], input[1], input[2], false);
  }
  function lab(rgb) {
    const [r, g, b] = rgb.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ];
  }
  function fromLab([L, a, b]) {
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3,
      m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3,
      s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
    return [
      4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
    ].map((x) => clamp(x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055));
  }
  function stats(image) {
    const sum = [0, 0, 0],
      square = [0, 0, 0],
      step = 4 * Math.max(1, Math.floor(image.data.length / 4 / 8192));
    let n = 0;
    for (let i = 0; i < image.data.length; i += step) {
      n++;
      lab([image.data[i] / 255, image.data[i + 1] / 255, image.data[i + 2] / 255]).forEach((x, k) => {
        sum[k] += x;
        square[k] += x * x;
      });
    }
    const mean = sum.map((x) => x / n);
    return { mean, sd: square.map((x, k) => Math.sqrt(Math.max(0, x / n - mean[k] ** 2))) };
  }
  const filmCache = new Map();
  async function film(asset) {
    if (!filmCache.has(asset.path)) {
      const res = await fetch(asset.path);
      if (!res.ok) throw Error("无法读取胶片色表");
      if (/\.lut3d\.(gz|bin)$/.test(asset.path)) {
        const cube = await parsePLUT(res.body);
        filmCache.set(asset.path, cube);
        return cube;
      }
      const text = asset.path.endsWith(".cube.bin")
        ? await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).text()
        : await res.text();
      filmCache.set(asset.path, parseCube(text));
    }
    return filmCache.get(asset.path);
  }
  const nikonGrids = new WeakMap();
  function nikonGrid(spec) {
    if (!nikonGrids.has(spec)) {
      const grid = new Float32Array(33 ** 3 * 3),
        color = nikonKernel(spec);
      let offset = 0;
      for (let b = 0; b <= 32; b++)
        for (let g = 0; g <= 32; g++)
          for (let r = 0; r <= 32; r++) {
            grid.set(color(r, g, b, true), offset);
            offset += 3;
          }
      nikonGrids.set(spec, grid);
    }
    return nikonGrids.get(spec);
  }
  async function transform(r, catalog, source, onGrid = false) {
    const filmId = r.film || catalog.styles[r.preset_id]?.film;
    const table =
      r.cube || (filmId && !r.nikon ? await film(catalog.film_luts.find((f) => f.id === filmId)) : null);
    const scale = r.strength / 100,
      gain = 2 ** (r.brightness / 100),
      warm = 2 ** (r.warmth * 0.003);
    const ref = r.reference,
      blend = r.reference_strength / 100;
    const exactFilm =
      table && table.size === 33 && table.low.every((v) => v === 0) && table.high.every((v) => v === 1);
    const grid = onGrid
      ? r.previewGrid || (r.nikon ? nikonGrid(r.nikon) : exactFilm ? table.table : null)
      : null;
    const gains = [warm * gain, gain, gain / warm];
    return (input, offset) => {
      let c = input;
      if (grid) c = [grid[offset], grid[offset + 1], grid[offset + 2]];
      else if (r.nikon) c = nikonColor(r.nikon, c);
      else if (table) c = lookup(table, c);
      else if (r.preset_id === "fresh_jp_portrait") c = c.map((v, i) => v * 0.94 + [0.09, 0.1, 0.08][i]);
      else if (r.preset_id === "commercial_noir") c = c.map((v) => (v - 0.48) * 1.22 + 0.4);
      else if (r.preset_id !== "original") c = c.map((v) => v + 0.08 * v * (1 - v));
      c = c.map((v, i) => clamp(mix(input[i], v, scale) * gains[i]));
      if (r.contrast) c = c.map((v) => clamp((v - 0.5) * (1 + r.contrast / 100) + 0.5));
      if (r.blue || r.rosy) {
        const [h, s, v] = hsv(c),
          weight = h > 160 && h < 275 ? (r.blue || 0) / 100 : 0;
        const skin = (Math.max(0, 1 - Math.abs(h - 25) / 35) * (r.rosy || 0)) / 100;
        c = rgb(
          (h - 5 * skin + 360) % 360,
          clamp(s * (1 + 0.5 * weight + 0.08 * skin)),
          clamp(v - 0.07 * s * weight + 0.07 * s * skin),
        );
      }
      if (ref && blend) {
        const transferred = fromLab(
          lab(c).map(
            (v, i) =>
              (v - source.mean[i]) * clamp(ref.sd[i] / Math.max(0.001, source.sd[i]), 0.25, 4) + ref.mean[i],
          ),
        );
        c = c.map((v, i) => mix(v, transferred[i], blend));
      }
      return c;
    };
  }
  // Compile complex color operations once per edit. The image loop only interpolates.
  async function compile(recipe, catalog, source) {
    if (
      (recipe.previewGrid || recipe.nikon) &&
      recipe.strength === 100 &&
      !recipe.brightness &&
      !recipe.warmth &&
      !recipe.reference &&
      !recipe.blue &&
      !recipe.rosy &&
      !recipe.contrast
    ) {
      const values = recipe.previewGrid || nikonGrid(recipe.nikon),
        table = new Float32Array(values.length);
      for (let i = 0; i < table.length; i++) table[i] = values[i] * 255;
      return table;
    }
    const fn = await transform(recipe, catalog, source, true),
      n = 33,
      table = new Float32Array(n ** 3 * 3);
    let p = 0;
    for (let b = 0; b < n; b++)
      for (let g = 0; g < n; g++)
        for (let r = 0; r < n; r++) {
          const c = fn([r / 32, g / 32, b / 32], p);
          for (let k = 0; k < 3; k++) table[p++] = c[k] * 255;
        }
    return table;
  }
  const base = new Uint16Array(256),
    fraction = new Float32Array(256);
  for (let i = 0; i < 256; i++) {
    const t = (i * 32) / 255;
    base[i] = Math.min(31, Math.floor(t));
    fraction[i] = t - base[i];
  }
  function render(original, table, spatial = 0) {
    const image = new ImageData(new Uint8ClampedArray(original.data), original.width, original.height);
    const d = image.data;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i],
        g = d[i + 1],
        b = d[i + 2],
        x = fraction[r],
        y = fraction[g],
        z = fraction[b];
      let p = 3 * (base[r] + 33 * (base[g] + 33 * base[b]));
      for (let k = 0; k < 3; k++, p++) {
        const low = mix(mix(table[p], table[p + 3], x), mix(table[p + 99], table[p + 102], x), y);
        const high = mix(
          mix(table[p + 3267], table[p + 3270], x),
          mix(table[p + 3366], table[p + 3369], x),
          y,
        );
        d[i + k] = mix(low, high, z);
      }
    }
    if (spatial) {
      const src = new Uint8ClampedArray(d),
        row = image.width * 4;
      for (let y = 1; y < image.height - 1; y++)
        for (let x = 1; x < image.width - 1; x++) {
          const i = y * row + x * 4;
          for (let k = i; k < i + 3; k++)
            d[k] += spatial * (src[k] - (src[k - 4] + src[k + 4] + src[k - row] + src[k + row]) * 0.25);
        }
    }
    return image;
  }
  function sharp(r) {
    const s = r.nikon;
    return s
      ? clamp(((s.sharpening * 0.13 + s.mid_sharpening * 0.1 + s.clarity * 0.13) * r.strength) / 100, -1, 2)
      : 0;
  }
  async function fit0300(r, catalog, source, name) {
    if (
      r.nikon?.version === "0300" &&
      r.strength === 100 &&
      !r.reference &&
      !r.brightness &&
      !r.warmth &&
      !r.contrast &&
      !r.blue &&
      !r.rosy
    )
      return NikonPC.encode0300(r.nikon, name);
    const fn = await transform(r, catalog, source);
    const curve_raw = Array.from({ length: 257 }, (_, i) =>
      Math.round(32767 * clamp(lum(fn(Array(3).fill(i / 256))))),
    );
    const curve_points = Array.from({ length: 17 }, (_, i) => [
      Math.round((i * 255) / 16),
      Math.round((255 * curve_raw[i * 16]) / 32767),
    ]);
    let satError = 0,
      hueError = 0,
      satWeight = 0,
      hueWeight = 0;
    for (let h = 0; h < 360; h += 15)
      for (const v of [0.3, 0.6, 0.9]) {
        const input = rgb(h, 0.65, v),
          [hb, sb] = hsv(input.map((x) => curve_raw[Math.round(x * 256)] / 32767));
        const [ht, st] = hsv(fn(input));
        const w = v * sb;
        hueError += w * (((ht - hb + 540) % 360) - 180);
        hueWeight += w;
        satError += w * sb * (st - sb);
        satWeight += w * sb * sb;
      }
    const spatial = r.nikon || {};
    return NikonPC.encode0300(
      {
        base: r.monochrome && r.strength === 100 && !r.warmth ? 0x0d
          : spatial.version === "0310" ? 1 : spatial.base,
        curve_points,
        curve_raw,
        hue: clamp(hueError / Math.max(0.001, hueWeight) / 5, -3, 3),
        saturation: clamp((3 * satError) / Math.max(0.001, satWeight), -3, 3),
        sharpening: ((spatial.sharpening || 0) * r.strength) / 100,
        clarity: ((spatial.clarity || 0) * r.strength) / 100,
        mid_sharpening: ((spatial.mid_sharpening || 0) * r.strength) / 100,
      },
      name,
    );
  }
  function instruction(text, r) {
    const p = {};
    const add = (key, delta, min = -100) => (p[key] = clamp((r[key] || 0) + delta, min, 100));
    if (/亮一点|亮一些|亮些|提亮画面|明亮|太暗/.test(text) && !/脸.{0,3}亮一点/.test(text))
      add("brightness", 14);
    if (/暗一点|暗一些|太亮|压暗画面/.test(text)) add("brightness", -14);
    if (/通透|质感强|去灰|去雾/.test(text)) add("contrast", 20);
    if (/天空|天更蓝/.test(text)) add("blue", 22);
    if (/红润|气色|肤色|白皙|人脸|脸亮/.test(text)) add("rosy", 20);
    if (/淡一点|淡雅|别太假|太浓|自然一点/.test(text)) add("strength", -18, 0);
    if (/暖|温柔一点/.test(text)) add("warmth", 18);
    if (/冷一点|冷调|冷些|凉一点/.test(text)) add("warmth", -18);
    for (const [re, id] of [
      [/胶片/, "gold_film"],
      [/电影感|青橙/, "cinestill_cinema"],
      [/日系/, "fresh_jp_portrait"],
      [/深邃|商业暗调/, "commercial_noir"],
    ]) {
      if (re.test(text)) Object.assign(p, { preset_id: id, nikon: null, film: null });
    }
    return p;
  }
  let database;
  function db() {
    if (!database)
      database = new Promise((resolve, reject) => {
        const req = indexedDB.open("PicTuneOfflineDB", 1);
        req.onupgradeneeded = () => {
          for (const name of ["recipes", "photos", "originals"])
            req.result.createObjectStore(name, { keyPath: "id" });
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
    return database;
  }
  async function records(store, id) {
    const conn = await db();
    return new Promise((resolve, reject) => {
      const os = conn.transaction(store).objectStore(store);
      const req = id === undefined ? os.getAll() : os.get(id);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  async function put(entries) {
    const conn = await db();
    return new Promise((resolve, reject) => {
      const tx = conn.transaction(Object.keys(entries), "readwrite");
      for (const [name, value] of Object.entries(entries)) tx.objectStore(name).put(value);
      tx.oncomplete = resolve;
      tx.onabort = () => reject(tx.error);
    });
  }
  function canvas(w, h) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  }
  function resized(bitmap, max) {
    const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
    const c = canvas(
      Math.max(1, Math.round(bitmap.width * scale)),
      Math.max(1, Math.round(bitmap.height * scale)),
    );
    c.getContext("2d").drawImage(bitmap, 0, 0, c.width, c.height);
    return c;
  }
  return {
    defaults,
    compile,
    transform,
    render,
    sharp,
    stats,
    fit0300,
    parseCube,
    parsePLUT,
    lookup,
    nikonColor,
    instruction,
    records,
    put,
    canvas,
    resized,
  };
})();
