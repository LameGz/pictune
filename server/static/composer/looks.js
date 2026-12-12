// Geometry is shared by thumbnails, the editor and full-size exports.
export const editions = {
  journal: { name: "漫游画报", max: 5, ratio: "4:5", bg: "#f7f4e9", padding: 4, gap: 1.1, title: "Wander" },
  print: { name: "纸上来信", max: 6, ratio: "4:5", bg: "#cbd0bd", padding: 6, gap: 2.5, title: "Dear days" },
  cine: { name: "宽银幕", max: 4, ratio: "3:4", bg: "#131416", padding: 0, gap: 0.7, title: "Slow Motion" },
  arch: { name: "落日拱廊", max: 4, ratio: "4:5", bg: "#a43823", padding: 5, gap: 2, title: "Soleil" },
  proof: {
    name: "银盐印样",
    max: 9,
    ratio: "1:1",
    bg: "#171718",
    padding: 3,
    gap: 1.2,
    title: "CONTACT SHEET",
  },
  gallery: { name: "留白展签", max: 6, ratio: "1:1", bg: "#fcfbf8", padding: 7, gap: 2, title: "Still Life" },
};

export const bindings = {
  clean: { name: "原片无边", bg: "#faf8f3", gap: 0, radius: 0 },
  album: { name: "月白画册", bg: "#f6f2e8", gap: 1.8, radius: 0 },
  negative: { name: "暗房胶卷", bg: "#151517", gap: 1.2, radius: 1 },
  instant: { name: "手帐相纸", bg: "#c1c9bb", gap: 3.5, radius: 0 },
};

export const mounts = {
  ivory: { name: "象牙白", bg: "#faf8f0", width: 88, shadow: 0, radius: 0, layout: "split", scale: 90 },
  slate: { name: "午夜蓝", bg: "#19242e", width: 80, shadow: 4, radius: 0, layout: "center", scale: 95 },
  mist: { name: "柔焦", background: "blur", width: 84, shadow: 7, radius: 4, layout: "center", scale: 100 },
  rose: { name: "赤陶", bg: "#903f30", width: 92, shadow: 0, radius: 0, layout: "split", scale: 90 },
};

export const studios = {
  paper: { name: "影棚白", bg: "#ffffff", scale: 50, background: "solid", glare: false },
  noir: { name: "石墨黑", bg: "#222328", scale: 66, background: "solid", glare: true },
  sand: { name: "燕麦色", bg: "#e2d6be", scale: 58, background: "solid", glare: false },
  glass: { name: "环境光", background: "blur", blur: 74, scale: 62, glare: true },
};

export function preset(group, id) {
  const camera = group === "body";
  const { name, ...changes } = (camera ? studios : mounts)[id];
  return camera
    ? changes
    : { background: "solid", aspect: "original", bold: false, italic: false, auto: true, ...changes };
}

const number = (n) => String(n).padStart(2, "0");
const box = (x, y, w, h) => ({ x, y, w, h, crop: "pan" });
const inset = (r, x, y, b = y) => ({ ...r, x: r.x + x, y: r.y + y, w: r.w - x * 2, h: r.h - y - b });

// Leave the untrimmed bounds on the cell so page culling includes the whole
// print. No part of a border is tied to the edge of an output page.
export function mounted(r, kind, unit) {
  if (!kind || kind === "clean") return r;
  const u = Math.min(unit, r.w * 2.1, r.h * 2.6);
  const image =
    kind === "negative"
      ? inset(r, 0, u * 0.061)
      : kind === "album"
        ? inset(r, u * 0.009, u * 0.015, u * 0.065)
        : inset(r, u * 0.029, u * 0.029, u * 0.093);
  // Anchor the caption to the next fragment if it would straddle a cut.
  const spread = r.crop === "spreadPan";
  const next = Math.floor(image.x / unit + 1) * unit,
    end = image.x + image.w;
  const last = Math.floor(end / unit) * unit;
  const left = spread && next - image.x < 0.116 * u ? next + 0.005 * u : image.x;
  const right = spread && end > last && end - last < 0.086 * u ? last - 0.005 * u : end;
  return { ...image, frame: { ...r, kind, u, left, right } };
}

function rows(r, count, cols, gap) {
  const nrows = Math.ceil(count / cols);
  const height = (r.h - (nrows - 1) * gap) / nrows;
  return Array.from({ length: count }, (_, i) => {
    const row = Math.floor(i / cols);
    const n = Math.min(cols, count - row * cols);
    const width = (r.w - (n - 1) * gap) / n;
    return box(r.x + (i % cols) * (width + gap), r.y + row * (height + gap), width, height);
  });
}

