"use strict";
const $ = (id) => document.getElementById(id);
const categories = {
  all: "全部",
  favorites: "收藏",
  cinema: "电影感",
  vintage: "复古胶片",
  fresh: "清新日系",
  portrait: "人像暖调",
  color: "色彩负片",
  film: "胶片 LUT",
  imported: "我的导入",
};
const catalog = { styles: {}, film_luts: [] };
const filters = [];
const favorites = new Set(JSON.parse(localStorage.getItem("pocket-stars") || "[]"));
let current = null,
  photo = null,
  loadId = 0,
  paintId = 0,
  host = "",
  toastTimer;
let stripCategory = "all",
  libraryCategory = "all",
  split = false,
  splitAt = 0.5;
const native = (name) => window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins[name];

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function toast(message) {
  clearTimeout(toastTimer);
  $("notice").textContent = message;
  $("notice").hidden = false;
  toastTimer = setTimeout(() => ($("notice").hidden = true), 4800);
}
const task =
  (fn) =>
  (...args) =>
    Promise.resolve()
      .then(() => fn(...args))
      .catch((error) => toast(error.message));
async function response(url, options) {
  const result = await fetch(url, options);
  if (!result.ok) throw Error("读取失败 · HTTP " + result.status);
  return result;
}
function tab(id) {
  for (const button of document.querySelectorAll("nav button")) {
    const active = button.dataset.tab === id;
    $(button.dataset.tab).hidden = !active;
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (id === "library") drawLibrary();
  window.scrollTo(0, 0);
}
function button(label, fn, className) {
  const node = el("button", label, className);
  node.onclick = task(fn);
  return node;
}
function matches(row, key) {
  return key === "all" || (key === "favorites" ? favorites.has(row.id) : row.category === key);
}
function pills(id, selected, change) {
  $(id).replaceChildren(
    ...Object.entries(categories).map(([key, label]) => {
      const node = button(label, () => change(key), "pill");
      node.setAttribute("aria-pressed", String(key === selected));
      return node;
    }),
  );
}
function recipe(row, editing = false) {
  return {
    ...Offline.defaults,
    preset_id: "original",
    strength: editing ? +$("strength").value : 100,
    brightness: editing ? +$("brightness").value : 0,
    warmth: editing ? +$("warmth").value : 0,
    nikon: row?.spec,
    cube: row?.cube,
    film: row?.category === "film" ? row.id : null,
  };
}
function tone(row, input) {
  return row.spec ? Offline.nikonColor(row.spec, input) : Offline.lookup(row.cube, input);
}
function swatch(row) {
  const node = el("span", null, "swatch");
  [
    [0.13, 0.18, 0.23],
    [0.48, 0.53, 0.4],
    [0.87, 0.7, 0.52],
  ].forEach((rgb, i) => {
    const color = row ? tone(row, rgb) : rgb;
    node.style.setProperty(
      ["--a", "--b", "--c"][i],
      "rgb(" + color.map((x) => Math.round(255 * x)).join(",") + ")",
    );
  });
  return node;
}
function curve(row) {
  const ns = "http://www.w3.org/2000/svg",
    svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 110 34");
  svg.setAttribute("aria-hidden", "true");
  const samples = Array.from({ length: 17 }, (_, i) => tone(row, Array(3).fill(i / 16)));
  ["#caa083", "#acc59a", "#94b6c5"].forEach((color, k) => {
    const path = document.createElementNS(ns, "polyline");
    path.setAttribute("points", samples.map((s, i) => [2 + i * 6.5, 32 - s[k] * 30].join(",")).join(" "));
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", color);
    svg.append(path);
  });
  return svg;
}
function drawStrip() {
  pills("pills", stripCategory, (k) => {
    stripCategory = k;
    drawStrip();
  });
  const rows = [null, ...filters.filter((r) => matches(r, stripCategory))];
  $("looks").replaceChildren(
    ...rows.map((row) => {
      const node = button(row?.name || "原图", () => select(row), "look");
      node.dataset.id = row?.id || "original";
      node.title = row?.file || "原图";
      node.setAttribute("aria-pressed", String(current === row));
      node.prepend(swatch(row));
      return node;
    }),
  );
}
function drawLibrary() {
  pills("categories", libraryCategory, (k) => {
    libraryCategory = k;
    drawLibrary();
  });
  const query = $("search").value.trim().toLowerCase();
  const visible = filters
    .filter(
      (r) =>
        matches(r, libraryCategory) &&
        [r.name, r.creator, r.file, ...r.tags, ...r.scenes].join(" ").toLowerCase().includes(query),
    )
    .sort((a, b) => Number(favorites.has(b.id)) - Number(favorites.has(a.id)));
  $("count").textContent = visible.length + " 套";
  $("cards").replaceChildren(
    ...visible.map((row) => {
      const card = el("article", null, "card");
      card.dataset.id = row.id;
      const fav = favorites.has(row.id),
        star = button(
          fav ? "★" : "☆",
          () => {
            if (fav) favorites.delete(row.id);
            else favorites.add(row.id);
            localStorage.setItem("pocket-stars", JSON.stringify([...favorites]));
            drawLibrary();
            drawStrip();
          },
          "star",
        );
      star.setAttribute("aria-label", (fav ? "取消收藏 " : "收藏 ") + row.name);
      const foot = el("footer");
      foot.append(
        button("套用", () => select(row)),
        button("导出 .NP3", () => savePC(row, false)),
      );
      if (host && row.raw) foot.append(button("同步到电脑", () => syncRecipe(row)));
      card.append(
        curve(row),
        star,
        el("strong", row.name),
        el("small", row.creator),
        el("p", row.scenes.join(" · ")),
        foot,
      );
      return card;
    }),
  );
  if (!visible.length) $("cards").append(el("p", "没有匹配的滤镜"));
}
async function select(row) {
  current = row;
  for (const b of $("looks").children)
    b.setAttribute("aria-pressed", String(b.dataset.id === (row?.id || "original")));
  tab("filter");
  if (photo) await render();
  else toast("选一张照片，即可套用" + (row?.name || "原图"));
}
async function openPhoto(blob, name) {
  const ticket = ++loadId;
  const bitmap = await createImageBitmap(blob);
  if (ticket !== loadId) {
    bitmap.close();
    return;
  }
  const edge = Math.min(
    850,
    Math.ceil(document.querySelector("main").clientWidth * Math.min(1.5, devicePixelRatio)),
  );
  const proxy = Offline.resized(bitmap, edge),
    ctx = proxy.getContext("2d");
  photo?.bitmap.close();
  photo = { bitmap, name, pixels: ctx.getImageData(0, 0, proxy.width, proxy.height) };
  for (const canvas of [$("before"), $("graded")]) {
    canvas.width = proxy.width;
    canvas.height = proxy.height;
  }
  $("before").getContext("2d").drawImage(proxy, 0, 0);
  $("photoTitle").textContent = name + " · 长按看原图";
  $("welcome").hidden = true;
  $("editor").hidden = $("replacePhoto").hidden = false;
  $("strength").value = 100;
  $("brightness").value = $("warmth").value = 0;
  $("amount").value = "100%";
  compare(false);
  tab("filter");
  drawStrip();
  await render();
}
async function render() {
  const ticket = ++paintId,
    selected = current,
    r = recipe(selected, true),
    p = photo;
  if (!p) return;
  r.previewGrid = selected?.previewGrid;
  const table = await Offline.compile(r, catalog);
  if (ticket !== paintId || p !== photo) return;
  $("graded")
    .getContext("2d")
    .putImageData(Offline.render(p.pixels, table, Offline.sharp(r)), 0, 0);
  $("graded").dataset.filter = selected?.id || "original";
}
function compare(on) {
  split = on;
  $("stage").classList.toggle("split", on);
  $("split").setAttribute("aria-pressed", String(on));
  $("before").hidden = $("divider").hidden = !on;
  $("before").style.clipPath = on ? "inset(0 " + (100 - 100 * splitAt) + "% 0 0)" : "";
  $("divider").style.left = splitAt * 100 + "%";
}
function moveDivider(event) {
  const rect = $("stage").getBoundingClientRect();
  splitAt = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  compare(true);
}
async function saveBlob(blob, name) {
  const plugin = native("PhotoExport");
  if (plugin) {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(reader.error);
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.readAsDataURL(blob);
    });
    await plugin.save({ data, name, mime: blob.type });
  } else {
    const a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
}
async function savePhoto() {
  if (!photo) return;
  $("save").disabled = true;
  try {
    const p = photo,
      r = recipe(current, true),
      bitmap = await createImageBitmap(p.bitmap);
    try {
      const table = await Offline.compile(r, catalog),
        out = Offline.canvas(bitmap.width, bitmap.height);
      const ctx = out.getContext("2d", { willReadFrequently: true });
      // Limit temporary memory to a strip, with one neighbouring row for sharpening.
      for (let y = 0; y < out.height; y += 256) {
        const h = Math.min(256, out.height - y),
          top = Math.max(0, y - 1),
          end = Math.min(out.height, y + h + 1);
        const strip = Offline.canvas(out.width, end - top),
          sc = strip.getContext("2d");
        sc.drawImage(bitmap, 0, top, out.width, end - top, 0, 0, out.width, end - top);
        const pixels = Offline.render(sc.getImageData(0, 0, out.width, end - top), table, Offline.sharp(r));
        ctx.putImageData(pixels, 0, top, 0, y - top, out.width, h);
        strip.width = strip.height = 1;
      }
      const blob = await new Promise((resolve) => out.toBlob(resolve, "image/jpeg", 0.96));
      if (!blob) throw Error("手机内存不足，无法导出原尺寸照片");
      await saveBlob(blob, p.name.replace(/\.[^.]+$/, "") + "-PicTune.jpg");
      toast("已保存 " + out.width + " × " + out.height + " 高清图");
    } finally {
      bitmap.close();
    }
  } finally {
    $("save").disabled = false;
  }
}
async function savePC(row, editing) {
  const bytes = await Offline.fit0300(
    recipe(row, editing),
    catalog,
    null,
    row?.spec?.name || row?.name || "PicTune",
  );
  await saveBlob(new Blob([bytes], { type: "application/octet-stream" }), "PICCON01.NP3");
  toast("复制到 SD 卡 NIKON/CUSTOMPC，在 Z30 管理优化校准中载入");
}
async function importFiles(files) {
  let count = 0;
  const errors = [];
  for (const file of files) {
    let entries;
    try {
      entries = await NikonPC.unpack(file, true);
    } catch (error) {
      errors.push(file.name + " · " + error.message);
      continue;
    }
    for (const entry of entries)
      try {
        const filename = entry.name,
          raw = entry.data,
          cube = /\.cube$/i.test(filename);
        const row = {
          id: "pocket-" + (crypto.randomUUID?.() || Date.now() + "-" + Math.random()),
          file: filename,
          raw,
          name: filename.replace(/\.[^.]+$/, ""),
          creator: "本机导入",
          category: "imported",
          tags: [],
          scenes: ["本机导入"],
        };
        if (cube) row.cube = Offline.parseCube(new TextDecoder().decode(raw));
        else {
          row.spec = NikonPC.parse(raw);
          row.name = row.spec.name;
        }
        await Offline.put({
          recipes: { id: row.id, filename, raw, spec: row.spec, source: "本机导入", pocket: true },
        });
        filters.push(row);
        count++;
      } catch (error) {
        errors.push(entry.name + " · " + error.message);
      }
  }
  libraryCategory = "imported";
  drawLibrary();
  drawStrip();
  toast(
    "已导入 " + count + " 套滤镜" + (errors.length ? "，" + errors.length + " 项失败：" + errors[0] : ""),
  );
}
async function syncRecipe(row) {
  const file = new File([row.raw], row.file);
  const form = new FormData();
  form.append("file", file);
  const path = row.cube ? "/api/v2/nikon/cubes/import" : "/api/v2/nikon/recipes/import";
  await response(host + path, { method: "POST", body: form });
  toast("已同步到电脑");
}
function dateLabel(time) {
  const d = new Date(time);
  return Number.isNaN(+d)
    ? "日期未知"
    : [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join(
        "-",
      );
}
function album(id, rows) {
  const root = $(id);
  root.replaceChildren();
  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r.date)) groups.set(r.date, []);
    groups.get(r.date).push(r);
  }
  for (const date of [...groups.keys()].sort().reverse()) {
    const grid = el("div", null, "album");
    for (const row of groups.get(date)) {
      const item = button(row.name, async () => openPhoto(await row.load(), row.name));
      item.title = row.name;
      const img = el("img");
      img.alt = "";
      img.loading = "lazy";
      if (row.thumb) img.src = row.thumb;
      else if (row.nativeUri) nativeThumbs.observe(Object.assign(img, { nativeUri: row.nativeUri }));
      item.prepend(img);
      grid.append(item);
    }
    root.append(el("h3", date), grid);
  }
  if (!rows.length) root.append(el("p", "该相册暂无照片"));
}
const nativeThumbs = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries)
    if (isIntersecting) {
      nativeThumbs.unobserve(target);
      native("CameraFolderPicker")
        .thumbnail({ uri: target.nativeUri })
        .then((r) => {
          target.src = "data:image/jpeg;base64," + r.data;
        })
        .catch(() => {
          target.alt = "点按读取照片";
        });
    }
});
let localUrls = [];
function clearAlbum() {
  nativeThumbs.disconnect();
  localUrls.forEach(URL.revokeObjectURL);
  localUrls = [];
}
async function batch() {
  const picker = native("CameraFolderPicker");
  if (!picker) {
    $("batchFiles").click();
    return;
  }
  const { files } = await picker.pick();
  clearAlbum();
  album(
    "localAlbum",
    files.map((f) => ({
      name: f.name,
      date: dateLabel(f.modified),
      nativeUri: f.uri,
      load: async () => {
        const r = await picker.read({ uri: f.uri });
        return (await fetch("data:" + f.mime + ";base64," + r.data)).blob();
      },
    })),
  );
}
async function connect(event) {
  event.preventDefault();
  host = "";
  $("remote").hidden = true;
  $("mode").textContent = "离线暗房";
  const value = $("host").value.trim();
  $("connection").textContent = "当前为离线独立模式，可随时选手机或读卡器照片套滤镜。";
  if (!value) {
    localStorage.removeItem("pocket-host");
    return;
  }
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol)) throw Error();
    const origin = url.origin,
      res = await response(origin + "/api/health", { signal: AbortSignal.timeout(6500) });
    if ((await res.json()).status !== "ok") throw Error();
    host = origin;
    localStorage.setItem("pocket-host", host);
    $("remote").hidden = false;
    $("desktop").href = host + "/studio";
    $("connection").textContent = "已连接 " + host;
    $("mode").textContent = "已连接电脑";
  } catch {
    toast("电脑未连接，可继续离线套色。请检查地址、网络和跨源设置。");
  }
}
async function browse() {
  const rows = await (await response(host + "/api/v2/library/assets")).json();
  album(
    "remoteAlbum",
    rows.map((r) => {
      const base = host + "/api/v2/library/assets/" + encodeURIComponent(r.id);
      return {
        name: r.original_name,
        date: r.shot_at?.slice(0, 10) || "日期未知",
        thumb: base + "/thumb",
        load: async () => (await response(base + "/photo")).blob(),
      };
    }),
  );
}
async function scan() {
  const devices = await (await response(host + "/api/v2/sync/usb/devices")).json();
  const z30 = devices.find((d) => /\bz\s*30\b/i.test(d.name));
  if (!z30) {
    toast("未发现 Z30，请检查相机和 USB 数据线");
    return;
  }
  await response(host + "/api/v2/sync/usb/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_path: z30.device_path }),
  });
  toast("已开始同步，完成后可浏览电脑相册");
}
async function previewGrids() {
  const res = await response("nikon_preview.bin");
  const data = new Uint8Array(
    await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer(),
  );
  const text = new TextDecoder();
  if (text.decode(data.subarray(0, 4)) !== "PT10") throw Error("预览色表版本错误");
  const grids = new Map(),
    n = 33 ** 3 * 3;
  let pos = 4;
  while (pos < data.length) {
    const len = data[pos++],
      id = text.decode(data.subarray(pos, pos + len));
    pos += len;
    const table = new Float32Array(n);
    const prior = [0, 0, 0];
    for (let i = 0; i < n; i++) {
      if (i % 99 === 0) prior.fill(0);
      const channel = i % 3;
      prior[channel] = (prior[channel] + data[pos + i] + (data[pos + n + i] << 8)) & 1023;
      table[i] = prior[channel] / 1023;
    }
    grids.set(id, table);
    pos += 2 * n;
  }
  return grids;
}
async function init() {
  const [cloud, films, stored, grids] = await Promise.all([
    response("cloud.json").then((r) => r.json()),
    response("films.json").then((r) => r.json()),
    Offline.records("recipes"),
    previewGrids(),
  ]);
  catalog.film_luts = films;
  const nikon = cloud.map(({ data, ...row }) => ({
    ...row,
    previewGrid: grids.get(row.id),
    spec: NikonPC.parse(Uint8Array.from(atob(data), (c) => c.charCodeAt(0))),
  }));
  const luts = await Promise.all(
    films.map(async (row) => {
      const res = await response(row.path),
        cube = Offline.parseCube(
          await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).text(),
        );
      return {
        ...row,
        cube,
        previewGrid: cube.table,
        file: row.id + ".cube",
        creator: "GlassMeter · Glass Works",
        category: "film",
        tags: ["胶片 LUT"],
        scenes: [
          {
            "kodak-portra-400": "肤色 · 人像",
            "fuji-velvia-50": "风光 · 山野",
            "cinestill-800t": "街景 · 夜色",
            "kodak-gold-200": "日光 · 街拍",
            "kodak-ektar-100": "旅行 · 风景",
            "fuji-provia-100f": "自然 · 日常",
          }[row.id],
        ],
      };
    }),
  );
  filters.push(...nikon, ...luts);
  for (const r of stored.filter((r) => r.pocket)) {
    const cube = /\.cube$/i.test(r.filename) ? Offline.parseCube(new TextDecoder().decode(r.raw)) : null;
    filters.push({
      id: r.id,
      raw: r.raw,
      file: r.filename,
      name: r.spec?.name || r.filename.replace(/\.cube$/i, ""),
      cube,
      spec: r.spec,
      category: "imported",
      creator: "本机导入",
      tags: [],
      scenes: ["本机导入"],
    });
  }
  drawStrip();
  drawLibrary();
  $("host").value =
    localStorage.getItem("pocket-host") || (location.pathname.startsWith("/mobile/") ? location.origin : "");
  document.body.dataset.ready = "true";
  if ("serviceWorker" in navigator && !native("PhotoExport")) await navigator.serviceWorker.register("sw.js");
}
document.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => tab(b.dataset.tab)));
$("choose").onclick = $("replacePhoto").onclick = () => $("photoFile").click();
$("photoFile").onchange = task(async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) await openPhoto(file, file.name);
});
document.querySelectorAll("[data-sample]").forEach(
  (b) =>
    (b.onclick = task(async () => {
      const name = b.dataset.sample + ".jpg";
      await openPhoto(await (await response("samples/" + name)).blob(), name);
    })),
);
$("split").onclick = () => compare(!split);
$("stage").oncontextmenu = (e) => e.preventDefault();
$("stage").onpointerdown = (e) => {
  e.currentTarget.setPointerCapture(e.pointerId);
  if (split) moveDivider(e);
  else $("before").hidden = false;
};
$("stage").onpointermove = (e) => {
  if (split && e.currentTarget.hasPointerCapture(e.pointerId)) moveDivider(e);
};
$("stage").onlostpointercapture = () => compare(split);
$("fineButton").onclick = () => {
  $("fine").hidden = !$("fine").hidden;
  $("fineButton").setAttribute("aria-expanded", String(!$("fine").hidden));
};
let frame;
for (const key of ["strength", "brightness", "warmth"])
  $(key).oninput = () => {
    $("amount").value = $("strength").value + "%";
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(task(render));
  };
