import { filmPlan, filmEdge, dateBack } from "./film.js";
import { inSpread, paintPage, paintSpread, spreadPlan } from "./spread.js";
import { editions, editionPlan, editionTitle, onPrint, printEdge, stationery } from "./looks.js";

export const templates = {
  ...Object.fromEntries(Object.entries(editions).map(([key, e]) => [key, [e.name, e.max, e.ratio]])),
  grid9: ["九宫格", 9, "1:1"],
  numbered: ["编号九宫格", 9, "3:4"],
  grid4: ["四宫格", 4, "1:1"],
  grid6: ["六宫格", 6, "3:4"],
  triptych: ["电影三联", 3, "3:4"],
  vertical: ["竖拼长图", Infinity, "auto"],
  horizontal: ["横拼长图", Infinity, "auto"],
  pairH: ["左右对比", 2, "4:5"],
  pairV: ["上下对比", 2, "3:4"],
  slice9: ["九宫格切图", 1, "1:1", 3, 3],
  slice3: ["三联横切", 1, "auto", 3, 1],
  slice4: ["四宫格切图", 1, "1:1", 2, 2],
};

export const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
export const pad = (n) => String(n).padStart(2, "0");
const rect = (x, y, w, h) => ({ x, y, w, h });
const ratio = (key, fallback) => {
  const [w, h] = key.split(":").map(Number);
  return w / h || fallback;
};
const ink = (color) => {
  const [r, g, b] = color
    .slice(1)
    .match(/../g)
    .map((t) => parseInt(t, 16));
  return r * 0.299 + g * 0.587 + b * 0.114 < 154 ? "#faf8f1" : "#171513";
};

export function templateStyle(key) {
  const numbered = key === "numbered",
    triptych = key === "triptych";
  return {
    template: key,
    aspect: templates[key][2],
    padding: numbered ? 3 : triptych ? 4 : 1,
    gap: numbered || triptych ? 1 : 0.5,
    radius: 0,
    bg: "#ffffff",
    numbers: numbered,
    heading: numbered,
    title: "",
    labels: key.startsWith("pair"),
    before: "Before",
    after: "After",
    ...(editions[key] && {
      padding: editions[key].padding,
      gap: editions[key].gap,
      bg: editions[key].bg,
      heading: true,
      numbers: true,
    }),
  };
}

export function cameraName(camera) {
  const suffix = { black: "黑", silver: "银", green: "绿" }[camera.finish];
  return camera.brand + " " + camera.model + (suffix ? " · " + suffix : "");
}

export function metadata(item, settings) {
  const m = item.meta,
    model = m.model || "",
    make = m.make || "";
  return {
    model: model.toUpperCase().startsWith(make.toUpperCase()) ? model : (make + " " + model).trim(),
    lens: m.lensModel || "",
    date: (m.dateTimeOriginal || "").replace(/^(\d{4}):(\d\d):/, "$1.$2."),
    params: ExifFrame.exposure({
      ...m,
      focalLength: (settings.equivalent && m.focalLength35mm) || m.focalLength,
    }),
    ...item.edits,
    signature: settings.signature,
  };
}

