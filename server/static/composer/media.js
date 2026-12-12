const url = (file) => new URL(file, import.meta.url);
export const catalog = await (await fetch(url("catalog.json"))).json();
export const blank = () => document.createElement("canvas");
export const encode = (canvas, type = "image/jpeg", quality = 0.9) =>
  new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(Error("画布编码失败，请降低尺寸"))), type, quality),
  );

let database;
async function store(key, value) {
  database ??= new Promise((resolve, reject) => {
    const db = indexedDB.open("PicTuneLayout", 1);
    db.onupgradeneeded = () => db.result.createObjectStore("files");
    db.onerror = () => reject(db.error);
    db.onsuccess = () => resolve(db.result);
  });
  const db = await database;
  return new Promise((resolve, reject) => {
    const tx = db.transaction("files", value === undefined ? "readonly" : "readwrite");
    const files = tx.objectStore("files");
    const req =
      value === undefined ? files.get(key) : value === null ? files.delete(key) : files.put(value, key);
    tx.oncomplete = () => resolve(req.result);
    tx.onabort = () => reject(tx.error);
  });
}
export const workspace = (value) => store("workspace", value);

let pack, currentCamera, cameraImage;
const urls = new Map(),
  fonts = new Map();
const assetBlob = (asset, type) => pack.slice(asset.offset, asset.offset + asset.size, type);
export const installed = () => !!pack;
export function thumbnail(camera) {
  if (!pack) return "";
  if (!urls.has(camera.id)) urls.set(camera.id, URL.createObjectURL(assetBlob(camera, "image/webp")));
  return urls.get(camera.id);
}
export async function cameraBitmap(camera) {
  if (!pack) throw Error("请先安装机身素材包");
  if (camera.id !== currentCamera) {
    const next = await createImageBitmap(assetBlob(camera, "image/webp"));
    cameraImage?.close();
    cameraImage = next;
    currentCamera = camera.id;
  }
  return cameraImage;
}
export async function loadFont(mark) {
  if (mark.font === "system") return;
  if (!pack) throw Error("请先安装字体素材");
  const asset = catalog.fonts.find(
    (f) => f.family === mark.font && f.style === (mark.bold ? "Bold" : mark.italic ? "Italic" : "Regular"),
  );
  if (!fonts.has(asset.file)) {
    const face = new FontFace(asset.family, await assetBlob(asset, "font/ttf").arrayBuffer(), {
      style: asset.style === "Italic" ? "italic" : "normal",
      weight: asset.style === "Bold" ? "700" : "400",
    });
    document.fonts.add(await face.load());
    fonts.set(asset.file, face);
  }
}

async function verify(blob, trusted = false) {
  if (blob.size !== catalog.size) throw Error("素材包不完整或版本不匹配");
  if (crypto.subtle) {
    const bytes = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
    const hex = Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
    if (hex !== catalog.sha256) throw Error("素材校验失败，请使用指定版本的素材包");
  } else if (!trusted) throw Error("请在 HTTPS、localhost 或 APK 里安装并校验素材");
}
export async function restorePack() {
  if (pack) return;
  const blob = catalog.bundled
    ? await (await fetch(url("gear.ptgear"))).blob()
    : await store("gear:" + catalog.revision);
  if (blob) {
    await verify(blob, true);
    pack = blob;
  }
}
export async function installPack(blob, progress, signal) {
  if (!blob) {
    const files = [...catalog.cameras, ...catalog.fonts],
      parts = [];
    const base =
      "https://raw.githubusercontent.com/vacate0506/GearLab/" + catalog.revision + "/flutter_app/assets/";
    for (let i = 0; i < files.length; i += 4) {
      const assets = await Promise.all(
        files.slice(i, i + 4).map(async (a) => {
          const res = await fetch(base + a.file, {
            signal,
            referrerPolicy: "no-referrer",
            credentials: "omit",
          });
          if (!res.ok) throw Error("下载失败，请重试或导入本地素材包");
          return res.blob();
        }),
      );
      parts.push(...assets);
      progress(parts.length + " / " + files.length);
    }
    blob = new Blob(parts);
  }
  await verify(blob);
  signal.throwIfAborted();
  await store("gear:" + catalog.revision, blob);
  pack = blob;
}

export function releaseArt() {
  urls.forEach((u) => URL.revokeObjectURL(u));
  urls.clear();
  cameraImage?.close();
  currentCamera = cameraImage = null;
  pack = null;
}

