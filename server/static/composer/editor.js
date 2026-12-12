import { layout, paint, templates, templateStyle, clamp, pad } from "./render.js";
import { inSpread, spreadHit } from "./spread.js";
import { bindings, localDelta, localPoint, preset } from "./looks.js";
import { defaults, esc, btn, inspector, preferences, output, cameraList } from "./panels.js";
import {
  blank,
  catalog,
  encode,
  workspace,
  restorePack,
  installPack,
  installed,
  cameraBitmap,
  thumbnail,
  releaseArt,
  loadFont,
  motionPart,
  motionJpeg,
  videoSupported,
  animate,
} from "./media.js";

const host = document.createElement("div");
host.id = "composer";
document.body.append(host);
const root = host.attachShadow({ mode: "open" });
root.innerHTML =
  '<link rel="stylesheet" href="' +
  new URL("editor.css", import.meta.url) +
  '">' +
  '<dialog id="desk" aria-label="照片排版">' +
  '<div id="tools">' +
  btn("close", "‹ 返回") +
  "<strong>PicTune <i>排版</i></strong>" +
  '<div id="modes" class="tabs">' +
  ["机身", "水印", "拼图"]
    .map((name, i) => btn("mode", name, 'value="' + ["camera", "watermark", "collage"][i] + '"'))
    .join("") +
  "</div>" +
  btn("prefs", "偏好") +
  btn("save", "导出作品", 'class="accent"') +
  "</div>" +
  '<aside id="library"><div class="row"><strong>照片 <small id="count"></small></strong>' +
  btn("add", "＋ 添加") +
  "</div>" +
  '<div id="strip"></div><div id="actions">' +
  btn("prev", "←", 'aria-label="前移照片"') +
  btn("next", "→", 'aria-label="后移照片"') +
  btn("remove", "移除") +
  btn("undo", "撤销") +
  "</div></aside>" +
  '<div id="stage"><canvas id="preview" aria-label="排版预览"></canvas>' +
  '<div id="empty"><div class="mark">+</div><strong>打开照片，开始排版</strong><p>可一次导入多张照片，也可拖入文件</p>' +
  btn("add", "选择照片", 'class="accent"') +
  btn("demo", "试用样片") +
  "</div>" +
  '<div id="stageTools"><span id="status"></span>' +
  btn("play", "▶ 预览实况") +
  btn("zoomOut", "−", 'aria-label="缩小"') +
  btn("fit", "适应") +
  btn("zoomIn", "＋", 'aria-label="放大"') +
  "</div></div>" +
  '<aside id="settings"><div id="controls"></div></aside>' +
  '<div id="toast" role="status" hidden></div><div id="progress" hidden><span></span>' +
  btn("cancel", "中断") +
  "</div>" +
  '<input id="files" type="file" multiple accept="image/*,.nef,.tif,.tiff,.heic,.mp4,.mov" hidden>' +
  '<input id="backdrop" type="file" accept="image/*" hidden><input id="pack" type="file" accept=".ptgear" hidden>' +
  '<dialog id="panel"><div class="row"><h3></h3>' +
  btn("back", "关闭") +
  '</div><div id="panelBody"></div></dialog>' +
  "</dialog>";
const $ = (id) => root.getElementById(id),
  desk = $("desk"),
  canvas = $("preview"),
  panel = $("panel");
const q = (selector) => root.querySelector(selector);
const control = (id) => q('[data-do="' + id + '"]');
const localKey = "pictune.composer.v1";
const s = defaults();
s.grid = templateStyle("grid9");
s.overrides = {};
let photos = [],
  pos = 0,
  undo,
  bgFile,
  bgImage,
  options,
  lastPlan,
  lastItems = [],
  loaded = false;
let saveTimer,
  messageTimer,
  ticket = 0,
  frame = 0,
  job,
  picker,
  zoom = 1,
  move = [0, 0],
  currentKey;
let folder,
  swapping = false;
const previews = new Map();
const item = () => photos[pos];
const isGrid = () => s.mode === "collage";
const selected = (style = s, source = photos) => {
  if (!source.length) return [];
  if (style.mode !== "collage") return [source[pos]];
  if (inSpread(style)) return source.slice();
  const [, max] = templates[style.grid.template],
    start = source.length > max ? pos : 0;
  return source.slice(start, start + max);
};
const isLive = () => isGrid() && !inSpread(s) && selected().some((p) => p.motion);
const safe =
  (fn) =>
  async (...args) => {
    try {
      await fn(...args);
    } catch (e) {
      if (e.name !== "AbortError") notify(e.message || "操作失败");
    }
  };
function notify(text) {
  clearTimeout(messageTimer);
  const toast = $("toast");
  if (panel.open) panel.append(toast);
  else desk.append(toast);
  toast.textContent = text;
  toast.hidden = false;
  messageTimer = setTimeout(() => (toast.hidden = true), 4800);
}

