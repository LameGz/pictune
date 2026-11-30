"use strict";
const $ = (id) => document.getElementById(id);
const sceneNames = {
  landscape: "风光",
  portrait: "人像",
  portrait_outdoor: "外景人像",
  commercial_coaxial: "商业静物",
};
const styleInfo = [
  ["smart_natural", "智能自然", "landscape", "none"],
  ["cinematic_landscape", "通透电影风光", "landscape", "contrast(1.2) saturate(1.2)"],
  ["fresh_portrait", "清透自然人像", "portrait", "brightness(1.15)"],
  ["editorial_portrait", "杂志质感人像", "portrait", "contrast(1.2)"],
  ["film_warm", "温柔胶片暖调", "landscape", "sepia(.45)"],
  ["commercial_noir", "高级商业暗调", "commercial", "contrast(1.2)"],
];
let state,
  view = "compare",
  commands = Promise.resolve(),
  noticeTimer,
  config,
  aiRevision;
const sliders = new Map(),
  selects = new Map();
const endpoint = (action) => "/api/v2/session/" + state.session_id + "/" + action;
function node(tag, text, parent) {
  const el = document.createElement(tag);
  if (text !== null) el.textContent = text;
  if (parent) parent.append(el);
  return el;
}
function notice(message, working = false) {
  clearTimeout(noticeTimer);
  const n = $("notice");
  n.textContent = message;
  n.hidden = !message;
  n.setAttribute("aria-busy", working);
  if (!working && message) noticeTimer = setTimeout(() => (n.hidden = true), 5200);
}
function task(message, work) {
  commands = commands.then(() => perform(message, work));
  return commands;
}
async function perform(message, work) {
  notice(message, true);
  const active = document.querySelector("dialog[open]");
  try {
    await work();
    notice("");
  } catch (e) {
    notice(e.message);
    if (active) {
      let error = active.querySelector(".dialog-error");
      if (!error) {
        error = node("p", "", active);
        error.className = "dialog-error";
        error.setAttribute("role", "alert");
      }
      error.textContent = e.message;
    }
  } finally {
    if (state) syncControls();
  }
}
async function request(path, method = "GET", body) {
  const init = { method };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail;
    try {
      detail = (await res.json()).detail;
    } catch {}
    if (detail?.qa) {
      showQA(detail.qa);
      $("proDialog").showModal();
    }
    throw Error(
      typeof detail === "string" ? detail : detail?.message || "操作未完成，请再试一次。",
    );
  }
  return res;
}
async function json(path, method, body) {
  return (await request(path, method, body)).json();
}
function refresh(data) {
  const previous = state;
  state = { ...data, original: data.original || previous?.original };
  $("welcome").hidden = true;
  $("editor").hidden = false;
  $("proOpen").disabled = false;
  $("filename").textContent = state.filename;
  $("diagnosis").textContent = state.diagnosis;
  $("after").src = state.preview;
  $("before").src = state.original;
  const info = state.source;
  const caption = info.fallback_embedded_jpeg
    ? "内嵌预览 · 高光余量受限"
    : info.kind === "RAW"
      ? "RAW 16-bit · " + (info.has_superwhite ? "已保留超白高光" : "已预留高光空间")
      : info.kind + " · " + sceneNames[state.scene];
  $("photoInfo").textContent = caption;
  $("dimensions").textContent = caption + "　" + state.size.join(" × ");
  for (const label of [$("photoInfo"), $("dimensions")]) {
    label.classList.toggle("limited-preview", info.fallback_embedded_jpeg);
  }
  $("undo").disabled = !state.can_undo;
  $("redo").disabled = !state.can_redo;
  $("change").hidden = aiRevision !== state.revision;
  syncControls();
  setView(view);
  if ($("proDialog").open) refreshPro();
  if (state.scene === "commercial_coaxial" && !state.qa)
    checkCommercial(state.session_id, state.revision);
}
async function checkCommercial(id, revision) {
  try {
    const data = await json("/api/v2/session/" + id + "/qa?revision=" + revision);
    if (!data || state.session_id !== id || state.revision !== revision) return;
    state.qa = data.qa;
    state.preview = data.preview;
    $("after").src = data.preview;
    if ($("proDialog").open) refreshPro();
  } catch (e) {
    if (state.session_id === id && state.revision === revision) notice(e.message);
  }
}
function syncControls() {
  document
    .querySelectorAll("#styles button")
    .forEach((b) => b.setAttribute("aria-pressed", state.recipe.preset_id === b.dataset.id));
  for (const [key, control] of sliders) {
    const val = state.recipe[key];
    control.input.value = val;
    control.output.value = val + (key === "strength" ? "%" : "");
  }
  for (const [key, input] of selects) input.value = String(state.recipe[key]);
}
let dragGeneration = 0,
  dragTimer,
  draggingRequest = false,
  nextPreview;