export async function motionPart(file) {
  // Some phones omit the XMP offset. Accept an appended ISO BMFF only if it has
  // a movie and media box, never a marker in a compressed JPEG scan alone.
  const tag = async (start, size) => new Uint8Array(await file.slice(start, start + size).arrayBuffer());
  const head = await tag(0, 2);
  if (head[0] !== 255 || head[1] !== 216) return;
  const page = 1024 * 1024;
  for (let end = file.size; end > 8; end -= page) {
    const start = Math.max(0, end - page - 8),
      data = await tag(start, end - start);
    for (let i = data.lastIndexOf(102); i >= 4; i = data.lastIndexOf(102, i - 1)) {
      if (data[i + 1] !== 116 || data[i + 2] !== 121 || data[i + 3] !== 112) continue;
      let pos = start + i - 4,
        movie = false,
        media = false;
      for (let n = 0; n < 4096 && pos + 8 <= file.size; n++) {
        const box = await tag(pos, 16),
          view = new DataView(box.buffer);
        const type = String.fromCharCode(...box.subarray(4, 8));
        let size = view.getUint32(0);
        if (size === 1 && box.length === 16) size = Number(view.getBigUint64(8));
        if (size === 0 && type === "mdat") size = file.size - pos;
        if (size < 8 || pos + size > file.size) break;
        movie ||= type === "moov";
        media ||= type === "mdat";
        pos += size;
        if (movie && media) return file.slice(start + i - 4, file.size, "video/mp4");
      }
    }
  }
}

export function motionJpeg(jpg, mp4) {
  const payload = new TextEncoder().encode(
    "http://ns.adobe.com/xap/1.0/\0" +
      '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">' +
      '<rdf:Description rdf:about="" xmlns:Camera="http://ns.google.com/photos/1.0/camera/" ' +
      'xmlns:Container="http://ns.google.com/photos/1.0/container/" xmlns:Item="http://ns.google.com/photos/1.0/container/item/" ' +
      'Camera:MotionPhoto="1" Camera:MotionPhotoVersion="1" Camera:MotionPhotoPresentationTimestampUs="-1">' +
      '<Container:Directory><rdf:Seq><rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="image/jpeg" Item:Semantic="Primary"/></rdf:li>' +
      '<rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="video/mp4" Item:Semantic="MotionPhoto" Item:Length="' +
      mp4.size +
      '"/>' +
      "</rdf:li></rdf:Seq></Container:Directory></rdf:Description></rdf:RDF></x:xmpmeta>",
  );
  const len = payload.length + 2;
  return new Blob([new Uint8Array([255, 216, 255, 225, len >> 8, len & 255]), payload, jpg.slice(2), mp4], {
    type: "image/jpeg",
  });
}

function ready(video, signal) {
  return new Promise((resolve, reject) => {
    const fail = () => reject(Error("实况视频解码失败，请检查文件或关闭实况导出"));
    const timeout = setTimeout(fail, 15000);
    signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    video.onloadeddata = () => {
      clearTimeout(timeout);
      if (video.videoWidth && video.videoHeight) resolve();
      else fail();
    };
    video.onerror = () => {
      clearTimeout(timeout);
      fail();
    };
  });
}

function base64(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 16384) text += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return btoa(text);
}

function seek(video, time, signal) {
  if (video.currentTime === time || time >= video.duration) return;
  return new Promise((resolve, reject) => {
    const abort = () => finish(signal.reason);
    const timeout = setTimeout(() => finish(Error("实况取帧超时")), 10000);
    function finish(error) {
      clearTimeout(timeout);
      signal.removeEventListener("abort", abort);
      video.onseeked = null;
      if (error) reject(error);
      else resolve();
    }
    signal.addEventListener("abort", abort, { once: true });
    video.onseeked = () => finish();
    video.currentTime = time;
  });
}

const nativeEncoder = () => window.Capacitor?.isPluginAvailable?.("MotionMuxer") && window.VideoEncoder;
function videoSettings({ width, height }) {
  return {
    codec: "avc1.420028",
    width,
    height,
    bitrate: 6000000,
    framerate: 24,
    avc: { format: "avc" },
    latencyMode: "realtime",
  };
}
export async function videoSupported(w, h) {
  return (
    !nativeEncoder() || (await VideoEncoder.isConfigSupported(videoSettings({ width: w, height: h }))).supported
  );
}