function remember() {
  if (!s.prefs.sync && item()) item().style = copyStyle();
  const { out, prefs, mark } = s;
  try {
    localStorage.setItem(localKey, JSON.stringify({ out, prefs, signature: mark.signature }));
  } catch {
    notify("本机无法保存偏好");
  }
  clearTimeout(saveTimer);
  if (prefs.remember) saveTimer = setTimeout(saveDraft, 700);
}
function copyStyle() {
  return structuredClone({ body: s.body, mark: s.mark, film: s.film, date: s.date });
}
function styleFor(photo) {
  if (s.prefs.sync || !photo?.style || isGrid()) return s;
  const style = structuredClone(photo.style);
  style.mark.signature = s.mark.signature;
  return { ...s, ...style };
}
async function saveDraft() {
  try {
    await workspace({ photos: photos.map(({ url, ...p }) => p), pos, state: s, bgFile });
  } catch {
    notify("本机草稿写入失败，请检查可用空间");
  }
}
async function restore() {
  const data = JSON.parse(localStorage.getItem(localKey) || "{}");
  Object.assign(s.out, data.out);
  Object.assign(s.prefs, data.prefs);
  s.mark.signature = data.signature || "";
  if (s.prefs.remember) {
    const draft = await workspace();
    if (draft) {
      photos = draft.photos;
      pos = draft.pos;
      Object.assign(s, draft.state, { prefs: s.prefs, out: s.out });
      bgFile = draft.bgFile;
    }
  }
}

function updateProgress(value) {
  q("#progress span").textContent = value;
}
async function run(label, work, cancel = "中断") {
  if (job) return;
  job = new AbortController();
  const signal = job.signal;
  control("cancel").textContent = cancel;
  updateProgress(label);
  $("progress").hidden = false;
  desk.classList.add("busy");
  try {
    await work(signal);
  } finally {
    $("progress").hidden = true;
    desk.classList.remove("busy");
    job = null;
    schedule();
  }
}

function freePreview(photo) {
  previews.get(photo)?.close();
  previews.delete(photo);
  if (photo.url) URL.revokeObjectURL(photo.url);
  delete photo.url;
}
function clear() {
  photos.forEach(freePreview);
  photos = [];
  pos = 0;
  undo = null;
  bgFile = null;
  bgImage?.close();
  bgImage = null;
  s.body.background = "solid";
  currentKey = null;
}

async function add(blob, name, meta, motion, key) {
  let image;
  try {
    image = await createImageBitmap(blob);
  } catch (e) {
    if (/\.tiff?$/i.test(name) || blob.type === "image/tiff")
      image = await (await import("./tiff.js")).tiffBitmap(blob);
    else if (options.decode) image = await options.decode(blob);
    else throw e;
    const decoded = blank();
    decoded.width = image.width;
    decoded.height = image.height;
    decoded.getContext("2d").drawImage(image, 0, 0);
    blob = await encode(decoded, "image/png");
    decoded.width = 1;
  }
  try {
    const thumb = blank(),
      scale = Math.min(1, 256 / Math.max(image.width, image.height));
    thumb.width = Math.max(1, Math.round(image.width * scale));
    thumb.height = Math.max(1, Math.round(image.height * scale));
    thumb.getContext("2d").drawImage(image, 0, 0, thumb.width, thumb.height);
    const photo = {
      name,
      blob,
      meta,
      motion,
      key,
      thumb: await encode(thumb),
      width: image.width,
      height: image.height,
      aspect: image.width / image.height,
      pan: [0.5, 0.5],
      filmPan: [0.5, 0.5],
      edits: {},
    };
    photos.push(photo);
    return photo;
  } finally {
    image.close();
  }
}

async function importFiles(input) {
  const files = Array.from(input),
    videos = new Map();
  const key = (file) => file.name.replace(/\.[^.]+$/, "").toLowerCase();
  for (const file of files) if (/\.(mov|mp4)$/i.test(file.name)) videos.set(key(file), file);
  const stills = files.filter((file) => !/\.(mov|mp4)$/i.test(file.name));
  const start = photos.length,
    errors = [];
  await run("读取照片", async (signal) => {
    for (const [i, file] of stills.entries()) {
      if (signal.aborted) break;
      updateProgress("读取照片 " + (i + 1) + " / " + stills.length);
      try {
        const meta = await ExifFrame.read(file);
        await add(file, file.name, meta, videos.get(key(file)) || (await motionPart(file)));
      } catch {
        errors.push(file.name);
      }
    }
  });
  if (photos.length > start) pos = start;
  refresh(true);
  if (!stills.length) notify("请同时选择同名照片和 MOV / MP4");
  if (errors.length) notify("未能解码 " + errors.join("、"));
}

async function bitmap(photo, edge) {
  const longer = Math.max(photo.width, photo.height);
  const resize =
    longer > edge
      ? {
          [photo.width > photo.height ? "resizeWidth" : "resizeHeight"]: Math.max(1, Math.round(edge)),
          resizeQuality: "high",
        }
      : {};
  return createImageBitmap(photo.blob, resize);
}
async function assets(index, style = s) {
  const result = { index, stock: catalog.stocks[style.film.stock] };
  if (style.mode === "camera") {
    result.camera = catalog.cameras.find((c) => c.id === style.body.id);
    result.art = await cameraBitmap(result.camera);
    if (style.body.background === "image") {
      if (!bgFile) throw Error("请选择背景照片");
      bgImage ??= await createImageBitmap(bgFile);
      result.custom = bgImage;
    }
  } else if (style.mode === "watermark" && style.mark.layout !== "film") await loadFont(style.mark);
  return result;
}