function gridPlan(w, items, s, tile) {
  const key = s.template,
    n = items.length,
    [, , , nx, ny] = templates[key];
  if (nx) {
    const a = ratio(s.aspect, ny === 1 ? clamp(items[0].aspect, 1.15, 3) : 1);
    // Each independent JPG uses the same crop. Never cut a downscaled preview into pieces.
    const h = Math.round(tile == null ? w / a : (w * nx) / ny / a);
    return { w, h, nx, ny, tile, cells: [{ ...rect(0, 0, w, h), crop: "pan", radius: s.radius / 100 }] };
  }
  const cells = [],
    outer = (w * s.padding) / 100,
    gap = (w * s.gap) / 100;
  if (editions[key]) return editionPlan(w, Math.round(w / ratio(s.aspect, ratio(templates[key][2], 1))), n, s);
  if (key === "horizontal") {
    const row = w / (items.reduce((sum, i) => sum + i.aspect, 0) + (s.padding * 2 + s.gap * (n - 1)) / 100);
    const pad = (row * s.padding) / 100;
    let x = pad;
    for (const item of items) {
      cells.push(rect(x, pad, row * item.aspect, row));
      x += row * (item.aspect + s.gap / 100);
    }
    return { w, h: Math.round(row + pad * 2), cells, long: true };
  }
  if (key === "vertical") {
    let y = outer;
    for (const item of items) {
      const width = w - outer * 2,
        height = width / item.aspect;
      cells.push(rect(outer, y, width, height));
      y += height + gap;
    }
    return { w, h: Math.round(y - gap + outer), cells, long: true };
  }
  const cols = ["triptych", "pairV"].includes(key) || n === 1 ? 1 : n > 4 && key !== "grid6" ? 3 : 2;
  const rows = Math.ceil(n / cols),
    h = Math.round(w / ratio(s.aspect, key === "triptych" ? 0.75 : cols / rows));
  const header = s.heading && s.title.trim() ? w * 0.085 : 0;
  const numbers = s.numbers && !key.startsWith("pair"),
    foot = numbers ? w * 0.036 : 0;
  const rowGap = gap + (numbers ? w * 0.012 : 0);
  const cw = (w - outer * 2 - gap * (cols - 1)) / cols;
  const ch = (h - outer * 2 - header - foot * rows - rowGap * (rows - 1)) / rows;
  if (ch < 1) throw Error("画幅不足，请减小留白或间距");
  for (let i = 0; i < n; i++) {
    const row = Math.floor(i / cols),
      inRow = Math.min(cols, n - row * cols);
    const width = inRow === cols ? cw : (w - outer * 2 - gap * (inRow - 1)) / inRow;
    cells.push({
      ...rect(outer + (i % cols) * (width + gap), outer + header + row * (ch + foot + rowGap), width, ch),
      crop: "pan",
      number: numbers ? pad(i + 1) : "",
      label: s.labels && key.startsWith("pair") ? (i ? s.after || "After" : s.before || "Before") : "",
    });
  }
  return { w, h, cells, header: header ? outer + header * 0.4 : 0, foot };
}

export function layout(w, items, state, tile = null) {
  if (inSpread(state)) return spreadPlan(w, items, state.spread, tile);
  const item = items[0],
    a = item.aspect;
  if (state.mode === "collage") return gridPlan(w, items, state.grid, tile);
  if (state.mode === "camera") {
    const side = a < 0.99,
      width = side ? w / 2 : w,
      height = Math.round(width / a);
    const left = side && state.body.swap;
    return {
      w,
      h: side ? height : 2 * height,
      side,
      body: rect(side && !left ? width : 0, 0, width, height),
      cells: [rect(left ? width : 0, side ? 0 : height, width, height)],
    };
  }
  const s = state.mark,
    values = metadata(item, s);
  if (s.layout === "film") return filmPlan(w, a, state.film, values);
  const split = s.layout === "split";
  const field = (k) => (s.visible.includes(k) ? values[k]?.trim() : "");
  const left = [field("model"), [field("date"), field("signature")].filter(Boolean).join(" · ")].filter(
    Boolean,
  );
  const right = [field("params"), field("lens")].filter(Boolean);
  const lines = split
    ? Array.from(
        { length: 2 * Math.max(left.length, right.length) },
        (_, i) => (i % 2 ? right : left)[Math.floor(i / 2)] || "",
      )
    : s.order.map(field).filter(Boolean);
  const original = a * (a >= 1 ? 0.94 : 0.96),
    landscape = a < 1 ? clamp(1 / a, 1.25, 1.78) : a * 0.95;
  const h = Math.round(w / ratio(s.aspect, s.aspect === "wide" ? landscape : original));
  const font = (h * 0.028 * s.scale) / 100,
    count = split ? Math.ceil(lines.length / 2) : lines.length;
  const lineHeight = font * 1.24,
    block = count * lineHeight;
  const top = Math.max(h * 0.042, Math.min(w, h) * s.shadow * 0.0065),
    gap = lines.length ? Math.max(0.024 * h, top * 0.55) : 0;
  const pw = Math.min((w * s.width) / 100, (h - top - block - gap - (lines.length ? 0.032 * h : top)) * a),
    ph = pw / a;
  const y = (h - ph - block - gap) / 2;
  return {
    w,
    h,
    lines,
    font,
    lineHeight,
    split,
    textY: y + ph + gap + lineHeight * 0.5,
    cells: [rect((w - pw) / 2, y, pw, ph)],
    values,
  };
}

