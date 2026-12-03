"use strict";

function nativeBlob(uri) {
  return response(window.Capacitor.convertFileSrc(uri)).then((result) => result.blob());
}

function namedOriginal(blob, name) {
  const kind = CullEngine.kind(name);
  const mime = kind === "nef" ? "image/x-nikon-nef" : kind === "jpg" ? "image/jpeg" : blob.type;
  return mime === blob.type ? blob : new Blob([blob], { type: mime });
}

function cameraRow(row) {
  const time = CullEngine.dateTime(row.captureDate);
  return { id: row.handle, name: row.filename, time, date: time.slice(0, 10),
    folder: String(row.storageId ?? "") };
}

function localTime(time) {
  if (!time || !Number.isFinite(+new Date(time))) return "";
  const d = new Date(time);
  return dateLabel(time) + "T" + [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, "0")).join(":");
}

let cullStars;
try { cullStars = new Set(JSON.parse(localStorage.getItem("pocket-photo-stars") || "[]")); }
catch { cullStars = new Set(); }

class CullAlbum {
  constructor(source, dateMenu) {
    this.source = source;
    this.tools = $(source + "Cull");
    this.root = $(source + "Album");
    this.dateMenu = dateMenu;
    this.filter = "all";
    this.selected = new Set();
    this.saved = new Set();
    this.thumbs = new Map();
    this.cards = [];
    this.nodes = new Map();
    this.queue = Promise.resolve();
    this.generation = 0;
    this.observer = new IntersectionObserver((entries) => {
      for (const { target, isIntersecting } of entries) {
        if (!isIntersecting) continue;
        this.observer.unobserve(target);
        this.thumbnail(target.card);
      }
    }, { rootMargin: "120px" });
    this.filters = new Map([["all", "全部"], ["recommended", "仅推荐"], ["starred", "已星标"],
      ["sharp", "隐藏模糊"]].map(([key, label]) => [key, button(label, () => {
      this.filter = key;
      this.update();
    }, "pill")]));
    this.preference = el("select");
    this.preference.replaceChildren(new Option("优先 JPG", "jpg"), new Option("优先 NEF", "nef"),
      new Option("同时导入两者", "both"));
    this.preference.value = localStorage.getItem("pocket-originals") || "jpg";
    this.preference.onchange = () => {
      localStorage.setItem("pocket-originals", this.preference.value);
      this.update();
    };
    if (!this.preference.value) this.preference.value = "jpg";
    this.recommend = button("一键全选推荐", () => this.selectRecommended());
    this.save = button("保存所选原片", () => this.saveSelected(), "primary");
    this.status = el("p", "", "compat-note");
    this.status.setAttribute("role", "status");
    const chips = el("div", null, "rail cull-chips");
    chips.append(...this.filters.values());
    const pref = el("label", "导入偏好 ");
    pref.append(this.preference);
    const actions = el("div", null, "cull-actions");
    actions.append(this.recommend, this.save);
    this.tools.append(chips, pref, actions, this.status);
    this.tools.hidden = true;
    if (dateMenu) dateMenu.onchange = () => this.draw();
  }

  clear() {
    this.resetThumbnails();
    this.selected.clear();
    this.saved.clear();
    this.cards = [];
    this.nodes.clear();
    this.root.replaceChildren();
    this.tools.hidden = true;
    this.status.textContent = "";
    if (this.dateMenu) this.dateMenu.replaceChildren(new Option("全部日期", ""));
  }

  resetThumbnails() {
    ++this.generation;
    this.observer.disconnect();
    for (const entry of this.thumbs.values()) if (entry.url) URL.revokeObjectURL(entry.url);
    this.thumbs.clear();
  }

  setRows(rows) {
    this.cards = CullEngine.pair(rows);
    this.tools.hidden = !this.cards.length;
    if (this.dateMenu) {
      const date = this.dateMenu.value, dates = new Set(this.cards.map((card) => card.date));
      this.dateMenu.replaceChildren(new Option("全部日期", ""), ...[...dates].map((key) => new Option(key, key)));
      this.dateMenu.value = dates.has(date) ? date : "";
    }
    this.draw();
  }