async function nativeClip(plugin, canvas, players, draw, signal, audio) {
  const { width, height } = canvas,
    live = players.filter(Boolean);
  const settings = videoSettings(canvas);
  const frames = [];
  let config, failure;
  const encoder = new VideoEncoder({
    output(chunk, meta) {
      const bytes = new Uint8Array(chunk.byteLength);
      chunk.copyTo(bytes);
      const description = meta.decoderConfig?.description;
      if (description) config = base64(new Uint8Array(description));
      frames.push({ data: base64(bytes), time: chunk.timestamp, key: chunk.type === "key" });
    },
    error(e) {
      failure = e;
    },
  });
  try {
    encoder.configure(settings);
    const count = Math.max(1, Math.round(Math.min(3, Math.max(...live.map((v) => v.duration))) * 24));
    for (let i = 0; i < count; i++) {
      signal.throwIfAborted();
      await Promise.all(live.map((v) => seek(v, i / 24, signal)));
      if (failure) throw failure;
      draw(players);
      const frame = new VideoFrame(canvas, { timestamp: Math.round((i * 1e6) / 24) });
      try {
        encoder.encode(frame, { keyFrame: i % 24 === 0 });
      } finally {
        frame.close();
      }
      if (encoder.encodeQueueSize >= 4) await encoder.flush();
    }
    await encoder.flush();
    signal.throwIfAborted();
    if (!config || frames.length === 0) throw Error("实况编码失败");
    const sound = audio ? base64(new Uint8Array(await audio.arrayBuffer())) : "";
    const result = await plugin.mux({ frames, config, width, height, audio: sound });
    const bytes = atob(result.data);
    return new Blob([Uint8Array.from(bytes, (c) => c.charCodeAt(0))], { type: "video/mp4" });
  } finally {
    if (encoder.state !== "closed") encoder.close();
  }
}

// Repaint from synchronized decoders. Capture the canvas, never the screen or microphone.
export async function animate(items, canvas, draw, record, audio, signal) {
  const players = items.map((item) => {
    if (!item.motion) return null;
    const video = document.createElement("video");
    video.playsInline = true;
    video.muted = true;
    video.preload = "auto";
    video.src = URL.createObjectURL(item.motion);
    return video;
  });
  const live = players.filter(Boolean);
  let recorder, stream, context;
  try {
    await Promise.all(live.map((v) => ready(v, signal)));
    signal.throwIfAborted();
    draw(players);
    if (record && nativeEncoder()) {
      return await nativeClip(
        window.Capacitor.Plugins.MotionMuxer,
        canvas,
        players,
        draw,
        signal,
        audio ? items.find((i) => i.motion).motion : null,
      );
    }
    const parts = [];
    if (audio) {
      context = new AudioContext();
      await context.resume();
      live[0].muted = false;
      const source = context.createMediaElementSource(live[0]);
      if (record) {
        const audioOut = context.createMediaStreamDestination();
        source.connect(audioOut);
        stream = canvas.captureStream(30);
        stream.addTrack(audioOut.stream.getAudioTracks()[0]);
      } else source.connect(context.destination);
    }
    let done;
    if (record) {
      const mime = "video/mp4;codecs=avc1.420028" + (audio ? ",mp4a.40.2" : "");
      if (!window.MediaRecorder?.isTypeSupported(mime) || !canvas.captureStream)
        throw Error("设备不支持 H.264 实况编码，请关闭实况导出");
      stream ??= canvas.captureStream(30);
      recorder = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 8000000 });
      done = new Promise((resolve) => {
        recorder.ondataavailable = (e) => {
          if (e.data.size) parts.push(e.data);
        };
        recorder.onstop = resolve;
      });
      recorder.start();
    }
    await Promise.all(live.map((v) => v.play()));
    const start = performance.now();
    while (live.some((v) => !v.ended) && performance.now() - start < 3000) {
      signal.throwIfAborted();
      if (recorder && recorder.state !== "recording") throw Error("实况合成中断");
      draw(players);
      await new Promise((r) => setTimeout(r, 1000 / 30));
    }
    if (recorder) {
      recorder.stop();
      await done;
      const result = new Blob(parts, { type: "video/mp4" });
      if ((await result.slice(4, 8).text()) !== "ftyp") throw Error("设备未产生可用的 MP4");
      return result;
    }
  } finally {
    if (recorder?.state === "recording") recorder.stop();
    stream?.getTracks().forEach((t) => t.stop());
    context?.close();
    for (const v of live) {
      v.pause();
      URL.revokeObjectURL(v.src);
      v.removeAttribute("src");
      v.load();
    }
  }
}
