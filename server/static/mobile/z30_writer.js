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

function z30WifiChanged() {
  const connected = ptpStatus?.state === "connected";
  $("z30WifiControl").hidden = !connected;
  if (!connected && $("z30Wifi").checked) {
    $("z30Wifi").checked = false;
    z30ResetSlots();
  }
}

function z30ExportOpened() {
  $("saveOriginal").disabled = !photo;
  $("originalHint").textContent = photo ? photo.name + (photo.raw ? " · 保存内嵌 JPEG" : " · 原尺寸") : "在滤镜页选一张照片。";
  if (current?.payload && z30Presets.includes(current) && z30SelectedPreset !== current.id) {
    $("z30Source").value = "preset";
    $("z30PresetSearch").value = "";
    z30SelectedPreset = current.id;
    z30SourceChanged();
  }
  z30RefreshFilterDraft();
  z30WifiChanged();
  z30DrawPreview();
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
  const row = current?.z30 ? lastColorLook : current;
  if (z30Drafts.filter?.settings === z30FitSettings(row)) return;
  delete z30Drafts.filter;
  if (z30Draft?.source === "filter") z30LoadDraft(null);
}

function z30SourceChanged() {
  ++z30FitTicket;
  const source = $("z30Source").value;
  $("z30FitFilter").hidden = source !== "filter";
  $("z30PresetGroup").hidden = source !== "preset";
  $("z30PickReference").hidden = source !== "photo";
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
    : { source: "preset", payload: row.payload, row, message: "机身原始曲线 · 614 字节 · 无需拟合。 " + row.description }
    : null);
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
    $("z30Metrics").textContent = draft.message;
    $("z30Plot").setAttribute("points", decoded.lut.map((v, i) => (8 + i * 144 / 255).toFixed(2)
      + "," + (100 - v * 90 / 32767).toFixed(2)).join(" "));
  }
  $("z30Result").hidden = !draft;
  z30DrawPreview();
  z30Buttons();
}

function z30DrawPreview() {
  const canvas = $("z30PhotoPreview");
  const pixels = photo?.pixels || (z30Draft?.source === "photo" ? z30ReferencePixels : null);
  canvas.hidden = !pixels || !z30Draft;
  $("z30EditorPreview").hidden = !photo;
  if (canvas.hidden) return;
  canvas.width = pixels.width;
  canvas.height = pixels.height;
  const decoded = Z30Curve.decodePayload(z30DraftPayload());
  canvas.getContext("2d").putImageData(Z30Curve.render(pixels, decoded, 1, 0, 0), 0, 0);
}

function z30Edit() {
  z30RememberEdits();
  cancelAnimationFrame(z30Paint);
  z30Paint = requestAnimationFrame(z30DrawPreview);
}

async function z30FitActive() {
  const row = current?.z30 ? lastColorLook : current;
  if (!row) throw Error("请先在滤镜页套用一个全彩滤镜或黑白配方");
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
  z30LoadDraft({ source: "filter", settings: settingsKey, payload: Z30Curve.encodePayload(row.name_en || row.spec?.name || row.id, result.lut),
    message: row.name + " · 均值 / P95 · ΔE₀₀ " + values(deltaE2000) + " · 亮度 " + values(luma)
      + " · RGB " + values(rgb) + "（0–255）· Lab " + values(lab) + "。 " + result.warning });
}

async function z30FitReference(file) {
  const request = ++z30FitTicket;
  z30Canonical ||= await response("assets/z30_tone_pack/canonical_luma.json").then((r) => r.json());
  const { bitmap, raw } = await photoInput(file, file.name, 192);
  try {
    const canvas = Offline.resized(bitmap, 192);
    const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    const result = Z30Curve.fitPhoto(pixels, z30Canonical);
    if (request !== z30FitTicket) return;
    z30ReferencePixels = pixels;
    z30LoadDraft({ source: "photo", payload: Z30Curve.encodePayload("Photo Tone", result.lut),
      message: file.name + (raw ? " · NEF 内嵌预览" : "") + " · 灰阶拟合偏差 "
        + result.metrics.luma.mean.toFixed(1) + "（均值）· P95 " + result.metrics.luma.p95.toFixed(1)
        + " / 255。 " + result.warning });
  } finally {
    bitmap.close();
  }
}