function rounded(ctx, r, radius) {
  ctx.beginPath();
  if (r.arch) {
    const top = Math.min(r.w / 2, r.h * 0.65);
    ctx.ellipse(r.x + r.w / 2, r.y + top, r.w / 2, top, 0, Math.PI, 2 * Math.PI);
    ctx.lineTo(r.x + r.w, r.y + r.h);
    ctx.lineTo(r.x, r.y + r.h);
    ctx.closePath();
  } else if (radius && ctx.roundRect) ctx.roundRect(r.x, r.y, r.w, r.h, radius);
  else ctx.rect(r.x, r.y, r.w, r.h);
}

export function cover(ctx, image, r, pan = [0.5, 0.5], slice) {
  const iw = image.videoWidth || image.naturalWidth || image.width,
    ih = image.videoHeight || image.naturalHeight || image.height;
  const nx = slice?.nx || 1,
    ny = slice?.ny || 1,
    index = slice?.tile || 0;
  const scale = Math.max((r.w * nx) / iw, (r.h * ny) / ih) * (r.focus || 1);
  const sw = r.w / scale,
    sh = r.h / scale;
  ctx.drawImage(
    image,
    (iw - sw * nx) * pan[0] + (index % nx) * sw,
    (ih - sh * ny) * pan[1] + Math.floor(index / nx) * sh,
    sw,
    sh,
    r.x,
    r.y,
    r.w,
    r.h,
  );
}

function backdrop(ctx, r, image, s, custom) {
  ctx.save();
  rounded(ctx, r, 0);
  ctx.clip();
  ctx.fillStyle = s.bg;
  ctx.fillRect(r.x, r.y, r.w, r.h);
  if (s.background === "blur") {
    const blur = Math.max(0.5, Math.min(r.w, r.h) * s.blur * 0.0006);
    ctx.filter = "blur(" + blur + "px)";
    cover(ctx, image, rect(r.x - blur * 3, r.y - blur * 3, r.w + blur * 6, r.h + blur * 6));
    ctx.filter = "none";
    ctx.fillStyle = "#0004";
    ctx.fillRect(r.x, r.y, r.w, r.h);
  } else if (s.background === "image" && custom) cover(ctx, custom, r);
  ctx.restore();
}

function text(ctx, value, x, y, size, width, color, align = "center", font = "600", family = "sans-serif") {
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = "middle";
  ctx.font = font + " " + size + "px " + family;
  ctx.fillText(value, x, y, width);
}

