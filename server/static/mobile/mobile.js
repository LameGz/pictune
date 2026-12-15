"use strict";
const $ = (id) => document.getElementById(id);
const categories = {
  all: "全部",
  favorites: "收藏",
  cloud: "尼康云创",
  fuji: "富士胶片",
  kodak: "柯达胶片",
  cinestill: "电影 CineStill",
  gr: "理光 GR",
  mono: "黑白胶片",
  imported: "我的导入",
  z30: "Z30 机身 (121)",
};
const catalog = { styles: {}, film_luts: [] };
const filters = [];
const z30Presets = [];
const rawPhoto = /\.(nef|nrw|cr2|cr3|arw|dng|raf|orf|rw2)$/i;
const heicPhoto = /\.(heic|heif)$/i;
const favorites = new Set(JSON.parse(localStorage.getItem("pocket-stars") || "[]"));
let current = null,
  lastColorLook = null,
  photo = null,
  loadId = 0,
  paintId = 0,
  host = "",
  toastTimer;
let stripCategory = "all",
  libraryCategory = "all",
  split = false,
  splitAt = 0.5;
const MAX_PIXELS = 36e6;
const frameDefaults = { style: "none", date: true, filter: true, lcd: false };
const frameState = (() => {
  try {
    const { style = "none", date = true, filter = true, lcd = false } = JSON.parse(localStorage.getItem("pocket-frame") || "{}");
    return { style, date, filter, lcd };
  } catch {
    return { ...frameDefaults };
  }
})();
if (frameState.style === "gallery") frameState.style = "blur";
// Restore the last optional preset only once the user opens the frame tool.
let deferredFrame = String(frameState.style).startsWith("qf-") ? frameState.style : "";
if (!ExifFrame.styles.includes(frameState.style)) frameState.style = "none";
const thumbCache = new Map(), thumbTables = new Map(), thumbQueue = [], thumbQueued = new Set();
let thumbObserver = null, thumbWorkerQueued = false, thumbWorkerActive = false;
let frameRaf = 0, lookToastTimer = 0, stagePress = null, frameBlur;
const native = (name) => window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins[name];

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function toast(message) {
  if ($("z30Sheet").open) {
    delete $("z30Status").dataset.loglink;
    $("z30Status").textContent = message;
    return;
  }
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
function setEditing(on) {
  $("filter").classList.toggle("editing", on);
  $("editor").hidden = !on;
  $("welcome").hidden = on;
  $("resumeEdit").hidden = !photo;
  $("resumeEdit").querySelector("span").textContent = photo?.name || "";
  const label = on ? "换照片" : "选照片";
  $("choose").setAttribute("aria-label", label);
  $("choose").querySelector("strong").textContent = label;
}
function tab(id) {
  $("toStart").hidden = id !== "filter" || $("editor").hidden;
  for (const section of document.querySelectorAll("main > section")) section.hidden = section.id !== id;
  for (const button of document.querySelectorAll("nav button")) {
    const active = button.dataset.tab === (id === "library" ? "filter" : id);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (id === "library") drawLibrary();
  if (id === "sync") task(preparePtp)();
  if (id === "out") outOpened();
  window.scrollTo(0, 0);
}
function button(label, fn, className) {
  const node = el("button", label, className);
  node.onclick = task(fn);
  return node;
}
function matches(row, key) {
  return key === "all" || (key === "favorites" ? favorites.has(row.id)
    : row.category === key || row.categories?.includes(key));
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
    monochrome: row?.monochrome,
  };
}
function tone(row, input) {
  if (row.z30) return Z30Curve.color(row.z30, input);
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
function lookKind(row) {
  if (!row) return "original";
  if (row.z30) return "body";
  if (row.category === "imported") return "imported";
  if (row.monochrome || row.category === "mono") return "mono";
  return "color";
}
function drawStrip() {
  pills("pills", stripCategory, (k) => {
    stripCategory = k;
    drawStrip();
  });
  $("z30Search").hidden = stripCategory !== "z30";
  const query = $("z30Search").value.trim().toLowerCase();
  const rows = stripCategory === "z30" ? z30Presets.filter((r) => z30Matches(r, query))
    : [null, ...filters.filter((r) => matches(r, stripCategory)),
      ...z30Presets.filter((r) => stripCategory === "favorites" && favorites.has(r.id))];
  $("looks").replaceChildren(
    ...rows.map((row) => {
      const node = button(null, () => select(row), "look");
      node.dataset.id = row?.id || "original";
      node.dataset.kind = lookKind(row);
      node.title = row?.file || "原图";
      node.setAttribute("aria-pressed", String(current === row));
      node._lookRow = row;
      const thumb = document.createElement("canvas");
      thumb.className = "thumb";
      thumb.width = thumb.height = 96;
      const fallback = swatch(row);
      for (const prop of ["--a", "--b", "--c"]) thumb.style.setProperty(prop, fallback.style.getPropertyValue(prop));
      const badgeText = { body: "机身", mono: "黑白", imported: "导入" }[node.dataset.kind];
      if (badgeText) node.append(el("i", badgeText, "badge"));
      const shortName = row?.name.replace(/^(柯达|富士|伊尔福)\s*/, "");
      node.append(thumb, el("span", shortName || "原图", "name"));
      return node;
    }),
  );
  if (!rows.length) $("looks").append(el("small", "没有匹配的机身预设"));
  drawLookThumbs();
}

function rememberThumbTable(id, table) {
  if (thumbTables.has(id)) thumbTables.delete(id);
  thumbTables.set(id, table);
  while (thumbTables.size > 40) thumbTables.delete(thumbTables.keys().next().value);
}
function paintCachedThumb(node, data) {
  const canvas = node.querySelector(".thumb");
  if (!canvas || !data) return;
  canvas.getContext("2d").putImageData(data, 0, 0);
  canvas.dataset.ready = "1";
}
function queueLookThumb(node) {
  if (!photo || !node?.isConnected) return;
  const row = node._lookRow;
  const key = loadId + "|" + (row?.id || "original");
  const cached = thumbCache.get(key);
  if (cached) {
    paintCachedThumb(node, cached);
    return;
  }
  if (thumbQueued.has(node)) return;
  thumbQueued.add(node);
  thumbQueue.push({ node, row, key, input: photo });
  scheduleThumbWorker();
}
function scheduleThumbWorker() {
  if (thumbWorkerQueued || thumbWorkerActive) return;
  thumbWorkerQueued = true;
  const run = () => {
    thumbWorkerQueued = false;
    processThumbQueue();
  };
  if (window.requestIdleCallback) requestIdleCallback(run, { timeout: 260 });
  else setTimeout(run, 24);
}
async function processThumbQueue() {
  if (thumbWorkerActive) return;
  thumbWorkerActive = true;
  const start = performance.now();
  try {
    while (thumbQueue.length && performance.now() - start < 8) {
      const item = thumbQueue.shift();
      thumbQueued.delete(item.node);
      if (item.node.isConnected && item.input === photo) await paintLookThumb(item);
    }
  } finally {
    thumbWorkerActive = false;
    if (thumbQueue.length) scheduleThumbWorker();
  }
}
async function paintLookThumb({ node, row, key, input }) {
  try {
    let data = thumbCache.get(key);
    if (!data) {
      if (!row) data = input.thumb;
      else if (row.z30) data = Z30Curve.render(input.thumb, row.z30, 1, 0, 0);
      else {
        let table = thumbTables.get(row.id);
        if (!table) {
          const r = recipe(row, false);
          r.previewGrid = row.previewGrid;
          table = await Offline.compile(r, catalog);
        }
        rememberThumbTable(row.id, table);
        if (input !== photo) return;
        data = Offline.render(input.thumb, table, null);
      }
      thumbCache.set(key, data);
    }
    if (input !== photo || !node.isConnected) return;
    paintCachedThumb(node, data);
  } catch {
    // Thumbnail failures are intentionally non-blocking; the gradient fallback remains.
  }
}
function drawLookThumbs() {
  thumbObserver?.disconnect();
  thumbObserver = null;
  thumbQueue.length = 0;
  thumbQueued.clear();
  const nodes = [...document.querySelectorAll("#looks button.look")];
  if (!photo || !nodes.length) return;
  if (!("IntersectionObserver" in window)) {
    nodes.slice(0, 14).forEach(queueLookThumb);
    return;
  }
  thumbObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) queueLookThumb(entry.target);
  }, { root: $("looks"), rootMargin: "0px 240px" });
  for (const node of nodes) thumbObserver.observe(node);
}