function schedulePreview(key, value) {
  nextPreview = {
    key,
    value,
    session: state.session_id,
    revision: state.revision,
    gesture: dragGeneration,
  };
  if (!draggingRequest && !dragTimer) dragTimer = setTimeout(previewDrag, 90);
}
async function previewDrag() {
  dragTimer = null;
  const input = nextPreview;
  nextPreview = null;
  if (!input) return;
  draggingRequest = true;
  try {
    const path = "/api/v2/session/" + input.session + "/preview?revision=" + input.revision;
    const proof = await json(path, "POST", { [input.key]: input.value });
    if (
      proof &&
      input.gesture === dragGeneration &&
      state.session_id === input.session &&
      state.revision === proof.revision
    )
      $("after").src = proof.preview;
  } catch (e) {
    if (input.gesture === dragGeneration) notice(e.message);
  } finally {
    draggingRequest = false;
    if (nextPreview) dragTimer = setTimeout(previewDrag, 0);
  }
}
function slider(parent, key, label, min, max, step = 1) {
  const wrap = node("label", "", parent);
  wrap.className = "slider";
  node("span", label, wrap);
  const output = node("output", "", wrap),
    input = node("input", null, wrap);
  Object.assign(input, { type: "range", min, max, step });
  input.setAttribute("aria-label", label);
  input.oninput = () => {
    output.value = input.value + (key === "strength" ? "%" : "");
    schedulePreview(key, Number(input.value));
  };
  input.onchange = () => {
    dragGeneration++;
    clearTimeout(dragTimer);
    dragTimer = nextPreview = null;
    update({ [key]: Number(input.value) });
  };
  sliders.set(key, { input, output });
}
function select(parent, key, label, entries, convert = (v) => v) {
  const wrap = node("label", label, parent),
    input = node("select", null, wrap);
  for (const [value, text] of entries) node("option", text, input).value = value;
  input.onchange = () => update({ [key]: convert(input.value) });
  selects.set(key, input);
}
function update(patch) {
  task("正在调整照片…", async () => refresh(await json(endpoint("update"), "POST", patch)));
}
function move(dir) {
  task("正在还原照片…", async () => refresh(await json(endpoint(dir), "POST")));
}
function setView(mode) {
  view = mode;
  $("picture").dataset.view = mode;
  for (const b of $("views").children) b.setAttribute("aria-pressed", b.dataset.view === mode);
  const compare = mode === "compare";
  for (const el of [$("divider"), $("split"), ...document.querySelectorAll(".tag")])
    el.hidden = !compare;
  $("before").hidden = mode === "after" || mode === "detail";
  $("picture").style.setProperty("--cut", mode === "before" ? "100%" : $("split").value + "%");
  $("loupe").hidden = mode !== "detail";
  if (mode === "detail" && state) loadDetail(0.5, 0.5);
}
let detailTicket = 0;
async function loadDetail(x, y) {
  const ticket = ++detailTicket,
    revision = state.revision,
    id = state.session_id;
  $("loupe").querySelector("p").textContent = "正在读取原尺寸细节…";
  try {
    const crop = await json(endpoint("detail") + "?x=" + x + "&y=" + y);
    if (
      ticket !== detailTicket ||
      state.session_id !== id ||
      state.revision !== revision ||
      view !== "detail"
    )
      return;
    $("detailBefore").src = crop.original;
    $("detailAfter").src = crop.preview;
    $("loupe").querySelector("p").textContent = "点击照片选择细节位置 · 原图像素 1:1";
  } catch (e) {
    if (ticket === detailTicket) notice(e.message);
  }
}
async function create(file, demo) {
  await task("正在读取照片并调整光影…", async () => {
    const data = new FormData();
    if (file) data.append("image", file);
    else data.append("demo_type", demo);
    const newState = await json("/api/v2/session", "POST", data);
    view = "compare";
    aiRevision = null;
    refresh(newState);
    if (config) await json(endpoint("api-config"), "POST", config);
  });
}
function instruct(text) {
  if (!text.trim()) return;
  task("正在按你的想法修图…", async () => {
    const data = await json(endpoint("instruct"), "POST", { text: text.trim() });
    aiRevision = data.revision;
    refresh(data);
    $("change").hidden = false;
    $("changeText").textContent =
      data.summary + (data.regions.length ? " · " + data.regions.join("、") : "");
    $("undoAI").hidden = !data.changed;
    $("prompt").value = "";
  });
}
async function save(format) {
  await task("正在用原图生成高清照片…", async () => {
    const response = await request(endpoint("export") + "?format=" + format, "POST");
    const url = URL.createObjectURL(await response.blob()),
      link = node("a", "", document.body);
    link.href = url;
    link.download =
      state.filename.replace(/\.[^.]+$/, "") + "-成片." + (format === "jpg" ? "jpg" : "tif");
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  });
}
function settings() {
  return {
    privacy: $("privacy").value,
    base_url: $("baseUrl").value,
    model: $("model").value,
    api_key: $("key").value,
    second_look: $("privacy").value === "preview_768" && $("review").checked,
  };
}
function setupPro() {
  const group = (title) => {
    const el = node("section", null, $("proFields"));
    node("h3", title, el);
    return el;
  };
  let g = group("显影与场景");
  select(g, "scene_mode", "照片场景", [["auto", "自动识别"], ...Object.entries(sceneNames)]);
  select(g, "highlight_mode", "RAW 高光恢复", [
    ["blend", "自然融合"],
    ["reconstruct", "重建高光"],
  ]);
  slider(g, "exposure_ev", "基础曝光", -3, 3, 0.05);
  slider(g, "wb_temp", "白平衡色温", -1, 1, 0.02);
  slider(g, "wb_tint", "白平衡色调", -1, 1, 0.02);
  g = group("全局光影");
  const axis = node("label", "光轴角度（0–360°，留空自动）", g);
  const angle = node("input", null, axis);
  Object.assign(angle, { type: "number", min: 0, max: 360, id: "angle", placeholder: "自动" });
  angle.onchange = () => update({ theta_deg: angle.value === "" ? "auto" : Number(angle.value) });
  slider(g, "feather_width_pct", "光影羽化", 40, 80);
  slider(g, "dark_ev", "暗侧曝光", -2.5, -0.5, 0.05);
  slider(g, "bright_ev", "亮侧曝光", 0.25, 1.5, 0.05);
  slider(g, "background_ev", "环境压暗", -1.5, 0, 0.05);
  slider(g, "clarity", "通透感", -100, 100);
  g = group("风光分区");
  slider(g, "sky_ev", "天空曝光", -1.5, 1, 0.05);
  slider(g, "sky_dehaze", "天空去灰", 0, 1, 0.02);
  slider(g, "sky_chroma", "青蓝提纯", -0.5, 0.5, 0.02);
  slider(g, "water_ev", "水面曝光", -1, 1, 0.05);
  slider(g, "foliage_hue", "植被黄绿分离", -15, 15);
  slider(g, "foliage_chroma", "植被彩度", -0.5, 0.5, 0.02);
  g = group("人像三频");
  slider(g, "low_evenness", "低频匀肤", 0, 1, 0.01);
  slider(g, "mid_blemish", "中频柔化", 0, 1, 0.01);
  node("small", "高频毛孔、睫毛、发丝 · 锁定 1.0×", g);
  select(
    g,
    "skin_guard",
    "肤色护栏",
    [
      ["true", "开启"],
      ["false", "关闭"],
    ],
    (v) => v === "true",
  );
  slider(g, "skin_rosy", "自然红润", -1, 1, 0.02);
  slider(g, "skin_ev", "肤色提亮", -0.6, 0.6, 0.02);
  slider(g, "eye_clarity", "眼部提神", 0, 1, 0.01);
  g = group("显示变换");
  select(g, "display_curve", "显示曲线", [
    ["sigmoid", "Sigmoid"],
    ["filmic", "Filmic"],
  ]);
  slider(g, "lut_strength", "LUT 强度", 0, 100);
}
function showQA(qa) {
  $("qa").replaceChildren();
  if (!qa) {
    node(
      "p",
      state.scene === "commercial_coaxial"
        ? "正在检查本版商业成片…"
        : "选择商业静物场景后，可查看 13 条质检结果。",
      $("qa"),
    );
    return;
  }
  node("p", qa.status === "pass" ? "全部通过" : "需要复核 · " + qa.issues.join("、"), $("qa"));
  for (const row of qa.redlines) {
    const el = node(
      "p",
      row.id +
        "　" +
        row.name +
        "　" +
        (row.passed ? "通过" : "复核") +
        "　" +
        (row.value === null ? "—" : Number(row.value.toPrecision(4))),
      $("qa"),
    );
    el.className = "qa-row " + (row.passed ? "qa-pass" : "qa-review");
    node(
      "small",
      "门槛 " +
        row.op +
        " " +
        row.threshold +
        " " +
        row.unit +
        " · " +
        row.region +
        (row.note ? " · " + row.note : ""),
      el,
    );
  }
}
function refreshPro() {
  $("angle").value = state.recipe.theta_deg === "auto" ? "" : state.recipe.theta_deg;
  const layer = $("layer"),
    previous = layer.value;
  layer.replaceChildren();
  const labels = {
    light: "同轴光场",
    sculpt: "面部 / 主体塑形",
    mask: "主体 / 场景蒙版",
    sky: "天空",
    water: "水面",
    foliage: "植被",
  };
  for (const key of state.layers) node("option", labels[key], layer).value = key;
  if (state.layers.includes(previous)) layer.value = previous;
  layer.onchange();
  showQA(state.qa);
  $("clearLut").disabled = !state.recipe.lut_id;
  $("revisionList").replaceChildren();
  state.history.forEach((line, i) =>
    node("li", line + (i === state.cursor ? "（当前）" : ""), $("revisionList")),
  );
}
for (const [id, name, sample, filter] of styleInfo) {
  const b = node("button", null, $("styles")),
    img = node("img", null, b);
  b.dataset.id = id;
  img.src = "/api/v2/samples/" + sample + ".jpg";
  img.alt = "";
  img.style.filter = filter;
  node("span", name, b);
  b.onclick = () => update({ preset_id: id });
}
slider($("sliders"), "strength", "效果浓淡", 0, 100);
slider($("sliders"), "brightness", "整体明暗", -100, 100);
slider($("sliders"), "warmth", "冷暖氛围", -100, 100);
for (const text of [
  "✨ 更通透",
  "🌤️ 天空更蓝",
  "😊 肤色自然红润",
  "🌙 更深邃高级",
  "☀️ 亮一点",
  "🍃 淡雅一点",
])
  node("button", text, $("chips")).onclick = () => instruct(text);
