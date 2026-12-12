"use strict";
let catalog,
  connected = false,
  hostBase = localStorage.getItem("picTuneHost") || "",
  activeTab = "library";
let activeAsset = null,
  hostLook = "",
  localPhoto = null,
  sse,
  selectedDate = "",
  favoritesOnly = false;
const lookHistory = new Map();
let swRegistration,
  libraryTicket = 0,
  previewTicket = 0,
  localRevision = 0,
  installPrompt;
const api = "/api/v2",
  safeRun = (work) => task("正在处理…", work);
const button = (parent, label, work) => {
  const b = node("button", label, parent);
  b.onclick = () => safeRun(work);
  return b;
};
const actions = (parent) => {
  const el = node("div", null, parent);
  el.className = "actions";
  return el;
};
const tile = (parent) => {
  const el = node("article", null, parent);
  el.className = "tile";
  return el;
};
const uid = () =>
  globalThis.crypto?.randomUUID?.() || Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
const postFile = (url, file) => {
  const fd = new FormData();
  fd.append("file", file);
  return json(url, "POST", fd);
};
const readImage = (c) =>
  c.getContext("2d", { willReadFrequently: true }).getImageData(0, 0, c.width, c.height);
async function download(blob, name) {
  if (window.Capacitor?.isNativePlatform?.()) {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(reader.error);
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.readAsDataURL(blob);
    });
    await window.Capacitor.Plugins.PhotoExport.save({
      data,
      name,
      mime: blob.type || "application/octet-stream",
    });
    return;
  }
  const url = URL.createObjectURL(blob),
    a = node("a", null, document.body);
  a.href = url;
  a.download = name;
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function placePhotoActions() {
  const area = activeTab === "library" ? "libraryEntry" : $("editor").hidden ? "welcomeEntry" : "studioEntry";
  $(area).append($("photoActions"));
}
function showTab(tab) {
  activeTab = tab;
  document.body.dataset.tab = tab;
  for (const b of $("tabs").children) {
    if (b.dataset.tab === tab) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  $("libraryPanel").hidden = tab !== "library";
  $("nikonPanel").hidden = tab !== "nikon";
  $("syncPanel").hidden = tab !== "sync";
  $("welcome").hidden = tab !== "library" && !(tab === "studio" && !state);
  $("editor").hidden = tab !== "studio" || !state;
  placePhotoActions();
  window.scrollTo(0, 0);
}
async function hostFetch(path, options) {
  if (!connected) throw Error("电脑已离线，请从照片库选择本机照片。");
  try {
    return await fetch(hostBase + path, options);
  } catch (error) {
    await setConnection(false);
    throw Error("电脑连接已中断，本机照片和配方仍可使用。");
  }
}
function clearHostSession() {
  if (state && !state.local) {
    state = null;
    activeAsset = null;
    hostLook = "";
    lookHistory.clear();
    aiRevision = null;
    $("offlineCanvas").hidden = true;
    $("undo").disabled = $("redo").disabled = $("proOpen").disabled = true;
    $("proDialog").close();
    $("backToPhoto").hidden = true;
    showTab(activeTab);
  }
}
async function setConnection(value) {
  connected = value;
  document.body.dataset.connected = String(value);
  $("mode").textContent = value ? "⚡ 已连接电脑主机" : "📱 离线本机模式（手机独立修图）";
  $("offlineStatus").textContent = value
    ? ""
    : "离线模式已就绪：支持选图、胶片风格、尼康 .NP3 导入/套色与导出。";
  $("architecture").hidden = !value;
  $("architecture").href = hostBase + "/architecture";
  $("wifiSyncEntry").href = hostBase + "/mobile/#sync";
  $("file").accept = value
    ? "image/*,.nef,.cr2,.cr3,.arw,.dng,.raf,.orf,.rw2,.tiff"
    : "image/jpeg,image/png,image/webp,image/avif";
  $("welcome").querySelector(".upload-content p").textContent = value
    ? "手机照片、高清 TIFF 与相机 RAW"
    : "从手机相册或 USB-C 读卡器选择 JPG、PNG 等照片";
  sse?.close();
  sse = null;
  if (value) {
    sse = new EventSource(hostBase + api + "/sync/events");
    sse.addEventListener("asset_added", () => loadLibrary().catch((e) => notice(e.message)));
    for (const name of ["sync_done", "sync_progress"])
      sse.addEventListener(name, (event) => {
        const info = JSON.parse(event.data);
        $("syncStatus").textContent =
          name === "sync_done"
            ? "已导入 " + info.added + " 张，跳过 " + info.skipped + " 张，失败 " + info.failed + " 张。"
            : info.file || "正在同步…";
      });
    sse.onerror = () => {
      if (connected) probeHost(false).catch((e) => notice(e.message));
    };
  } else clearHostSession();
  await Promise.all([
    loadStyles(),
    loadLibrary(),
    activeTab === "nikon" ? loadRecipes() : null,
    value && activeTab === "sync" ? ftpStatus() : null,
  ]);
}
async function health() {
  const url = new URL("/api/health", hostBase || location.origin).href;
  // Worker probes keep expected HTTP 404s on ordinary static hosts out of the page console.
  const worker =
    navigator.serviceWorker?.controller ||
    swRegistration?.active ||
    swRegistration?.waiting ||
    swRegistration?.installing;
  if (worker) {
    return new Promise((resolve) => {
      const pair = new MessageChannel();
      const finish = (v) => {
        clearTimeout(timer);
        pair.port1.close();
        resolve(v);
      };
      const timer = setTimeout(() => finish(false), 1550);
      pair.port1.onmessage = (e) => finish(e.data === true);
      worker.postMessage({ health: url }, [pair.port2]);
    });
  }
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(1500), cache: "no-store" });
    return res.ok && (await res.json()).backend === "fast";
  } catch {
    return false;
  }
}
let probeNumber = 0;
async function probeHost(force = true) {
  const number = ++probeNumber,
    value = await health();
  if (number !== probeNumber) return;
  if (force || connected !== value) await setConnection(value);
  $("hostStatus").textContent = value
    ? "已连接 " + (hostBase || location.origin)
    : "未连接电脑，可继续在本机修图。";
}
async function openHostAsset(id) {
  const data = await json(api + "/library/assets/" + id + "/open", "POST");
  activeAsset = id;
  hostLook =
    data.recipe.nikon_base != null ? localStorage.getItem("pc:" + hostBase + ":" + id) || "尼康优化校准" : "";
  $("offlineCanvas").hidden = true;
  view = "compare";
  aiRevision = null;
  lookHistory.clear();
  lookHistory.set(data.cursor, hostLook);
  refresh({ ...data, nikonName: hostLook });
  if (config) await json(endpoint("api-config"), "POST", config);
}
async function hostEdit(action, body, method = "POST") {
  const data = await json(endpoint(action), method, body);
  if (action === "undo" || action === "redo") hostLook = lookHistory.get(data.cursor) || "";
  if (data.recipe.nikon_base == null) hostLook = "";
  lookHistory.set(data.cursor, hostLook);
  if (activeAsset) {
    await json(api + "/library/assets/" + activeAsset, "PATCH", {
      recipe: data.recipe,
      session_id: data.session_id,
    });
    localStorage.setItem("pc:" + hostBase + ":" + activeAsset, hostLook);
  }
  return { ...data, nikonName: data.recipe.nikon_base != null ? hostLook || "尼康优化校准" : "" };
}
async function openFiles(files) {
  let first,
    errors = [];
  const importToHost = connected;
  for (const file of files) {
    try {
      if (importToHost) {
        const asset = await postFile(api + "/library/assets", file);
        first ??= asset.id;
      } else {
        const bmp = await bitmap(file),
          id = uid();
        const photo = {
          id,
          name: file.name,
          recipe: { ...Offline.defaults },
          updated: Date.now(),
          thumb: Offline.resized(bmp, 280).toDataURL("image/jpeg", 0.8),
        };
        bmp.close();
        await Offline.put({ photos: photo, originals: { id, file } });
        first ??= id;
      }
    } catch (e) {
      errors.push(file.name + " · " + e.message);
    }
  }
  if (first) {
    if (!importToHost) await openLocal(first);
    else if (connected) await openHostAsset(first);
  }
  await loadLibrary();
  if (errors.length) throw Error(errors.join("；"));
}
async function demoFile(kind) {
  const res = await fetch(catalog.samples[kind]);
  return new File([await res.blob()], kind + ".jpg", { type: "image/jpeg" });
}
async function bitmap(file) {
  try {
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw Error("手机无法读取这张照片，请选 JPG / PNG，或连接电脑显影 RAW。");
  }
}
async function openLocal(id) {
  const [photo, orig] = await Promise.all([Offline.records("photos", id), Offline.records("originals", id)]);
  const bmp = await bitmap(orig.file),
    proxy = Offline.resized(bmp, 1280),
    pixels = readImage(proxy);
  localPhoto?.bmp.close();
  previewTicket++;
  localPhoto = {
    photo,
    bmp,
    pixels,
    source: Offline.stats(pixels),
    original: proxy.toDataURL("image/jpeg", 0.93),
    history: [photo.recipe],
    cursor: 0,
  };
  activeAsset = null;
  view = "compare";
  aiRevision = null;
  await renderLocal(photo.recipe);
  refresh(localState());
  showTab("studio");
}
function localState() {
  const { photo, bmp, history, cursor, original } = localPhoto,
    recipe = history[cursor];
  return {
    local: true,
    session_id: "local-" + photo.id,
    filename: photo.name,
    original,
    preview: original,
    source: { kind: "本机" },
    diagnosis: "本机修图 · 原尺寸保存",
    size: [bmp.width, bmp.height],
    revision: localRevision,
    recipe,
    nikonName: recipe.nikon?.name,
    can_undo: cursor > 0,
    can_redo: cursor < history.length - 1,
  };
}
async function renderLocal(r) {
  const ticket = ++previewTicket,
    p = localPhoto,
    table = await Offline.compile(r, catalog, p.source);
  if (ticket !== previewTicket || p !== localPhoto) return;
  const c = $("offlineCanvas");
  c.hidden = false;
  if (c.width !== p.pixels.width || c.height !== p.pixels.height) {
    c.width = p.pixels.width;
    c.height = p.pixels.height;
  }
  c.getContext("2d").putImageData(Offline.render(p.pixels, table, Offline.sharp(r)), 0, 0);
}
let frame = 0,
  previewRecipe;
