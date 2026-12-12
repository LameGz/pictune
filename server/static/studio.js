"use strict";
const $ = (id) => document.getElementById(id);
const sceneNames = {
  landscape: "风光",
  portrait: "人像",
  portrait_outdoor: "外景人像",
  commercial_coaxial: "商业静物",
};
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
  const res = await hostFetch(path, init);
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
  const newSession = state?.session_id !== data.session_id;
  const previous = state;
  state = { ...data, original: data.original || previous?.original };
  if(newSession) showTab("studio");
  document.body.dataset.localEditor = String(Boolean(data.local));
  $("filmChoice").hidden = !data.local;
  $("filmSelect").value = data.recipe.film || "";
  $("nikonBadge").textContent = data.nikonName || "";
  $("nikonBadge").hidden = !data.nikonName;
  $("welcome").hidden = activeTab !== "library";
  $("offlineCanvas").hidden = !data.local;
  $("editor").hidden = activeTab !== "studio";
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
      : info.kind + " · " + (sceneNames[state.scene] || "日常");
  $("photoInfo").textContent = caption;
  $("dimensions").textContent = caption + "　" + state.size.join(" × ");
  for (const label of [$("photoInfo"), $("dimensions")]) {
    label.classList.toggle("limited-preview", info.fallback_embedded_jpeg);
  }
  $("undo").disabled = !state.can_undo;
  $("redo").disabled = !state.can_redo;
  $("change").hidden = aiRevision !== state.revision;
  $("clearReference").disabled = !state.recipe.reference_id;
  $("referenceStatus").textContent = state.recipe.reference_id ? "已应用参考图" : "";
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
    if(val===undefined)continue;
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
  if(state.local){localPreview(key,value);return;}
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
  task("正在调整照片…", async () => commitPatch(patch));
}
function move(dir) {
  task("正在还原照片…", async () => changeHistory(dir));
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
  if(state.local){await localDetail(x,y);return;}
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
    if(file || !connected){await openFiles(file?[file]:[await demoFile(demo)]);return;}
    activeAsset=null;hostLook="";
    data.append("demo_type", demo);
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
    const data = state.local ? await localInstruct(text) : await hostEdit("instruct",{text:text.trim()});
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
    if(state.local){await localJpg();return;}
    const response = await request(endpoint("export") + "?format=" + format, "POST");
    await download(await response.blob(),state.filename.replace(/\.[^.]+$/, "") + "-成片." + (format === "jpg" ? "jpg" : "tif"));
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
  g = group("暗房影调");
  select(g, "ai_lut", "AI 自适应 LUT", [["true", "开启"], ["false", "关闭"]], v => v === "true");
  for (const [key, label] of [["auto_tone", "自动测光"], ["dehaze", "去灰"], ["grain", "胶片颗粒"]])
    slider(g, key, label, 0, 100);
  for (const [key, label] of [["highlights", "高光"], ["shadows", "阴影"], ["whites", "白点"], ["blacks", "黑点"], ["clarity", "清晰度"]])
    slider(g, key, label, -100, 100);
  g = group("八色调节");
  for (const [key, label] of Object.entries({red:"红", orange:"橙", yellow:"黄", green:"绿", aqua:"青", blue:"蓝", purple:"紫", magenta:"品红"})) {
    const panel = node("details", null, g);
    node("summary", label + "色", panel);
    slider(panel, key+"_hue", "色相", -180, 180);
    slider(panel, key+"_sat", "饱和度", -100, 100);
    slider(panel, key+"_lum", "明度", -100, 100);
  }
  g = group("阴影与高光分调");
  for (const [key, label] of [["shadow", "阴影"], ["highlight", "高光"]]) {
    slider(g, key+"_hue", label+"色相", 0, 360);
    slider(g, key+"_sat", label+"饱和度", 0, 100);
  }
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
  $("colorEngine").textContent = ({adaptive_3dlut:"本版使用本机 AI 自适应 LUT", darkroom:"本版使用本地暗房", commercial_s6:"本版使用 S0–S6 商业光影"})[state.color_engine] || "";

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
async function loadStyles() {
  const presets = connected ? await json("/api/v2/presets") : catalog.styles;
  $("styles").replaceChildren();
  for (const [id, style] of Object.entries(presets)) {
    const button = node("button", null, $("styles"));
    const img = node("img", null, button);
    button.dataset.id = id;
    img.loading = "lazy";
    img.src = catalog.styles[id].path;
    img.alt = "";
    button.title = style.description || style.name;
    node("span", style.name, button);
    button.onclick = () => update({preset_id: id});
  }
  if (state) syncControls();
}

slider($("referenceSliders"), "reference_strength", "抄色强度", 0, 100);
function uploadReference(file) {
  if (!file) return;
  task("正在读取参考图的光色…", async () => {
    const data = new FormData();
    if(state.local){await localReference(file);return;}
    data.append("file", file);
    data.append("strength", state.recipe.reference_strength);
    refresh(await hostEdit("reference",data));
  });
}
$("referenceFile").onchange = () => {
  uploadReference($("referenceFile").files[0]);
  $("referenceFile").value = "";
};
$("referenceCard").ondrop = e => {
  e.preventDefault();
  e.stopPropagation();
  document.body.classList.remove("dragging");
  uploadReference(e.dataTransfer.files[0]);
};
$("clearReference").onclick = () => task("正在还原光色…", async () =>
  state.local ? commitPatch({reference:null,reference_id:null}) : refresh(await hostEdit("reference",undefined,"DELETE")));
slider($("sliders"), "strength", "效果浓淡", 0, 100);
slider($("sliders"), "brightness", "整体明暗", -100, 100);
slider($("sliders"), "warmth", "冷暖氛围", -100, 100);
for (const text of [
  "✨ 更通透",
  "🌤️ 天空更蓝",
  "😊 肤色自然红润",
  "🌙 更深邃高级",
  "☀️ 亮一点",
  "🍃 日系空气感",
  "🎬 青橙电影感",
])
  node("button", text, $("chips")).onclick = () => instruct(text);
setupPro();
$("undo").onclick = $("undoAI").onclick = () => move("undo");
$("redo").onclick = () => move("redo");
$("reset").onclick = () => update({ strength: 80, brightness: 0, warmth: 0 });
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
  $("layerImage").src = hostBase + endpoint("layer/" + $("layer").value) + "?revision=" + state.revision;
};
$("proOpen").onclick = () => {
  refreshPro();
  $("proDialog").showModal();
};
$("apiOpen").onclick = () => $("apiDialog").showModal();
let creativeCatalog = [];
async function initCreative() {
  const res = await json("/api/v2/creative/styles");
  creativeCatalog = res.styles || [];
  const sel = $("creativeStyle");
  sel.replaceChildren();
  for (const st of creativeCatalog) {
    const opt = node("option", st.name + "（" + st.aspect_ratio + "）", sel);
    opt.value = st.id;
  }
  sel.onchange = renderCreativeFields;
  renderCreativeFields();
}
function renderCreativeFields() {
  const st = creativeCatalog.find((x) => x.id === $("creativeStyle").value);
  if (!st) return;
  $("creativeDesc").textContent = st.subtitle + " · " + st.license_note;
  const host = $("creativeFields");
  host.replaceChildren();
  for (const f of st.extra_fields || []) {
    const lab = node("label", f.label, host);
    if (f.type === "boolean") {
      lab.className = "check";
      const inp = node("input", null, lab);
      inp.type = "checkbox";
      inp.dataset.ckey = f.key;
      inp.checked = Boolean(f.default);
    } else if (f.options) {
      const s = node("select", null, lab);
      s.dataset.ckey = f.key;
      for (const o of f.options) {
        const opt = node("option", o, s);
        opt.value = o;
      }
      s.value = f.default || f.options[0];
    } else {
      const inp = node("input", null, lab);
      inp.dataset.ckey = f.key;
      inp.placeholder = f.placeholder || "";
    }
  }
}
function collectCreativeParams() {
  const out = {};
  $("creativeFields").querySelectorAll("[data-ckey]").forEach((el) => {
    out[el.dataset.ckey] = el.type === "checkbox" ? el.checked : el.value;
  });
  return out;
}
$("creativeOpen").onclick = async () => {
  if (!creativeCatalog.length) await initCreative().catch((e) => notice(e.message));
  $("creativeDialog").showModal();
};
$("creativeCopyPrompt").onclick = () =>
  task("正在编排提示词…", async () => {
    const res = await json("/api/v2/creative/prompt", "POST", {
      style_id: $("creativeStyle").value,
      params: collectCreativeParams(),
    });
    if (navigator.clipboard) await navigator.clipboard.writeText(res.prompt).catch(() => {});
    $("creativeStatus").textContent = "已生成提示词（" + res.prompt.length + " 字），可直接粘贴到生图工具或填中转站出图。";
  });
