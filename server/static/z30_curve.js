"use strict";
const Z30Curve = (() => {
  const MAX = 32767, SIZE = 614;
  const STEPS = { quick_sharp: 1, sharp: .25, mid_sharp: .25, clarity: .25,
    contrast: .25, brightness: .25, saturation: .25 };
  const KEYS = Object.keys(STEPS);
  const HEADER = [1, 0x49, 0x30, 0, 255, 0, 255, 1, 15, 5];
  const MODES = ["neutral", "channels", "hybrid"];
  const clamp = (x) => Math.max(0, Math.min(1, x));
  const bytes = (input) => input instanceof Uint8Array ? input : new Uint8Array(input);
  const view = (data) => new DataView(data.buffer, data.byteOffset, data.byteLength);
  const mix = (a, b, t) => a + (b - a) * t;
  const luma = ([r, g, b]) => .2126 * r + .7152 * g + .0722 * b;
  const base64 = (data) => btoa(String.fromCharCode(...data));
  const fromBase64 = (data) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));

  function sanitizeName(name, fallback = "PicTune") {
    return name.normalize("NFKD").replace(/\p{M}/gu, "").replace(/[^ -~]/gu, "?")
      .replace(/^ +| +$/g, "").slice(0, 19) || fallback;
  }
  function getName(data) {
    const field = data.subarray(2, 22);
    const end = field.indexOf(0);
    return String.fromCharCode(...(end < 0 ? field : field.subarray(0, end)));
  }
  function setName(data, name) {
    data.fill(0, 2, 22);
    data.set(Array.from(sanitizeName(name), (c) => c.charCodeAt(0)), 2);
  }
  function validatePayload(data) {
    if (data.length !== SIZE || data[0] !== 2 || data[1] !== 0)
      throw Error("需要 02 00 版本的 614 字节曲线配方");
    const name = getName(data);
    if (!name.trim() || name.length > 19 || /[^ -~]/.test(name) ||
        data.subarray(2 + name.length, 22).some(Boolean))
      throw Error("机身名称须为 1–19 个可打印 ASCII 字符，末尾为 NUL");
  }
  function setParams(data, params) {
    KEYS.forEach((key, i) => {
      if (key === "brightness" || key === "contrast" || !(key in params)) return;
      const value = Math.floor(params[key] / STEPS[key] + .5);
      if (!Number.isInteger(value) || value < -128 || value > 127)
        throw Error(key + " 超出参数字节范围");
      data[0x18 + i] = value & 255;
    });
  }
  function encodePayload(name, lut, params = {}, points = null) {
    if (lut.length !== 256 || Array.from(lut).some((v, i) =>
      !Number.isInteger(v) || v < 0 || v > MAX || (i > 0 && v < lut[i - 1])))
      throw Error("需要 256 个单调递增的 15 位曲线码值");
    const data = new Uint8Array(SIZE), dv = view(data);
    data[0] = 2;
    setName(data, name);
    setParams(data, params);
    data.set(HEADER, 0x23);
    const control = points || [51, 102, 153, 204].map((x) => [x, Math.floor(lut[x] * 255 / MAX + .5)]);
    if (control.length !== 4 || control.some((p) => p.length !== 2 ||
      p.some((v) => !Number.isInteger(v) || v < 0 || v > 255)))
      throw Error("需要 4 组有效的 LCD 控制点");
    data.set(control.flat(), 0x2f);
    lut.forEach((v, i) => dv.setUint16(0x66 + 2 * i, v));
    return data;
  }
  function editPayload(input, name, params) {
    const data = bytes(input).slice();
    validatePayload(data);
    setName(data, name);
    setParams(data, params);
    return data;
  }
  function decodePayload(input) {
    const data = bytes(input), dv = view(data);
    validatePayload(data);
    const lut = Array.from({ length: 256 }, (_, i) => dv.getUint16(0x66 + 2 * i));
    return { name: getName(data), family: data[0x2c], lut,
      monotone: lut.every((v, i) => v <= MAX && (!i || v >= lut[i - 1])),
      params: Object.fromEntries(KEYS.map((k, i) => [k, dv.getInt8(0x18 + i) * STEPS[k]])),
      control_points: Array.from({ length: 4 }, (_, i) => [data[0x2f + 2 * i], data[0x30 + 2 * i]]) };
  }
  function decodeSlot(input) {
    const data = bytes(input), length = data.length;
    const status = length >= 2 ? view(data).getUint16(0, true) : null;
    if (!length || length === 36 && status === 0) return { state: "empty", name: "", status, length };
    const name = getName(data).replace(/[^\x00-\x7f]/g, "\ufffd");
    if (length === 36 && status === 1) {
      const raw_params = KEYS.slice(1).map((_, i) => view(data).getInt8(0x1b + i));
      const params = Object.fromEntries(KEYS.slice(1).map((k, i) => [k, raw_params[i] / 4]));
      return { state: "params", name, status, length, raw_params, params };
    }
    if (length === SIZE && status === 2) return { state: "curve", name, status, length };
    return { state: "unknown", name: "", status, length };
  }

  function isotonic(values, weights) {
    const blocks = [];
    values.forEach((value, i) => {
      blocks.push({ start: i, value, weight: weights[i] });
      while (blocks.length > 1 && blocks.at(-2).value > blocks.at(-1).value) {
        const right = blocks.pop(), left = blocks.at(-1);
        left.value = (left.value * left.weight + right.value * right.weight) / (left.weight + right.weight);
        left.weight += right.weight;
      }
    });
    return blocks.flatMap(({ start, value }, i) =>
      Array((blocks[i + 1]?.start ?? values.length) - start).fill(value));
  }
  function spline(x, y, weights) {
    const knots = [], values = [], mass = [];
    x.forEach((k, i) => {
      if (knots.at(-1) === k) {
        const j = knots.length - 1;
        values[j] += y[i] * weights[i];
        mass[j] += weights[i];
      } else {
        knots.push(k);
        values.push(y[i] * weights[i]);
        mass.push(weights[i]);
      }
    });
    const z = isotonic(values.map((v, i) => v / mass[i]), mass);
    const widths = knots.slice(1).map((k, i) => k - knots[i]);
    const slopes = widths.map((w, i) => (z[i + 1] - z[i]) / w);
    const endSlope = (w, next, a, b) => Math.max(0, ((2 * w + next) * a - w * b) / (w + next));
    const first = endSlope(widths[0], widths[1], slopes[0], slopes[1]);
    const last = endSlope(widths.at(-1), widths.at(-2), slopes.at(-1), slopes.at(-2));
    const tangents = [first, ...slopes.slice(1).map((next, i) => {
      if (!slopes[i] || !next) return 0;
      const a = 2 * widths[i + 1] + widths[i], b = widths[i + 1] + 2 * widths[i];
      return (a + b) / (a / slopes[i] + b / next);
    }), last];
    let segment = 0, previous = 0;
    return Array.from({ length: 256 }, (_, i) => {
      const t = i / 255;
      while (segment < widths.length - 1 && t > knots[segment + 1]) segment++;
      const w = widths[segment], u = (t - knots[segment]) / w, v = 1 - u;
      const value = (1 + 2 * u) * v * v * z[segment] + u * v * v * w * tangents[segment]
        + u * u * (3 - 2 * u) * z[segment + 1] - u * u * v * w * tangents[segment + 1];
      previous = Math.max(previous, Math.floor(clamp(value) * MAX + .5));
      return previous;
    });
  }
  function lookup(lut, t) {
    const p = clamp(t) * 255, i = Math.floor(p);
    return mix(lut[i], lut[Math.min(i + 1, 255)], p - i) / MAX;
  }
  function quantile(sorted, q) {
    const p = q * (sorted.length - 1), i = Math.floor(p);
    return mix(sorted[i], sorted[Math.min(i + 1, sorted.length - 1)], p - i);
  }
  function summary(values) {
    return { mean: values.reduce((a, b) => a + b, 0) / values.length,
      p95: quantile(values.sort((a, b) => a - b), .95) };
  }
  function tone(lut) {
    let flatSteps = 0, longestFlat = 0, run = 0, maxStep = 0;
    for (let i = 1; i < lut.length; i++) {
      const jump = lut[i] - lut[i - 1];
      if (!jump) { flatSteps++; run++; } else run = 0;
      longestFlat = Math.max(longestFlat, run);
      maxStep = Math.max(maxStep, jump * 255 / MAX);
    }
    return { black: lut[0] / MAX, mid: lut[128] / MAX, white: lut[255] / MAX,
      flatSteps, longestFlat, maxStep };
  }
  function lab(rgb) {
    const [r, g, b] = rgb.map((v) => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
    const f = (v) => v > (6 / 29) ** 3 ? Math.cbrt(v) : v / (3 * (6 / 29) ** 2) + 4 / 29;
    const x = f((.4124564 * r + .3575761 * g + .1804375 * b) / .95047);
    const y = f(.2126729 * r + .7151522 * g + .0721750 * b);
    const z = f((.0193339 * r + .1191920 * g + .9503041 * b) / 1.08883);
    return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
  }
  function deltaE2000([l1, a1, b1], [l2, a2, b2]) {
    const rad = Math.PI / 180, cos = (a) => Math.cos(a * rad), sin = (a) => Math.sin(a * rad);
    const ratio = (c) => Math.sqrt(c ** 7 / (c ** 7 + 25 ** 7));
    const factor = 1.5 - .5 * ratio((Math.hypot(a1, b1) + Math.hypot(a2, b2)) / 2);
    a1 *= factor;
    a2 *= factor;
    const c1 = Math.hypot(a1, b1), c2 = Math.hypot(a2, b2);
    const h1 = (Math.atan2(b1, a1) / rad + 360) % 360, h2 = (Math.atan2(b2, a2) / rad + 360) % 360;
    const d = h2 - h1, split = Math.abs(d) > 180, sum = h1 + h2;
    const dh = c1 * c2 ? (split ? d - Math.sign(d) * 360 : d) : 0;
    const h = c1 * c2 ? (sum + (split ? (sum < 360 ? 360 : -360) : 0)) / 2 : sum;
    const c = (c1 + c2) / 2, dl = ((l1 + l2) / 2 - 50) ** 2;
    const t = 1 - .17 * cos(h - 30) + .24 * cos(2 * h) + .32 * cos(3 * h + 6) - .20 * cos(4 * h - 63);
    const L = (l2 - l1) / (1 + .015 * dl / Math.sqrt(20 + dl));
    const C = (c2 - c1) / (1 + .045 * c);
    const H = (2 * Math.sqrt(c1 * c2) * sin(dh / 2)) / (1 + .015 * c * t);
    const rt = -2 * ratio(c) * sin(60 * Math.exp(-(((h - 275) / 25) ** 2)));
    return Math.sqrt(Math.max(0, L * L + C * C + H * H + rt * C * H));
  }
  function fitFilter(transform, mode = "auto") {
    if (mode !== "auto" && !MODES.includes(mode)) throw Error("未知拟合模式");
    const n = 9, axis = Array.from({ length: n }, (_, i) => i / (n - 1));
    const samples = [], neutral = new Array(n), channels = Array(n).fill(0);
    for (let r = 0; r < n; r++) for (let g = 0; g < n; g++) for (let b = 0; b < n; b++) {
      const rgb = [axis[r], axis[g], axis[b]], target = transform(rgb).map(clamp);
      samples.push({ rgb, target, targetLab: lab(target) });
      if (r === g && g === b) neutral[r] = luma(target);
      [r, g, b].forEach((k, c) => { channels[k] += target[c] / (3 * n * n); });
    }
    const candidates = MODES.map((key, i) => {
      const y = [neutral, channels, neutral.map((v, j) => .6 * v + .4 * channels[j])][i];
      const lut = spline(axis, y, [3, 1, 1, 1, 1, 1, 1, 1, 3]);
      const l = [], rgbError = [], labError = [], de = [];
      for (const { rgb, target, targetLab } of samples) {
        const fit = rgb.map((v) => lookup(lut, v)), fitLab = lab(fit);
        l.push(Math.abs(luma(target) - luma(fit)) * 255);
        rgbError.push(Math.hypot(...fit.map((v, c) => v - target[c])) * 255 / Math.sqrt(3));
        labError.push(Math.hypot(...fitLab.map((v, c) => v - targetLab[c])));
        de.push(deltaE2000(fitLab, targetLab));
      }
      const metrics = { samples: samples.length, luma: summary(l), rgb: summary(rgbError),
        lab: summary(labError), deltaE2000: summary(de) };
      const stats = tone(lut);
      const score = metrics.deltaE2000.mean + .12 * metrics.luma.mean + .025 * metrics.luma.p95
        + .02 * stats.longestFlat + .04 * Math.max(0, stats.maxStep - 3);
      return { mode: key, lut, metrics, tone: stats, score };
    });
    const chosen = mode === "auto" ? candidates.reduce((a, b) => a.score <= b.score ? a : b)
      : candidates[MODES.indexOf(mode)];
    return { ...chosen, candidates: Object.fromEntries(candidates.map((c) => [c.mode, c.score])),
      warning: "1D 曲线只近似影调。分色相、分离色调和局部处理保留在手机端。" };
  }
  function fitPhoto(pixels, canonical) {
    const data = pixels.data, values = [];
    let black = 0, white = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      const l = (.2126 * data[i] + .7152 * data[i + 1] + .0722 * data[i + 2]) / 255;
      values.push(l);
      black += Number(l <= .003);
      white += Number(l >= .997);
    }
    if (!values.length) throw Error("参考图没有可用像素");
    values.sort((a, b) => a - b);
    const x = [0], y = [values[0]];
    for (let i = 0; i <= 64; i++) {
      x.push(quantile(canonical, i / 64));
      y.push(quantile(values, i / 64));
    }
    x.push(1);
    y.push(values.at(-1));
    const lut = spline(x, y, x.map(() => 1));
    const error = x.map((v, i) => Math.abs(lookup(lut, v) - y[i]) * 255);
    return { mode: "photo", lut, tone: tone(lut),
      metrics: { samples: values.length, luma: summary(error),
        clipLow: black / values.length, clipHigh: white / values.length },
      warning: "从参考图的亮度分位数推定影调。结果受场景和曝光影响。" };
  }

  const sof = new Set([0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf]);
  function jpegEnd(data, pos) {
    let frame = false, scan = false;
    while (pos + 1 < data.length && data[pos] === 255) {
      while (data[pos] === 255) pos++;
      const marker = data[pos++];
      if (marker === 0xd9) return frame && scan ? pos : -1;
      if (!marker || marker === 0xd8 || marker >= 0xd0 && marker <= 0xd7 || pos + 2 > data.length) break;
      const size = (data[pos] << 8) | data[pos + 1];
      if (size < 2 || pos + size > data.length) break;
      if (sof.has(marker)) frame = size >= 8 && !!(data[pos + 3] || data[pos + 4])
        && !!(data[pos + 5] || data[pos + 6]);
      pos += size;
      if (marker === 0xda && frame && size >= 6) {
        scan = true;
        while ((pos = data.indexOf(255, pos)) >= 0) {
          const first = pos;
          while (data[pos] === 255) pos++;
          const code = data[pos];
          if (code !== 0 && !(code >= 0xd0 && code <= 0xd7)) {
            pos = first;
            break;
          }
          pos++;
        }
        if (pos < 0) break;
      }
    }
    return -1;
  }
  function extractEmbeddedJpegFromRaw(input) {
    const data = bytes(input);
    let start = 0, end = 0;
    for (let i = data.indexOf(255); i >= 0; i = data.indexOf(255, i + 1)) {
      if (data[i + 1] !== 0xd8 || data[i + 2] !== 255) continue;
      const stop = jpegEnd(data, i + 2);
      if (stop - i > end - start) { start = i; end = stop; }
    }
    return end ? data.slice(start, end) : null;
  }

  function color(spec, rgb) {
    const out = rgb.map((v) => lookup(spec.lut, v)), y = luma(out);
    return out.map((v) => clamp(y + (v - y) * Math.max(0, 1 + (spec.params.saturation || 0) / 10)));
  }
  function render(pixels, spec, strength, brightness, warmth) {
    const { width, height, data } = pixels, result = new ImageData(width, height);
    const [r, g, b] = [brightness / 100 + warmth * .003, brightness / 100, brightness / 100 - warmth * .003]
      .map((v) => 2 ** v);
    const saturation = Math.max(0, 1 + (spec.params.saturation || 0) / 10);
    const table = spec.lut.map((v) => v * 255 / MAX);
    const out = result.data;
    for (let i = 0; i < data.length; i += 4) {
      const cr = table[data[i]], cg = table[data[i + 1]], cb = table[data[i + 2]];
      const y = .2126 * cr + .7152 * cg + .0722 * cb;
      out[i] = mix(data[i], y + (cr - y) * saturation, strength) * r;
      out[i + 1] = mix(data[i + 1], y + (cg - y) * saturation, strength) * g;
      out[i + 2] = mix(data[i + 2], y + (cb - y) * saturation, strength) * b;
      out[i + 3] = data[i + 3];
    }
    const detail = strength * (.07 * (spec.params.clarity || 0) + .025 * (spec.params.sharp || 0)
      + .018 * (spec.params.mid_sharp || 0) + .02 * (spec.params.quick_sharp || 0));
    if (!detail || width < 3 || height < 3) return result;
    const row = width * 4, source = out.slice();
    for (let y = 1; y < height - 1; y++) for (let x = 1; x < width - 1; x++) {
      const i = y * row + 4 * x;
      for (let c = i; c < i + 3; c++)
        out[c] = source[c] + detail * (source[c] - (source[c - 4] + source[c + 4] +
          source[c - row] + source[c + row]) / 4);
    }
    return result;
  }
  return { sanitizeName, encodePayload, decodePayload, editPayload, decodeSlot, base64, fromBase64,
    fitFilter, fitPhoto, extractEmbeddedJpegFromRaw, color, render };
})();
if (typeof module !== "undefined") module.exports = Z30Curve;
