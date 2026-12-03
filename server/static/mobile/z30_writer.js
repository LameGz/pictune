"use strict";
const z30Params = {
  quick_sharp: ["快速锐化", -2, 2, 1],
  sharp: ["锐化", -3, 9, .25],
  mid_sharp: ["中等锐化", -5, 5, .25],
  clarity: ["清晰度", -5, 5, .25],
  saturation: ["饱和度", -3, 3, .25],
};
const z30Fields = new Map();
const z30Drafts = {};
let z30Draft = null, z30ReferencePixels, z30Canonical, z30FitTicket = 0;
let z30Rows = [], z30Busy = false, z30ActiveTransport, z30SelectedPreset = "", z30Paint;
let z30SheetPushed = false, z30ConfirmResolve = null, z30UserSlot = false;
let z30SuccessTimer = 0, z30ReferenceApply = false, z30SheetSession = 0;

function z30WifiChanged() {
  const connected = ptpStatus?.state === "connected";
  $("z30WifiControl").hidden = !connected;
  if (!connected && $("z30Wifi").checked) {
    $("z30Wifi").checked = false;
    z30ResetSlots();
  }
}

function z30OpenSheet(expandAdvanced = false) {
  const sheet = $("z30Sheet");
  if (sheet.open || z30Busy) return;
  ++z30SheetSession;
  z30UserSlot = false;
  clearTimeout(z30SuccessTimer);
  $("z30Write").classList.remove("success");
  $("z30Status").textContent = "";
  $("z30CameraHint").hidden = true;
  delete $("z30Status").dataset.loglink;
  try {
    history.pushState({ z30Sheet: 1 }, "");
    z30SheetPushed = true;
  } catch {
    z30SheetPushed = false;
  }
  $("z30Advanced").open = Boolean(expandAdvanced);
  sheet.showModal();
  sheet.scrollTop = 0;
  requestAnimationFrame(() => { if (sheet.open) sheet.classList.add("open"); });
  z30SheetOpened();
}

function z30Answer(value) {
  const resolve = z30ConfirmResolve;
  z30ConfirmResolve = null;
  $("z30Confirm").hidden = true;
  if (resolve) resolve(value);
}

function z30CloseSheet(fromPopstate = false) {
  const sheet = $("z30Sheet");
  if (!sheet.open) return;
  ++z30SheetSession;
  ++z30FitTicket;
  z30Answer(false);
  sheet.classList.remove("open", "fitting");
  sheet.style.transform = "";
  sheet.style.transition = "";
  if (sheet.open) sheet.close();
  if (z30SheetPushed && !fromPopstate) {
    z30SheetPushed = false;
    history.back();
  } else z30SheetPushed = false;
}

function z30SheetOpened() {
  z30WifiChanged();
  z30SlotOptions();
  if (!current) {
    $("z30Source").value = "filter";
    z30UpdateSourceVisibility("filter");
    z30LoadDraft(null);
    $("z30Summary").textContent = "先在滤镜里选一个效果";
    $("z30Note").hidden = true;
    $("z30Quality").textContent = "";
    z30SilentSlotRead();
    return;
  }
  if (z30Presets.includes(current)) {
    $("z30Source").value = "preset";
    z30UpdateSourceVisibility("preset");
    z30SelectedPreset = current.id;
    $("z30PresetSearch").value = "";
    z30PresetOptions();
    $("z30Preset").value = current.id;
    z30UsePreset();
  } else if (current.id === "z30-reference") {
    $("z30Source").value = "photo";
    z30UpdateSourceVisibility("photo");
    z30LoadDraft(z30Drafts.photo || null);
  } else {
    $("z30Source").value = "filter";
    z30UpdateSourceVisibility("filter");
    z30RefreshFilterDraft();
    if (z30Drafts.filter) {
      z30LoadDraft(z30Drafts.filter);
    } else {
      z30LoadDraft(null);
      const sheet = $("z30Sheet");
      sheet.classList.add("fitting");
      $("z30Summary").textContent = current.name + " · 正在转换为机身影调…";
      $("z30Quality").textContent = "";
      const session = z30SheetSession;
      z30FitActive()
        .catch((error) => {
          if (session === z30SheetSession) $("z30Status").textContent = error.message;
        })
        .finally(() => { if (session === z30SheetSession) sheet.classList.remove("fitting"); });
    }
  }
  z30SilentSlotRead();
}