function z30Matches(row, query) {
  return [row.name, row.name_en, row.description, ...row.tags].join(" ").toLowerCase().includes(query);
}
function drawLibrary() {
  pills("categories", libraryCategory, (k) => {
    libraryCategory = k;
    drawLibrary();
  });
  const query = $("search").value.trim().toLowerCase();
  const rows = libraryCategory === "z30" ? z30Presets
    : libraryCategory === "favorites" ? [...filters, ...z30Presets] : filters;
  const visible = rows
    .filter(
      (r) =>
        matches(r, libraryCategory) &&
        [r.name, r.name_en, r.creator, r.file, r.description, ...r.tags, ...r.scenes].join(" ").toLowerCase().includes(query),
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
        row.z30 ? button("导出 .z30", () => saveZ30Blob(row.payload, row.z30.name, "z30"))
          : button("导出 .NP3", () => savePC(row, false)),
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
  if (row && !row.z30) lastColorLook = row;
  if (photo && !$("library").hidden) {
    setEditing(true);
    setTool("looks");
  }
  tab("filter");
  for (const b of $("looks").children) {
    const active = b.dataset.id === (row?.id || "original");
    b.setAttribute("aria-pressed", String(active));
    if (active) b.scrollIntoView?.({ inline: "center", behavior: "smooth", block: "nearest" });
  }
  if (photo) await render();
  else toast("选一张照片，即可套用" + (row?.name || "原图"));
}
function blobBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error);
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.readAsDataURL(blob);
  });
}
async function photoInput(blob, name, maxEdge = 0) {
  const raw = rawPhoto.test(name);
  let source = blob;
  if (raw) {
    const signature = new Uint8Array(await blob.slice(0, 3).arrayBuffer());
    if (!(signature[0] === 255 && signature[1] === 216 && signature[2] === 255)) {
      const jpeg = Z30Curve.extractEmbeddedJpegFromRaw(await blob.arrayBuffer());
      if (!jpeg) throw Error("这个 RAW 文件里没有可用的 JPEG 预览");
      source = new Blob([jpeg], { type: "image/jpeg" });
    }
  }
  try {
    return { bitmap: await createImageBitmap(source), source, raw };
  } catch (error) {
    if (!heicPhoto.test(name) && !/^image\/hei[cf]/i.test(blob.type)) throw error;
    const decoder = native("PhotoExport");
    if (!decoder) throw Error("此浏览器无法离线解码 HEIC，请在 Android APK 中打开或改用 JPG");
    const { data } = await decoder.decodeHeic({ data: await blobBase64(blob), maxEdge });
    source = await (await fetch("data:image/jpeg;base64," + data)).blob();
    return { bitmap: await createImageBitmap(source), source, raw };
  }
}
function centerCropThumb(source) {
  const canvas = Offline.canvas(96, 96);
  const ctx = canvas.getContext("2d");
  const scale = Math.max(96 / source.width, 96 / source.height);
  const width = source.width * scale, height = source.height * scale;
  ctx.drawImage(source, (96 - width) / 2, (96 - height) / 2, width, height);
  const pixels = ctx.getImageData(0, 0, 96, 96);
  canvas.width = canvas.height = 1;
  return pixels;
}
async function openPhoto(blob, name) {
  const ticket = ++loadId;
  const [input, meta] = await Promise.all([photoInput(blob, name), ExifFrame.read(blob)]);
  let { bitmap } = input;
  const { source, raw } = input;
  if (ticket !== loadId) {
    bitmap.close();
    return;
  }
  if (raw && source !== blob && meta.orientation > 1) {
    const embedded = await ExifFrame.read(source);
    if (!embedded.orientation) bitmap = await orientEmbedded(bitmap, meta.orientation);
    if (ticket !== loadId) {
      bitmap.close();
      return;
    }
  }
  const edge = 700;
  const proxy = Offline.resized(bitmap, edge),
    ctx = proxy.getContext("2d");
  photo?.bitmap.close();
  thumbCache.clear();
  photo = { bitmap, name, source, raw, meta, pixels: ctx.getImageData(0, 0, proxy.width, proxy.height),
    thumb: centerCropThumb(proxy) };
  for (const canvas of [$("before"), $("graded")]) {
    canvas.width = proxy.width;
    canvas.height = proxy.height;
  }
  $("before").getContext("2d").drawImage(proxy, 0, 0);
  proxy.width = proxy.height = 1;
  $("photoTitle").textContent = name + (raw ? " · NEF 内嵌预览" : " · 长按看原图");
  setEditing(true);
  $("strength").value = 100;
  $("brightness").value = $("warmth").value = 0;
  $("amount").value = "100%";
  resetFrameMeta();
  compare(false);
  tab("filter");
  drawStrip();
  await render();
}
async function orientEmbedded(bitmap, orientation) {
  const w = bitmap.width, h = bitmap.height;
  const transforms = {
    2: [-1, 0, 0, 1, w, 0], 3: [-1, 0, 0, -1, w, h], 4: [1, 0, 0, -1, 0, h],
    5: [0, 1, 1, 0, 0, 0], 6: [0, 1, -1, 0, h, 0],
    7: [0, -1, -1, 0, h, w], 8: [0, -1, 1, 0, 0, w],
  };
  if (!transforms[orientation]) return bitmap;
  const canvas = Offline.canvas(orientation >= 5 ? h : w, orientation >= 5 ? w : h);
  try {
    const ctx = canvas.getContext("2d");
    ctx.setTransform(...transforms[orientation]);
    ctx.drawImage(bitmap, 0, 0);
    return await createImageBitmap(canvas);
  } finally {
    bitmap.close();
    canvas.width = canvas.height = 1;
  }
}
async function render() {
  const ticket = ++paintId,
    selected = current,
    r = recipe(selected, true),
    p = photo;
  if (!p) return;
  if (selected?.z30) {
    $("graded").getContext("2d").putImageData(Z30Curve.render(p.pixels, selected.z30,
      r.strength / 100, r.brightness, r.warmth), 0, 0);
    $("graded").dataset.filter = selected.id;
    framePhotoChanged();
    return;
  }
  r.previewGrid = selected?.previewGrid;
  const table = await Offline.compile(r, catalog);
  if (ticket !== paintId || p !== photo) return;
  $("graded")
    .getContext("2d")
    .putImageData(Offline.render(p.pixels, table, Offline.sharp(r)), 0, 0);
  $("graded").dataset.filter = selected?.id || "original";
  framePhotoChanged();
}
function framePhotoChanged() {
  frameBlur?.scratch.dispose();
  frameBlur = undefined;
  updateFrame();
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
    const data = await blobBase64(blob);
    await plugin.save({ data, name, mime: blob.type });
  } else {
    const a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
}
const framePrefs = (() => {
  try { return JSON.parse(localStorage.getItem("pocket-frame-options")) || {}; }
  catch { return {}; }
})();
let frameGroup = "推荐", manualMeta = {}, lastPreview = 0, pendingPreview;
const controls = ["date","filter","lcd","strip","margin","corner","blur","title"];
const control = key => $("frame" + key[0].toUpperCase() + key.slice(1));
const frameStars = new Set(framePrefs.stars || []);
const metadata = { make:"品牌", model:"型号", focalLength:"焦距 mm", fNumber:"光圈", iso:"ISO", exposureTime:"快门秒数" };
function printMeta() {
  const meta = {...photo.meta, ...manualMeta};
  if ($("frameEq").checked && meta.focalLength35mm && window.FocalEq) {
    const eq = FocalEq.equivalentFor(meta.focalLength, photo.meta.focalLength, meta.focalLength35mm);
    if (eq) meta.focalLength = eq;
  }
  return meta;
}
function resetFrameMeta() {
  manualMeta = {};
  $("frameEq").checked = false;
  clearTimeout(pendingPreview);
  $("frameExif").replaceChildren(...Object.entries(metadata).map(([key,label]) => {
    const input = el("input");
    input.placeholder = label;
    input.setAttribute("aria-label", label);
    input.dataset.frameExif = key;
    input.value = photo.meta[key] ?? "";
    input.oninput = () => {
      const value = input.value.trim();
      manualMeta[key] = ["model","make"].includes(key) ? value : Number(value) || 0;
      updateFrame();
    };
    return input;
  }));
  syncFrameControls();
  drawFrameCards();
}
function persistFrameState() {
  const {style} = frameState;
  const defaults = Frames.defaults(style);
  framePrefs[style] = Object.fromEntries(controls.filter(key => frameState[key] !== defaults[key])
    .map(key => [key,frameState[key]]));
  framePrefs.stars = [...frameStars];
  localStorage.setItem("pocket-frame-options", JSON.stringify(framePrefs));
  localStorage.setItem("pocket-frame", JSON.stringify({style}));
}
function toggleSettings(show) {
  $("frameSettings").hidden = !show;
  $("frameCards").hidden = show;
  $("frameTune").setAttribute("aria-expanded", String(show));
  $("frameTune").textContent = show ? "样式" : "参数";
}
function syncFrameControls() {
  const {style} = frameState;
  const row = Frames.find(style);
  const fields = Frames.fields(style);
  $("frameStyle").value = style;
  $("frameOptions").hidden = !row;
  $("frameName").textContent = row?.name || "";
  $("frameStar").setAttribute("aria-pressed", String(frameStars.has(style)));
  $("frameStar").textContent = frameStars.has(style) ? "已收藏" : "收藏";
  for (const key of controls) {
    const input = control(key);
    (input.closest("label") || input).hidden = !fields[key];
    if (input.type === "checkbox") input.checked = frameState[key];
    else input.value = frameState[key];
  }
  const useExif = fields.exif && (!fields.strip || frameState.strip);
  $("frameExif").hidden = !useExif;
  $("frameAvatar").parentElement.hidden = !fields.avatar;
  $("frameEq").parentElement.hidden = !(useExif && photo?.meta.focalLength35mm > 0 && photo.meta.focalLength > 0);
  $("frameTune").hidden = !Object.values(fields).some(Boolean);
  $("save").classList.toggle("framed", !!row);
  $("save").dataset.frameLabel = row?.name || "";
}
function setFrameStyle(style) {
  deferredFrame = "";
  if (style === "gallery") style = "blur";
  if (!Frames.find(style)) style = "none";
  Object.assign(frameState, Frames.defaults(style), framePrefs[style], {style});
  if (style !== "none") framePrefs.recent = [style, ...(framePrefs.recent || []).filter(id => id !== style)].slice(0,5);
  persistFrameState();
  toggleSettings(false);
  syncFrameControls();
  if (split) compare(false);
  updateFrame();
  drawFrameCards();
  $("frameCards").querySelector('[aria-checked=true]')?.scrollIntoView({block:"nearest"});
}
function drawFrameCards() {
  const query = $("frameSearch").value.trim().toLowerCase();
  const {items,groups,find} = Frames;
  let rows = items;
  if (query) rows = items.filter(r => (r.name + groups[r.group] + (r.preset?.templateTag || "")).toLowerCase().includes(query));
  else if (frameGroup === "最近") rows = (framePrefs.recent || []).map(find).filter(Boolean);
  else if (frameGroup === "收藏") rows = items.filter(r => frameStars.has(r.id));
  else if (frameGroup === "推荐") {
    const m = photo?.meta || {};
    const group = m.iso >= 1600 ? 3 : m.focalLength >= 50 ? 2 : m.model || m.make ? 1 : 0;
    const suggested = items.filter(r => r.preset && r.group === group).slice(0,6);
    // Keep the native buttons in place when the lazy bundle finishes loading.
    rows = [...items.filter(r => !r.preset), ...suggested];
  } else if (frameGroup !== "全部") rows = items.filter(r => groups[r.group] === frameGroup);
  if (!query && ["全部","推荐"].includes(frameGroup)) rows = [{id:"none", name:"无边框"}, ...rows];
  for (const b of $("toolFrame").querySelectorAll("[data-group]"))
    b.setAttribute("aria-pressed", String(!query && b.dataset.group === frameGroup));
  $("frameCards").replaceChildren(...rows.map(({id,name}) => {
    const node = button(name, () => setFrameStyle(id));
    node.dataset.frame = id;
    node.setAttribute("role","radio");
    node.setAttribute("aria-checked", String(id === frameState.style));
    return node;
  }));
  if (!rows.length) $("frameCards").append(el("small",query ? "没有匹配的相框" : "这里还没有相框"));
}
function initFrames() {
  const legacy = {...frameState};
  Object.assign(frameState, Frames.defaults(frameState.style), framePrefs[frameState.style] || legacy);
  for (const name of Frames.groups) {
    const node = el("button",name);
    node.dataset.group = name;
    $("frameGroups").append(node);
  }
  for (const b of $("toolFrame").querySelectorAll("[data-group]")) b.onclick = () => {
    frameGroup = b.dataset.group;
    $("frameSearch").value = "";
    toggleSettings(false);
    drawFrameCards();
    $("frameCards").scrollTop = 0;
  };
  $("frameSearch").oninput = () => { toggleSettings(false); drawFrameCards(); };
  $("frameStar").onclick = () => {
    const id = frameState.style;
    if (frameStars.has(id)) frameStars.delete(id); else frameStars.add(id);
    persistFrameState();
    syncFrameControls();
    drawFrameCards();
  };
  $("frameTune").onclick = () => toggleSettings($("frameSettings").hidden);
  $("frameEq").onchange = () => updateFrame();
  $("frameAvatar").onchange = task(async () => {
    const file = $("frameAvatar").files[0];
    if (!file) return;
    const image = new Image();
    image.src = URL.createObjectURL(file);
    try { await image.decode(); window.__qfsAvatarImg = image; updateFrame(); }
    finally { URL.revokeObjectURL(image.src); }
  });
  for (const key of controls) {
    const input = control(key);
    input.oninput = () => {
      frameState[key] = input.type === "checkbox" ? input.checked : input.type === "range" ? +input.value : input.value;
      if (key === "strip") syncFrameControls();
      if (input.type === "range") throttlePreview(updateFrame);
      else updateFrame();
    };
    input.onchange = () => { clearTimeout(pendingPreview); persistFrameState(); updateFrame(); };
  }
  $("frameStyle").onchange = () => setFrameStyle($("frameStyle").value);
  syncFrameControls();
  drawFrameCards();
}
function throttlePreview(fn) {
  clearTimeout(pendingPreview);
  pendingPreview = setTimeout(() => { lastPreview = performance.now(); fn(); }, Math.max(0, 92 - performance.now() + lastPreview));
}
function frameOptions(look) {
  return {
    date: frameState.date,
    filter: frameState.filter ? cleanLookName(look) : "",
    lcd: frameState.lcd,
    title: $("frameTitle").value,
  };
}
function cleanLookName(look) {
  return typeof look?.name === "string" ? look.name : "";
}
function setTool(name) {
  if (!["looks", "frame", "adjust"].includes(name)) name = "looks";
  $("toolbar").dataset.active = name;
  for (const button of document.querySelectorAll("#toolbar [data-tool]"))
    button.setAttribute("aria-selected", String(button.dataset.tool === name));
  $("toolLooks").hidden = name !== "looks";
  $("toolFrame").hidden = name !== "frame";
  $("toolAdjust").hidden = name !== "adjust";
  if (name === "frame") task(async () => {
    await Frames.load();
    if (deferredFrame) {
      const id = deferredFrame;
      deferredFrame = "";
      if (Frames.find(id)) setFrameStyle(id);
    }
    syncFrameControls();
    drawFrameCards();
  })();
}
function updateFrame(source) {
  cancelAnimationFrame(frameRaf);
  frameRaf = requestAnimationFrame(() => {
    frameRaf = 0;
    drawFramePreview(source);
  });
}
function drawFramePreview(source) {
  const canvas = $("framePreview");
  const style = frameState.style;
  if (!photo || style === "none" || $("editor").hidden) {
    canvas.hidden = true;
    $("stage").classList.remove("framed");
    frameBlur?.scratch.dispose();
    frameBlur = undefined;
    return;
  }
  const image = source || (stagePress && !$("before").hidden ? $("before") : $("graded"));
  const width = image.width, height = image.height;
  if (!width || !height) {
    canvas.hidden = true;
    $("stage").classList.remove("framed");
    return;
  }
  const preset = Frames.find(style)?.preset;
  if (preset) {
    try {
      Frames.render(image, canvas, preset, printMeta(), frameState);
      canvas.hidden = false;
      $("stage").classList.add("framed");
    } catch (error) {
      canvas.hidden = true;
      $("stage").classList.remove("framed");
      toast("相框绘制失败 · " + error.message);
    }
    return;
  }
  const frame = ExifFrame.layout(width, height, style, printMeta(), frameOptions(current));
  canvas.width = frame.width;
  canvas.height = frame.height;
  const ctx = canvas.getContext("2d");
  const cache = style === "blur" && image === $("graded");
  const key = `${frame.width}:${frame.height}`;
  if (frameBlur && (style !== "blur" || (cache && frameBlur.key !== key))) {
    frameBlur.scratch.dispose();
    frameBlur = undefined;
  }
  const scratch = ExifFrame.paintBackground(ctx, width, height, style, frame,
    { backdrop: image, scratch: cache ? frameBlur?.scratch : undefined });
  try {
    ctx.drawImage(image, frame.x, frame.y);
    ExifFrame.paint(ctx, width, height, style, frame, scratch, { backdrop: image });
    if (cache) frameBlur = { key, scratch };
  } finally {
    if (frameBlur?.scratch !== scratch) scratch.dispose();
  }
  canvas.hidden = false;
  $("stage").classList.add("framed");
}
function outOpened() {
  $("saveOriginal").disabled = !photo;
  $("originalHint").textContent = photo ? photo.name + (photo.raw ? " · 保存内嵌 JPEG" : " · 原尺寸") : "在「修图」里选一张照片。";
  if (!photo) {
    $("exifDetails").replaceChildren(el("div", "选一张照片后读取 EXIF。"));
    return;
  }
  const m = photo.meta, fields = [
    ["总拍摄次数", m.totalShutterCount], ["机械快门次数", m.mechanicalShutterCount],
    ["相机", m.model || m.make], ["镜头", m.lensModel],
    ["机内优化校准", [m.pictureControl, m.pictureControlVersion].filter(Boolean).join(" · ")],
    ["曝光参数", ExifFrame.exposure(m)], ["35 mm 等效焦距", m.focalLength35mm && m.focalLength35mm + " mm"],
    ["拍摄时间", m.dateTimeOriginal], ["方向", m.orientation],
  ];
  const details = fields.filter(([, value]) => value != null && value !== "")
    .flatMap(([label, value]) => [el("dt", label), el("dd", value)]);
  $("exifDetails").replaceChildren(...(details.length ? details : [el("div", "此照片没有可用的 EXIF 信息。")]));
}