function z30ApplyToEditor() {
  const payload = z30DraftPayload();
  const decoded = Z30Curve.decodePayload(payload);
  $("strength").value = 100;
  $("brightness").value = $("warmth").value = 0;
  $("amount").value = "100%";
  return select({ id: "z30-preview", name: decoded.name, z30: decoded, payload });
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

function z30SlotOptions() {
  const menu = $("z30Slot"), retained = menu.value || "9";
  const rows = new Map(z30Rows.map((row) => [row.slot, row]));
  menu.replaceChildren(...Array.from({ length: 9 }, (_, i) => {
    const slot = i + 1, row = rows.get(slot);
    const label = "C" + slot + (row ? " · " + z30State(row) + (row.name ? " · " + row.name : "") : "");
    return new Option(label, String(slot));
  }));
  menu.value = retained;
}

function z30Buttons() {
  const row = z30Rows.find((slot) => slot.slot === Number($("z30Slot").value));
  const available = z30SameTransport(z30ActiveTransport, z30Transport()) && row &&
    ["empty", "params", "curve"].includes(row.state) && !z30Busy;
  $("z30Write").disabled = !available || !z30Draft;
  $("z30Read").disabled = z30Busy;
  $("z30Slot").disabled = z30Busy;
  $("z30Wifi").disabled = z30Busy;
  $("z30Disconnect").disabled = z30Busy;
  for (const button of $("z30BackupList").querySelectorAll("button"))
    button.disabled = !available || button.dataset.restorable !== "true";
}

function z30ResetSlots() {
  z30ActiveTransport = undefined;
  z30Rows = [];
  $("z30Status").textContent = "";
  $("z30Read").textContent = $("z30Wifi").checked ? "读取 Wi-Fi 槽位（实验性）" : "连接 USB-C 读取槽位";
  $("z30Disconnect").hidden = true;
  $("z30BackupList").replaceChildren();
  z30SlotOptions();
  z30Buttons();
}

function z30Log(log) {
  $("z30LogGroup").hidden = !log?.length;
  $("z30Log").replaceChildren(...(log || []).map((line) => el("li", line)));
}

async function z30Run(work, label) {
  if (z30Busy) return;
  z30Busy = true;
  z30Buttons();
  $("z30Status").textContent = label;
  try {
    await work();
  } catch (error) {
    $("z30Status").textContent = error.message;
    if (error.data?.log) z30Log(error.data.log);
  } finally {
    z30Busy = false;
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

async function z30ReadFromCamera() {
  const transport = z30Transport();
  z30ResetSlots();
  return z30Run(async () => {
    if (transport.kind === "usb" && transport.plugin) {
      const status = await transport.plugin.getStatus();
      if (!status.devices?.length) throw Error("未找到 Nikon Z30。请检查 USB-C 数据线并唤醒相机。");
      if (!status.devices[0].permission) {
        const permission = await transport.plugin.requestPermission();
        if (!permission.granted) throw Error("USB 访问权限未授予");
      }
    }
    await z30ReadSlots(transport);
    const failures = z30Rows.filter((row) => ["error", "unknown"].includes(row.state)).length;
    $("z30Status").textContent = "已读取 " + z30Rows.length + " 个槽位" + (failures ? " · " + failures + " 个不可写" : "");
    await z30ShowBackups(transport);
  }, "正在连接相机并读取槽位…");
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

async function z30WriteToCamera(backupFile) {
  const transport = z30Transport(), slot = Number($("z30Slot").value);
  if (!z30SameTransport(z30ActiveTransport, transport)) throw Error("请重新读取槽位");
  const args = backupFile ? { slot, backupFile, force: false }
    : { slot, payloadBase64: Z30Curve.base64(z30DraftPayload()), force: false };
  const send = () => backupFile
    ? z30Call(transport, "restoreBackup", "restorePictureControlBackup", "restore", args)
    : z30Call(transport, "writeSlot", "writePictureControlSlot", "write", args);
  if (backupFile && !confirm("将备份写回 C" + slot + "？")) return;
  return z30Run(async () => {
    let result;
    try {
      result = await send();
      if (result.slotOccupied) {
        const row = result.slotOccupied;
        const limitation = row.state === "params" ? "\n相机的直写接口无法原样恢复 36 字节槽位。" : "";
        if (!confirm("覆盖 C" + slot + " 的「" + (row.name || z30State(row)) + "」？写入前会备份。"
          + limitation)) {
          $("z30Status").textContent = "已取消覆盖 C" + slot;
          return;
        }
        if (!z30SameTransport(transport, z30Transport())) throw Error("连接已更换，请重新读取槽位");
        args.force = true;
        args.expectedBase64 = row.payloadBase64;
        result = await send();
      }
      z30Log(result.log);
      if (result.slotOccupied) throw Error("槽位内容已变化，请更新槽位列表后重新确认");
      if (result.ok !== true || result.verified !== true) throw Error("相机未确认逐字节校验");
    } catch (error) {
      z30ActiveTransport = undefined;
      throw error;
    }
    const written = "C" + slot + " 写入成功 · 614 字节读回一致";
    try {
      await z30ReadSlots(transport);
      z30Log(result.log);
      await z30ShowBackups(transport);
      $("z30Status").textContent = written;
    } catch (error) {
      $("z30Status").textContent = written + " · 刷新失败 " + error.message;
    }
  }, "正在备份、写入并读回 C" + slot + "…");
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
$("z30PickReference").onclick = () => $("z30Reference").click();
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
$("z30Slot").onchange = z30Buttons;
$("z30Read").onclick = task(z30ReadFromCamera);
$("z30Disconnect").onclick = task(async () => {
  await native("NikonPtpUsb")?.disconnect();
  z30ResetSlots();
});
$("z30Write").onclick = task(() => z30WriteToCamera());
$("saveOriginal").onclick = task(saveOriginalPhoto);
$("exportCompat").onclick = task(() => savePC(z30Draft ? { z30: Z30Curve.decodePayload(z30DraftPayload()) } : current, true));