async function saveOriginalPhoto() {
  const p = photo;
  if (!p) return;
  const name = p.name.replace(/\.[^.]+$/, "") + ".jpg";
  const signature = new Uint8Array(await p.source.slice(0, 3).arrayBuffer());
  if (signature[0] === 255 && signature[1] === 216 && signature[2] === 255) {
    await saveBlob(p.source.slice(0, p.source.size, "image/jpeg"), name);
  } else {
    const canvas = Offline.canvas(p.bitmap.width, p.bitmap.height);
    canvas.getContext("2d").drawImage(p.bitmap, 0, 0);
    const jpeg = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", .96));
    canvas.width = canvas.height = 1;
    if (!jpeg) throw Error("手机内存不足，无法保存原尺寸 JPG");
    await saveBlob(jpeg, name);
  }
  toast("已保存 " + name);
}

function z30DraftPayload() {
  if (!z30Draft) throw Error("请先准备机身曲线");
  const params = Object.fromEntries([...z30Fields].map(([key, input]) => [key, Number(input.value)]));
  return Z30Curve.editPayload(z30Draft.payload, $("z30Name").value, params);
}

function saveZ30Blob(payload, name, ext) {
  const safeName = Z30Curve.sanitizeName(name).replace(/[\\/:*?"<>|]/g, "-");
  return saveBlob(new Blob([payload], { type: "application/octet-stream" }), safeName + "." + ext);
}

function z30RememberEdits() {
  if (z30Draft) z30Draft.payload = z30DraftPayload();
}

function z30FitSettings(row) {
  const r = recipe(row, true);
  return [row?.id, r.strength, r.brightness, r.warmth].join("|");
}

function z30RefreshFilterDraft() {
  const row = current?.z30 && current.id !== "z30-reference" ? lastColorLook : current;
  if (z30Drafts.filter?.settings === z30FitSettings(row)) return;
  delete z30Drafts.filter;
  if (z30Draft?.source === "filter") z30LoadDraft(null);
}

function z30UpdateSourceVisibility(source) {
  $("z30FitFilter").hidden = source !== "filter";
  $("z30PresetGroup").hidden = source !== "preset";
  $("z30PickReference").hidden = source !== "photo";
}

function z30SourceChanged() {
  ++z30FitTicket;
  const source = $("z30Source").value;
  z30UpdateSourceVisibility(source);
  if (source === "preset") {
    z30PresetOptions();
    z30UsePreset();
  } else {
    if (source === "filter") z30RefreshFilterDraft();
    z30LoadDraft(z30Drafts[source] || null);
  }
}

function z30PresetOptions() {
  const query = $("z30PresetSearch").value.trim().toLowerCase();
  const visible = z30Presets.filter((row) => z30Matches(row, query));
  const menu = $("z30Preset");
  menu.replaceChildren(...visible.map((row) => new Option(row.name + " · " + row.name_en, row.id)));
  if (visible.some((row) => row.id === z30SelectedPreset)) menu.value = z30SelectedPreset;
  menu.disabled = !visible.length;
}

function z30UsePreset() {
  const id = $("z30Preset").value;
  const row = z30Presets.find((item) => item.id === id);
  const previous = z30Drafts.preset;
  z30SelectedPreset = id;
  z30LoadDraft(row ? previous?.row === row ? previous
    : { source: "preset", payload: row.payload, row, metrics: null,
      message: "机身原始曲线 · 614 字节 · 无需拟合。 " + row.description }
    : null);
}

function z30QualityText(draft) {
  if (!draft) return "";
  if (draft.source === "preset") return "原生";
  const mean = draft.metrics?.deltaE2000?.mean ?? draft.metrics?.luma?.mean;
  if (!Number.isFinite(mean)) return "";
  const [dots, label] = mean < 2 ? ["●●●●●", "几乎一致"]
    : mean < 4 ? ["●●●●○", "很接近"]
    : mean < 7 ? ["●●●○○", "大致接近"]
    : ["●●○○○", "仅保留明暗"];
  return "匹配度 " + dots + " " + label;
}

function z30UpdateSheetInfo() {
  const summary = $("z30Summary"), note = $("z30Note"), quality = $("z30Quality");
  if (!z30Draft) {
    if (current) summary.textContent = current.name + " · 准备机身影调";
    note.hidden = true;
    quality.textContent = "";
    return;
  }
  if (z30Draft.source === "preset") {
    summary.textContent = (z30Draft.row?.name || $("z30Name").value) + " · Z30 原生影调，机身效果与手机一致";
    note.hidden = true;
  } else if (z30Draft.source === "photo") {
    summary.textContent = "参考图影调 · 只提取明暗影调";
    note.textContent = "参考图只提取明暗影调";
    note.hidden = false;
  } else {
    const row = current?.z30 && current.id !== "z30-reference" ? lastColorLook : current;
    summary.textContent = (row?.name || $("z30Name").value) + " · 转换为机身影调";
    note.textContent = "机身仅保存影调曲线，完整色彩留在手机端";
    note.hidden = false;
  }
  quality.textContent = z30QualityText(z30Draft);
}

function z30LoadDraft(draft) {
  z30Draft = draft;
  if (draft) {
    z30Drafts[draft.source] = draft;
    const decoded = Z30Curve.decodePayload(draft.payload);
    $("z30Name").value = decoded.name;
    for (const [key, input] of z30Fields) {
      input.value = decoded.params[key];
      input.previousElementSibling.textContent = input.value;
    }
    $("z30Metrics").textContent = draft.message || "";
    $("z30Plot").setAttribute("points", decoded.lut.map((v, i) => (8 + i * 144 / 255).toFixed(2)
      + "," + (100 - v * 90 / 32767).toFixed(2)).join(" "));
  }
  $("z30Result").hidden = !draft;
  z30UpdateSheetInfo();
  z30DrawPreview();
  z30Buttons();
}

function z30DrawPreview() {
  const lookCanvas = $("z30LookPreview"), bodyCanvas = $("z30PhotoPreview");
  const pixels = photo?.pixels || (z30Draft?.source === "photo" ? z30ReferencePixels : null);
  const wrapper = document.querySelector(".z30-previews");
  const preset = z30Draft?.source === "preset";
  lookCanvas.hidden = lookCanvas.parentElement.hidden = !photo || preset;
  bodyCanvas.hidden = bodyCanvas.parentElement.hidden = !pixels || !z30Draft;
  wrapper.classList.toggle("single", lookCanvas.hidden || bodyCanvas.hidden);
  wrapper.hidden = lookCanvas.hidden && bodyCanvas.hidden;
  $("z30PreviewLabel").textContent = preset ? "手机与机身效果一致" : "机身效果";
  $("z30EditorPreview").hidden = !photo || !z30Draft || z30Draft.source === "preset";
  if (!pixels) return;
  if (!lookCanvas.hidden) {
    lookCanvas.width = pixels.width;
    lookCanvas.height = pixels.height;
    const ctx = lookCanvas.getContext("2d");
    if (photo && $("graded").width) ctx.drawImage($("graded"), 0, 0, pixels.width, pixels.height);
    else ctx.putImageData(pixels, 0, 0);
  }
  if (bodyCanvas.hidden) return;
  bodyCanvas.width = pixels.width;
  bodyCanvas.height = pixels.height;
  const decoded = Z30Curve.decodePayload(z30DraftPayload());
  bodyCanvas.getContext("2d").putImageData(Z30Curve.render(pixels, decoded, 1, 0, 0), 0, 0);
}

function z30Edit() {
  z30RememberEdits();
  cancelAnimationFrame(z30Paint);
  z30Paint = requestAnimationFrame(z30DrawPreview);
}

async function z30FitActive() {
  const row = current?.z30 && current.id !== "z30-reference" ? lastColorLook : current;
  if (!row) throw Error("请先在滤镜里选一个效果");
  const request = ++z30FitTicket;
  const settingsKey = z30FitSettings(row);
  const settings = recipe(row, true);
  settings.previewGrid = row.previewGrid;
  const transform = await Offline.transform(settings, catalog, null, true);
  const result = Z30Curve.fitFilter((rgb) => {
    const [r, g, b] = rgb.map((v) => Math.round(v * 32));
    return transform(rgb, 3 * (r + 33 * g + 33 * 33 * b));
  });
  if (request !== z30FitTicket) return;
  const { deltaE2000, luma, rgb, lab } = result.metrics;
  const values = (pair) => pair.mean.toFixed(1) + " / " + pair.p95.toFixed(1);
  z30LoadDraft({ source: "filter", settings: settingsKey, metrics: result.metrics,
    payload: Z30Curve.encodePayload(row.name_en || row.spec?.name || row.id, result.lut),
    message: row.name + " · 均值 / P95 · ΔE₀₀ " + values(deltaE2000) + " · 亮度 " + values(luma)
      + " · RGB " + values(rgb) + "（0–255）· Lab " + values(lab) + "。 " + result.warning });
}

function z30PaintReferenceTile(bitmap) {
  const tile = $("z30ExtractRef"), canvas = tile.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const scale = Math.max(canvas.width / bitmap.width, canvas.height / bitmap.height);
  const width = bitmap.width * scale, height = bitmap.height * scale;
  ctx.drawImage(bitmap, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);
  tile.classList.add("active");
}

async function z30FitReference(file) {
  const request = ++z30FitTicket;
  const apply = z30ReferenceApply;
  z30ReferenceApply = false;
  z30Canonical ||= await response("assets/z30_tone_pack/canonical_luma.json").then((r) => r.json());
  const { bitmap, raw } = await photoInput(file, file.name, 192);
  const canvas = Offline.resized(bitmap, 192);
  try {
    const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    const result = Z30Curve.fitPhoto(pixels, z30Canonical);
    if (request !== z30FitTicket) return;
    z30ReferencePixels = pixels;
    z30PaintReferenceTile(bitmap);
    z30LoadDraft({ source: "photo", metrics: result.metrics,
      payload: Z30Curve.encodePayload("Photo Tone", result.lut),
      message: file.name + (raw ? " · NEF 内嵌预览" : "") + " · 灰阶拟合偏差 "
        + result.metrics.luma.mean.toFixed(1) + "（均值）· P95 " + result.metrics.luma.p95.toFixed(1)
        + " / 255。 " + result.warning });
    if (apply) await z30ApplyToEditor();
  } finally {
    canvas.width = canvas.height = 1;
    bitmap.close();
  }
}

function z30ApplyToEditor() {
  const payload = z30DraftPayload();
  const decoded = Z30Curve.decodePayload(payload);
  $("strength").value = 100;
  $("brightness").value = $("warmth").value = 0;
  $("amount").value = "100%";
  const reference = z30Draft?.source === "photo";
  const applied = select({
    id: reference ? "z30-reference" : "z30-preview",
    name: reference ? "参考图影调" : decoded.name,
    z30: decoded,
    payload,
    kind: "body",
  });
  if ($("z30Sheet").open) z30CloseSheet();
  return applied;
}

function z30Transport() {
  if (!$("z30Wifi").checked) return { kind: "usb", plugin: native("NikonPtpUsb") };
  return { kind: "wifi", plugin: ptpSource?.plugin, base: ptpSource?.base,
    connection: ptpStatus?.connectionId };
}

function z30SameTransport(a, b) {
  return a?.kind === b?.kind && a?.plugin === b?.plugin && a?.base === b?.base && a?.connection === b?.connection;
}

async function z30Call(transport, usbMethod, wifiMethod, path, body) {
  if (transport.kind === "usb") {
    if (!transport.plugin) throw Error("USB-C 直写请使用 Android APK。网页仍可离线拟合和导出配方。");
    return transport.plugin[usbMethod](body);
  }
  if (transport.plugin) return transport.plugin[wifiMethod](body);
  return (await ptpFetch(transport.base, "z30/" + path, body)).json();
}

const z30State = (row) => ({ empty: "空", params: "36B 仅参数", curve: "614B 曲线",
  error: "读取失败", unknown: "格式未知" })[row.state] || "等待读取";

function z30RecommendedSlot() {
  const rows = new Map(z30Rows.map((row) => [row.slot, row]));
  if (!z30Rows.length) return 9;
  for (let slot = 9; slot >= 1; slot--) if (rows.get(slot)?.state === "empty") return slot;
  return 9;
}

function z30SlotOptions() {
  const menu = $("z30Slot"), selected = menu.value || "9";
  const rows = new Map(z30Rows.map((row) => [row.slot, row]));
  menu.replaceChildren(...Array.from({ length: 9 }, (_, i) => {
    const slot = i + 1, row = rows.get(slot);
    const label = "C" + slot + (row ? " · " + z30State(row) + (row.name ? " · " + row.name : "") : "");
    return new Option(label, String(slot));
  }));
  menu.value = z30UserSlot ? selected : String(z30RecommendedSlot());
  z30DrawSlotGrid();
}

function z30DrawSlotGrid() {
  const rows = new Map(z30Rows.map((row) => [row.slot, row]));
  const recommended = z30RecommendedSlot();
  for (const tile of document.querySelectorAll("#z30SlotGrid [data-slot]")) {
    const slot = Number(tile.dataset.slot);
    const row = rows.get(slot);
    const state = row?.state || "unread";
    const friendly = {
      unread: "未读取", empty: "空", params: "基础配方", curve: row?.name || "曲线配方",
      error: "读不到", unknown: "未知格式",
    }[state];
    tile.dataset.state = state;
    tile.dataset.recommended = String(slot === recommended);
    tile.setAttribute("aria-checked", String(Number($("z30Slot").value) === slot));
    tile.setAttribute("aria-disabled", String(["error", "unknown"].includes(state)));
    tile.replaceChildren(el("strong", "C" + slot), el("span", friendly));
    tile.onclick = () => {
      if (["error", "unknown"].includes(state) || z30Busy) return;
      z30UserSlot = true;
      $("z30Slot").value = String(slot);
      z30Buttons();
      z30DrawSlotGrid();
    };
  }
}

function z30Buttons() {
  const row = z30Rows.find((slot) => slot.slot === Number($("z30Slot").value));
  const writable = !row || ["empty", "params", "curve"].includes(row.state);
  $("z30Write").disabled = z30Busy || !z30Draft || !writable;
  if (!$("z30Write").classList.contains("success"))
    $("z30Write").textContent = $("z30Wifi").checked ? "Wi-Fi 写入 Z30" : "USB-C 写入 Z30";
  $("z30SaveRecipe").disabled = $("z30SaveBin").disabled = !z30Draft;
  $("z30Read").disabled = z30Busy;
  $("z30Slot").disabled = z30Busy;
  $("z30Wifi").disabled = z30Busy;
  $("z30Disconnect").disabled = z30Busy;
  const connected = z30SameTransport(z30ActiveTransport, z30Transport()) && row &&
    ["empty", "params", "curve"].includes(row.state) && !z30Busy;
  for (const button of $("z30BackupList").querySelectorAll("button"))
    button.disabled = !connected || button.dataset.restorable !== "true";
}

function z30ResetSlots() {
  z30ActiveTransport = undefined;
  z30Rows = [];
  $("z30Status").textContent = "";
  $("z30Read").textContent = $("z30Wifi").checked ? "读取 Wi-Fi 槽位（实验性）" : "重新读取槽位";
  $("z30Disconnect").hidden = true;
  $("z30BackupList").replaceChildren();
  z30SlotOptions();
  z30Buttons();
}

function z30Log(log) {
  $("z30LogGroup").hidden = !log?.length;
  $("z30Log").replaceChildren(...(log || []).map((line) => el("li", line)));
}

function z30Step(name) {
  const order = ["connect", "read", "write"];
  for (const node of $("z30Steps").querySelectorAll("[data-step]")) {
    const index = order.indexOf(node.dataset.step), active = order.indexOf(name);
    node.classList.toggle("active", index === active);
    node.classList.toggle("done", index < active);
  }
}

async function z30Run(work, label, showSteps = false) {
  if (z30Busy) return;
  z30Busy = true;
  z30Buttons();
  delete $("z30Status").dataset.loglink;
  $("z30CameraHint").hidden = true;
  $("z30Status").textContent = label;
  if (showSteps) {
    $("z30Steps").hidden = false;
    z30Step("connect");
  }
  try {
    await work();
  } catch (error) {
    $("z30Status").textContent = error.message + (error.data?.log ? " · 查看日志 ›" : "");
    $("z30Status").dataset.loglink = error.data?.log ? "1" : "";
    if (error.data?.log) z30Log(error.data.log);
  } finally {
    z30Busy = false;
    $("z30Steps").hidden = true;
    z30Buttons();
  }
}

async function z30ReadSlots(transport) {
  const result = await z30Call(transport, "readSlots", "readPictureControlSlots", "slots");
  if (!z30SameTransport(transport, z30Transport())) throw Error("连接已更换，请重新读取槽位");
  z30Rows = result.slots;
  z30ActiveTransport = transport;
  $("z30Disconnect").hidden = transport.kind !== "usb";
  z30SlotOptions();
  z30Log(result.log);
}

async function z30EnsureTransport(transport) {
  if (z30SameTransport(z30ActiveTransport, transport)) return;
  z30Step("connect");
  if (transport.kind === "usb") {
    if (!transport.plugin) throw Error("网页版无法直连相机，请用 PicTune Pocket App；也可在高级选项导出 .z30");
    const status = await transport.plugin.getStatus();
    if (!status.devices?.length) throw Error("没找到相机：用 USB-C 数据线连接 Z30 并唤醒它");
    if (!status.devices[0].permission) {
      const permission = await transport.plugin.requestPermission();
      if (!permission.granted) throw Error("USB 访问权限未授予");
    }
  }
  z30Step("read");
  await z30ReadSlots(transport);
  const failures = z30Rows.filter((row) => ["error", "unknown"].includes(row.state)).length;
  $("z30Status").textContent = "已读取 " + z30Rows.length + " 个槽位" + (failures ? " · " + failures + " 个不可写" : "");
  await z30ShowBackups(transport);
}

async function z30ReadFromCamera() {
  if (z30Busy) return;
  const transport = z30Transport();
  z30ResetSlots();
  return z30Run(async () => {
    await z30EnsureTransport(transport);
  }, "正在连接相机并读取槽位…");
}

async function z30SilentSlotRead() {
  const transport = z30Transport();
  const session = z30SheetSession;
  if (transport.kind !== "usb" || !transport.plugin || z30Rows.length || z30Busy) return;
  try {
    const status = await transport.plugin.getStatus();
    if (!status.devices?.[0]?.permission || z30Rows.length || z30Busy || session !== z30SheetSession
        || !z30SameTransport(transport, z30Transport())) return;
    await z30Run(async () => {
      try {
        await z30ReadSlots(transport);
        $("z30Status").textContent = "已读取 " + z30Rows.length + " 个槽位";
        await z30ShowBackups(transport);
      } catch {
        $("z30Status").textContent = "";
      }
    }, "正在读取槽位…");
  } catch {
    // Silent reads never surface permission or transient USB errors.
  }
}

async function z30ShowBackups(transport) {
  const { backups } = await z30Call(transport, "listBackups", "listPictureControlBackups", "backups");
  if (!z30SameTransport(transport, z30Transport())) return;
  $("z30BackupList").replaceChildren(...backups.map((row) => {
    const item = el("div", null, "z30-backup");
    const restorable = row.state === "curve" && row.length === 614;
    const restore = button("恢复到所选槽位", () => z30WriteToCamera(row.backupFile));
    restore.dataset.restorable = String(restorable);
    restore.disabled = true;
    item.append(el("small", "C" + row.slot + " · " + z30State(row) + " · " + (row.name || row.backupFile)),
      restorable ? restore : el("small", "机身完整曲线写入需要 614 字节"));
    return item;
  }));
  if (!backups.length) $("z30BackupList").textContent = "暂无备份";
  z30Buttons();
}

function z30Ask(row, backup = false) {
  if (z30ConfirmResolve) z30Answer(false);
  const slot = Number($("z30Slot").value);
  const title = backup ? "将备份写回 C" + slot + "？"
    : "C" + slot + " 里已有「" + (row?.name || z30State(row || { state: "unknown" })) + "」";
  const limitation = row?.state === "params" ? "\n这是相机里的基础配方，覆盖后无法原样写回。" : "";
  $("z30ConfirmTitle").textContent = title;
  $("z30ConfirmText").textContent = backup ? "写回前会自动校验备份内容。" + limitation
    : "覆盖前会自动备份到手机。" + limitation;
  $("z30ConfirmYes").textContent = backup ? "写回备份" : "覆盖并写入";
  $("z30Confirm").hidden = false;
  $("z30ConfirmNo").focus();
  return new Promise((resolve) => {
    z30ConfirmResolve = resolve;
  });
}

async function z30WriteCore(backupFile, payload) {
  const session = z30SheetSession;
  const transport = z30Transport(), slot = Number($("z30Slot").value);
  if (!z30SameTransport(z30ActiveTransport, transport)) throw Error("请重新读取槽位");
  const row = z30Rows.find((item) => item.slot === slot);
  if (row && ["error", "unknown"].includes(row.state)) throw Error("C" + slot + " 读不到，请换个槽位");
  const args = backupFile ? { slot, backupFile, force: false }
    : { slot, payloadBase64: payload, force: false };
  const send = () => backupFile
    ? z30Call(transport, "restoreBackup", "restorePictureControlBackup", "restore", args)
    : z30Call(transport, "writeSlot", "writePictureControlSlot", "write", args);
  let result;
  try {
    result = await send();
    if (result.slotOccupied) {
      const occupied = result.slotOccupied;
      if (!occupied.payloadBase64) throw Error("未能读取原槽位内容，请重新读取槽位");
      if (session !== z30SheetSession || !await z30Ask(occupied, Boolean(backupFile))) {
        $("z30Status").textContent = "已取消覆盖 C" + slot;
        document.querySelector('#z30SlotGrid [data-slot="' + slot + '"]')?.focus();
        return false;
      }
      if (!z30SameTransport(transport, z30Transport())) throw Error("连接已更换，请重新读取槽位");
      args.force = true;
      args.expectedBase64 = occupied.payloadBase64;
      result = await send();
    }
    z30Log(result.log);
    if (result.slotOccupied) throw Error("槽位内容已变化，请更新槽位列表后重新确认");
    if (result.ok !== true || result.verified !== true) throw Error("相机未确认逐字节校验");
  } catch (error) {
    z30ActiveTransport = undefined;
    throw error;
  }
  const written = "C" + slot + (backupFile ? " 备份已写回" : " 写入成功") + " · 读回校验一致";
  try {
    await z30ReadSlots(transport);
    z30Log(result.log);
    await z30ShowBackups(transport);
    $("z30Status").textContent = written;
  } catch (error) {
    $("z30Status").textContent = written + " · 刷新失败 " + error.message;
  }
  const writeButton = $("z30Write");
  clearTimeout(z30SuccessTimer);
  writeButton.classList.add("success");
  writeButton.textContent = "✓ 已存进 C" + slot;
  $("z30CameraHint").textContent = "相机：拍摄菜单 › 设定优化校准 › 选 C" + slot;
  $("z30CameraHint").hidden = false;
  document.querySelector('#z30SlotGrid [data-slot="' + slot + '"]')?.classList.add("written");
  z30SuccessTimer = setTimeout(() => {
    writeButton.classList.remove("success");
    z30Buttons();
    document.querySelectorAll("#z30SlotGrid .written").forEach((tile) => tile.classList.remove("written"));
  }, 2400);
  return true;
}

async function z30WriteToCamera(backupFile) {
  const slot = Number($("z30Slot").value);
  return z30Run(async () => {
    await z30WriteCore(backupFile);
  }, "正在备份、写入并读回 C" + slot + "…");
}

async function z30Primary() {
  if (z30Busy || !z30Draft) return;
  const session = z30SheetSession;
  const transport = z30Transport();
  if (transport.kind === "usb" && !transport.plugin) {
    $("z30Status").textContent = "网页版无法直连相机，请用 PicTune Pocket App；也可在高级选项导出 .z30";
    return;
  }
  const payload = Z30Curve.base64(z30DraftPayload());
  return z30Run(async () => {
    await z30EnsureTransport(transport);
    if (session !== z30SheetSession) return;
    const slot = Number($("z30Slot").value);
    const row = z30Rows.find((item) => item.slot === slot);
    if (row && ["error", "unknown"].includes(row.state)) throw Error("C" + slot + " 读不到，请换个槽位");
    z30Step("write");
    await z30WriteCore(null, payload);
  }, "正在连接相机…", true);
}

for (const [key, [label, min, max, step]] of Object.entries(z30Params)) {
  const node = el("label", label);
  const output = el("output", "0");
  const input = el("input");
  Object.assign(input, { type: "range", min, max, step, id: "z30-" + key });
  node.append(output, input);
  $("z30Params").append(node);
  input.oninput = () => {
    output.textContent = input.value;
    z30Edit();
  };
  z30Fields.set(key, input);
}
z30SlotOptions();
$("z30Source").onchange = z30SourceChanged;
$("z30PresetSearch").oninput = () => { z30PresetOptions(); z30UsePreset(); };
$("z30Preset").onchange = z30UsePreset;
$("z30FitFilter").onclick = task(z30FitActive);
$("z30PickReference").onclick = () => {
  z30ReferenceApply = false;
  $("z30Reference").click();
};
$("z30ExtractRef").onclick = () => {
  z30ReferenceApply = true;
  $("z30Reference").click();
};
$("z30Reference").onchange = task((event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (file) return z30FitReference(file);
});
$("z30Name").onchange = () => {
  $("z30Name").value = Z30Curve.sanitizeName($("z30Name").value);
  z30Edit();
};
$("z30EditorPreview").onclick = task(z30ApplyToEditor);
for (const [id, ext] of [["z30SaveRecipe", "z30"], ["z30SaveBin", "bin"]])
  $(id).onclick = task(() => saveZ30Blob(z30DraftPayload(), $("z30Name").value, ext));
$("z30Wifi").onchange = z30ResetSlots;
$("z30Slot").onchange = () => {
  z30UserSlot = true;
  z30Buttons();
  z30DrawSlotGrid();
};
$("z30Read").onclick = task(z30ReadFromCamera);
$("z30Disconnect").onclick = task(async () => {
  await native("NikonPtpUsb")?.disconnect();
  z30ResetSlots();
});
$("z30Write").onclick = task(z30Primary);
$("saveOriginal").onclick = task(saveOriginalPhoto);
$("export").onclick = task(() => savePC(current, true));
$("z30Open").onclick = () => z30OpenSheet(false);
$("z30Manage").onclick = () => z30OpenSheet(true);
$("z30SheetClose").onclick = () => z30CloseSheet();
$("z30ConfirmYes").onclick = () => z30Answer(true);
$("z30ConfirmNo").onclick = () => z30Answer(false);
$("z30Status").onclick = () => {
  if (!$("z30Status").dataset.loglink) return;
  $("z30Advanced").open = true;
  $("z30LogGroup").open = true;
  $("z30LogGroup").scrollIntoView({ block: "nearest" });
};
$("z30Sheet").addEventListener("cancel", (event) => {
  event.preventDefault();
  z30CloseSheet();
});
window.addEventListener("popstate", () => {
  if ($("z30Sheet").open) z30CloseSheet(true);
});

for (const handle of document.querySelectorAll(".sheet-drag,.sheet-header")) {
  handle.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button")) return;
    const sheet = $("z30Sheet");
    const startY = event.clientY, startTime = performance.now();
    let dy = 0;
    handle.setPointerCapture(event.pointerId);
    sheet.style.transition = "none";
    const move = (moveEvent) => {
      dy = Math.max(0, moveEvent.clientY - startY);
      sheet.style.transform = `translate(-50%, ${dy}px)`;
    };
    const up = (event) => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      sheet.style.transition = "";
      const elapsed = Math.max(1, performance.now() - startTime);
      if (event.type === "pointerup" && (dy > 96 || dy / elapsed > 0.6)) z30CloseSheet();
      else sheet.style.transform = "";
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
}