  dated() {
    const date = this.dateMenu?.value;
    return date ? this.cards.filter((card) => card.date === date) : this.cards;
  }

  draw() {
    this.observer.disconnect();
    this.nodes.clear();
    this.root.replaceChildren();
    let day, grid;
    for (const card of this.dated()) {
      if (card.date !== day) {
        day = card.date;
        grid = el("div", null, "album cull-grid");
        const heading = el("h3", day);
        this.root.append(heading, grid);
      }
      const cell = el("article", null, "cull-card");
      const img = el("img");
      img.alt = "";
      const open = button(card.first.name, async () => {
        const [row] = CullEngine.originals(card, this.preference.value);
        open.disabled = true;
        try { await row.open(); }
        finally { open.disabled = false; }
      }, "cull-photo");
      open.prepend(img);
      open.title = card.members.map((row) => row.name).join(" + ");
      const marks = el("div", null, "cull-marks");
      if (card.paired) marks.append(el("span", "JPG+NEF", "cull-badge"));
      const rank = el("span", "", "cull-badge cull-rank");
      marks.append(rank);
      const controls = el("div", null, "cull-flags");
      const selected = this.flag("选择 " + card.first.name, "选择", (checked) => {
        checked ? this.selected.add(card.key) : this.selected.delete(card.key);
        this.update();
      });
      const star = this.flag("星标 " + card.first.name, "☆", (checked) => {
        const key = this.starKey(card);
        checked ? cullStars.add(key) : cullStars.delete(key);
        localStorage.setItem("pocket-photo-stars", JSON.stringify([...cullStars]));
        this.update();
      });
      controls.append(selected.label, star.label);
      cell.append(open, marks, controls);
      grid.append(cell);
      this.nodes.set(card.key, { cell, rank, img, selected, star });
      const entry = this.thumbs.get(card.key);
      if (entry?.url) img.src = entry.url;
      else if (!entry) this.observer.observe(Object.assign(img, { card }));
    }
    if (!this.cards.length) this.root.append(el("p", "该相册暂无照片"));
    this.update();
  }

  flag(name, text, change) {
    const label = el("label"), input = el("input"), caption = el("span", text);
    input.type = "checkbox";
    input.setAttribute("aria-label", name);
    input.onchange = () => change(input.checked);
    label.append(input, caption);
    return { label, input, caption };
  }

  starKey(card) { return this.source + ":" + card.key; }

  rankings() {
    return CullEngine.rank(this.cards, new Map([...this.thumbs].map(([key, entry]) => [key, entry.score])));
  }

  update() {
    const ranks = this.rankings();
    for (const [key, chip] of this.filters) chip.setAttribute("aria-pressed", String(key === this.filter));
    for (const card of this.dated()) {
      const node = this.nodes.get(card.key), rank = ranks.get(card.key);
      if (!node) continue;
      const starred = cullStars.has(this.starKey(card));
      node.star.input.checked = starred;
      node.star.caption.textContent = starred ? "★" : "☆";
      node.selected.input.checked = this.selected.has(card.key);
      node.rank.hidden = !rank || (!rank.recommended && rank.burstSize < 2);
      if (rank) {
        node.rank.textContent = rank.recommended ? (rank.burstSize > 1 ? "最清晰" : "推荐") : "连拍 " + rank.burstSize;
        node.rank.title = "清晰度 " + Math.round(rank.sharpness);
        node.rank.classList.toggle("recommended", rank.recommended);
      }
      node.cell.hidden = this.filter === "recommended" && !rank?.recommended ||
        this.filter === "starred" && !starred || this.filter === "sharp" && !!rank?.blurry;
    }
    for (const grid of this.root.querySelectorAll(".cull-grid")) {
      const empty = ![...grid.children].some((card) => !card.hidden);
      grid.hidden = grid.previousElementSibling.hidden = empty;
    }
    const count = this.chosen().length;
    this.save.textContent = "保存所选原片" + (count ? " · " + count : "");
    this.save.disabled = !count || Boolean(this.busy);
    this.recommend.disabled = Boolean(this.busy);
  }