export function editionPlan(w, h, n, s) {
  const key = s.template,
    u = Math.min(w, h),
    edge = (u * s.padding) / 100,
    gap = (u * s.gap) / 100;
  const title = s.heading && (s.title.trim() || editions[key].title);
  const band = title
    ? u * { journal: 0.16, print: 0.138, cine: 0.12, arch: 0.155, proof: 0.073, gallery: 0.12 }[key]
    : 0;
  const top = key === "journal" || key === "proof";
  const page = box(edge, edge + (top ? band : 0), w - 2 * edge, h - 2 * edge - band);
  const { x, y, w: width, h: height } = page;
  let cells;
  if (key === "journal" && n > 1) {
    const hero = (height - gap) * (n === 2 ? 0.56 : 0.645);
    cells = [
      box(x, y, width, hero),
      ...rows(box(x, y + hero + gap, width, height - hero - gap), n - 1, n - 1, gap),
    ];
  } else if (["arch", "gallery"].includes(key) && n > 1) {
    const hero = (width - gap) * (key === "arch" ? 0.603 : 0.556);
    const offset = key === "gallery" && n <= 4 ? 0.085 * height : 0;
    cells = [
      box(x, y, hero, height),
      ...rows(
        box(x + hero + gap, y + offset, width - hero - gap, height - 2 * offset),
        n - 1,
        n > 4 ? 2 : 1,
        gap,
      ),
    ];
  } else {
    const cols = key === "cine" || n === 1 ? 1 : key === "proof" && n >= 5 ? 3 : n > 4 && w >= h ? 3 : 2;
    cells = rows(page, n, cols, gap);
  }
  if (key === "arch") cells[0].arch = true;
  if (key === "proof") cells = cells.map((r) => mounted(r, "negative", u * 0.61));
  if (key === "print")
    cells = cells.map((r, i) => {
      const angle = [-0.069, 0.048, 0.044, -0.052, -0.036, 0.063][i];
      // Fit even very tall, narrow cards inside their allocated space.
      const margin = Math.max(0, Math.max(r.w, r.h) * Math.abs(angle) * 0.52 - gap * 0.24);
      const a = inset(r, Math.min(margin, r.w * 0.11), Math.min(margin, r.h * 0.11));
      return { ...mounted(a, "instant", u * 0.72), angle };
    });
  return { w, h, cells, edition: key, page, band, edge, title, u };
}

export function onPrint(ctx, r) {
  if (!r.angle) return;
  const { x, y, w, h } = r.frame;
  ctx.translate(x + w / 2, y + h / 2);
  ctx.rotate(r.angle);
  ctx.translate(-x - w / 2, -y - h / 2);
}

export function localPoint(x, y, r) {
  if (!r.angle) return [x, y];
  const f = r.frame,
    dx = f.x + f.w / 2,
    dy = f.y + f.h / 2;
  const [a, b] = localDelta(x - dx, y - dy, r);
  return [dx + a, dy + b];
}
export function localDelta(x, y, r) {
  if (!r.angle) return [x, y];
  const a = Math.cos(r.angle),
    b = Math.sin(r.angle);
  return [x * a + y * b, y * a - x * b];
}

const serif = 'Georgia, "Times New Roman", serif';
const mono = 'Consolas, "Courier New", monospace';
function type(c, str, x, y, size, width, ink, align = "left", font = "500", family = mono) {
  c.fillStyle = ink;
  c.font = font + " " + size + "px " + family;
  c.textAlign = align;
  c.textBaseline = "middle";
  c.fillText(str, x, y, width);
}
function rule(c, x, y, w, h, color) {
  c.fillStyle = color;
  c.fillRect(x, y, w, h);
}
function disc(c, x, y, r, color) {
  c.fillStyle = color;
  c.beginPath();
  c.arc(x, y, r, 0, Math.PI * 2);
  c.fill();
}
export function stationery(c, w, h, unit) {
  const step = unit * 0.039;
  if (step < 2) return;
  for (let x = step / 2; x < w; x += step) rule(c, x, 0, unit * 0.0008, h, "#54524330");
  for (let y = step / 2; y < h; y += step) rule(c, 0, y, w, unit * 0.0008, "#54524330");
}