function camera(ctx, plan, image, s, { camera, art, custom }) {
  const r = plan.body,
    a = camera.aspect;
  backdrop(ctx, r, image, s, custom);
  const rotation = plan.side ? Number(s.rotation) : 0,
    span = r.w * (plan.side ? 1.32 : 1);
  const reserve = s.showTitle ? span * (s.subtitle.trim() ? 0.079 : 0.056) : 0;
  const scale = s.scale / 100,
    maxH = r.h - span * 0.052 - reserve;
  const w = rotation
    ? Math.min(r.h * scale * 1.08, maxH, r.w * 0.88 * a)
    : Math.min(r.w * scale * (plan.side ? 1.22 : 1), r.w * 0.88, maxH * a);
  const h = w / a,
    height = rotation ? w : h;
  const x = r.x + r.w / 2,
    y = r.y + (r.h - reserve) / 2;
  ctx.save();
  rounded(ctx, r, 0);
  ctx.clip();
  ctx.translate(x, y);
  ctx.rotate((rotation * Math.PI) / 180);
  ctx.save();
  ctx.shadowColor = "#0005";
  ctx.shadowOffsetY = span * 0.009;
  ctx.shadowBlur = span * 0.015;
  ctx.drawImage(art, -w / 2, -h / 2, w, h);
  ctx.restore();
  if (camera.screen) {
    const [sx, sy, sw, sh] = camera.screen;
    const inset = Math.min(w * sw, h * sh) * camera.inset;
    ctx.translate((sx + sw / 2 - 0.5) * w, (sy + sh / 2 - 0.5) * h);
    ctx.rotate((-rotation * Math.PI) / 180);
    const tw = (rotation ? h * sh : w * sw) - 2 * inset,
      th = (rotation ? w * sw : h * sh) - 2 * inset;
    const screen = rect(-tw / 2, -th / 2, tw, th);
    rounded(ctx, screen, Math.min(tw, th) * 0.017);
    ctx.clip();
    ctx.fillStyle = "#070808";
    ctx.fill();
    if (s.fit === "fill") cover(ctx, image, screen);
    else {
      const f = Math.min(tw / image.width, th / image.height);
      ctx.drawImage(image, (-image.width * f) / 2, (-image.height * f) / 2, image.width * f, image.height * f);
    }
    if (s.glare) {
      const g = ctx.createLinearGradient(-tw / 2, -th / 2, tw / 3, th / 2);
      g.addColorStop(0, "#fff7");
      g.addColorStop(0.47, "#fff1");
      g.addColorStop(0.48, "#fff0");
      ctx.fillStyle = g;
      ctx.fillRect(-tw / 2, -th / 2, tw, th);
    }
  }
  ctx.restore();
  if (s.showTitle) {
    const titleY = y + height / 2 + span * 0.035;
    const color = s.background === "solid" ? ink(s.bg) : "#fff";
    ctx.save();
    if (s.background !== "solid") {
      ctx.shadowBlur = span * 0.008;
      ctx.shadowColor = "#000";
    }
    text(ctx, s.title.trim() || camera.brand + " " + camera.model, x, titleY, 0.0335 * span, r.w * 0.94, color);
    text(
      ctx,
      s.subtitle.toUpperCase(),
      x,
      titleY + 0.031 * span,
      0.013 * span,
      r.w * 0.95,
      color,
      "center",
      "500",
    );
    ctx.restore();
  }
}

function markText(ctx, p, s) {
  const color = s.auto ? (s.background === "solid" ? ink(s.bg) : "#fbfaf6") : s.color;
  const r = p.cells[0],
    family = s.font === "system" ? "system-ui" : s.font + ", system-ui";
  const style = (s.italic ? "italic " : "") + (s.bold ? "700" : "400");
  p.lines.forEach((line, i) => {
    const row = p.split ? Math.floor(i / 2) : i;
    const align = p.split ? (i % 2 ? "right" : "left") : "center";
    const x = p.split ? r.x + (i % 2 ? r.w : 0) : p.w / 2;
    text(
      ctx,
      line,
      x,
      p.textY + p.lineHeight * row,
      p.font * (row ? 0.72 : 1),
      p.split ? r.w * 0.48 : p.w * 0.94,
      color,
      align,
      style,
      family,
    );
  });
}