function schedule() {
  ticket++;
  if (!frame && desk.open && !job)
    frame = requestAnimationFrame(() => {
      frame = 0;
      safe(render)();
    });
}
async function render() {
  const version = ticket,
    items = selected();
  if (opening || job || !desk.open || !items.length) return;
  if (s.mode === "camera" && !installed()) {
    canvas.hidden = true;
    $("status").textContent = "请下载或导入机身素材";
    return;
  }
  const w = Math.min(1500, Math.max(inSpread(s) ? 1200 : 720, $("stage").clientWidth * 1.6));
  let p = layout(Math.round(w), items, s);
  if (p.h > 2900) p = layout(Math.max(32, Math.floor((w * 2900) / p.h)), items, s);
  const art = await assets(photos.indexOf(items[0]));
  if (inSpread(s)) art.active = pos;
  const images = [];
  for (let i = 0; i < items.length; i++) {
    if (version !== ticket || job) return;
    const photo = items[i];
    let image = previews.get(photo);
    const edge = Math.min(1800, Math.ceil(Math.max(p.cells[i].w, p.cells[i].h) * (p.views ? 2 : 1.4)));
    if (!image || Math.max(image.width, image.height) < Math.min(edge, Math.max(photo.width, photo.height))) {
      const decoded = await bitmap(photo, edge);
      if (version !== ticket || job) {
        decoded.close();
        return;
      }
      image?.close();
      image = decoded;
    }
    previews.delete(photo);
    previews.set(photo, image);
    images.push(image);
  }
  if (version !== ticket || job) return;
  while (previews.size > Math.max(10, items.length)) {
    const oldest = previews.keys().next().value;
    previews.get(oldest).close();
    previews.delete(oldest);
  }
  paint(canvas, p, items, images, s, art, true);
  lastPlan = p;
  lastItems = items;
  canvas.hidden = false;
  canvas.dataset.mode = s.mode;
  canvas.dataset.version = version;
  $("status").textContent = p.views
    ? "跨页拼贴 · " + s.spread.pages + " 页"
    : isGrid()
      ? templates[s.grid.template][0] + " · " + items.length + " 张"
      : item().name;
}