  chosen() {
    return this.cards.filter((card) => this.selected.has(card.key))
      .flatMap((card) => CullEngine.originals(card, this.preference.value))
      .filter((row) => !this.saved.has(row.id));
  }

  thumbnail(card) {
    const known = this.thumbs.get(card.key);
    if (known) return known.promise;
    const generation = this.generation, entry = {};
    entry.promise = this.queue.then(async () => {
      if (generation !== this.generation) return;
      for (const row of card.members) {
        try {
          const blob = await row.thumbnail();
          if (generation !== this.generation) return;
          const bitmap = await createImageBitmap(blob);
          try {
            if (generation !== this.generation) return;
            this.scoreCanvas ||= Offline.canvas(64, 64);
            const ctx = this.scoreCanvas.getContext("2d", { willReadFrequently: true });
            ctx.drawImage(bitmap, 0, 0, 64, 64);
            entry.score = CullEngine.score(ctx.getImageData(0, 0, 64, 64).data, 64, 64);
            entry.url = URL.createObjectURL(blob);
          } finally { bitmap.close(); }
          const img = this.nodes.get(card.key)?.img;
          if (img) img.src = entry.url;
          this.update();
          return;
        } catch {
          // If one member has no usable preview, try the other member of the pair.
        }
      }
      const img = this.nodes.get(card.key)?.img;
      if (img && generation === this.generation) img.alt = "点按读取照片";
    });
    this.thumbs.set(card.key, entry);
    this.queue = entry.promise;
    return entry.promise;
  }

  async selectRecommended() {
    const cards = this.dated(), generation = this.generation;
    this.busy = true;
    this.status.textContent = "正在分析已列出的缩略图…";
    this.update();
    try {
      await Promise.all(cards.map((card) => this.thumbnail(card)));
      if (generation !== this.generation) return;
      const ranks = this.rankings();
      const picks = cards.filter((card) => ranks.get(card.key)?.recommended);
      for (const card of picks) this.selected.add(card.key);
      this.status.textContent = picks.length ? "已选择 " + picks.length + " 张推荐照片" : "当前日期暂无推荐照片";
    } finally {
      this.busy = false;
      this.update();
    }
  }

  async saveSelected() {
    const rows = this.chosen();
    const generation = this.generation;
    let count = 0;
    this.busy = true;
    this.update();
    try {
      for (const row of rows) {
        if (generation !== this.generation) break;
        this.status.textContent = "正在保存 " + (count + 1) + " / " + rows.length + " · " + row.name;
        if (row.save) await row.save();
        else await saveBlob(namedOriginal(await row.load(), row.name), row.name);
        ++count;
        if (generation !== this.generation) return;
        this.saved.add(row.id);
        const card = this.cards.find((card) => card.members.includes(row));
        if (card && CullEngine.originals(card, this.preference.value).every((member) => this.saved.has(member.id)))
          this.selected.delete(card.key);
      }
      if (generation === this.generation) this.status.textContent = "已保存 " + count + " 个原片";
    } catch (error) {
      if (generation === this.generation)
        this.status.textContent = "已保存 " + count + " / " + rows.length + " 个原片 · " + error.message;
    } finally {
      this.busy = false;
      this.update();
    }
  }
}

const usbAlbum = new CullAlbum("usb", $("usbDate"));
const wifiAlbum = new CullAlbum("ptp", $("ptpDate"));
const localAlbum = new CullAlbum("local");
let usbCount = 0, usbRows = [], usbGeneration = 0, usbListener;

async function usbTemporary(plugin, result, use) {
  try { return await use(result); }
  finally { await plugin.releasePhoto({ uri: result.uri }).catch(() => {}); }
}