function showLookToast(name) {
  const node = $("lookToast");
  clearTimeout(lookToastTimer);
  node.textContent = name;
  node.hidden = false;
  node.classList.add("show");
  lookToastTimer = setTimeout(() => {
    node.classList.remove("show");
    lookToastTimer = setTimeout(() => (node.hidden = true), 190);
  }, 900);
}
function selectSiblingLook(direction) {
  const nodes = [...document.querySelectorAll("#looks button.look")].filter((node) => !node.hidden);
  if (!nodes.length) return;
  const id = current?.id || "original";
  const index = Math.max(0, nodes.findIndex((node) => node.dataset.id === id));
  const next = nodes[Math.max(0, Math.min(nodes.length - 1, index + direction))];
  if (!next || next.dataset.id === id) return;
  next.onclick?.();
  showLookToast(next._lookRow?.name || "原图");
}

const launchComposer = task(async (mode) => {
  const { openComposer } = await import("./composer/editor.js");
  const p = $("editor").hidden ? null : photo, r = recipe(current, true);
  const unedited = !current && !r.brightness && !r.warmth && !p?.raw;
  await openComposer({
    mode,
    pocket: true,
    samples: ["street", "landscape", "portrait"].map(name => "./samples/" + name + ".jpg"),
    save: saveBlob,
    decode: async (file) => (await photoInput(file, file.name)).bitmap,
    current: p && {
      key: JSON.stringify([loadId, current?.id, r.strength, r.brightness, r.warmth]),
      name: p.name, meta: p.meta, original: p.source,
      read: () => unedited ? p.source : savePhoto("", true),
    },
  });
});

