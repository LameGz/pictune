"use strict";
// The native renderer remains usable while the optional bundle is loading.
const Frames = (() => {
  const groups = ["留白白框","参数水印","光影模糊","胶片复古","票根邮票","杂志拼贴","艺术质感","署名头像"];
  const tags = ["高级感 极简","水印","光影","胶片 复古 影院","票根 邮票","杂志 手作 潮流 创意","艺术 质感 氛围 星空 现代 奢华","个性"];
  const native = { classic:0, blur:2, polaroid:3, film:3 };
  const items = Object.entries(native).map(([id, group]) => ({id, group, name:ExifFrame.labels[id]}));
  const find = id => items.find(row => row.id === id);
  let loading;
  async function load() {
    if (loading) return loading;
    loading = (async () => {
      const response = await fetch("qf_engine.bin");
      if (!response.ok) throw Error("相框资源不可用");
      const stream = response.body.pipeThrough(new DecompressionStream("gzip"));
      const code = await new Response(stream).text();
      Function(code)();
      for (const preset of window.QF_PRESETS) {
        const {templateName:name, templateTag:tag} = preset;
        const group = ["相机参数水印","签名+参数"].includes(name) ? 1 :
          tags.findIndex(list => list.split(" ").includes(tag));
        items.push({id:"qf-" + name, name, group, preset});
      }
    })().catch(error => { loading = null; throw error; });
    return loading;
  }
  function defaults(id) {
    const t = find(id)?.preset;
    const off = t && (t.paramStripDefaultOff ?? StyleCaps.noParamStrip(t.templateName));
    return { date:true, filter:true, lcd:false, strip:!off, margin:t?.baseMargin.globalMargin ?? 1,
      corner:t?.cornerConfig.cornerRadiusAll ?? 0, blur:t?.blurIntensity ?? 50, title:"" };
  }
  function fields(id) {
    const t = find(id)?.preset;
    if (!t) return {date:true, filter:true, lcd:id==="film", title:id==="polaroid", exif:true};
    if (!t.photoFrameStyle) return {strip:true, exif:true, corner:true,
      margin:["Left","Right","Top","Bottom"].some(side => t.baseMargin["margin"+side]),
      title:t.templateName === "拍立得签名", date:["简约日期","NOMO复古相机"].includes(t.templateName)};
    const rows = StyleCaps.visibleRows(t.photoFrameStyle);
    return { margin:rows.rowGlobalMargin, corner:rows.rowCornerRadius, blur:rows.rowBgBlurInt,
      title:rows.rowSignText || rows.rowPolaroidCaption || rows.rowHassyCaption,
      date:rows.rowGlassDate || rows.rowAppleDate, avatar:rows.rowAvatarShow,
      exif:rows.rowParamFontSize || rows.rowAppleDate || rows.rowXmText1 };
  }
  function render(source, canvas, t, meta, options, full = false) {
    const template = structuredClone(t);
    const {margin,corner,blur,title,date,strip} = options;
    if (t.photoFrameStyle) template.baseMargin.globalMargin = margin;
    else for (const side of ["Left","Right","Top","Bottom"]) template.baseMargin["margin"+side] *= margin;
    template.cornerConfig.cornerRadiusAll = corner;
    template.blurIntensity = blur;
    template.decorConfig.exifAutoText = Number(strip && !t.photoFrameStyle);
    template.liquidGlassDate = Number(date);
    template.appleCard = {...t.appleCard, showDate:Number(date)};
    template.userSignature = template.hassyCaption = template.polaroidCaption = title;
    const {make,model,focalLength,fNumber,iso,exposureTime:seconds} = meta;
    const exif = { make, model, focal:focalLength ? focalLength+"mm" : "",
      aperture:fNumber ? "f/"+fNumber : "", iso:iso ? "ISO "+iso : "",
      shutter:seconds ? (seconds < 1 ? "1/"+Math.round(1/seconds) : seconds+"s") : "" };
    template.manualExif = {};
    const shot = new Date(String(meta.dateTimeOriginal || "").replace(/^(\d{4}):(\d\d):(\d\d)/,"$1-$2-$3").replace(" ","T"));
    // Replace sample captions from the plugin before either preview or export.
    const lines = template.decorConfig.textLines;
    for (const line of lines) {
      if (/^50mm f/.test(line.text)) line.text = "";
      if (line.text === "SIGN HERE") line.text = title;
      if (/^2026[.]08[.]/.test(line.text))
        line.text = date && !isNaN(shot) ? String(meta.dateTimeOriginal).slice(0,10).replace(/[:-]/g, ".") : "";
    }
    source.naturalWidth = source.width;
    source.naturalHeight = source.height;
    const app = { dom:{canvas}, image:{el:source, exif,
      srcW:full ? source.width : photo.bitmap.width, srcH:full ? source.height : photo.bitmap.height}, template, date:isNaN(shot) ? new Date() : shot,
      displayMax:full ? Math.max(8192, source.width, source.height) : 700, uiDprOverride:1,
      applyZoomStyle(){}, requestRender: updateFrame };
    window.qfsImage = () => new Image();
    window.App = app;
    try { window.__render(app, false); }
    finally { window.App = null; }
  }
  return {load, items, groups, find, defaults, fields, render};
})();
