// Physical dimensions are in mm. Portrait negatives run vertically, except half frame and XPan.
export function filmPlan(w, aspect, s, values) {
  const wide = s.format === "120",
    strip = s.view === "strip";
  const forced = { half: 18 / 24, xpan: 65 / 24 }[s.format];
  const vertical = !forced && aspect < 0.98;
  const a = forced || aspect,
    short = wide ? 56 : 24;
  const rebate = wide ? (strip ? 2.8 : 1.4) : strip ? 5.5 : 1.35;
  const gap = wide ? (strip ? 1.8 : 1.4) : strip ? 1.35 : 1.1;
  const dx = vertical ? rebate : gap,
    dy = vertical ? gap : rebate;
  const width = vertical ? short : a * short,
    mm = w / (width + 2 * dx);
  const h = Math.round((width / a + 2 * dy) * mm);
  return {
    film: true,
    w,
    h,
    mm,
    vertical,
    wide,
    strip,
    gap,
    values,
    cells: [{ x: dx * mm, y: dy * mm, w: width * mm, h: (width / a) * mm, crop: "filmPan" }],
  };
}

function barcode(c, x, y, width, bits, frame) {
  const pattern = "1010" + bits.toString(2).padStart(12, "0") + frame.toString(2).padStart(6, "0") + "101";
  const step = width / pattern.length;
  for (let i = 0; i < pattern.length; i++) {
    c.fillRect(x + i * step, y, step * 0.58, 0.45);
    if (pattern[i] === "1") c.fillRect(x + i * step, y + 0.55, step * 0.94, 0.69);
  }
}

export function filmEdge(c, p, s, stock, index) {
  const { mm, w, h, wide, vertical } = p;
  c.save();
  c.fillStyle = stock.base;
  c.fillRect(0, 0, w, h);
  if (vertical) {
    c.translate(w, 0);
    c.rotate(Math.PI / 2);
  }
  c.scale(mm, mm);
  const len = (vertical ? h : w) / mm,
    depth = (vertical ? w : h) / mm;
  const frame = (((s.frame || index + 1 + s.advance) - 1) % (wide ? 16 : 36)) + 1;
  const phase = (s.advance * 1.91 + s.seed * 0.47) % 4.75;
  if (p.strip && !wide) {
    c.fillStyle = s.holes;
    for (let x = phase - 4.75; x < len; x += 4.75) {
      for (const y of [2.1, depth - 4.08]) {
        c.beginPath();
        if (c.roundRect) c.roundRect(x, y, 2.79, 1.98, 0.38);
        else c.rect(x, y, 2.79, 1.98);
        c.fill();
      }
    }
  }
  if (p.strip) {
    c.fillStyle = stock.marking;
    c.textBaseline = "middle";
    c.textAlign = "center";
    c.font = "bold 1.42px monospace";
    const brand = s.label.trim() || stock.brand;
    const center = stock.layout === "fuji" ? 0.57 : 0.46;
    c.fillText(brand, len * center, 1.12, len * 0.62);
    c.fillText(String(frame), len * 0.075, 1.12, len * 0.12);
    c.fillText("▶", len * 0.93, 1.12, len * 0.08);
    c.fillText(stock.tag, len * 0.18, depth - 1.05, len * 0.31);
    if (!wide) barcode(c, len * 0.36, depth - 1.69, len * 0.39, stock.dx, frame);
    else c.fillText(brand, len * 0.54, depth - 1.26, len * 0.38);
    c.fillText(frame + "A", len * 0.88, depth - 1.1, len * 0.18);
  }
  c.restore();
}