async function savePhoto(style = "", forComposer = false) {
  if (!photo) return;
  if (style === "gallery") style = "blur";
  const preset = Frames.find(style)?.preset;
  const nativeStyle = preset ? "none" : style;
  const meta = printMeta(), settings = {...frameState};
  $("save").disabled = true;
  try {
    const p = photo, selected = current,
      r = recipe(selected, true),
      options = frameOptions(selected),
      bitmap = await createImageBitmap(p.bitmap);
    let out;
    try {
      const table = selected?.z30 ? null : await Offline.compile(r, catalog);
      const sourceW = bitmap.width, sourceH = bitmap.height;
      let frame = ExifFrame.layout(sourceW, sourceH, nativeStyle, meta, options);
      const pixelsOut = frame.width * frame.height;
      const scale = forComposer ? 1 : Math.min(1, Math.sqrt(MAX_PIXELS / pixelsOut));
      let imageW = Math.max(1, Math.floor(sourceW * scale));
      let imageH = Math.max(1, Math.floor(sourceH * scale));
      if (scale < 1) {
        frame = ExifFrame.layout(imageW, imageH, nativeStyle, meta, options);
        while (frame.width * frame.height > MAX_PIXELS) {
          if (imageW >= imageH) imageW--; else imageH--;
          frame = ExifFrame.layout(imageW, imageH, nativeStyle, meta, options);
        }
      }
      out = Offline.canvas(frame.width, frame.height);
      const ctx = out.getContext("2d", { willReadFrequently: true });
      const scratch = ExifFrame.paintBackground(ctx, imageW, imageH, nativeStyle, frame, { backdrop: $("graded") });
      try {
        // Limit temporary memory to a strip, with one neighbouring row for sharpening.
        for (let y = 0; y < sourceH; y += 256) {
          const h = Math.min(256, sourceH - y),
            top = Math.max(0, y - 1),
            end = Math.min(sourceH, y + h + 1);
          const strip = Offline.canvas(sourceW, end - top),
            sc = strip.getContext("2d");
          sc.drawImage(bitmap, 0, top, sourceW, end - top, 0, 0, sourceW, end - top);
          const original = sc.getImageData(0, 0, sourceW, end - top);
          const pixels = selected?.z30 ? Z30Curve.render(original, selected.z30, r.strength / 100, r.brightness, r.warmth)
            : Offline.render(original, table, Offline.sharp(r));
          if (scale === 1) ctx.putImageData(pixels, frame.x, frame.y + top, 0, y - top, sourceW, h);
          else {
            const startY = Math.round(y * imageH / sourceH);
            const endY = Math.round((y + h) * imageH / sourceH);
            if (endY > startY) {
              sc.putImageData(pixels, 0, 0);
              ctx.drawImage(strip, 0, y - top, sourceW, h, frame.x, frame.y + startY, imageW, endY - startY);
            }
          }
          strip.width = strip.height = 1;
        }
        ExifFrame.paint(ctx, imageW, imageH, nativeStyle, frame, scratch, { backdrop: $("graded") });
      } finally {
        scratch?.dispose();
      }
      if (preset) {
        const framed = Offline.canvas(1, 1);
        Frames.render(out, framed, preset, meta, settings, true);
        out.width = out.height = 1;
        out = framed;
      }
      const blob = await new Promise((resolve) => out.toBlob(resolve, forComposer ? "image/png" : "image/jpeg", 0.96));
      if (!blob) throw Error("手机内存不足，无法导出原尺寸照片");
      if (forComposer) return blob;
      await saveBlob(blob, p.name.replace(/\.[^.]+$/, "") + (style ? "-PicTune-EXIF.jpg" : "-PicTune.jpg"));
      toast("已保存 " + out.width + " × " + out.height + " 高清图");
    } finally {
      if (out) out.width = out.height = 1;
      bitmap.close();
    }
  } finally {
    $("save").disabled = false;
  }
}
async function savePC(row, editing) {
  const bytes = row?.z30 ? NikonPC.encode0300({
    base: 1, sharpening: row.z30.params.sharp, mid_sharpening: row.z30.params.mid_sharp,
    clarity: row.z30.params.clarity, saturation: row.z30.params.saturation,
    curve_raw: [...row.z30.lut, row.z30.lut[255]],
    curve_points: [0, ...row.z30.control_points.map((point) => point[0]), 255]
      .map((i) => [i, Math.round(row.z30.lut[i] * 255 / 32767)]),
  }, row.z30.name) : await Offline.fit0300(
    recipe(row, editing),
    catalog,
    null,
    row?.spec?.name || row?.name_en || row?.name || "PicTune",
  );
  await saveBlob(new Blob([bytes], { type: "application/octet-stream" }), "PICCON01.NP3");
  toast("复制到 SD 卡 NIKON/CUSTOMPC。Z30 机身导入只保留基础参数。");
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
      const item = button(row.name, row.open || (async () => openPhoto(await row.load(), row.name)));
      item.title = row.name;
      const img = el("img");
      img.alt = "";
      img.loading = "lazy";
      if (row.thumb) img.src = row.thumb;
      item.prepend(img);
      grid.append(item);
    }
    root.append(el("h3", date), grid);
  }
  if (!rows.length) root.append(el("p", "该相册暂无照片"));
}
async function batch() {
  const picker = native("CameraFolderPicker");
  if (!picker) {
    $("batchFiles").click();
    return;
  }
  const { files } = await picker.pick();
  localAlbum.clear();
  localAlbum.setRows(files.map((file) => {
    const time = CullEngine.dateTime(file.captureDate) || localTime(file.modified);
    const load = () => nativeBlob(file.uri);
    return { id: file.uri, folder: file.folder, name: file.name, date: time.slice(0, 10), time, load,
      open: async () => openPhoto(await load(), file.name),
      thumbnail: async () => {
        try {
          const { data } = await picker.thumbnail({ uri: file.uri });
          return (await response("data:image/jpeg;base64," + data)).blob();
        } catch {
          return thumbnailBlob(await load(), file.name);
        }
      } };
  }));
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
    await preparePtp();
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
  await preparePtp();
}

