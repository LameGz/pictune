import { templates, metadata, cameraName } from "./render.js";
import { bindings, editions, mounts, studios, preset } from "./looks.js";
import { catalog, installed, thumbnail } from "./media.js";

export const esc = (text) =>
  String(text ?? "").replace(
    /[&<>"']/g,
    (t) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[t],
  );
export const btn = (id, label, attr = "") =>
  '<button type="button" data-do="' + id + '" ' + attr + ">" + label + "</button>";
const section = (title, content, open = true) =>
  "<details " + (open ? "open" : "") + "><summary>" + title + "</summary>" + content + "</details>";
const row = (body) => '<div class="row">' + body + "</div>";
const note = (body) => '<p class="note">' + body + "</p>";
const ratios = { auto: "自适应", "1:1": "1:1", "3:4": "3:4", "4:5": "4:5", "9:16": "9:16", "16:9": "16:9" };
const frameRatios = {
  original: "原画幅",
  wide: "横向画廊",
  "9:16": "9:16",
  "16:9": "16:9",
  "4:3": "4:3",
  "3:2": "3:2",
  "1:1": "1:1",
  "4:5": "4:5",
};
const brands = {
  RICOH: "理光",
  FUJIFILM: "富士",
  NIKON: "尼康",
  SONY: "索尼",
  LUMIX: "松下 Panasonic",
  CANON: "佳能",
  LEICA: "徕卡",
  OLYMPUS: "奥林巴斯",
  "OM SYSTEM": "奥之心",
  CONTAX: "康泰时",
  PENTAX: "宾得",
  ROLLEI: "禄来",
  HASSELBLAD: "哈苏",
  MINOLTA: "美能达",
};

export const defaults = () => ({
  mode: "watermark",
  spread: {
    mode: "regular",
    frame: "clean",
    pages: "9",
    style: "half",
    aspect: "1:1",
    cut: 50,
    bg: "#faf8f3",
    gap: 0,
    radius: 0,
  },
  body: {
    id: "nikon-z30",
    scale: 50,
    fit: "fill",
    glare: false,
    showTitle: true,
    title: "",
    subtitle: "",
    bg: "#ffffff",
    background: "solid",
    blur: 70,
    swap: false,
    rotation: "90",
  },
  mark: {
    layout: "center",
    background: "blur",
    bg: "#ffffff",
    blur: 85,
    width: 90,
    aspect: "original",
    shadow: 6,
    radius: 2.1,
    font: "system",
    bold: true,
    italic: false,
    scale: 100,
    color: "#151515",
    auto: true,
    signature: "",
    equivalent: true,
    order: ["model", "params", "lens", "date", "signature"],
    visible: ["model", "params"],
  },
  date: {
    enabled: false,
    data: false,
    style: "lcd",
    order: "ymd",
    position: "inside",
    corner: "br",
    intensity: 3.5,
    scale: 100,
    text: "",
  },
  film: {
    stock: "11",
    format: "135",
    view: "strip",
    holes: "#ffffff",
    frame: 0,
    fog: 35,
    leak: 0,
    seed: 1,
    advance: 0,
    label: "",
  },
  out: { width: "2160", quality: 90, scope: "current", motion: true, audio: false },
  prefs: { favorites: [], recent: [], theme: "dark", remember: false, sync: true },
  ui: { search: "", type: "all", brand: "all", category: "all" },
});

export function field(path, obj) {
  const bind = (k) => 'data-bind="' + path + "." + k + '"';
  const wrap = (name, element, cls = "") =>
    '<label class="field ' + cls + '"><span>' + name + "</span>" + element + "</label>";
  return {
    check: (k, name) =>
      wrap(name, '<input type="checkbox" ' + bind(k) + (obj[k] ? " checked" : "") + ">", "toggle"),
    color: (k, name) =>
      row(
        wrap(name, '<input type="color" ' + bind(k) + ' value="' + esc(obj[k]) + '">') +
          btn("pick", "吸管", 'data-color="' + path + "." + k + '"'),
      ),
    text: (k, name, hint = "", len = 80) =>
      wrap(
        name,
        '<input type="text" ' +
          bind(k) +
          ' value="' +
          esc(obj[k]) +
          '" maxlength="' +
          len +
          '" placeholder="' +
          esc(hint) +
          '">',
      ),
    slide: (k, name, lo, hi, step = 1, unit = "%") =>
      wrap(
        name,
        '<input type="range" ' +
          bind(k) +
          ' min="' +
          lo +
          '" max="' +
          hi +
          '" step="' +
          step +
          '" value="' +
          obj[k] +
          '"><output data-unit="' +
          unit +
          '">' +
          obj[k] +
          unit +
          "</output>",
        "slider",
      ),
    select: (k, name, options) =>
      wrap(
        name,
        "<select " +
          bind(k) +
          ">" +
          Object.entries(options)
            .map(
              ([id, label]) =>
                '<option value="' +
                esc(id) +
                '" ' +
                (String(obj[k]) === id ? "selected" : "") +
                ">" +
                esc(label) +
                "</option>",
            )
            .join("") +
          "</select>",
      ),
    tabs: (k, options) =>
      '<div class="tabs">' +
      Object.entries(options)
        .map(
          ([id, label]) =>
            '<button type="button" ' +
            bind(k) +
            ' value="' +
            esc(id) +
            '" aria-pressed="' +
            (String(obj[k]) === id) +
            '">' +
            esc(label) +
            "</button>",
        )
        .join("") +
      "</div>",
  };
}

function match(cam, q) {
  const roman = (s) =>
    s
      .replace(/vii|iii|ii|iv|vi|v\b/g, (v) => ({ vii: 7, iii: 3, ii: 2, iv: 4, vi: 6, v: 5 })[v])
      .replace(/m(\d)/g, "$1");
  const norm = (s) => s.toLowerCase().replaceAll("α", "a").replaceAll("μ", "u").replace(/[\s-]/g, "");
  const text = norm(cameraName(cam) + " " + brands[cam.brand] + " " + cam.id);
  return (norm(q).match(/[a-z0-9]+|[\u4e00-\u9fff]+/g) || []).every((token) =>
    [text, roman(text)].some((h) =>
      [token, roman(token)].some((t) => {
        let i = 0;
        for (const ch of h) if (ch === t[i]) i++;
        return i === t.length;
      }),
    ),
  );
}

export function cameraList(s) {
  const { type, brand, search } = s.ui;
  const source =
    type === "recent"
      ? s.prefs.recent.map((id) => catalog.cameras.find((c) => c.id === id)).filter(Boolean)
      : catalog.cameras;
  const list = source.filter(
    (c) =>
      (brand === "all" || c.brand === brand) &&
      (type === "all" ||
        type === "recent" ||
        (type === "fav" ? s.prefs.favorites.includes(c.id) : type === (c.screen ? "digital" : "film"))) &&
      match(c, search),
  );
  return (
    list
      .map((c) =>
        btn(
          "camera",
          (installed() ? '<img loading="lazy" alt="" src="' + thumbnail(c) + '">' : "") +
            "<span>" +
            esc(cameraName(c)) +
            "</span>",
          'data-id="' + c.id + '" aria-pressed="' + (s.body.id === c.id) + '"',
        ),
      )
      .join("") || note("没有符合条件的机身")
  );
}

export function installPanel() {
  return installed()
    ? note("已安装 95 款机身和 3 套字体，可离线使用。")
    : '<div class="install">' +
        note("安装 95 款机身和 3 套字体（约 30 MB）。下载时仅从 GearLab 读取素材，照片留在本机。") +
        row(btn("install", "下载素材", 'class="accent"') + btn("loadPack", "导入 .ptgear")) +
        "</div>";
}

function background(key, obj) {
  const f = field(key, obj),
    camera = key === "body";
  return (
    f.tabs("background", { solid: "纯色", blur: "毛玻璃", ...(camera ? { image: "背景图" } : {}) }) +
    (obj.background === "solid"
      ? f.color("bg", "背景色")
      : obj.background === "blur"
        ? f.slide("blur", "模糊", 0, 100)
        : btn("background", "选择背景照片"))
  );
}

function cameraPanel(s, item) {
  const f = field("body", s.body),
    ui = field("ui", s.ui),
    selected = catalog.cameras.find((c) => c.id === s.body.id);
  const star = s.prefs.favorites.includes(selected.id);
  return (
    (installed() ? "" : installPanel()) +
    row("<strong>" + esc(cameraName(selected)) + "</strong>" + btn("favorite", star ? "★ 已收藏" : "☆ 收藏")) +
    (installed() ? samples("body.studio", studios, activePreset("body", s.body, studios)) : "") +
    '<input id="cameraSearch" type="search" aria-label="查找机身" placeholder="搜索品牌、型号或别名" value="' +
    esc(s.ui.search) +
    '">' +
    ui.tabs("type", { all: "全部", digital: "数码", film: "胶片", fav: "收藏", recent: "最近" }) +
    ui.select("brand", "品牌", {
      all: "全部品牌",
      ...Object.fromEntries(Object.entries(brands).map(([k, v]) => [k, v + " · " + k])),
    }) +
    '<div id="cameras">' +
    cameraList(s) +
    "</div>" +
    section(
      "机身与屏幕",
      f.slide("scale", "机身大小", 34, 88) +
        (selected.screen
          ? f.select("fit", "屏幕照片", { fill: "填满", fit: "适应" }) + f.check("glare", "屏幕反光")
          : "") +
        (item?.aspect < 0.99
          ? f.select("rotation", "竖图机身", { 90: "顺时针 90°", "-90": "逆时针 90°", 0: "横向" }) +
            f.check("swap", "机身在左")
          : "") +
        f.check("showTitle", "显示标题") +
        f.text("title", "标题", selected.brand + " " + selected.model) +
        f.text("subtitle", "副标题"),
    ) +
    section("背景", background("body", s.body))
  );
}

function filmPanel(s) {
  const f = field("film", s.film),
    ui = field("ui", s.ui);
  const choices = Object.fromEntries(
    catalog.stocks
      .map((v, i) => [i, v])
      .filter(([, v]) => s.ui.category === "all" || v.category === s.ui.category)
      .map(([i, v]) => [i, v.name]),
  );
  return section(
    "胶卷片边",
    ui.tabs("category", { all: "全部", slide: "正片", negative: "负片", bw: "黑白" }) +
      f.select("stock", "胶卷", choices) +
      f.tabs("format", { 135: "135", half: "半格", xpan: "XPan", 120: "120" }) +
      f.tabs("view", { strip: "整条胶卷", frame: "单张片窗" }) +
      (s.film.format !== "120" && s.film.view === "strip"
        ? f.select("holes", "齿孔", { "#ffffff": "白底", "#000000": "黑底" })
        : "") +
      f.text("label", "片边文字", "自动使用胶卷名") +
      f.slide("frame", "帧号", 0, s.film.format === "120" ? 16 : 36, 1, "") +
      note("帧号为 0 时按照片顺序编号。半格和 XPan 可拖动照片取景。") +
      f.slide("fog", "边缘光晕", 0, 100) +
      f.slide("leak", "漏光", 0, 100) +
      row(btn("advance", "过片") + btn("seed", "换一台相机") + btn("resetCrop", "复位取景")),
  );
}

function activePreset(group, settings, entries) {
  return Object.keys(entries).find((id) =>
    Object.entries(preset(group, id)).every(([key, value]) => settings[key] === value),
  );
}
function samples(group, entries, selected) {
  const cards = Object.entries(entries).map(([key, v]) => {
    const name = v.name || v[0];
    return (
      '<button type="button" data-bind="' +
      group +
      '" value="' +
      key +
      '" aria-pressed="' +
      (selected === key) +
      '">' +
      '<span><canvas class="sample" aria-hidden="true"></canvas></span>' +
      name +
      "</button>"
    );
  });
  return (
    '<div class="templates ' + (group === "grid.template" ? "" : "quartet") + '">' + cards.join("") + "</div>"
  );
}
function markPanel(s, item) {
  const m = s.mark,
    f = field("mark", m),
    d = field("date", s.date),
    film = m.layout === "film";
  const names = { model: "机型", lens: "镜头", params: "参数", date: "日期", signature: "签名" };
  const values = item ? metadata(item, m) : { signature: m.signature };
  const fields = m.order
    .map(
      (k, i) =>
        '<div class="exif">' +
        '<input type="checkbox" aria-label="显示' +
        names[k] +
        '" data-visible="' +
        k +
        '" ' +
        (m.visible.includes(k) ? "checked" : "") +
        ">" +
        '<input type="text" aria-label="' +
        names[k] +
        '" placeholder="' +
        names[k] +
        '" data-exif="' +
        k +
        '" maxlength="128" value="' +
        esc(values[k]) +
        '">' +
        btn("up", "↑", 'aria-label="上移' + names[k] + '" data-index="' + i + '" ' + (i ? "" : "disabled")) +
        btn(
          "down",
          "↓",
          'aria-label="下移' + names[k] + '" data-index="' + i + '" ' + (i === 4 ? "disabled" : ""),
        ) +
        "</div>",
    )
    .join("");
  return (
    f.tabs("layout", { center: "居中", split: "左右分栏", film: "胶卷片边" }) +
    (film ? filmPanel(s) : samples("mark.mount", mounts, activePreset("mark", m, mounts))) +
    section(
      "EXIF 与签名",
      fields + f.check("equivalent", "使用 35mm 等效焦距") + btn("restoreExif", "还原原图 EXIF"),
      !film,
    ) +
    (!film
      ? section(
          "印框与文字",
          background("mark", m) +
            f.select("aspect", "画幅", frameRatios) +
            f.slide("width", "照片宽度", 40, 100) +
            f.slide("radius", "圆角", 0, 12, 0.1) +
            f.slide("shadow", "阴影", 0, 14, 0.5) +
            f.select("font", "字体", {
              system: "系统",
              Montserrat: "Montserrat",
              Lora: "Lora",
              JetBrainsMono: "JetBrains Mono",
            }) +
            (!installed() ? installPanel() : "") +
            f.slide("scale", "字号", 50, 180) +
            row(f.check("bold", "粗体") + f.check("italic", "斜体")) +
            f.check("auto", "自动文字颜色") +
            (!m.auto ? f.color("color", "文字颜色") : ""),
        )
      : "") +
    section(
      "石英日期后背",
      d.check("enabled", "开启日期后背") +
        (film ? d.check("data", "拍摄数据片间印字") : "") +
        d.tabs("style", { lcd: "LCD 数码管", led: "LED 点阵" }) +
        d.tabs("order", { ymd: "年 月 日", mdy: "月 日 年" }) +
        (film ? d.tabs("position", { inside: "画面内", between: "片间印字" }) : "") +
        d.select("corner", "位置", { tl: "左上", tr: "右上", bl: "左下", br: "右下" }) +
        d.text("text", "自定义", "默认拍摄日期，缺失时用今天", 24) +
        d.slide("scale", "大小", 50, 180) +
        d.slide("intensity", "亮度", 0.5, 7, 0.5, ""),
    )
  );
}

function collage(s, item) {
  const a = s.spread,
    f = field("spread", a);
  const tabs = f.tabs("mode", { regular: "拼图与切图", swipe: "跨页拼贴" });
  if (a.mode !== "swipe") return tabs + mosaic(s);
  return (
    tabs +
    row(
      '<strong id="spreadCount"></strong>' +
        btn("swapSpread", "互换位置") +
        btn("swipe", "连滑预览 ›", 'class="accent"'),
    ) +
    samples("spread.frame", bindings, a.frame || "clean") +
    '<div class="row spreadSize">' +
    f.select(
      "pages",
      "导出页数",
      Object.fromEntries(Array.from({ length: 8 }, (_, i) => [i + 2, i + 2 + " 页"])),
    ) +
    f.select("aspect", "单页比例", { "1:1": "1:1", "4:5": "4:5", "3:4": "3:4", "16:9": "16:9" }) +
    "</div>" +
    f.tabs("style", { half: "左右各半", double: "双排错落", wide: "横向长卷" }) +
    (a.style === "half" ? f.slide("cut", "左页占比", 25, 75) : "") +
    (item
      ? field("photo", { zoom: Math.round((item.focus || 1) * 100) }).slide("zoom", "照片缩放", 100, 300, 5)
      : "") +
    note("点按选图，拖动调整取景，双击复位。总览按发布顺序换行。") +
    '<p class="note" id="spreadLive" hidden>跨页拼贴使用实况封面，导出静态 JPG。</p>' +
    section(
      "拼贴样式",
      f.slide("gap", "照片间距", 0, 8, 0.5) +
        f.slide("radius", "圆角", 0, 28, 0.5) +
        f.color("bg", "底色") +
        row(btn("resetCrop", "复位构图") + btn("resetSpread", "恢复默认")),
    )
  );
}

function mosaic(s) {
  const g = s.grid,
    f = field("grid", g),
    [, max, , nx] = templates[g.template];
  const pair = g.template.startsWith("pair"),
    long = max === Infinity;
  const edition = editions[g.template];
  const collection = (name, filter) =>
    "<h4>" +
    name +
    "</h4>" +
    samples(
      "grid.template",
      Object.fromEntries(Object.entries(templates).filter(([id]) => filter(id))),
      g.template,
    );
  return (
    collection("精选版式", (id) => editions[id]) +
    (edition
      ? (g.template !== "arch" && g.template !== "journal" ? f.check("numbers", "显示编号") : "") +
        f.check("heading", "版式标题") +
        (g.heading ? f.text("title", "标题", edition.title, 36) : "")
      : "") +
    collection("基础拼图", (id) => !editions[id] && !id.startsWith("slice")) +
    collection("社交切图 · 单张照片", (id) => id.startsWith("slice")) +
    note(
      nx
        ? "从一张原图分块输出，预览切线与编号不会出现在成片中。"
        : long
          ? "按原比例拼接全部照片。可双指或滚轮缩放。"
          : "从选中照片开始，最多取 " + max + " 张。拖动单格取景，双击复位。",
    ) +
    section(
      "画布",
      (!long ? f.select("aspect", "比例", ratios) : "") +
        f.color("bg", "底色") +
        (!nx ? f.slide("padding", "外边距", 0, 10, 0.5) + f.slide("gap", "间距", 0, 8, 0.5) : "") +
        f.slide("radius", "圆角", 0, 28, 0.5) +
        (pair
          ? f.check("labels", "显示对比标识") + f.text("before", "左 / 上") + f.text("after", "右 / 下")
          : nx || long || edition
            ? ""
            : f.check("numbers", "照片编号") +
              f.check("heading", "标题栏") +
              f.text("title", "标题", "输入标题")) +
        row(btn("resetCrop", "复位构图") + btn("resetGrid", "恢复默认")),
    )
  );
}

export function inspector(s, item) {
  return s.mode === "camera"
    ? cameraPanel(s, item)
    : s.mode === "watermark"
      ? markPanel(s, item)
      : collage(s, item);
}

export function preferences(s) {
  const f = field("prefs", s.prefs);
  return (
    section(
      "工作区",
      f.tabs("theme", { dark: "暗色", light: "浅色" }) +
        f.check("sync", "所有照片共用机身和水印样式") +
        f.check("remember", "在此设备保留照片与排版") +
        note("默认仅在当前页面保留照片。开启后可在下次打开时继续，关闭会清除已存草稿。") +
        btn("clear", "清空照片"),
    ) +
    section(
      "机身与字体",
      installPanel() +
        note(
          '素材来自 <a href="https://github.com/vacate0506/GearLab" rel="noopener noreferrer" target="_blank">GearLab 1.1.7</a> · ' +
            catalog.revision.slice(0, 8) +
            "。品牌及商标属于各自权利人。",
        ) +
        row(
          '<a href="https://github.com/LameGz/pictune" target="_blank" rel="noopener noreferrer">PicTune 仓库</a>' +
            btn("update", "检查更新"),
        ) +
        '<p role="status" id="version"></p>',
    )
  );
}

export function output(s, count, motion) {
  const f = field("out", s.out),
    cols = s.mode === "collage" && (s.spread.mode === "swipe" || templates[s.grid.template][3]);
  return (
    (count > 1 && s.mode !== "collage"
      ? f.tabs("scope", { current: "当前照片", all: "全部 " + count + " 张" })
      : "") +
    f.select("width", cols ? "每张宽度" : "输出宽度", { 1440: "1440 px", 2160: "2160 px", 4096: "4096 px" }) +
    f.slide("quality", "JPG 画质", 50, 100, 1, "") +
    (window.showDirectoryPicker
      ? row(btn("directory", "选择保存文件夹") + '<small id="folder"></small>')
      : "") +
    (motion ? f.check("motion", "保留实况照片") + f.check("audio", "保留首张实况原声") : "") +
    '<p class="note" id="sizeInfo"></p>' +
    row(btn("back", "返回") + btn("export", "保存 JPG", 'class="accent"'))
  );
}