const segments = ["abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg"];
const dots = [
  "699996",
  "262227",
  "69168f",
  "691196",
  "1359f1",
  "f8e196",
  "688e96",
  "f12444",
  "696996",
  "699716",
];
function digits(c, word, x, y, size, led, intensity, maxWidth) {
  c.save();
  const unit = Math.min(size / 7, maxWidth / (word.length * 5.5));
  c.translate(x, y);
  c.scale(unit, unit);
  c.translate(-word.length * 2.75, -3.5);
  c.fillStyle = "#ff913f";
  c.strokeStyle = c.fillStyle;
  c.lineWidth = 0.68;
  c.shadowColor = "#ff4000";
  c.shadowBlur = unit * intensity;
  c.globalAlpha = Math.min(1, 0.36 + intensity / 6);
  for (const ch of word) {
    if (/\d/.test(ch) && led) {
      for (const [row, mask] of [...dots[ch]].entries()) {
        for (let col = 0; col < 4; col++)
          if (parseInt(mask, 16) & (8 >> col)) {
            c.beginPath();
            c.arc(col + 0.5, row * 1.12 + 0.6, 0.39, 0, 2 * Math.PI);
            c.fill();
          }
      }
    } else if (/\d/.test(ch)) {
      const strokes = {
        a: [0.4, 0, 3.6, 0],
        b: [4, 0.35, 4, 3.1],
        c: [4, 3.9, 4, 6.65],
        d: [0.4, 7, 3.6, 7],
        e: [0, 3.9, 0, 6.65],
        f: [0, 0.35, 0, 3.1],
        g: [0.4, 3.5, 3.6, 3.5],
      };
      for (const key of segments[ch]) {
        const [a, b, d, e] = strokes[key];
        c.beginPath();
        c.moveTo(a, b);
        c.lineTo(d, e);
        c.stroke();
      }
    } else if (ch !== " ") {
      c.font = "bold 7px monospace";
      c.textBaseline = "middle";
      c.textAlign = "center";
      c.fillText(ch, 2, 3.65, 5);
    }
    c.translate(5.5, 0);
  }
  c.restore();
}

function dateString(value, s) {
  if (s.text.trim()) return s.text.trim().toUpperCase();
  const date = new Date();
  const match = value.match(/(\d{4})[:./-](\d{1,2})[:./-](\d{1,2})/);
  const [, y, m, d] = match || ["", date.getFullYear(), date.getMonth() + 1, date.getDate()];
  const year = "'" + String(y).slice(-2),
    md = String(m).padStart(2, "0") + " " + String(d).padStart(2, "0");
  return s.order === "ymd" ? year + " " + md : md + " " + year;
}

export function dateBack(c, p, s, film, stock) {
  const r = p.cells[0],
    short = Math.min(r.w, r.h);
  if (p.film) {
    c.save();
    c.beginPath();
    c.rect(r.x, r.y, r.w, r.h);
    c.clip();
    c.globalCompositeOperation = "screen";
    if (film.fog) {
      c.globalAlpha = film.fog / 100;
      const edges = [
        [0, 0, 0, 1],
        [0, 1, 0, -1],
        [0, 0, 1, 0],
        [1, 0, -1, 0],
      ];
      for (const [x, y, dx, dy] of edges) {
        const sx = r.x + x * r.w,
          sy = r.y + y * r.h,
          len = short * 0.042;
        const g = c.createLinearGradient(sx, sy, sx + dx * len, sy + dy * len);
        g.addColorStop(0, stock.fog);
        g.addColorStop(0.25, stock.fog + "52");
        g.addColorStop(1, stock.fog + "00");
        c.fillStyle = g;
        c.fillRect(r.x, r.y, r.w, r.h);
      }
    }
    if (film.leak) {
      const x = film.advance % 2 ? r.x : r.x + r.w,
        y = r.y + r.h * (0.2 + (film.seed % 7) * 0.11);
      const g = c.createRadialGradient(x, y, 0, x, y, short * 0.72);
      g.addColorStop(0, "#ffdc80");
      g.addColorStop(0.43, stock.fog);
      g.addColorStop(1, "#ed270000");
      c.globalAlpha = film.leak / 100;
      c.fillStyle = g;
      c.fillRect(r.x, r.y, r.w, r.h);
    }
    c.restore();
  }
  function imprint(value, near) {
    c.save();
    const band = p.gap * p.mm;
    if (p.vertical) c.translate(p.w / 2, near ? band / 2 : p.h - band / 2);
    else {
      c.translate(near ? band / 2 : p.w - band / 2, p.h / 2);
      c.rotate(-Math.PI / 2);
    }
    digits(
      c,
      value,
      0,
      0,
      band * Math.min(0.8, s.scale * 0.0055),
      s.style === "led",
      s.intensity,
      short * 0.91,
    );
    c.restore();
  }
  if (s.data && p.film && p.values.params) imprint(p.values.params.replaceAll(" · ", " "), true);
  if (!s.enabled) return;
  const word = dateString(p.values.date, s);
  if (p.film && s.position === "between") return imprint(word, !s.data);
  const size = short * 0.00048 * s.scale,
    width = Math.min((word.length * size * 5.5) / 7, r.w * 0.88);
  const dx = width / 2 + short * 0.047,
    dy = size / 2 + short * 0.055;
  digits(
    c,
    word,
    r.x + (s.corner.endsWith("r") ? r.w - dx : dx),
    r.y + (s.corner.startsWith("b") ? r.h - dy : dy),
    size,
    s.style === "led",
    s.intensity,
    width,
  );
}
