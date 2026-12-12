// Viewport and bounds logic adapted from Open-SCRL's core/document/coordinates.ts.
// MIT, Copyright (c) 2026 Open-SCRL contributors. See Open-SCRL-LICENSE.txt.
import { mounted } from "./looks.js";
export const inSpread = (s) => s.mode === "collage" && s.spread.mode === "swipe";

function intersects(a, b) {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
}

function viewport(index, w, h) {
  return { x: index * w, y: 0, w, h };
}

// Work in page units, independent of preview and output resolution. For nine pages
// the default column widths are ½, 1, 1, 1, 1, 1, 1, 1, 1, ½. Each inner column
// is bisected by a page boundary, including the two seams at overview row wraps.
function halfColumns(items, pages, height, cut) {
  const n = items.length,
    count = Math.min(n, pages + 1);
  const edges = [0];
  for (let i = 1; i < count; i++) edges.push(Math.round((i * (pages + 1)) / count) - cut / 100);
  edges.push(pages);
  // Partition consecutive photos into columns. Prefer portrait photos alone and
  // landscape photos stacked, minimizing crop without changing the user's order.
  const limit = Math.ceil(n / count);
  let choices = new Map([[0, { score: 0, groups: [] }]]);
  for (let column = 0; column < count; column++) {
    const x = edges[column],
      w = edges[column + 1] - x,
      left = count - column - 1;
    const next = new Map();
    for (const [start, choice] of choices) {
      for (let k = 1; k <= Math.min(limit, n - start - left); k++) {
        if (n - start - k > limit * left) continue;
        let score = choice.score;
        for (let i = start; i < start + k; i++)
          score += Math.abs(Math.log((items[i].aspect * height) / (w * k)));
        if (score >= (next.get(start + k)?.score ?? Infinity)) continue;
        next.set(start + k, { score, groups: [...choice.groups, { x, w, k }] });
      }
    }
    choices = next;
  }
  const cells = [];
  for (const { x, w, k } of choices.get(n).groups)
    for (let i = 0; i < k; i++) cells.push({ x, y: (i * height) / k, w, h: height / k });
  return cells;
}

function strips(items, pages, height, double) {
  const rows = double && items.length > 1 ? 2 : 1;
  const cells = [];
  for (let row = 0; row < rows; row++) {
    const perRow = Math.ceil(items.length / rows);
    const group = items.slice(row * perRow, (row + 1) * perRow);
    const widths = group.map(
      (item, i) => Math.max(0.45, Math.min(2.4, item.aspect)) * (rows === 1 ? 1 : (i + row) % 2 ? 1.16 : 0.84),
    );
    const sum = widths.reduce((a, b) => a + b, 0);
    let x = 0;
    for (const aspect of widths) {
      const w = (aspect * pages) / sum;
      cells.push({ x, y: (row * height) / rows, w, h: height / rows });
      x += w;
    }
  }
  return cells;
}

export function spreadPlan(width, items, s, tile) {
  const pages = +s.pages,
    [a, b] = s.aspect.split(":").map(Number);
  const cols = tile != null ? 1 : pages === 4 ? 2 : pages === 8 ? 4 : Math.min(pages, 3);
  const pageW = Math.max(1, Math.floor(width / cols)),
    pageH = Math.max(1, Math.round((pageW * b) / a));
  const w = cols * pageW,
    h = tile != null ? pageH : Math.ceil(pages / cols) * pageH;
  const boxes =
    s.style === "half"
      ? halfColumns(items, pages, b / a, s.cut)
      : strips(items, pages, b / a, s.style === "double");
  const cells = boxes.map((r, i) => {
    const x = Math.round(r.x * pageW),
      y = Math.round((r.y * pageH * a) / b);
    const rw = Math.round((r.x + r.w) * pageW) - x,
      rh = Math.round(((r.y + r.h) * pageH * a) / b) - y;
    const d = Math.floor(Math.min((s.gap * pageW) / 200, Math.max(0, (Math.min(rw, rh) - 1) / 2)));
    return mounted(
      {
        x: x + d,
        y: y + d,
        w: Math.max(1, rw - 2 * d),
        h: Math.max(1, rh - 2 * d),
        crop: "spreadPan",
        focus: items[i].focus || 1,
      },
      s.frame,
      pageW,
    );
  });
  const views = Array.from({ length: tile == null ? pages : 1 }, (_, i) => {
    const index = tile ?? i;
    const bounds = viewport(index, pageW, pageH);
    return {
      index,
      bounds,
      dx: (i % cols) * pageW,
      dy: Math.floor(i / cols) * pageH,
      ids: cells.flatMap((r, j) => (intersects(r.frame || r, bounds) ? [j] : [])),
    };
  });
  return { w, h, cells, views, pageW, pageH, tile };
}

export function spreadHit(plan, x, y) {
  const v = plan.views.find(({ dx, dy }) => x >= dx && x < dx + plan.pageW && y >= dy && y < dy + plan.pageH);
  if (!v) return -1;
  const px = x - v.dx + v.bounds.x,
    py = y - v.dy;
  return (
    v.ids.find((i) => {
      const r = plan.cells[i];
      return px >= r.x && px < r.x + r.w && py >= r.y && py < r.y + r.h;
    }) ?? -1
  );
}

// A single high-resolution page can contain several large originals. Decode
// and release each visible photo before requesting the next one.
export async function paintPage(ctx, p, draw, decode) {
  const { bounds, ids } = p.views[0];
  ctx.save();
  ctx.translate(-bounds.x, 0);
  try {
    for (const i of ids) {
      const image = await decode(i);
      try {
        draw(p.cells[i], i, image);
      } finally {
        image.close();
      }
    }
  } finally {
    ctx.restore();
  }
}

export function paintSpread(ctx, p, draw, guides, active) {
  for (const { bounds, dx, dy, ids, index } of p.views) {
    const { x, w, h } = bounds;
    ctx.save();
    ctx.beginPath();
    ctx.rect(dx, dy, w, h);
    ctx.clip();
    ctx.translate(dx - x, dy);
    for (const i of ids) draw(p.cells[i], i);
    if (guides && ids.includes(active)) {
      const r = p.cells[active];
      ctx.strokeStyle = "#ffb364";
      ctx.lineWidth = Math.max(3, w * 0.022);
      ctx.strokeRect(r.x, r.y, r.w, r.h);
    }
    ctx.restore();
    if (!guides) continue;
    const u = Math.max(10, Math.round(Math.min(w, h) * 0.082));
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = Math.max(2, u * 0.14);
    ctx.strokeRect(dx, dy, w, h);
    ctx.fillStyle = "#101710b0";
    ctx.fillRect(dx, dy, u * 2.2, u * 1.55);
    ctx.fillStyle = "white";
    ctx.font = "500 " + u + "px monospace";
    ctx.fillText(String(index + 1).padStart(2, "0"), dx + u * 0.44, dy + u * 1.12);
  }
}