$("creativeForm").onsubmit = (e) => {
  e.preventDefault();
  if (!state) return ($("creativeStatus").textContent = "请先打开或选择一张照片，再生成创意海报。");
  if (!$("relayUrl").value.trim() || !$("relayModel").value.trim())
    return ($("creativeStatus").textContent = "请先展开并填写 Image 2.5 中转站 Base URL 和模型 ID。");
  task("正在通过 Image 2.5 中转站生成海报…", async () => {
    const fd = new FormData();
    fd.append("style_id", $("creativeStyle").value);
    fd.append("base_url", $("relayUrl").value.trim());
    fd.append("model_id", $("relayModel").value.trim());
    fd.append("api_key", $("relayKey").value.trim());
    fd.append("protocol", $("relayProtocol").value);
    fd.append("params_json", JSON.stringify(collectCreativeParams()));
    fd.append("session_id", state.session_id);
    const out = await json("/api/v2/creative/generate", "POST", fd);
    $("creativeImg").src = out.image_data_url;
    $("creativeDownload").href = out.image_data_url;
    $("creativeOutput").hidden = false;
    $("creativeStatus").textContent = "生成完成（" + out.protocol_used + "）" + (out.attribution ? " · " + out.attribution : "");
  });
};
$("privacy").onchange = () => {
  $("review").disabled = $("privacy").value !== "preview_768";
};
$("privacy").onchange();
$("settings").onsubmit = (e) => {
  e.preventDefault();
  task("保存设置…", async () => {
    const next = settings();
    if (state && !state.local) await json(endpoint("api-config"), "POST", next);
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
    refresh(await hostEdit("lut",data));
  });
$("clearLut").onclick = () => update({ lut_id: null });
$("file").onchange = () => {
  const files=Array.from($("file").files);
  if(files.length)task("正在导入照片…",()=>openFiles(files));
  $("file").value = "";
};
document.querySelector(".choose").onclick = () => $("file").click();
$("switch").onclick = () => {
  $("welcome").hidden = false;
  $("editor").hidden = true;
  $("backToPhoto").hidden = false;
  placePhotoActions();
};
$("backToPhoto").onclick = () => {
  $("welcome").hidden = true;
  $("editor").hidden = false;
  placePhotoActions();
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