function resetView() {
  zoom = 1;
  move = [0, 0];
  transform();
}
function transform() {
  canvas.style.transform = "translate(" + move[0] + "px," + move[1] + "px) scale(" + zoom + ")";
  control("fit").textContent = zoom === 1 ? "适应" : Math.round(zoom * 100) + "%";
}
function syncStrip() {
  const active = selected();
  $("count").textContent = photos.length;
  $("strip").innerHTML = photos
    .map((p, i) => {
      p.url ??= URL.createObjectURL(p.thumb);
      return btn(
        "select",
        '<img draggable="false" src="' +
          p.url +
          '" alt=""><span>' +
          pad(i + 1) +
          "</span>" +
          "<small>" +
          esc(p.name) +
          "</small>" +
          (p.motion ? "<i>LIVE</i>" : ""),
        'data-index="' +
          i +
          '" aria-label="' +
          esc(p.name) +
          '" class="' +
          (active.includes(p) ? "used" : "") +
          '" aria-pressed="' +
          (pos === i) +
          '"',
      );
    })
    .join("");
  control("undo").disabled = !undo;
  control("remove").disabled = !photos.length;
  control("prev").disabled = !pos;
  control("next").disabled = pos >= photos.length - 1;
  q('#strip [aria-pressed="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
function applyLook(style, path, id) {
  if (path === "spread.frame") {
    const { bg, gap, radius } = bindings[id];
    style.spread = { ...style.spread, frame: id, bg, gap, radius };
  } else if (path === "mark.mount" || path === "body.studio") {
    const group = path.split(".")[0];
    style[group] = { ...style[group], ...preset(group, id) };
  } else {
    const { before, after, title } = style.grid;
    style.grid = { ...templateStyle(id), before, after, title, ...style.overrides };
  }
}

// Render only from small local thumbnails, never decode all originals to
// populate the template chooser. Discard results for an old panel.
async function sampleCards() {
  const cards = root.querySelectorAll("canvas.sample");
  if (!cards.length) return;
  const thumbs = [...root.querySelectorAll("#strip img")];
  if (!thumbs.length) {
    const demo = new Image();
    demo.src = options.demo || "./samples/street.jpg";
    thumbs.push(demo);
  }
  const art = {};
  if (s.mode === "camera") {
    art.camera = catalog.cameras.find((c) => c.id === s.body.id);
    art.art = new Image();
    art.art.src = thumbnail(art.camera);
    await art.art.decode();
  }
  await Promise.all(thumbs.map((img) => img.decode()));
  if (!cards[0].isConnected) return;
  const source = photos.length
    ? photos
    : Array.from({ length: inSpread(s) ? 16 : 9 }, () => ({
        aspect: thumbs[0].naturalWidth / thumbs[0].naturalHeight,
        meta: {},
        edits: {},
      }));
  for (const card of cards) {
    const btn = card.closest("button");
    const style = { ...s };
    applyLook(style, btn.dataset.bind, btn.value);
    const items = selected(style, source);
    const images = items.map((photo) => thumbs[source.indexOf(photo) % thumbs.length]);
    const tile = inSpread(style) ? 0 : null;
    let plan = layout(192, items, style, tile);
    if (plan.h > 480) plan = layout(Math.max(1, Math.floor((192 * 480) / plan.h)), items, style, tile);
    if (plan.h < 1 || plan.h > 1500) continue;
    paint(card, plan, items, images, style, art, !!plan.nx);
  }
}

function refresh(reset = false) {
  swapping = false;
  if (isGrid() && photos.length && !s.spread.chosen) {
    s.spread.mode = photos.length > 9 ? "swipe" : "regular";
    const key =
      photos.length <= 5 ? "journal" : photos.length === 6 ? "gallery" : photos.length < 9 ? "proof" : "grid9";
    if (s.grid.template !== key) applyLook(s, "grid.template", key);
  }
  if (inSpread(s)) for (const photo of photos) photo.spreadPan ??= [0.5, 0.5];
  if (!s.prefs.sync && item() && item() !== activeStylePhoto) {
    if (item().style) {
      const signature = s.mark.signature;
      Object.assign(s, structuredClone(item().style));
      s.mark.signature = signature;
      s.ui.category = "all";
    }
    activeStylePhoto = item();
  }
  if (reset) {
    resetView();
    $("settings").scrollTop = 0;
  }
  picker = null;
  canvas.classList.remove("pick");
  desk.dataset.theme = s.prefs.theme;
  root.querySelectorAll("#modes button").forEach((b) => b.setAttribute("aria-pressed", b.value === s.mode));
  $("empty").hidden = !!photos.length;
  $("stageTools").hidden = !photos.length;
  control("save").disabled = !photos.length;
  control("play").hidden = !isLive();
  if (!photos.length) {
    canvas.hidden = true;
    lastPlan = null;
    lastItems = [];
  }
  syncStrip();
  $("controls").innerHTML = inspector(s, item());
  sampleCards().catch((e) => console.warn("无法预览模板", e));
  if (inSpread(s)) {
    $("spreadCount").textContent = photos.length + " 张照片 → " + s.spread.pages + " 页";
    control("swipe").disabled = !photos.length;
    control("swapSpread").disabled = photos.length < 2;
    if (item())
      q('[data-bind="photo.zoom"]').closest("label").querySelector("span").textContent = pad(pos + 1) + " 缩放";
    if (photos.some((p) => p.motion)) $("spreadLive").hidden = false;
  }
  schedule();
  remember();
}
let activeStylePhoto;

function exchange(from, to) {
  if (to < 0 || to >= photos.length) return;
  const [photo] = photos.splice(from, 1);
  photos.splice(to, 0, photo);
  pos = to;
  refresh();
}
function reorderFields(index, delta) {
  const order = s.mark.order;
  [order[index], order[index + delta]] = [order[index + delta], order[index]];
  refresh();
}
function choose(index) {
  if (!photos[index]) return;
  if (swapping && inSpread(s)) [photos[pos], photos[index]] = [photos[index], photos[pos]];
  pos = index;
  refresh();
}
function erase() {
  if (!item()) return;
  undo = { photo: item(), pos };
  freePreview(item());
  photos.splice(pos, 1);
  pos = Math.max(0, Math.min(pos, photos.length - 1));
  refresh();
}

function change(path, value, rebuild = true) {
  const [group, k] = path.split(".");
  if (path === "photo.zoom") {
    if (item()) item().focus = value / 100;
    schedule();
    remember();
    return;
  }
  if (group === "spread" || group === "grid") s.spread.chosen = true;
  if (group === "spread" && rebuild) resetView();
  if (["grid.template", "spread.frame", "mark.mount", "body.studio"].includes(path)) {
    applyLook(s, path, value);
    resetView();
  } else {
    if (group === "grid" && ["padding", "gap", "radius", "bg"].includes(k)) s.overrides[k] = value;
    s[group][k] = value;
  }
  if (path === "ui.category" && value !== "all")
    s.film.stock = String(catalog.stocks.findIndex((v) => v.category === value));
  if (path === "film.format" && value === "120") s.film.frame = Math.min(16, s.film.frame);
  if (path === "mark.font" && !installed() && value !== "system") {
    s.mark.font = "system";
    notify("请先下载或导入字体素材包");
  }
  if (path === "prefs.remember" && !value) safe(() => workspace(null))();
  if (path === "prefs.sync") {
    for (const photo of photos) photo.style = value ? null : copyStyle();
    activeStylePhoto = item();
  }
  if (group === "out") dimensions();
  if (group === "prefs") desk.dataset.theme = s.prefs.theme;
  if (rebuild && !panel.open) refresh();
  else {
    schedule();
    remember();
  }
}

function modal(title, body) {
  q("#panel h3").textContent = title;
  $("panelBody").innerHTML = body;
  panel.showModal();
}
async function swipe() {
  if (!inSpread(s) || !photos.length) return;
  if (photos.some((photo) => !previews.has(photo))) await render();
  const images = photos.map((p) => previews.get(p));
  if (images.some((v) => !v)) return notify("照片正在载入，请稍候");
  const pages = +s.spread.pages;
  const first = layout(720, photos, s, 0);
  modal(
    "连滑预览",
    '<div id="reader" aria-label="跨页拼贴" tabindex="0"></div>' +
      '<div class="row" id="readerNav">' +
      btn("pagePrev", "‹ 上一页") +
      '<strong aria-live="polite"></strong>' +
      btn("pageNext", "下一页 ›") +
      "</div>" +
      "<small>左右滑动检查接缝。发布时请按 01 到 " +
      pad(pages) +
      " 的顺序选图。</small>",
  );
  panel.classList.add("reading");
  panel.style.setProperty("--paper", first.w / first.h);
  const reader = $("reader"),
    prev = control("pagePrev"),
    next = control("pageNext");
  const refreshPage = () => {
    const index = clamp(Math.round(reader.scrollLeft / reader.clientWidth) || 0, 0, pages - 1);
    q("#readerNav strong").textContent = pad(index + 1) + " / " + pad(pages);
    prev.disabled = index === 0;
    next.disabled = index === pages - 1;
    return index;
  };
  const turn = (delta) =>
    reader.scrollTo({ left: (refreshPage() + delta) * reader.clientWidth, behavior: "smooth" });
  actions.pagePrev = () => turn(-1);
  actions.pageNext = () => turn(1);
  for (let i = 0; i < pages; i++) {
    const page = blank();
    page.setAttribute("aria-label", "第 " + (i + 1) + " 页");
    paint(page, layout(first.w, photos, s, i), photos, images, s, {});
    reader.append(page);
  }
  reader.onscroll = refreshPage;
  reader.onpointerdown = (e) => {
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    const start = reader.scrollLeft,
      x = e.clientX;
    reader.setPointerCapture(e.pointerId);
    reader.style.scrollSnapType = "none";
    reader.onpointermove = (m) => {
      reader.scrollLeft = start + x - m.clientX;
    };
    reader.onlostpointercapture = () => {
      reader.onpointermove = null;
      reader.style.scrollSnapType = "";
      turn(0);
    };
  };
  reader.focus();
  refreshPage();
}
panel.addEventListener("keydown", (e) => {
  if (!$("reader") || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  if (e.key === "ArrowLeft") actions.pagePrev();
  else actions.pageNext();
});
panel.addEventListener("close", () => {
  if (panel.open || !$("reader")) return;
  panel.classList.remove("reading");
  for (const c of root.querySelectorAll("#reader canvas")) c.width = 1;
  $("panelBody").replaceChildren();
  delete actions.pagePrev;
  delete actions.pageNext;
});

function outputs() {
  if (isGrid()) {
    const [, , , cols, rows] = templates[s.grid.template];
    const items = selected();
    if (inSpread(s)) return Array.from({ length: +s.spread.pages }, (_, tile) => ({ items, tile }));
    return cols ? Array.from({ length: cols * rows }, (_, tile) => ({ items, tile })) : [{ items }];
  }
  return (s.out.scope === "all" ? photos : [item()]).map((photo) => ({ items: [photo] }));
}
function dimensions() {
  if (!$("sizeInfo") || !item()) return;
  const targets = outputs(),
    { items, tile } = targets[0],
    p = layout(+s.out.width, items, styleFor(items[0]), tile);
  if ($("folder")) $("folder").textContent = folder?.name || "下载目录";
  $("sizeInfo").textContent =
    "共 " +
    targets.length +
    " 张 · " +
    (s.out.scope === "all" && !isGrid() ? "首张 " : "") +
    p.w +
    " × " +
    p.h +
    (targets.length > 1 && !folder && !window.Capacitor?.isNativePlatform?.()
      ? "。请允许浏览器下载多个文件。"
      : "");
}

async function motion(items, images, art, tile, signal, preview) {
  const output = preview ? canvas : blank();
  const p = layout(preview ? lastPlan.w : 1080, items, s, tile);
  const scale = Math.min(1, 1920 / p.h);
  let plan = scale === 1 ? p : layout(Math.round(p.w * scale), items, s, tile);
  if (!preview) {
    const width = plan.w;
    for (const candidate of [width, 1024, 960, 720, 540, 360, 240, 120]) {
      if (candidate > width) continue;
      plan = layout(candidate, items, s, tile);
      plan.w -= plan.w % 2;
      plan.h -= plan.h % 2;
      if (plan.w >= 2 && plan.h >= 2 && plan.h <= 1920 && (await videoSupported(plan.w, plan.h))) break;
      plan = null;
    }
    if (!plan) throw Error("设备不支持该比例的实况编码，请调整模板或关闭实况导出");
  }
  try {
    return await animate(
      items,
      output,
      (videos) => {
        paint(
          output,
          plan,
          items,
          videos.map((v, i) => v || images[i]),
          s,
          art,
          false,
        );
      },
      !preview,
      s.out.audio,
      signal,
    );
  } finally {
    if (!preview) output.width = 1;
  }
}
async function play() {
  if (!isLive() || !lastPlan) return;
  await run(
    "播放实况",
    async (signal) => {
      const items = selected();
      const art = await assets(pos);
      await motion(
        items,
        items.map((i) => previews.get(i)),
        art,
        null,
        signal,
        true,
      );
    },
    "停止",
  );
}

async function writeFile(jpg, name) {
  if (!folder) return options.save(jpg, name);
  let candidate = name;
  for (let i = 1; ; i++) {
    try {
      await folder.getFileHandle(candidate);
    } catch (e) {
      if (e.name === "NotFoundError") break;
      throw e;
    }
    candidate = name.replace(/\.jpg$/, " (" + i + ").jpg");
  }
  const handle = await folder.getFileHandle(candidate, { create: true });
  const writer = await handle.createWritable();
  try {
    await writer.write(jpg);
    await writer.close();
  } catch (e) {
    await writer.abort().catch(() => {});
    throw e;
  }
}

async function saveOne({ items, tile }, order, signal) {
  const style = styleFor(items[0]);
  const w = +s.out.width,
    plan = layout(w, items, style, tile),
    out = blank(),
    images = [];
  const animated = isLive() && s.out.motion;
  const name = items[0].name
    .replace(/\.[^.]*$/, "")
    .replace(/[^\w\u4e00-\u9fff.-]/g, "_")
    .slice(0, 60);
  const suffix = inSpread(s) ? "swipe" : isGrid() ? s.grid.template : s.mode;
  const filename = (animated ? "MVIMG_" : "") + name + "-PicTune-" + suffix + "-" + pad(order + 1) + ".jpg";
  if (plan.w * plan.h > 64000000 || plan.h > 32760) throw Error("画布过大，请减小导出宽度或分组拼接");
  try {
    const art = await assets(photos.indexOf(items[0]), style);
    const decode = (i) => {
      signal.throwIfAborted();
      const photo = items[i];
      const r = plan.cells[i],
        scale =
          Math.max((r.w * (plan.nx || 1)) / photo.width, (r.h * (plan.ny || 1)) / photo.height) *
          (r.focus || 1);
      return bitmap(photo, Math.ceil(scale * Math.max(photo.width, photo.height)));
    };
    if (plan.views) await paint(out, plan, items, decode, style, art);
    else {
      for (let i = 0; i < items.length; i++) images.push(await decode(i));
      signal.throwIfAborted();
      paint(out, plan, items, images, style, art);
    }
    signal.throwIfAborted();
    let jpg = await encode(out, "image/jpeg", s.out.quality / 100);
    out.width = out.height = 1;
    if (animated) jpg = motionJpeg(jpg, await motion(items, images, art, tile, signal, false));
    signal.throwIfAborted();
    await writeFile(jpg, filename);
    if (art.camera) {
      const id = art.camera.id;
      s.prefs.recent = [id, ...s.prefs.recent.filter((v) => v !== id)].slice(0, 12);
      remember();
    }
  } finally {
    images.forEach((image) => image.close());
    out.width = out.height = 1;
  }
}

async function save() {
  if (!photos.length || job) return;
  panel.close();
  const targets = outputs();
  await run(
    "准备导出",
    async (signal) => {
      let done = 0;
      const errors = [];
      for (const [i, target] of targets.entries()) {
        if (signal.aborted) break;
        updateProgress("导出 " + (i + 1) + " / " + targets.length);
        try {
          await saveOne(target, i, signal);
          done++;
        } catch (e) {
          if (!signal.aborted) errors.push(e.message);
          if (isGrid() || /取消/.test(e.message)) break;
        }
      }
      notify(
        (signal.aborted ? "已中断，保留 " : "已导出 ") +
          done +
          " / " +
          targets.length +
          " 张" +
          (errors.length ? " · " + errors[0] : ""),
      );
    },
    "中断导出",
  );
}

async function install(blob) {
  panel.close();
  await run("准备安装素材", async (signal) => {
    await installPack(blob, (v) => updateProgress("下载素材 " + v), signal);
    refresh();
    notify("95 款机身与 3 套字体已就绪");
  });
}
function close() {
  clearTimeout(saveTimer);
  if (s.prefs.remember) saveDraft();
  desk.close();
  ticket++;
  previews.forEach((image) => image.close());
  previews.clear();
  releaseArt();
  bgImage?.close();
  bgImage = null;
  canvas.width = 1;
  canvas.hidden = true;
  document.documentElement.style.overflow = previousOverflow;
  delete canvas.dataset.version;
  delete canvas.dataset.mode;
}
const actions = {
  close,
  swipe,
  play,
  remove: erase,
  export: save,
  back: () => panel.close(),
  cancel: () => job?.abort(),
  add: () => $("files").click(),
  background: () => $("backdrop").click(),
  loadPack: () => $("pack").click(),
  install: () => install(),
  select: (b) => choose(+b.dataset.index),
  directory: async () => {
    folder = await window.showDirectoryPicker({ mode: "readwrite" });
    dimensions();
  },
  prev: () => exchange(pos, pos - 1),
  next: () => exchange(pos, pos + 1),
  up: (b) => reorderFields(+b.dataset.index, -1),
  down: (b) => reorderFields(+b.dataset.index, 1),
  undo: () => {
    if (undo) {
      pos = undo.pos;
      photos.splice(pos, 0, undo.photo);
      undo = null;
      refresh();
    }
  },
  clear: () => {
    if (!photos.length || confirm("清空排版区的全部照片？原文件不受影响。")) {
      clear();
      refresh(true);
      panel.close();
    }
  },
  mode: (b) => {
    s.mode = b.value;
    refresh(true);
  },
  demo: async () => {
    const file = options.demo || "./samples/street.jpg";
    const blob = await (await fetch(file)).blob();
    await importFiles([new File([blob], "PicTune.jpg", { type: blob.type })]);
  },
  camera: (b) => {
    const id = b.dataset.id;
    s.body.id = id;
    const scroll = $("cameras").scrollTop;
    refresh();
    $("cameras").scrollTop = scroll;
  },
  favorite: () => {
    const a = s.prefs.favorites,
      i = a.indexOf(s.body.id);
    if (i === -1) a.push(s.body.id);
    else a.splice(i, 1);
    refresh();
  },
  pick: (b) => {
    if (!item() || canvas.hidden) return notify("请先打开照片");
    picker = b.dataset.color;
    canvas.classList.add("pick");
    notify("点按画面取色");
  },
  resetGrid: () => {
    s.overrides = {};
    s.grid = templateStyle(s.grid.template);
    refresh();
  },
  resetSpread: () => {
    s.spread = { ...defaults().spread, mode: "swipe", chosen: true };
    actions.resetCrop();
  },
  swapSpread: (button) => {
    swapping = !swapping;
    button.textContent = swapping ? "取消互换" : "互换位置";
    button.classList.toggle("accent", swapping);
    $("spreadCount").textContent = swapping
      ? "点选另一张照片"
      : photos.length + " 张照片 → " + s.spread.pages + " 页";
  },
  resetCrop: () => {
    for (const p of photos) {
      p[inSpread(s) ? "spreadPan" : isGrid() ? "pan" : "filmPan"] = [0.5, 0.5];
      if (inSpread(s)) p.focus = 1;
    }
    resetView();
    if (inSpread(s)) return refresh();
    schedule();
    remember();
  },
  restoreExif: () => {
    if (item()) item().edits = {};
    refresh();
  },
  advance: () => {
    s.film.advance++;
    schedule();
    remember();
  },
  seed: () => {
    s.film.seed++;
    schedule();
    remember();
  },
  fit: resetView,
  zoomIn: () => setZoom(zoom * 1.3),
  zoomOut: () => setZoom(zoom / 1.3),
  prefs: () => modal("排版偏好", preferences(s)),
  update: async () => {
    const status = $("version");
    status.textContent = "查询 GitHub Releases…";
    try {
      const response = await fetch("https://api.github.com/repos/LameGz/pictune/releases/latest", {
        referrerPolicy: "no-referrer",
      });
      if (!response.ok) throw Error();
      status.innerHTML =
        '最新发布 · <a target="_blank" rel="noopener noreferrer" href="https://github.com/LameGz/pictune/releases/latest">' +
        esc((await response.json()).tag_name) +
        "</a>";
    } catch {
      status.textContent = "无法读取版本，请检查网络或前往仓库查看。";
    }
  },
  save: () => {
    if (!photos.length) return;
    modal("导出作品", output(s, photos.length, isLive()));
    dimensions();
  },
};

root.addEventListener(
  "click",
  safe(async (e) => {
    const b = e.target.closest("button");
    if (!b || (job && b.dataset.do !== "cancel")) return;
    if (b.dataset.bind) change(b.dataset.bind, b.value);
    if (b.dataset.do) await actions[b.dataset.do](b);
  }),
);
root.addEventListener("input", (e) => {
  const input = e.target;
  if (input.id === "cameraSearch") {
    s.ui.search = input.value;
    $("cameras").innerHTML = cameraList(s);
  } else if (input.dataset.exif) {
    const k = input.dataset.exif;
    if (k === "signature") s.mark.signature = input.value;
    else if (item()) item().edits[k] = input.value;
    else return;
    if (input.value && !s.mark.visible.includes(k)) {
      s.mark.visible.push(k);
      q('[data-visible="' + k + '"]').checked = true;
    }
    schedule();
    remember();
  } else if (input.dataset.visible) {
    const k = input.dataset.visible;
    s.mark.visible = input.checked ? [...s.mark.visible, k] : s.mark.visible.filter((v) => v !== k);
    schedule();
    remember();
  } else if (input.dataset.bind) {
    const value =
      input.type === "range" ? +input.value : input.type === "checkbox" ? input.checked : input.value;
    if (input.type === "range")
      input.nextElementSibling.textContent = value + input.nextElementSibling.dataset.unit;
    change(input.dataset.bind, value, input.matches('select,input[type="checkbox"]'));
  }
});
for (const id of ["files", "pack", "backdrop"])
  $(id).onchange = safe(async (e) => {
    const files = Array.from(e.target.files);
    e.target.value = "";
    if (!files.length) return;
    if (id === "files") await importFiles(files);
    if (id === "pack") await install(files[0]);
    if (id === "backdrop") {
      const image = await createImageBitmap(files[0]);
      bgImage?.close();
      bgImage = image;
      bgFile = files[0];
      s.body.background = "image";
      refresh();
    }
  });
for (const event of ["drop", "dragover", "paste"])
  desk.addEventListener(
    event,
    safe(async (e) => {
      e.stopPropagation();
      if (job || panel.open || e.target.matches("input")) return;
      e.preventDefault();
      const data = e.dataTransfer || e.clipboardData;
      if (event !== "dragover" && data.files.length) await importFiles(data.files);
    }),
  );
desk.addEventListener("cancel", (e) => {
  if (e.target !== desk) return;
  e.preventDefault();
  if (job) job.abort();
  else close();
});
document.addEventListener(
  "keydown",
  safe(async (e) => {
    if (!desk.open || job || panel.open || e.composedPath()[0].matches("input,select,textarea")) return;
    const key = e.key.toLowerCase();
    const action =
      e.ctrlKey || e.metaKey
        ? { o: actions.add, e: actions.save, s: save, z: actions.undo }[key]
        : {
            arrowleft: () => choose(pos - 1),
            arrowright: () => choose(pos + 1),
            delete: erase,
            backspace: erase,
          }[key];
    if (action) {
      e.preventDefault();
      await action();
    }
  }),
);

let sorting;
$("strip").onpointerdown = (e) => {
  const card = e.target.closest("[data-index]");
  if (!card) return;
  const start = () => {
    sorting = { index: +card.dataset.index, id: e.pointerId, card };
    card.setPointerCapture(e.pointerId);
    card.classList.add("moving");
  };
  if (e.pointerType === "mouse") start();
  else {
    const timer = setTimeout(start, 350);
    const cancel = () => clearTimeout(timer);
    for (const type of ["pointerup", "pointercancel", "pointerleave"])
      card.addEventListener(type, cancel, { once: true });
  }
};
$("strip").onpointermove = (e) => {
  if (sorting) {
    const target = root.elementFromPoint(e.clientX, e.clientY)?.closest("[data-index]");
    q("#strip .target")?.classList.remove("target");
    if (target) target.classList.add("target");
  }
};
$("strip").onpointercancel = $("strip").onpointerup = (e) => {
  if (!sorting) return;
  const target = root.elementFromPoint(e.clientX, e.clientY)?.closest("[data-index]");
  sorting.card.classList.remove("moving");
  q("#strip .target")?.classList.remove("target");
  if (e.type === "pointerup" && target && sorting.card !== target)
    exchange(sorting.index, +target.dataset.index);
  sorting = null;
};

function setZoom(n) {
  zoom = clamp(n, 1, 8);
  if (zoom === 1) move = [0, 0];
  transform();
}
canvas.onwheel = (e) => {
  e.preventDefault();
  setZoom(zoom * Math.exp(-e.deltaY * 0.001));
};
const pointers = new Map();
let drag, pinch, tap;
function cellAt(e) {
  if (!lastPlan) return {};
  const b = canvas.getBoundingClientRect(),
    x = ((e.clientX - b.left) * canvas.width) / b.width,
    y = ((e.clientY - b.top) * canvas.height) / b.height;
  const index = lastPlan.views
    ? spreadHit(lastPlan, x, y)
    : lastPlan.cells.findIndex((r) => {
        const [px, py] = localPoint(x, y, r);
        return px >= r.x && px <= r.x + r.w && py >= r.y && py <= r.y + r.h;
      });
  return { x, y, r: lastPlan.cells[index], photo: lastItems[index] };
}
function distance() {
  const [a, b] = pointers.values();
  return Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY);
}
canvas.onpointerdown = (e) => {
  if (job) return;
  const { x, y, r, photo } = cellAt(e);
  if (picker) {
    const color = canvas.getContext("2d").getImageData(x, y, 1, 1).data;
    change(picker, "#" + Array.from(color.slice(0, 3), (c) => c.toString(16).padStart(2, "0")).join(""));
    return;
  }
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, e);
  if (pointers.size === 2) {
    pinch = { zoom, distance: distance() || 1 };
    drag = null;
    return;
  }
  if (lastPlan?.views && photo && swapping) {
    choose(photos.indexOf(photo));
    tap = drag = null;
    return;
  }
  if (lastPlan?.views && photo && photo !== item() && zoom === 1) choose(photos.indexOf(photo));
  if (tap && performance.now() - tap.t < 320 && Math.hypot(x - tap.x, y - tap.y) < 35) {
    if (r?.crop) photo[r.crop] = [0.5, 0.5];
    if (lastPlan?.views && photo) {
      photo.focus = 1;
      refresh();
    }
    resetView();
    schedule();
    remember();
    tap = null;
    return;
  }
  tap = { x, y, t: performance.now() };
  drag = { x: e.clientX, y: e.clientY, move, r, photo, pan: r?.crop && photo[r.crop] };
};
canvas.onpointermove = (e) => {
  if (!pointers.has(e.pointerId)) return;
  pointers.set(e.pointerId, e);
  if (pointers.size === 2) return setZoom((pinch.zoom * distance()) / pinch.distance);
  if (!drag) return;
  const { r, photo, pan } = drag;
  const dx = e.clientX - drag.x,
    dy = e.clientY - drag.y;
  if (zoom > 1) {
    move = [drag.move[0] + dx, drag.move[1] + dy];
    transform();
  } else if (pan) {
    const [sx, sy] = localDelta(dx, dy, r);
    const scale = canvas.width / canvas.getBoundingClientRect().width;
    const ax = Math.max(r.w, r.h * photo.aspect) * (r.focus || 1) - r.w,
      ay = Math.max(r.h, r.w / photo.aspect) * (r.focus || 1) - r.h;
    photo[r.crop] = [
      ax > 1 ? clamp(pan[0] - (sx * scale) / ax) : pan[0],
      ay > 1 ? clamp(pan[1] - (sy * scale) / ay) : pan[1],
    ];
    schedule();
  }
};
canvas.onpointerup = canvas.onpointercancel = (e) => {
  pointers.delete(e.pointerId);
  drag = null;
  remember();
};
new ResizeObserver(() => schedule()).observe($("stage"));

let previousOverflow,
  opening = false;
export async function openComposer(config) {
  if (opening || desk.open) return;
  opening = true;
  options = config;
  try {
    if (!loaded) {
      await safe(restore)();
      loaded = true;
    }
    previousOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    desk.showModal();
    await safe(() => run("读取排版素材", restorePack))();
    if (!installed() && s.mark.font !== "system") s.mark.font = "system";
    const current = config.current;
    if (current && current.key !== currentKey) {
      await safe(() =>
        run("读取当前成片", async (signal) => {
          const blob = await current.read();
          signal.throwIfAborted();
          await add(blob, current.name, current.meta, await motionPart(current.original || blob), current.key);
          currentKey = current.key;
          pos = photos.length - 1;
        }),
      )();
    }
    refresh(true);
  } finally {
    opening = false;
  }
}