let ptpSource, ptpStatus, ptpEvents, ptpReady, ptpListRequest = 0, ptpOpenRequest = 0;
let ptpRows = [], ptpOffset = 0;
const ptpPageSize = 200;
const ptpNewPhotos = new Map();

async function ptpFetch(base, path, body) {
  const result = await fetch(base + "/api/v2/sync/ptpip/" + path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (result.ok) return result;
  const data = await result.json().catch(() => ({}));
  throw Error(typeof data.detail === "string" ? data.detail : "相机请求失败 · HTTP " + result.status);
}

async function preparePtp() {
  const plugin = native("NikonPtpWifi"), base = plugin ? "" : host;
  const backend = !plugin && (Boolean(base) || location.pathname.startsWith("/mobile/"));
  if (ptpSource && ptpSource.plugin === plugin && ptpSource.base === base && ptpSource.backend === backend) return ptpReady;
  ptpEvents?.close();
  ptpEvents = null;
  const source = { plugin, base, backend };
  ptpSource = source;
  if (!plugin) {
    $("ptpGuide").textContent = "1. Z30 开启 Wi-Fi → 2. 电脑连相机热点或与相机同一 Wi-Fi → 3. 点下方连接";
  }
  setPtpStatus({ state: "disconnected" });
  if (!plugin && !backend) {
    $("ptpStatus").textContent = "网页传图需要连接 PicTune 电脑服务";
    return;
  }
  const changed = task((status) => ptpChanged(source, status));
  const added = task((row) => ptpAdded(source, row));
  ptpReady = (async () => {
    try {
      if (plugin) {
        await plugin.addListener("connectionChanged", changed);
        await plugin.addListener("photoAdded", added);
      }
      const status = plugin ? await plugin.getStatus() : await (await ptpFetch(base, "status")).json();
      if (source === ptpSource) watchPtp(source);
      await ptpChanged(source, status);
    } catch {
      if (source === ptpSource && !plugin && !host)
        $("ptpStatus").textContent = "独立网页请先在下方连接 PicTune 电脑服务";
    }
  })();
  return ptpReady;
}

function watchPtp(source) {
  if (source.plugin || ptpEvents) return;
  ptpEvents = new EventSource(source.base + "/api/v2/sync/events");
  ptpEvents.addEventListener("connectionChanged", task((event) => ptpChanged(source, JSON.parse(event.data))));
  ptpEvents.addEventListener("photoAdded", task((event) => ptpAdded(source, JSON.parse(event.data))));
  ptpEvents.onopen = task(async () => ptpChanged(source, await (await ptpFetch(source.base, "status")).json()));
}

function setPtpStatus(status) {
  const connected = status.state === "connected";
  ptpStatus = status;
  z30WifiChanged();
  $("ptpConnected").hidden = !connected;
  $("ptpConnect").hidden = connected;
  $("ptpStatus").textContent = connected
    ? "已连接 · " + (status.cameraName || "Nikon Z 30") +
      (status.battery == null ? " · 电量未知" : " · 电量 " + status.battery + "%")
    : status.message || "未连接";
  if (connected) return;
  ptpRows = [];
  ptpOffset = 0;
  ptpNewPhotos.clear();
  wifiAlbum.clear();
  $("ptpAlbum").removeAttribute("aria-busy");
  $("ptpRefresh").disabled = false;
  $("ptpMore").hidden = true;
  $("ptpMore").disabled = false;
  ++ptpListRequest;
  ++ptpOpenRequest;
}

async function ptpChanged(source, status) {
  if (source !== ptpSource) return;
  const reload = status.state === "connected" &&
    (ptpStatus.state !== "connected" || ptpStatus.connectionId !== status.connectionId);
  if (reload) setPtpStatus({ state: "disconnected" });
  setPtpStatus(status);
  if (reload) {
    $("ptpHost").value = status.host || $("ptpHost").value;
    $("ptpPort").value = status.port || $("ptpPort").value;
    watchPtp(source);
    await refreshPtp();
  }
}

async function connectPtp(event) {
  event.preventDefault();
  await preparePtp();
  const source = ptpSource;
  if (!source.plugin && !source.backend) {
    $("computerSync").open = true;
    throw Error("请先连接 PicTune 电脑服务");
  }
  const settings = {
    host: $("ptpHost").value.trim(),
    port: Number($("ptpPort").value),
  };
  $("ptpConnectButton").disabled = true;
  $("ptpStatus").textContent = "正在连接相机…";
  try {
    const status = source.plugin ? await source.plugin.connect(settings)
      : await (await ptpFetch(source.base, "connect", settings)).json();
    await ptpChanged(source, status);
  } catch (error) {
    if (source === ptpSource && ptpStatus.state !== "connected")
      setPtpStatus({ state: "disconnected", message: error.message });
    throw error;
  } finally {
    $("ptpConnectButton").disabled = false;
  }
}

async function disconnectPtp() {
  const source = ptpSource;
  const status = source.plugin ? await source.plugin.disconnect()
    : await (await ptpFetch(source.base, "disconnect", {})).json();
  await ptpChanged(source, status);
}

async function refreshPtp(offset = 0) {
  const source = ptpSource, request = ++ptpListRequest;
  if (!offset) {
    ptpNewPhotos.clear();
  }
  $("ptpRefresh").disabled = true;
  $("ptpMore").disabled = true;
  $("ptpAlbum").setAttribute("aria-busy", "true");
  if (!ptpRows.length) $("ptpAlbum").textContent = "正在读取相机照片…";
  try {
    const rows = source.plugin ? (await source.plugin.listPhotos({ format: "all", limit: ptpPageSize, offset })).photos
      : await (await ptpFetch(source.base, "photos?limit=" + ptpPageSize + "&offset=" + offset)).json();
    if (request !== ptpListRequest) return;
    if (!offset) wifiAlbum.resetThumbnails();
    const photos = new Map((offset ? ptpRows.concat(rows) : rows).map((row) => [row.handle, row]));
    for (const [handle, row] of ptpNewPhotos) photos.set(handle, row);
    ptpRows = [...photos.values()];
    ptpOffset = offset + rows.length;
    $("ptpMore").hidden = rows.length < ptpPageSize;
    drawPtp();
  } catch (error) {
    if (request === ptpListRequest && !ptpRows.length) $("ptpAlbum").textContent = "读取照片失败，请刷新重试。";
    throw error;
  } finally {
    if (request === ptpListRequest) {
      $("ptpRefresh").disabled = false;
      $("ptpMore").disabled = false;
      $("ptpAlbum").removeAttribute("aria-busy");
    }
  }
}

function drawPtp() {
  const source = ptpSource, connection = ptpStatus.connectionId;
  wifiAlbum.setRows(ptpRows.map((row) => ({
    ...cameraRow(row),
    thumbnail: async () => {
      if (source.plugin) {
        const { dataUrl } = await source.plugin.getThumb({ handle: row.handle, large: false });
        return (await response(dataUrl)).blob();
      }
      return (await ptpFetch(source.base, "thumb/" + row.handle)).blob();
    },
    load: async () => {
      if (connection !== ptpStatus.connectionId) throw Error("相机连接已更换，请刷新照片");
      return loadPtpPhoto(source, row, "archive");
    },
    open: () => openPtp(row),
  })));
}

async function loadPtpPhoto(source, row, mode) {
  const result = source.plugin ? await source.plugin.fetchPhoto({ handle: row.handle, mode }) : null;
  return result ? (await response(result.dataUrl)).blob()
    : (await ptpFetch(source.base, "preview/" + row.handle + "?mode=" + mode)).blob();
}

async function openPtp(row) {
  const source = ptpSource, request = ++ptpOpenRequest, mode = $("ptpMode").value;
  const blob = await loadPtpPhoto(source, row, mode);
  if (request !== ptpOpenRequest) return;
  await openPhoto(blob, row.filename);
  if (row.isRaw && request === ptpOpenRequest) toast("已打开 RAW 的相机 JPEG 预览");
}

async function ptpAdded(source, row) {
  if (ptpSource !== source || ptpStatus.state !== "connected" ||
      (row.connectionId && row.connectionId !== ptpStatus.connectionId)) return;
  if (!ptpRows.some((old) => old.handle === row.handle)) {
    ptpNewPhotos.set(row.handle, row);
    ptpRows.push(row);
    drawPtp();
  }
  if ($("ptpAuto").checked) await openPtp(row);
  else toast("刚拍到新照片 · " + row.filename);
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
  if (text.decode(data.subarray(0, 4)) !== "PT11") throw Error("预览色表版本错误");
  const grids = new Map(),
    n = 33 ** 3 * 3;
  let pos = 4;
  while (pos < data.length) {
    const len = data[pos++],
      id = text.decode(data.subarray(pos, pos + len));
    pos += len;
    const table = new Float32Array(n);
    const plane = 33 * 33 * 3, levels = new Uint16Array(n);
    for (let i = 0; i < n; i++) {
      const code = data[pos + i] + (data[pos + n + i] << 8);
      const delta = (code >> 1) ^ -(code & 1);
      levels[i] = (i < plane ? 0 : levels[i - plane]) + delta;
      table[i] = levels[i] / 1023;
    }
    grids.set(id, table);
    pos += 2 * n;
  }
  return grids;
}
async function init() {
  const [cloud, films, stored, grids, bodyPack] = await Promise.all([
    response("cloud.json").then((r) => r.json()),
    response("films.json").then((r) => r.json()),
    Offline.records("recipes"),
    previewGrids(),
    response("assets/z30_tone_pack/builtin_presets.json").then((r) => r.json()),
  ]);
  if (bodyPack.gzipRows) {
    const packed = await response(bodyPack.gzipRows);
    bodyPack.presets = await new Response(packed.body.pipeThrough(new DecompressionStream("gzip"))).json();
  }
  for (const row of bodyPack.presets) {
    const payload = Z30Curve.fromBase64(row.payload);
    z30Presets.push({ id: "z30-" + row.id, name: row.name, name_en: row.cam,
      tags: [row.cat], scenes: [row.desc], description: row.desc, creator: "Z30 机身影调库",
      category: "z30", payload, z30: Z30Curve.decodePayload(payload) });
  }
  catalog.film_luts = films;
  const nikon = cloud.map(({ data, ...row }) => ({
    ...row,
    previewGrid: grids.get(row.id),
    spec: NikonPC.parse(Uint8Array.from(atob(data), (c) => c.charCodeAt(0))),
  }));
  const luts = await Promise.all(
    films.map(async (row) => {
      const res = await response(row.path);
      const cube = await Offline.parsePLUT(res.body);
      return { ...row, cube, previewGrid: cube.table };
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
$("choose").onclick = () => $("photoFile").click();
$("toStart").onclick = () => {
  setEditing(false);
  tab("filter");
};
$("resumeEdit").onclick = () => {
  setEditing(true);
  tab("filter");
  updateFrame();
};
$("backToEdit").onclick = () => tab("filter");
$("openComposer").onclick = () => launchComposer("watermark");
$("openCollage").onclick = () => launchComposer("collage");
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
  stagePress = { x: e.clientX, y: e.clientY, time: performance.now() };
  if (split) moveDivider(e);
  else {
    $("before").hidden = false;
    $("stage").classList.add("holding");
  }
};
$("stage").onpointermove = (e) => {
  if (split && e.currentTarget.hasPointerCapture(e.pointerId)) {
    moveDivider(e);
    return;
  }
  if (!stagePress || frameState.style !== "none" || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
  const dx = e.clientX - stagePress.x, dy = e.clientY - stagePress.y;
  if (Math.abs(dx) > 10 && Math.abs(dx) > 1.5 * Math.abs(dy)) {
    $("before").hidden = true;
  }
};
$("stage").onpointerup = (e) => {
  if (!stagePress) return;
  const dx = e.clientX - stagePress.x, dy = e.clientY - stagePress.y;
  const duration = performance.now() - stagePress.time;
  const swipe = Math.abs(dx) > 56 && Math.abs(dy) < 48 && duration < 450;
  if (swipe && !split && frameState.style === "none") selectSiblingLook(dx < 0 ? 1 : -1);
  stagePress = null;
};
$("stage").onlostpointercapture = () => {
  stagePress = null;
  $("stage").classList.remove("holding");
  compare(split);
  if (!split) updateFrame();
};
for (const key of ["strength", "brightness", "warmth"]) {
  $(key).onchange = () => { clearTimeout(pendingPreview); task(render)(); };
  $(key).oninput = () => {
    $("amount").value = $("strength").value + "%";
    throttlePreview(task(render));
  };
}
$("save").onclick = task(() => savePhoto(frameState.style === "none" ? "" : frameState.style));
document.querySelectorAll("#toolbar [data-tool]").forEach((button) => {
  button.onclick = () => setTool(button.dataset.tool);
});
$("search").oninput = drawLibrary;
$("z30Search").oninput = drawStrip;
$("import").onclick = () => $("recipeFiles").click();
$("recipeFiles").onchange = task(async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  await importFiles(files);
});
$("batch").onclick = task(batch);
$("batchFiles").onchange = task(async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  if (!files.length) return;
  const rows = [];
  for (const [id, file] of files.entries()) {
    const meta = await ExifFrame.read(file);
    const time = CullEngine.dateTime(meta.dateTimeOriginal) || localTime(file.lastModified);
    rows.push({ id, name: file.name, time, date: time.slice(0, 10), load: () => file,
      open: () => openPhoto(file, file.name), thumbnail: () => thumbnailBlob(file, file.name) });
  }
  localAlbum.clear();
  localAlbum.setRows(rows);
});
$("connect").onsubmit = (e) => {
  e.preventDefault();
  task(connect)(e);
};
$("browse").onclick = task(browse);
$("scan").onclick = task(scan);
$("ptpConnect").onsubmit = task(connectPtp);
$("ptpDisconnect").onclick = task(disconnectPtp);
$("ptpRefresh").onclick = task(() => refreshPtp());
$("ptpMore").onclick = task(() => refreshPtp(ptpOffset));
document.addEventListener("DOMContentLoaded", () => {
  setTool("looks");
  initFrames();
  if (location.hash === "#sync") tab("sync");
  task(init)();
});