function usbRow(plugin, item) {
  const row = cameraRow(item), handle = item.handle;
  const captured = usbGeneration;
  return { ...row,
    async open() {
      try {
        $("usbStatus").textContent = "正在下载 " + row.name;
        const result = await plugin.downloadPhoto({ handle });
        await usbTemporary(plugin, result, async ({ uri }) => {
          const blob = await nativeBlob(uri);
          if (captured === usbGeneration) await openPhoto(blob, row.name);
        });
      } finally {
        $("usbProgress").hidden = true;
        if (captured === usbGeneration) $("usbStatus").textContent = "已连接 · Nikon Z 30";
      }
    },
    async save() {
      try {
        const result = await plugin.downloadPhoto({ handle });
        await usbTemporary(plugin, result, ({ uri, mime }) => {
          if (captured === usbGeneration) return native("PhotoExport").save({ uri, name: row.name, mime });
        });
      } finally { $("usbProgress").hidden = true; }
    },
    async thumbnail() {
      const result = await plugin.getThumb({ handle, large: true });
      if (result.dataUrl) return (await response(result.dataUrl)).blob();
      return usbTemporary(plugin, result, async ({ uri }) => thumbnailBlob(await nativeBlob(uri), row.name));
    },
  };
}

async function thumbnailBlob(blob, name) {
  const { bitmap } = await photoInput(blob, name, 192);
  try {
    const canvas = Offline.resized(bitmap, 192);
    try { return await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.84)); }
    finally { canvas.width = canvas.height = 1; }
  } finally { bitmap.close(); }
}

async function listUsb(offset = 0) {
  const plugin = native("NikonPtpUsb"), generation = usbGeneration;
  const previous = $("usbDate").value;
  if (!offset) {
    usbAlbum.clear();
    usbRows = [];
  }
  $("usbRefresh").disabled = $("usbMore").disabled = true;
  $("usbStatus").textContent = "正在读取相机照片…";
  try {
    const result = await plugin.listPhotos({ offset, limit: 200 });
    if (generation !== usbGeneration) return;
    const merged = new Map([...usbRows, ...result.photos.map((item) => usbRow(plugin, item))]
      .map((row) => [row.id, row]));
    usbRows = [...merged.values()];
    usbCount = offset + result.photos.length;
    usbAlbum.setRows(usbRows);
    if (previous && [...$("usbDate").options].some((option) => option.value === previous)) {
      $("usbDate").value = previous;
      usbAlbum.draw();
    }
    $("usbMore").hidden = !result.hasMore;
    $("usbStatus").textContent = "已连接 · Nikon Z 30 · 已列出 " + usbRows.length + " 个文件";
  } catch (error) {
    if (generation === usbGeneration) $("usbStatus").textContent = error.message;
    throw error;
  } finally {
    $("usbRefresh").disabled = $("usbMore").disabled = false;
  }
}

async function connectUsb() {
  const plugin = native("NikonPtpUsb");
  if (!plugin) throw Error("USB-C 直连需要在 Android APK 中使用");
  $("usbConnect").disabled = true;
  $("usbStatus").textContent = "正在连接 Z30…";
  try {
    const status = await plugin.getStatus();
    if (!status.devices?.length) throw Error("未检测到 Nikon Z30，请检查 USB-C 数据线和相机电源");
    if (!status.devices[0].permission && !(await plugin.requestPermission()).granted)
      throw Error("需要允许访问 Nikon Z30 USB 设备");
    if (!usbListener) usbListener = await plugin.addListener("downloadProgress", (progress) => {
      const bar = $("usbProgress");
      bar.hidden = false;
      bar.value = progress.received / progress.total;
      $("usbStatus").textContent = progress.filename + " · " + Math.round(bar.value * 100) + "%";
    });
    await plugin.connectCamera();
    $("usbConnect").hidden = true;
    $("usbConnected").hidden = false;
    await listUsb();
  } catch (error) {
    $("usbStatus").textContent = error.message;
    throw error;
  } finally { $("usbConnect").disabled = false; }
}

$("usbConnect").onclick = task(connectUsb);
$("usbRefresh").onclick = task(() => listUsb());
$("usbMore").onclick = task(() => listUsb(usbCount));
$("usbDisconnect").onclick = task(async () => {
  ++usbGeneration;
  usbAlbum.clear();
  usbRows = [];
  try { await native("NikonPtpUsb").disconnect(); }
  finally {
    $("usbConnect").hidden = false;
    $("usbConnected").hidden = $("usbProgress").hidden = $("usbMore").hidden = true;
    $("usbStatus").textContent = "未连接";
  }
});
if (!native("NikonPtpUsb")) $("usbStatus").textContent = "在 Android APK 中连接 Z30";
