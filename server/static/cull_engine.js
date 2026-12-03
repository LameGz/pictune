"use strict";

const CullEngine = (() => {
  const unknown = "日期未知";
  const kind = (name) => /\.nef$/i.test(name) ? "nef" : /\.jpe?g$/i.test(name) ? "jpg" : "other";

  function dateTime(value) {
    if (typeof value !== "string") return "";
    const match = /^(\d{4})[:-](\d{2})[:-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(\.\d+)?/.exec(value);
    return match ? match.slice(1, 4).join("-") + "T" + match.slice(4, 7).join(":") + (match[7] || "") : "";
  }

  function pair(rows) {
    const buckets = new Map();
    for (const row of rows) {
      const type = kind(row.name), day = row.date || unknown;
      const stem = row.name.replace(/\.[^.]+$/, "").toLowerCase();
      const key = JSON.stringify([row.folder || "", day, stem, type === "other" || day === unknown ? row.id : ""]);
      if (!buckets.has(key)) buckets.set(key, { jpg: [], nef: [], other: [] });
      buckets.get(key)[type].push(row);
    }
    const cards = [];
    for (const [key, files] of buckets) {
      const count = Math.max(files.jpg.length, files.nef.length, files.other.length);
      const byTime = (a, b) => (a.time || "").localeCompare(b.time || "");
      files.jpg.sort(byTime);
      files.nef.sort(byTime);
      for (let i = 0; i < count; i++) {
        const members = [files.jpg[i], files.nef[i], files.other[i]].filter(Boolean);
        const first = members[0];
        cards.push({ key: count === 1 ? key : key + ":" + i, members, first,
          date: first.date || unknown, paired: members.length === 2,
          time: members.find((member) => member.time)?.time || "" });
      }
    }
    return cards.sort((a, b) => Number(a.date === unknown) - Number(b.date === unknown) ||
      b.date.localeCompare(a.date) || b.time.localeCompare(a.time) ||
      b.first.name.localeCompare(a.first.name, undefined, { numeric: true }));
  }

  function originals(card, preference) {
    if (preference === "both") return card.members;
    return [card.members.find((row) => kind(row.name) === preference) || card.first];
  }

  function score(rgba, width, height) {
    if (width < 9 || height < 8) return null;
    const grey = new Float32Array(width * height);
    for (let i = 0, p = 0; i < grey.length; i++, p += 4) {
      grey[i] = rgba[p] * 0.2126 + rgba[p + 1] * 0.7152 + rgba[p + 2] * 0.0722;
    }
    let sum = 0, squared = 0;
    for (let y = 1; y < height - 1; y++) for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const value = 4 * grey[i] - grey[i - 1] - grey[i + 1] - grey[i - width] - grey[i + width];
      sum += value;
      squared += value * value;
    }
    const n = (width - 2) * (height - 2);
    const signature = [];
    for (let y = 0; y < 8; y++) {
      const cells = [];
      const y0 = Math.floor(y * height / 8), y1 = Math.floor((y + 1) * height / 8);
      for (let x = 0; x < 9; x++) {
        const x0 = Math.floor(x * width / 9), x1 = Math.floor((x + 1) * width / 9);
        let total = 0;
        for (let iy = y0; iy < y1; iy++) for (let ix = x0; ix < x1; ix++) total += grey[iy * width + ix];
        cells.push(total / ((y1 - y0) * (x1 - x0)));
      }
      for (let x = 0; x < 8; x++) signature.push(cells[x] > cells[x + 1]);
    }
    return { sharpness: Math.max(0, squared / n - (sum / n) ** 2), signature };
  }

  function similar(a, b) {
    return a.signature.reduce((n, bit, i) => n + Number(bit !== b.signature[i]), 0) <= 12;
  }

  function rank(cards, scores) {
    const result = new Map(), groups = [];
    const rated = cards.filter((card) => scores.get(card.key)).map((card) => {
      const at = Date.parse(card.time + "Z");
      return { card, score: scores.get(card.key), at: Number.isNaN(at) ? Infinity : at };
    }).sort((a, b) => a.at - b.at);
    for (const item of rated) {
      const group = groups[groups.length - 1], last = group?.[group.length - 1];
      if (last && item.card.date === last.card.date && item.at - last.at <= 3000 &&
          similar(item.score, group[0].score)) group.push(item);
      else groups.push([item]);
    }
    for (const group of groups) {
      const best = group.reduce((a, b) => b.score.sharpness > a.score.sharpness ? b : a);
      for (const item of group) result.set(item.card.key, {
        sharpness: item.score.sharpness, burstSize: group.length,
        recommended: item === best && (group.length > 1 || item.score.sharpness >= 12),
        blurry: item.score.sharpness < 12 ||
          (group.length > 1 && item.score.sharpness < best.score.sharpness * 0.3),
      });
    }
    return result;
  }

  return { unknown, kind, dateTime, pair, originals, score, rank };
})();

if (typeof module !== "undefined") module.exports = CullEngine;