setupPro();
$("undo").onclick = $("undoAI").onclick = () => move("undo");
$("redo").onclick = () => move("redo");
$("reset").onclick = () => update({ strength: 75, brightness: 0, warmth: 0 });
$("saveJpg").onclick = () => save("jpg");
$("saveTiff").onclick = () => save("tiff16");
$("instruction").onsubmit = (e) => {
  e.preventDefault();
  instruct($("prompt").value);
};
$("split").oninput = () => $("picture").style.setProperty("--cut", $("split").value + "%");
$("views").onclick = (e) => {
  if (e.target.dataset.view) setView(e.target.dataset.view);
};
$("picture").onclick = (e) => {
  if (view === "detail") {
    const b = $("picture").getBoundingClientRect();
    loadDetail((e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height);
  }
};
$("layer").onchange = () => {
  $("layerImage").src = endpoint("layer/" + $("layer").value) + "?revision=" + state.revision;
};
$("proOpen").onclick = () => {
  refreshPro();
  $("proDialog").showModal();
};
$("apiOpen").onclick = () => $("apiDialog").showModal();
$("privacy").onchange = () => {
  $("review").disabled = $("privacy").value !== "preview_768";
};
$("privacy").onchange();
$("settings").onsubmit = (e) => {
  e.preventDefault();
  task("保存设置…", async () => {
    const next = settings();
    if (state) await json(endpoint("api-config"), "POST", next);
    config = next;
    $("apiDialog").close();
  });
};
$("probe").onclick = () =>
  task("正在测试连接…", async () => {
    $("probeResult").textContent = (
      await json("/api/v2/api-config/test", "POST", settings())
    ).message;
  });
document.querySelectorAll(".close").forEach((b) => (b.onclick = () => b.closest("dialog").close()));
$("cube").onchange = () =>
  task("正在应用色彩风格…", async () => {
    if (!$("cube").files[0]) return;
    const data = new FormData();
    data.append("file", $("cube").files[0]);
    $("cube").value = "";
    refresh(await json(endpoint("lut"), "POST", data));
  });
$("clearLut").onclick = () => update({ lut_id: null });
$("file").onchange = () => {
  if ($("file").files[0]) create($("file").files[0]);
  $("file").value = "";
};
document.querySelector(".choose").onclick = () => $("file").click();
$("switch").onclick = () => {
  $("welcome").hidden = false;
  $("editor").hidden = true;
  $("backToPhoto").hidden = false;
};
$("backToPhoto").onclick = () => {
  $("welcome").hidden = true;
  $("editor").hidden = false;
};
document
  .querySelectorAll("[data-demo]")
  .forEach((b) => (b.onclick = () => create(null, b.dataset.demo)));
document.addEventListener("dragover", (e) => {
  e.preventDefault();
  document.body.classList.add("dragging");
});
document.addEventListener("dragleave", (e) => {
  if (!e.relatedTarget) document.body.classList.remove("dragging");
});
document.addEventListener("drop", (e) => {
  e.preventDefault();
  document.body.classList.remove("dragging");
  if (e.dataTransfer.files[0]) create(e.dataTransfer.files[0]);
});
document.addEventListener("paste", (e) => {
  const f = [...e.clipboardData.items].find((i) => i.type.startsWith("image/"))?.getAsFile();
  if (f) create(f);
});