function localPreview(key, value) {
  previewRecipe = { ...state.recipe, [key]: value };
  if (!frame)
    frame = requestAnimationFrame(() => {
      frame = 0;
      renderLocal(previewRecipe).catch((e) => notice(e.message));
    });
}
async function storeLocal() {
  cancelAnimationFrame(frame);
  frame = 0;
  const p = localPhoto,
    r = p.history[p.cursor];
  await renderLocal(r);
  localRevision++;
  const photo = {
    ...p.photo,
    recipe: r,
    updated: Date.now(),
    thumb: Offline.resized($("offlineCanvas"), 280).toDataURL("image/jpeg", 0.82),
  };
  await Offline.put({ photos: photo });
  p.photo = photo;
  refresh(localState());
}
async function commitPatch(patch) {
  if (!state.local) {
    refresh(await hostEdit("update", patch));
    return;
  }
  if (patch.preset_id && !("nikon" in patch)) Object.assign(patch, { nikon: null, film: null });
  const p = localPhoto,
    next = { ...state.recipe, ...patch };
  const oldHistory = p.history,
    oldCursor = p.cursor;
  p.history = [...p.history.slice(0, p.cursor + 1), next];
  p.cursor++;
  try {
    await storeLocal();
  } catch (error) {
    p.history = oldHistory;
    p.cursor = oldCursor;
    await renderLocal(state.recipe);
    throw error;
  }
}
async function changeHistory(dir) {
  if (!state.local) {
    refresh(await hostEdit(dir));
    return;
  }
  localPhoto.cursor = Math.max(
    0,
    Math.min(localPhoto.history.length - 1, localPhoto.cursor + (dir === "undo" ? -1 : 1)),
  );
  await storeLocal();
}
async function localInstruct(text) {
  const patch = Offline.instruction(text, state.recipe),
    changed = Object.keys(patch).length > 0;
  if (changed) await commitPatch(patch);
  return {
    ...localState(),
    changed,
    regions: [],
    summary: changed ? "已按“" + text + "”调整。" : "试试「亮一点」「通透」或「电影感」。",
  };
}
async function localReference(file) {
  const bmp = await bitmap(file);
  const ref = Offline.stats(readImage(Offline.resized(bmp, 320)));
  bmp.close();
  await commitPatch({ reference: ref, reference_id: "local" });
}
async function localDetail(x, y) {
  const ticket = ++detailTicket,
    p = localPhoto,
    bmp = p.bmp,
    r = state.recipe,
    side = Math.min(150, bmp.width, bmp.height);
  const c = Offline.canvas(side, side),
    ctx = c.getContext("2d");
  ctx.drawImage(
    bmp,
    Math.round(Math.max(0, Math.min(bmp.width - side, bmp.width * x - side / 2))),
    Math.round(Math.max(0, Math.min(bmp.height - side, bmp.height * y - side / 2))),
    side,
    side,
    0,
    0,
    side,
    side,
  );
  const table = await Offline.compile(r, catalog, p.source);
  if (ticket !== detailTicket || p !== localPhoto || view !== "detail") return;
  $("detailBefore").src = c.toDataURL();
  ctx.putImageData(Offline.render(readImage(c), table, Offline.sharp(r)), 0, 0);
  $("detailAfter").src = c.toDataURL();
  $("loupe").querySelector("p").textContent = "点击照片选择细节位置 · 原图像素 1:1";
}
const launchComposer = (mode) => safeRun(async () => {
  const { openComposer } = await import("./composer/editor.js");
  const meta = async () => {
    if (state.local) return ExifFrame.read((await Offline.records("originals", localPhoto.photo.id)).file);
    return activeAsset ? json(api + "/library/assets/" + activeAsset + "/exif") : {};
  };
  await openComposer({
    mode,
    samples: ["landscape","portrait","commercial"].map(name=>"./previews/"+name+".jpg"),
    save: download,
    demo: "./previews/landscape.jpg",
    current: state && {
      key: state.session_id + "/" + state.revision,
      name: state.filename, meta: await meta(),
      read: async () => state.local ? localJpg(true) : (await request(endpoint("export") + "?format=png", "POST")).blob(),
    },
  });
});
$("openComposer").onclick = () => launchComposer("watermark");
$("openCollage").onclick = () => launchComposer("collage");
async function localJpg(forComposer = false) {
  const p = localPhoto,
    r = state.recipe,
    table = await Offline.compile(r, catalog, p.source);
  const c = Offline.canvas(p.bmp.width, p.bmp.height),
    ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(p.bmp, 0, 0);
  // A one-row halo keeps sharpening continuous across strips.
  let previous = null;
  for (let y = 0; y < c.height; y += 256) {
    const h = Math.min(256, c.height - y),
      top = y ? 1 : 0,
      extra = y + h < c.height ? 1 : 0;
    const band = ctx.getImageData(0, y - top, c.width, h + top + extra);
    if (previous) band.data.set(previous);
    previous = band.data.slice((top + h - 1) * c.width * 4, (top + h) * c.width * 4);
    ctx.putImageData(Offline.render(band, table, Offline.sharp(r)), 0, y - top, 0, top, c.width, h);
  }
  const blob = await new Promise((resolve) => c.toBlob(resolve, forComposer ? "image/png" : "image/jpeg", 0.94));
  c.width = c.height = 1;
  if (!blob) throw Error("可用内存不足，无法生成原尺寸 JPG");
  if (forComposer) return blob;
  await download(blob, p.photo.name.replace(/\.[^.]+$/, "") + "-成片.jpg");
}
function showPhoto(parent, src, label, open) {
  const el = tile(parent),
    b = button(el, "", open),
    img = node("img", null, b);
  img.alt = "";
  img.src = src;
  node("span", label, b);
  return el;
}
async function loadLibrary() {
  const ticket = ++libraryTicket,
    local = await Offline.records("photos");
  if (ticket !== libraryTicket) return;
  $("recent").replaceChildren();
  for (const p of local.sort((a, b) => b.updated - a.updated))
    showPhoto($("recent"), p.thumb, p.name, () => openLocal(p.id));
  if (!local.length) node("small", "在手机上编辑的照片会出现在这里。", $("recent"));
  if (!connected) return;
  const params = new URLSearchParams();
  if (selectedDate) params.set("date", selectedDate);
  if (favoritesOnly) params.set("favorite", "true");
  const [dates, assets] = await Promise.all([
    json(api + "/library/dates"),
    json(api + "/library/assets?" + params),
  ]);
  if (ticket !== libraryTicket) return;
  $("dates").replaceChildren();
  $("assets").replaceChildren();
  for (const d of [{ date: "" }, ...dates]) {
    const b = button($("dates"), d.date || "全部日期", async () => {
      selectedDate = d.date;
      await loadLibrary();
    });
    b.setAttribute("aria-pressed", d.date === selectedDate);
  }
  for (const row of assets) {
    const url = api + "/library/assets/" + row.id;
    const el = showPhoto($("assets"), hostBase + url + "/thumb", row.original_name, () =>
      openHostAsset(row.id),
    );
    if (row.paired_ids.length) node("small", " RAW + JPG ", el);
    button(el, row.favorite ? "★ 已收藏" : "☆ 收藏", async () => {
      await json(url, "PATCH", { favorite: !row.favorite });
      await loadLibrary();
    });
  }
  if (!assets.length) node("small", "暂无符合条件的照片。", $("assets"));
}
let recipesTicket = 0;
async function loadRecipes() {
  const ticket = ++recipesTicket;
  const local = (await Offline.records("recipes")).filter(r => r.spec);
  let rows;
  if (connected) {
    rows = (await json(api + "/nikon/recipes")).map((r) => ({
      id: r.id,
      spec: r.parsed_json,
      remote: true,
      source: r.source === "builtin" ? "GlassMeter 色表拟合 · CC BY 4.0" : "电脑配方库",
    }));
    rows.push(...local.filter((r) => !r.id.startsWith("builtin-")));
  } else {
    rows = await Promise.all(
      catalog.nikon_recipes.map(async (a) => {
        const res = await fetch(a.path);
        if (!res.ok) throw Error("内置配方不可用");
        const raw = await res.arrayBuffer();
        return {
          ...a,
          raw,
          spec: NikonPC.parse(raw),
          favorite: local.find((r) => r.id === a.id)?.favorite || false,
        };
      }),
    );
    rows.push(...local.filter((r) => !r.id.startsWith("builtin-")));
  }
  if (ticket !== recipesTicket) return;
  $("recipeCards").replaceChildren();
  for (const r of rows) {
    const el = tile($("recipeCards")),
      s = r.spec,
      ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg"),
      line = document.createElementNS(ns, "polyline");
    const points = s.curve_raw.length
      ? s.curve_raw.map((v, i) => [(i * 255) / 256, (v * 255) / 32767])
      : s.curve_points.length
        ? s.curve_points
        : [
            [0, 0],
            [255, 255],
          ];
    svg.setAttribute("viewBox", "0 0 255 64");
    svg.setAttribute("aria-label", "色调曲线");
    svg.setAttribute("role", "img");
    line.setAttribute("points", points.map(([x, y]) => x + "," + (62 - (y * 60) / 255)).join(" "));
    line.setAttribute("fill", "none");
    line.setAttribute("stroke", "#d9e5a8");
    line.setAttribute("stroke-width", "2");
    svg.append(line);
    el.append(svg);
    node("h3", s.name, el);
    node(
      "small",
      { ["0310"]: "0310 灵活颜色", ["0300"]: "0300 Z30", ["0100"]: "NCP" }[s.version] + " · " + r.source,
      el,
    );
    const bar = actions(el);
    button(bar, "✨ 立即套用", () => applyPC(r));
    button(bar, "下载原件", () => downloadRecipe(r, false));
    button(bar, "导出 Z30 机内版", () => downloadRecipe(r, true));
    if (!r.remote)
      button(bar, r.favorite ? "★ 已收藏" : "☆ 收藏", async () => {
        await Offline.put({ recipes: { ...r, favorite: !r.favorite } });
        await loadRecipes();
      });
  }
}
async function rawRecipe(r) {
  return r.raw || (await (await request(api + "/nikon/recipes/" + r.id + "/download")).arrayBuffer());
}
async function applyPC(r) {
  if (!state) {
    showTab("library");
    throw Error("请先选一张照片，再套用配方。");
  }
  if (state.local) {
    await commitPatch({
      nikon: r.spec,
      film: null,
      preset_id: "",
      strength: 100,
      brightness: 0,
      warmth: 0,
      contrast: 0,
      blue: 0,
      rosy: 0,
      reference: null,
      reference_id: null,
    });
  } else {
    let id = r.id;
    if (!r.remote) {
      const result = await postFile(
        api + "/nikon/recipes/import",
        new File([r.raw], r.filename || r.spec.name + ".np3"),
      );
      id = result.imported[0].id;
    }
    hostLook = r.spec.name;
    refresh(await hostEdit("apply-np3/" + id));
  }
  showTab("studio");
}
async function importPC(files) {
  const errors = [];
  for (const file of files) {
    try {
      if (connected) {
        const result = await postFile(api + "/nikon/recipes/import", file);
        errors.push(...result.errors.map((e) => e.file + " · " + e.error));
      } else
        for (const item of await NikonPC.unpack(file)) {
          try {
            await Offline.put({
              recipes: {
                id: uid(),
                filename: item.name,
                spec: NikonPC.parse(item.data),
                raw: item.data.slice().buffer,
                source: "本机导入",
                favorite: false,
              },
            });
          } catch (e) {
            errors.push(item.name + " · " + e.message);
          }
        }
    } catch (e) {
      errors.push(file.name + " · " + e.message);
    }
  }
  await loadRecipes();
  if (errors.length) throw Error(errors.join("；"));
}
async function cameraBytes(r) {
  if (r.spec.version === "0300") return NikonPC.encode0300(r.spec);
  return Offline.fit0300({ ...Offline.defaults, strength: 100, nikon: r.spec }, catalog, null, r.spec.name);
}
async function downloadRecipe(r, z30) {
  let data;
  if (z30 && r.remote)
    data = await (await request(api + "/nikon/recipes/" + r.id + "/download?target=z30_0300")).blob();
  else data = new Blob([z30 ? await cameraBytes(r) : await rawRecipe(r)]);
  await download(
    data,
    z30 ? "PICCON01.NP3" : r.filename || r.spec.name + (r.spec.version === "0100" ? ".NCP" : ".NP3"),
  );
}
async function exportCurrent() {
  const name =
    state.nikonName || state.recipe.film || catalog.styles[state.recipe.preset_id]?.film || "PicTune";
  const data = state.local
    ? new Blob([await Offline.fit0300(state.recipe, catalog, localPhoto.source, name)])
    : await (await request(endpoint("export-np3"), "POST", { name, target: "z30_0300" })).blob();
  await download(data, "PICCON01.NP3");
}
async function ftpStatus() {
  const r = await json(api + "/sync/ftp/status");
  $("ftpStatus").textContent = r.running
    ? "正在接收 · " + (r.tls ? "FTPS" : "FTP") + " 端口 " + r.port
    : "收件箱已关闭";
  $("stopFTP").disabled = !r.running;
}
$("tabs").onclick = (e) => {
  const tab = e.target.closest("button")?.dataset.tab;
  if (!tab) return;
  showTab(tab);
  if (tab === "library") safeRun(loadLibrary);
  if (tab === "nikon") safeRun(loadRecipes);
  if (tab === "sync" && connected) safeRun(ftpStatus);
};
$("libraryChoose").onclick = () => $("file").click();
$("favFilter").onclick = () => {
  favoritesOnly = !favoritesOnly;
  $("favFilter").setAttribute("aria-pressed", favoritesOnly);
  safeRun(loadLibrary);
};
$("importPC").onclick = () => $("pcFiles").click();
$("pcFiles").onchange = () => {
  const files = Array.from($("pcFiles").files);
  $("pcFiles").value = "";
  safeRun(() => importPC(files));
};
$("exportPC").onclick = () => safeRun(exportCurrent);
$("filmSelect").onchange = () =>
  update({ film: $("filmSelect").value, nikon: null, preset_id: $("filmSelect").value ? "" : "ai_auto" });
