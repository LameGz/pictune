// Baseline, chunky TIFF strips. Decode one strip at a time and orient once before layout.
function lzw(bytes, size) {
  let pos = 0,
    bits = 9,
    next = 258,
    last,
    written = 0;
  const result = new Uint8Array(size),
    table = Array.from({ length: 256 }, (_, i) => Uint8Array.of(i));
  while (pos + bits <= bytes.length * 8 && written < size) {
    let id = 0;
    for (let k = 0; k < bits; k++, pos++) id = (id << 1) | ((bytes[pos >> 3] >> (7 - (pos & 7))) & 1);
    if (id === 257) break;
    if (id === 256) {
      bits = 9;
      next = 258;
      last = null;
      continue;
    }
    const value = id < next ? table[id] : id === next && last ? Uint8Array.of(...last, last[0]) : null;
    if (!value || value.length + written > size) throw Error("TIFF LZW 数据损坏");
    result.set(value, written);
    written += value.length;
    if (last && next < 4096) {
      const entry = new Uint8Array(last.length + 1);
      entry.set(last);
      entry[last.length] = value[0];
      table[next++] = entry;
      if (bits < 12 && next === (1 << bits) - 1) bits++;
    }
    last = value;
  }
  if (written !== size) throw Error("TIFF LZW 数据截断");
  return result;
}

async function inflateStrip(blob, compression, size) {
  if (compression === 8 || compression === 32946) {
    const stream = blob.stream().pipeThrough(new DecompressionStream("deflate")).getReader();
    const result = new Uint8Array(size);
    let offset = 0;
    try {
      for (;;) {
        const { done, value } = await stream.read();
        if (done) break;
        result.set(value, offset);
        offset += value.length;
      }
    } finally {
      await stream.cancel();
    }
    if (offset !== size) throw Error("TIFF 压缩数据不完整");
    return result;
  }
  const data = new Uint8Array(await blob.arrayBuffer());
  if (compression === 1) return data;
  if (compression === 5) return lzw(data, size);
  if (compression !== 32773) throw Error("暂不支持这种 TIFF 压缩方式");
  const dst = new Uint8Array(size);
  let i = 0,
    j = 0;
  while (i < data.length && j < size) {
    const n = data[i++];
    if (n < 128) {
      dst.set(data.subarray(i, i + n + 1), j);
      i += n + 1;
      j += n + 1;
    } else if (n > 128) {
      dst.fill(data[i++], j, j + 257 - n);
      j += 257 - n;
    }
  }
  if (j !== size) throw Error("TIFF PackBits 数据损坏");
  return dst;
}

export async function tiffBitmap(file) {
  const bytes = new DataView(await file.slice(0, 8).arrayBuffer());
  const le = bytes.getUint16(0) === 0x4949;
  if (bytes.getUint16(2, le) !== 42) throw Error("无效 TIFF");
  const offset = bytes.getUint32(4, le);
  const ifd = new DataView(await file.slice(offset, offset + 2 + 12 * 4096).arrayBuffer());
  const tags = new Map(),
    wanted = new Set([256, 257, 258, 259, 262, 273, 274, 277, 278, 279, 284, 317, 339]);
  for (let i = 0; i < ifd.getUint16(0, le); i++) {
    const at = 2 + 12 * i,
      tag = ifd.getUint16(at, le);
    if (!wanted.has(tag)) continue;
    const type = ifd.getUint16(at + 2, le),
      n = ifd.getUint32(at + 4, le),
      unit = type === 3 ? 2 : 4;
    if (![3, 4].includes(type) || n > 100000) throw Error("TIFF 标签无效");
    let data = ifd,
      start = at + 8;
    if (unit * n > 4) {
      const p = ifd.getUint32(start, le);
      data = new DataView(await file.slice(p, p + unit * n).arrayBuffer());
      start = 0;
    }
    tags.set(
      tag,
      Array.from({ length: n }, (_, k) =>
        unit === 2 ? data.getUint16(start + k * 2, le) : data.getUint32(start + k * 4, le),
      ),
    );
  }
  const value = (key, fallback) => tags.get(key)?.[0] ?? fallback;
  const w = value(256),
    h = value(257),
    rows = value(278, h),
    samples = value(277, 1),
    unit = value(258) / 8;
  const mode = value(262),
    offsets = tags.get(273),
    counts = tags.get(279);
  if (
    !(w > 0 && h > 0 && w * h <= 48000000 && rows > 0) ||
    ![1, 2].includes(unit) ||
    value(284, 1) !== 1 ||
    value(339, 1) !== 1 ||
    ![1, 2].includes(value(317, 1)) ||
    !(mode === 2 ? [3, 4].includes(samples) : [0, 1].includes(mode) && samples <= 2) ||
    offsets?.length !== Math.ceil(h / rows) ||
    counts?.length !== offsets.length
  )
    throw Error("仅支持分条存储的 8/16 位灰度或 RGB TIFF");
  const canvas = document.createElement("canvas"),
    orientation = value(274, 1);
  canvas.width = orientation >= 5 ? h : w;
  canvas.height = orientation >= 5 ? w : h;
  const ctx = canvas.getContext("2d"),
    strip = document.createElement("canvas");
  const matrix = [
    [1, 0, 0, 1, 0, 0],
    [-1, 0, 0, 1, w, 0],
    [-1, 0, 0, -1, w, h],
    [1, 0, 0, -1, 0, h],
    [0, 1, 1, 0, 0, 0],
    [0, 1, -1, 0, h, 0],
    [0, -1, -1, 0, h, w],
    [0, -1, 1, 0, 0, w],
  ];
  ctx.setTransform(...(matrix[orientation - 1] || matrix[0]));
  strip.width = w;
  for (let i = 0; i < offsets.length; i++) {
    const y = i * rows,
      n = Math.min(rows, h - y),
      len = n * w * unit * samples;
    const data = await inflateStrip(file.slice(offsets[i], offsets[i] + counts[i]), value(259, 1), len);
    if (data.length < len) throw Error("TIFF 数据截断");
    const view = new DataView(data.buffer),
      delta = value(317) === 2,
      channels = new Uint16Array(samples);
    strip.height = n;
    const part = strip.getContext("2d"),
      pixels = part.createImageData(w, n);
    for (let p = 0, k = 0; p < w * n; p++) {
      for (let j = 0; j < samples; j++, k += unit) {
        const sample = unit === 2 ? view.getUint16(k, le) : data[k];
        channels[j] = (sample + (delta && p % w ? channels[j] : 0)) & (unit === 1 ? 255 : 65535);
      }
      for (let c = 0; c < 3; c++) {
        const v = channels[mode === 2 ? c : 0] >> (unit === 2 ? 8 : 0);
        pixels.data[p * 4 + c] = mode === 0 ? 255 - v : v;
      }
      pixels.data[p * 4 + 3] = 255;
    }
    part.putImageData(pixels, 0, 0);
    ctx.drawImage(strip, 0, y);
  }
  const result = await createImageBitmap(canvas);
  canvas.width = strip.width = 1;
  return result;
}