function gridLabels(ctx, p, s, preview) {
  const color = ink(s.bg);
  if (p.edition) return editionTitle(ctx, p, s, color);
  if (p.header) text(ctx, s.title, p.w / 2, p.header, 0.04 * p.w, 0.88 * p.w, color);
  for (const r of p.cells) {
    if (r.number)
      text(
        ctx,
        r.number,
        r.x + r.w / 2,
        r.y + r.h + p.foot * 0.59,
        p.w * 0.019,
        r.w,
        color,
        "center",
        "500",
        "monospace",
      );
    if (r.label) {
      const u = Math.min(r.w, r.h) * 0.065;
      ctx.font = "600 " + u + "px sans-serif";
      const bw = Math.min(ctx.measureText(r.label).width + u * 1.4, r.w - u);
      ctx.fillStyle = "#000a";
      rounded(ctx, rect(r.x + u * 0.5, r.y + u * 0.5, bw, u * 1.8), u * 0.4);
      ctx.fill();
      text(ctx, r.label, r.x + u * 0.5 + bw / 2, r.y + u * 1.4, u, bw - u, "#fff");
    }
  }
  if (!preview || !p.nx) return;
  const cw = p.w / p.nx,
    ch = p.h / p.ny;
  for (let i = 0; i < p.nx * p.ny; i++) {
    const x = (i % p.nx) * cw,
      y = Math.floor(i / p.nx) * ch,
      size = Math.min(cw, ch) * 0.1;
    ctx.strokeStyle = "#0008";
    ctx.lineWidth = 3;
    ctx.strokeRect(x, y, cw, ch);
    ctx.strokeStyle = "#fffd";
    ctx.lineWidth = 1;
    ctx.strokeRect(x, y, cw, ch);
    ctx.fillStyle = "#050706ad";
    ctx.fillRect(x, y, size * 2, size * 1.5);
    text(ctx, pad(i + 1), x + size, y + size * 0.76, size, size * 1.8, "white", "center", "500", "monospace");
  }
}

// All output paths use the same plan, including moving frames and independent tile exports.
export function paint(canvas, p, items, images, s, assets, preview = false) {
  if (p.w * p.h > 64000000 || Math.max(p.w, p.h) > 32760 || Math.min(p.w, p.h) < 1)
    throw Error("画布超出设备上限，请减小导出宽度或分组拼接");
  if (canvas.width !== p.w) canvas.width = p.w;
  if (canvas.height !== p.h) canvas.height = p.h;
  const ctx = canvas.getContext("2d", { alpha: false });
  if (!ctx) throw Error("无法分配画布，请减小尺寸");
  ctx.imageSmoothingQuality = "high";
  const grid = s.mode === "collage",
    gridStyle = p.views ? s.spread : s.grid,
    mark = s.mode === "watermark";
  if (grid) {
    ctx.fillStyle = gridStyle.bg;
    ctx.fillRect(0, 0, p.w, p.h);
    if (p.edition === "print") stationery(ctx, p.w, p.h, p.u);
  } else if (!mark) camera(ctx, p, images[0], s.body, assets);
  else if (p.film) filmEdge(ctx, p, s.film, assets.stock, assets.index);
  else backdrop(ctx, rect(0, 0, p.w, p.h), images[0], s.mark);
  const draw = (r, i, image = images[i]) => {
    const corner = grid ? gridStyle.radius : mark ? s.mark.radius : 0;
    const radius = p.film ? p.mm * 0.4 : (Math.min(r.w, r.h) * corner) / 100;
    ctx.save();
    if (r.frame) {
      onPrint(ctx, r);
      printEdge(ctx, r, i, ink(gridStyle.bg), !!p.views || gridStyle.numbers);
    }
    rounded(ctx, r, radius);
    if (mark && !p.film && s.mark.shadow) {
      ctx.save();
      ctx.shadowBlur = (Math.min(p.w, p.h) * s.mark.shadow) / 100;
      ctx.shadowColor = "#0009";
      ctx.shadowOffsetY = p.h * 0.008;
      ctx.fillStyle = "#111";
      ctx.fill();
      ctx.restore();
    }
    ctx.clip();
    if (r.crop) cover(ctx, image, r, items[i][r.crop], p.tile == null || p.views ? null : p);
    else ctx.drawImage(image, r.x, r.y, r.w, r.h);
    ctx.restore();
  };
  if (p.views && typeof images === "function") return paintPage(ctx, p, draw, images);
  if (p.views) return paintSpread(ctx, p, draw, preview, assets.active);
  p.cells.forEach((r, i) => draw(r, i));
  if (grid) gridLabels(ctx, p, s.grid, preview);
  else if (mark) {
    if (!p.film) markText(ctx, p, s.mark);
    dateBack(ctx, p, s.date, s.film, assets.stock);
  }
}