$("hostForm").onsubmit = (e) => {
  e.preventDefault();
  safeRun(async () => {
    const value = $("hostUrl").value.trim(),
      url = value ? new URL(value) : null;
    if (url && (!["https:", "http:"].includes(url.protocol) || url.username || url.password))
      throw Error("请填写 HTTP 或 HTTPS 主机地址");
    const next = url?.origin || "";
    if (next !== hostBase) {
      sse?.close();
      clearHostSession();
      config = null;
      $("key").value = $("relayKey").value = "";
      hostBase = next;
      localStorage.setItem("picTuneHost", next);
    }
    await probeHost();
  });
};
async function usbDates() {
  const device = $("usbDevices").value,
    panel = $("usbDates");
  panel.replaceChildren();
  $("syncUSB").disabled = !device;
  if (!device) return;
  const dates = await json(api + "/sync/usb/dates?" + new URLSearchParams({ device_path: device }));
  for (const date of dates) {
    const label = node("label", null, panel),
      check = node("input", null, label);
    check.type = "checkbox";
    check.value = date;
    label.append(" " + date);
  }
}
$("usbDevices").onchange = () => safeRun(usbDates);
$("findUSB").onclick = () =>
  safeRun(async () => {
    const list = await json(api + "/sync/usb/devices");
    $("usbDevices").replaceChildren();
    for (const row of list) node("option", row.name, $("usbDevices")).value = row.device_path;
    await usbDates();
    $("syncStatus").textContent = list.length ? "选择相机后开始同步。" : "未发现相机，请检查 USB 连接。";
  });