$("save").onclick = task(savePhoto);
$("export").onclick = task(() => savePC(current, true));
$("search").oninput = drawLibrary;
$("import").onclick = () => $("recipeFiles").click();
$("recipeFiles").onchange = task(async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  await importFiles(files);
});
$("batch").onclick = task(batch);
$("batchFiles").onchange = async (e) => {
  clearAlbum();
  const files = [...e.target.files];
  e.target.value = "";
  album(
    "localAlbum",
    await Promise.all(
      files.map(async (f) => {
        const thumb = URL.createObjectURL(f);
        localUrls.push(thumb);
        return { name: f.name, date: await photoDate(f), thumb, load: () => f };
      }),
    ),
  );
};
async function photoDate(file) {
  // EXIF DateTimeOriginal is stored as a 20-byte ASCII value in the Exif IFD.
  const v = new DataView(await file.slice(0, 131072).arrayBuffer());
  if (v.byteLength > 14 && v.getUint16(0) === 0xffd8) {
    let i = 2;
    while (i + 12 < v.byteLength && v.getUint8(i) === 255) {
      const marker = v.getUint16(i),
        length = v.getUint16(i + 2);
      if (marker === 0xffe1 && v.getUint32(i + 4) === 0x45786966) {
        const base = i + 10,
          little = v.getUint16(base) === 0x4949;
        try {
          const u16 = (p) => v.getUint16(base + p, little),
            u32 = (p) => v.getUint32(base + p, little);
          const find = (ifd, tag) => {
            for (let j = 0; j < u16(ifd); j++) {
              const p = ifd + 2 + j * 12;
              if (u16(p) === tag) return u32(p + 8);
            }
            return 0;
          };
          const root = u32(4),
            exif = find(root, 0x8769);
          const pos = (exif && find(exif, 0x9003)) || find(root, 0x0132);
          if (pos) {
            const date = new TextDecoder().decode(new Uint8Array(v.buffer, base + pos, 10));
            if (/^\d{4}:\d{2}:\d{2}$/.test(date)) return date.replaceAll(":", "-");
          }
        } catch {
          /* A missing or partial EXIF record falls back to filesystem time. */
        }
      }
      if (length < 2 || marker === 0xffda) break;
      i += 2 + length;
    }
  }
  return dateLabel(file.lastModified);
}
$("connect").onsubmit = (e) => {
  e.preventDefault();
  task(connect)(e);
};
$("browse").onclick = task(browse);
$("scan").onclick = task(scan);
task(init)();