// Paint labels in the same coordinate space as the corresponding photograph.
export function printEdge(c, r, i, color, numbers) {
  const f = r.frame;
  if (!f) return;
  const { x, y, w, h, u, kind, left, right } = f,
    id = number(i + 1);
  c.save();
  if (kind === "instant") {
    c.shadowColor = "#31271344";
    c.shadowBlur = u * 0.016;
    c.shadowOffsetY = u * 0.009;
    rule(c, x, y, w, h, "#fffdf7");
    c.shadowColor = "transparent";
    if (numbers)
      type(
        c,
        id,
        r.angle ? x + w * 0.5 : left,
        y + h - u * 0.045,
        u * 0.035,
        u * 0.1,
        "#584e41",
        r.angle ? "center" : "left",
        "italic",
        serif,
      );
    if (r.angle && !(i % 3)) {
      c.translate(x + w * 0.44, y);
      c.rotate(-0.125);
      rule(c, -u * 0.103, -u * 0.021, u * 0.206, u * 0.043, "#eee3c7cb");
    }
  } else if (kind === "negative") {
    const n = Math.max(3, Math.round(w / (u * 0.073))),
      step = w / n;
    for (let j = 0; j < n; j++) {
      for (const cy of [y + u * 0.019, y + h - u * 0.019]) {
        c.fillStyle = "#e7dfcc";
        c.beginPath();
        const p = [x + step * (j + 0.29), cy - u * 0.012, step * 0.42, u * 0.024];
        if (c.roundRect) c.roundRect(...p, u * 0.004);
        else c.rect(...p);
        c.fill();
      }
    }
    if (numbers) {
      type(c, "▶  " + id, left + u * 0.008, y + u * 0.047, u * 0.022, u * 0.1, "#ef9c42", "left", "bold");
      type(c, id + "A", right - u * 0.008, y + h - u * 0.046, u * 0.021, u * 0.07, "#ef9c42", "right", "bold");
    }
  } else if (kind === "album") {
    const cy = y + h - u * 0.034;
    type(c, "Plate", left, cy, u * 0.036, u * 0.11, color, "left", "italic", serif);
    rule(c, left + u * 0.12, cy, Math.max(0, right - left - u * 0.21), u * 0.001, color);
    type(c, id, right, cy, u * 0.024, u * 0.08, color, "right");
  }
  c.restore();
}

export function editionTitle(c, p, s, color) {
  if (!p.title) return;
  const { w, h, u, page, band, edge, edition: key, title } = p,
    n = number(p.cells.length),
    x = page.x,
    end = w - edge,
    width = page.w;
  const red = color === "#171513" ? "#bc4128" : "#ffc080";
  const y = h - edge - band * 0.4;
  c.save();
  if (key === "journal") {
    const mid = edge + 0.061 * u;
    type(c, title, x, mid, 0.142 * u, width * 0.72, color, "left", "italic 600", serif);
    disc(c, end - u * 0.014, mid - u * 0.025, 0.014 * u, red);
    type(c, "PHOTO JOURNAL", end, mid + u * 0.013, 0.017 * u, width * 0.26, color, "right", "600");
    type(c, n + " / FRAMES", end, mid + u * 0.038, 0.016 * u, width * 0.26, color, "right");
    rule(c, x, page.y - u * 0.017, width, u * 0.002, color);
  } else if (key === "arch") {
    const ink = color === "#171513" ? color : "#fff1c9";
    type(c, title, x, y, 0.145 * u, width * 0.76, ink, "left", "400", serif);
    c.translate(end - u * 0.059, y - u * 0.009);
    disc(c, 0, 0, u * 0.027, ink);
    for (let i = 0; i < 24; i++) {
      c.rotate(Math.PI / 12);
      rule(c, -u * 0.0012, 0.032 * u, u * 0.0024, (i % 2 ? 0.013 : 0.026) * u, ink);
    }
  } else if (key === "print") {
    type(c, title, w / 2, y, 0.083 * u, width * 0.83, color, "center", "italic", serif);
  } else if (key === "proof") {
    rule(c, x, edge + u * 0.009, u * 0.016, u * 0.028, red);
    type(c, title, x + u * 0.033, edge + u * 0.025, u * 0.028, width * 0.62, color, "left", "700");
    type(c, "01 — " + n, end, edge + u * 0.025, u * 0.021, width * 0.23, red, "right");
  } else if (key === "cine") {
    const yy = h - edge - band * 0.5;
    type(c, title, w / 2, yy, 0.055 * u, width * 0.64, color, "center", "italic", serif);
    if (s.numbers) {
      type(c, "S C E N E", x + 0.025 * u, yy, u * 0.014, width * 0.14, color);
      type(c, "01 / " + n, end - 0.025 * u, yy, u * 0.015, width * 0.14, color, "right");
    }
  } else {
    rule(c, x, h - edge - u * 0.084, width, u * 0.0012, color);
    type(c, title, x, y + 0.009 * u, 0.069 * u, width * 0.64, color, "left", "400", serif);
    if (s.numbers) type(c, "( 01 — " + n + " )", end, y + u * 0.011, u * 0.021, width * 0.28, color, "right");
  }
  c.restore();
}