$("syncUSB").onclick = () =>
  safeRun(async () => {
    await json(api + "/sync/usb/import", "POST", {
      device_path: $("usbDevices").value,
      dates: [...$("usbDates").querySelectorAll(":checked")].map((el) => el.value),
    });
    $("syncStatus").textContent = "正在同步相机…";
  });
$("folderForm").onsubmit = (e) => {
  e.preventDefault();
  safeRun(async () => {
    const r = await json(api + "/sync/folder", "POST", { folder_path: $("folderPath").value });
    $("syncStatus").textContent = "新增 " + r.added + " 张，跳过 " + r.skipped + " 张。";
    await loadLibrary();
  });
};
$("ftpForm").onsubmit = (e) => {
  e.preventDefault();
  safeRun(async () => {
    await json(api + "/sync/ftp/start", "POST", {
      host: $("ftpHost").value,
      port: Number($("ftpPort").value),
      username: $("ftpUser").value,
      password: $("ftpPass").value,
    });
    $("ftpPass").value = "";
    await ftpStatus();
  });
};
$("stopFTP").onclick = () =>
  safeRun(async () => {
    await json(api + "/sync/ftp/stop", "POST");
    await ftpStatus();
  });
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installPrompt = e;
});
$("installPwa").onclick = async () => {
  if (installPrompt) {
    await installPrompt.prompt();
    await installPrompt.userChoice;
    installPrompt = null;
  } else
    $("installStatus").textContent =
      "在安卓 Chrome 菜单选择「安装应用」或「添加到主屏幕」。首次离线缓存需要 HTTPS 或 localhost。";
};
async function boot() {
  catalog = await (await fetch("./offline_manifest.json")).json();
  node("option", "跟随风格", $("filmSelect")).value = "";
  for (const f of catalog.film_luts) node("option", f.name, $("filmSelect")).value = f.id;
  $("hostUrl").value = hostBase;
  if ("serviceWorker" in navigator && !window.Capacitor?.isNativePlatform?.()) {
    try {
      swRegistration = await navigator.serviceWorker.register("./sw.js", { updateViaCache: "none" });
      navigator.serviceWorker.ready.then(() => ($("installStatus").textContent = "本机离线资源已就绪。"));
    } catch {
      $("installStatus").textContent = "浏览器未启用离线缓存。";
    }
  }
  await probeHost();
  document.body.dataset.ready = "true";
}
window.addEventListener("offline", () => {
  if (connected) setConnection(false).catch((e) => notice(e.message));
});
window.addEventListener("online", () => probeHost(false).catch((e) => notice(e.message)));
boot().catch((e) => notice(e.message));
