"""Nikon Z30 C 1.20 Picture Control payloads and display-referred tone fitting."""
import base64
import io
import json
import math
import re
import struct
import unicodedata
from functools import lru_cache
from pathlib import Path

PACK = Path(__file__).parent / "assets/z30_tone_pack"
PAYLOAD_SIZE = 614
LUT_MAX = 32767
HEADER = bytes.fromhex("01 49 30 00 FF 00 FF 01 0F 05")
STEPS = dict(quick_sharp=1, sharp=.25, mid_sharp=.25, clarity=.25,
             contrast=.25, brightness=.25, saturation=.25)
MODES = ("neutral", "channels", "hybrid")


def sanitize_name(name, fallback="PicTune"):
    text = "".join(
        ch if " " <= ch <= "~" else "?"
        for ch in unicodedata.normalize("NFKD", name)
        if unicodedata.category(ch)[0] != "M"
    )
    return text.strip(" ")[:19] or fallback


def encode_payload(name, lut, params=None, control_points=None):
    values = tuple(lut)
    if (len(values) != 256 or not all(int(v) == v and 0 <= v <= LUT_MAX for v in values)
            or any(a > b for a, b in zip(values, values[1:]))):
        raise ValueError("需要 256 个单调递增的 15 位曲线码值")
    data = bytearray(PAYLOAD_SIZE)
    data[:2] = b"\x02\x00"
    data[2:22] = sanitize_name(name).encode("ascii").ljust(20, b"\0")
    params = params or {}
    for offset, (key, step) in enumerate(STEPS.items(), 0x18):
        if key in ("contrast", "brightness"):
            continue
        value = math.floor(float(params.get(key, 0)) / step + .5)
        if not -128 <= value <= 127:
            raise ValueError(f"{key} 超出参数字节范围")
        struct.pack_into("b", data, offset, value)
    data[0x23:0x2d] = HEADER
    if control_points is None:
        control_points = [(x, math.floor(values[x] * 255 / LUT_MAX + .5)) for x in (51, 102, 153, 204)]
    if len(control_points) != 4 or any(
            len(p) != 2 or any(int(v) != v or not 0 <= v <= 255 for v in p) for p in control_points):
        raise ValueError("需要 4 组有效的 LCD 控制点")
    data[0x2f:0x37] = bytes(int(v) for point in control_points for v in point)
    struct.pack_into(">256H", data, 0x66, *map(int, values))
    return bytes(data)


def _name(data):
    return bytes(data[2:22]).split(b"\0", 1)[0]


def validate_payload(data):
    if len(data) != PAYLOAD_SIZE or data[:2] != b"\x02\x00":
        raise ValueError("需要 02 00 版本的 614 字节曲线配方")
    name = _name(data)
    if not name.strip() or len(name) > 19 or any(not 32 <= ch <= 126 for ch in name):
        raise ValueError("机身名称须为 1–19 个可打印 ASCII 字符")
    if any(data[2 + len(name):22]):
        raise ValueError("机身名称必须以 NUL 补齐")


def decode_payload(data):
    validate_payload(data)
    lut = struct.unpack_from(">256H", data, 0x66)
    return dict(name=_name(data).decode("ascii"), family=data[0x2c], lut=list(lut),
                monotone=all(a <= b for a, b in zip(lut, lut[1:])) and lut[-1] <= LUT_MAX,
                params={k: v * s for (k, s), v in zip(STEPS.items(), struct.unpack_from("7b", data, 0x18))},
                control_points=list(struct.iter_unpack("BB", data[0x2f:0x37])))


def decode_slot(data):
    status = int.from_bytes(data[:2], "little") if len(data) >= 2 else None
    result = dict(status=status, length=len(data), name="", state="unknown")
    if not data or len(data) == 36 and not status:
        return dict(result, state="empty")
    name = _name(data).decode("ascii", "replace")
    if len(data) == 36 and status == 1:
        # The sequence maps to menu controls provisionally; the six raw bytes are verified.
        raw_params = list(struct.unpack_from("6b", data, 0x1b))
        return dict(result, state="params", name=name, raw_params=raw_params,
                    params=dict(zip(tuple(STEPS)[1:], (v / 4 for v in raw_params))))
    if len(data) == PAYLOAD_SIZE and status == 2:
        return dict(result, state="curve", name=name)
    return result


def slot_record(slot, data):
    return dict(slot=slot, **decode_slot(data), payloadBase64=base64.b64encode(data).decode("ascii"))


@lru_cache(maxsize=1)
def preset_pack():
    return json.loads((PACK / "builtin_presets.json").read_bytes())


@lru_cache(maxsize=1)
def _canonical_luma():
    import numpy as np
    return np.asarray(json.loads((PACK / "canonical_luma.json").read_bytes()))


def _isotonic(values, weights):
    blocks = []
    for i, (value, weight) in enumerate(zip(values, weights)):
        blocks.append((i, value, weight))
        while len(blocks) > 1 and blocks[-2][1] > blocks[-1][1]:
            _, right, nr = blocks.pop()
            start, left, nl = blocks.pop()
            blocks.append((start, (left * nl + right * nr) / (nl + nr), nl + nr))
    result = list(values)
    for (start, value, _), (end, _, _) in zip(blocks, blocks[1:] + [(len(values), 0, 0)]):
        result[start:end] = [value] * (end - start)
    return result


def _fit(x, y, weights):
    import numpy as np
    from scipy.interpolate import PchipInterpolator
    x, y, weights = map(np.asarray, (x, y, weights))
    uniq, indices = np.unique(x, return_inverse=True)
    mass = np.bincount(indices, weights=weights)
    averages = np.bincount(indices, weights=y * weights) / mass
    curve = PchipInterpolator(uniq, _isotonic(averages, mass))(np.linspace(0, 1, 256))
    return np.maximum.accumulate(np.floor(np.clip(curve, 0, 1) * LUT_MAX + .5)).astype(int)


def _summary(values):
    import numpy as np
    return {"mean": float(np.mean(values)), "p95": float(np.quantile(values, .95))}


def _tone(lut):
    import numpy as np
    diff = np.diff(lut)
    flats = np.flatnonzero(np.r_[True, diff != 0, True])
    return dict(black=float(lut[0] / LUT_MAX), mid=float(lut[128] / LUT_MAX),
                white=float(lut[-1] / LUT_MAX), flatSteps=int(np.count_nonzero(diff == 0)),
                longestFlat=int(np.diff(flats).max() - 1), maxStep=float(diff.max() * 255 / LUT_MAX))


def _lab(rgb):
    import numpy as np
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    xyz = linear @ np.array([[.4124564, .2126729, .0193339],
                             [.3575761, .7151522, .1191920],
                             [.1804375, .0721750, .9503041]]) / [.95047, 1, 1.08883]
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    x, y, z = f.T
    return np.stack((116 * y - 16, 500 * (x - y), 200 * (y - z)), axis=-1)


def _delta_e2000(left, right):
    import numpy as np
    l1, a1, b1 = left.T
    l2, a2, b2 = right.T
    c = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    factor = 1.5 - .5 * np.sqrt(c**7 / (c**7 + 25**7))
    a1, a2 = a1 * factor, a2 * factor
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    h1, h2 = np.degrees(np.arctan2(b1, a1)) % 360, np.degrees(np.arctan2(b2, a2)) % 360
    d = h2 - h1
    separated = np.abs(d) > 180
    neutral = c1 * c2 == 0
    dh = np.where(neutral, 0, np.where(separated, d - np.sign(d) * 360, d))
    h_sum = h1 + h2
    h = np.where(neutral, h_sum, (h_sum + np.where(separated, np.where(h_sum < 360, 360, -360), 0)) / 2)
    l, c = (l1 + l2) / 2, (c1 + c2) / 2
    t = 1 - .17 * np.cos(np.radians(h - 30)) + .24 * np.cos(np.radians(2 * h))
    t += .32 * np.cos(np.radians(3 * h + 6)) - .20 * np.cos(np.radians(4 * h - 63))
    rt = -2 * np.sqrt(c**7 / (c**7 + 25**7)) * np.sin(np.radians(60 * np.exp(-((h - 275) / 25)**2)))
    dl = (l2 - l1) / (1 + .015 * (l - 50)**2 / np.sqrt(20 + (l - 50)**2))
    dc = (c2 - c1) / (1 + .045 * c)
    hue = 2 * np.sqrt(c1 * c2) * np.sin(np.radians(dh / 2)) / (1 + .015 * c * t)
    return np.sqrt(np.maximum(0, dl**2 + dc**2 + hue**2 + rt * dc * hue))


def fit_lut_to_z30_curve(source, mode="auto"):
    """Fit a CubeLUT, Nikon recipe, callable RGB transform or a regular RGB grid."""
    import numpy as np
    from .nikon_np3 import _source

    if mode not in ("auto", *MODES):
        raise ValueError("拟合模式须为 auto、neutral、channels 或 hybrid")
    supplied_grid = isinstance(source, (list, np.ndarray))
    n = len(source) if supplied_grid else 9
    if not 3 <= n <= 33:
        raise ValueError("RGB 网格边长须在 3–33 之间")
    axis = np.linspace(0, 1, n)
    rgb = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1)
    transform = source if callable(source) else None
    if supplied_grid:
        target = np.asarray(source, dtype=float)
    else:
        transform = transform or _source(source)[0]
        # Existing recipe transforms take an image-shaped RGB array.
        target = np.asarray(transform(rgb.reshape(n * n, n, 3))).reshape(rgb.shape)
    if target.shape != rgb.shape or not np.isfinite(target).all():
        raise ValueError("RGB 网格需要有限的 [R][G][B][3] 数据")
    target = np.clip(target, 0, 1)
    diagonal = target[np.arange(n), np.arange(n), np.arange(n)]
    luma = np.array([.2126, .7152, .0722])
    neutral = diagonal @ luma
    # Fit each input channel equally over a uniform RGB grid, with an optional
    # neutral-axis weight so hue shifts cannot dominate mid-gray.
    channels = np.stack([np.moveaxis(target[..., c], c, 0).reshape(n, -1).mean(1)
                         for c in range(3)]).mean(0)
    flat, truth = rgb.reshape(-1, 3), target.reshape(-1, 3)
    truth_lab = _lab(truth)
    candidates = []
    for key, y in zip(MODES, (neutral, channels, (.6 * neutral + .4 * channels))):
        lut = _fit(axis, y, np.r_[3, np.ones(n - 2), 3])
        fit = np.interp(flat, np.linspace(0, 1, 256), lut / LUT_MAX)
        delta_luma = np.abs((truth - fit) @ luma) * 255
        delta_rgb = np.linalg.norm(truth - fit, axis=-1) * 255 / np.sqrt(3)
        fit_lab = _lab(fit)
        metrics = dict(samples=len(flat), luma=_summary(delta_luma), rgb=_summary(delta_rgb),
                       lab=_summary(np.linalg.norm(truth_lab - fit_lab, axis=-1)),
                       deltaE2000=_summary(_delta_e2000(truth_lab, fit_lab)))
        tone = _tone(lut)
        score = (metrics["deltaE2000"]["mean"] + .12 * metrics["luma"]["mean"]
                 + .025 * metrics["luma"]["p95"] + .02 * tone["longestFlat"]
                 + .04 * max(0, tone["maxStep"] - 3))
        candidates.append(dict(mode=key, lut=lut.tolist(), metrics=metrics, tone=tone, score=score))
    result = min(candidates, key=lambda c: c["score"]) if mode == "auto" else candidates[MODES.index(mode)]
    return dict(result, candidates={c["mode"]: c["score"] for c in candidates},
                warning="1D 曲线只近似影调。分色相、分离色调和局部处理保留在手机端。")


def fit_photo_to_z30_curve(image):
    """Transfer a reference luminance distribution from a canonical scene."""
    import numpy as np
    from PIL import Image, ImageOps

    if isinstance(image, (bytes, bytearray, memoryview)):
        raw = bytes(image)
        # Nikon RAW is TIFF-based. Pillow can identify its container without
        # being able to decode the CFA image or pick the largest useful JPEG.
        if raw.startswith((b"II*\0", b"MM\0*")):
            raw = extract_embedded_jpeg(raw) or raw
        try:
            image = Image.open(io.BytesIO(raw))
            image.load()
        except OSError:
            jpeg = extract_embedded_jpeg(raw)
            if jpeg is None:
                raise ValueError("无法解码参考图或找到内嵌 JPEG") from None
            image = Image.open(io.BytesIO(jpeg))
    if isinstance(image, Image.Image):
        image = ImageOps.exif_transpose(image)
        image.thumbnail((192, 192))
        pixels = np.asarray(image.convert("RGBA"), dtype=float)
        rgb = pixels[..., :3][pixels[..., 3] >= 128] / 255
    else:
        rgb = np.asarray(image, dtype=float).reshape(-1, 3)
        if rgb.size and rgb.max() > 1:
            rgb = rgb / 255
    if not len(rgb) or not np.isfinite(rgb).all():
        raise ValueError("参考图没有可用像素")
    luma = np.clip(rgb, 0, 1) @ [.2126, .7152, .0722]
    canon = _canonical_luma()
    probabilities = np.linspace(0, 1, 65)
    x = np.r_[0, np.interp(probabilities, np.linspace(0, 1, len(canon)), canon), 1]
    y = np.r_[np.quantile(luma, 0), np.quantile(luma, probabilities), np.quantile(luma, 1)]
    lut = _fit(x, y, np.ones(len(x)))
    error = np.abs(np.interp(x, np.linspace(0, 1, 256), lut / LUT_MAX) - y) * 255
    return dict(mode="photo", lut=lut.tolist(), tone=_tone(lut),
                metrics=dict(samples=len(luma), luma=_summary(error),
                             clipLow=float(np.mean(luma <= .003)), clipHigh=float(np.mean(luma >= .997))),
                warning="从参考图的亮度分位数推定影调。结果受场景和曝光影响。")


_SOI = b"\xff\xd8\xff"
_SOF = {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf}


def _jpeg_end(raw, pos):
    frame = scan = False
    while pos + 1 < len(raw) and raw[pos] == 255:
        pos += 1
        while pos < len(raw) and raw[pos] == 255:
            pos += 1
        if pos == len(raw):
            break
        marker = raw[pos]
        pos += 1
        if marker == 0xd9:
            return pos if frame and scan else None
        if marker in (0, 0xd8) or 0xd0 <= marker <= 0xd7 or pos + 2 > len(raw):
            break
        size = (raw[pos] << 8) | raw[pos + 1]
        if size < 2 or pos + size > len(raw):
            break
        if marker in _SOF:
            frame = size >= 8 and any(raw[pos + 3:pos + 5]) and any(raw[pos + 5:pos + 7])
        pos += size
        if marker == 0xda and frame and size >= 6:
            scan = True
            while (pos := raw.find(b"\xff", pos)) >= 0:
                first = pos
                while pos < len(raw) and raw[pos] == 255:
                    pos += 1
                if pos == len(raw):
                    return None
                if raw[pos] != 0 and not 0xd0 <= raw[pos] <= 0xd7:
                    pos = first
                    break
                pos += 1
            if pos < 0:
                break
    return None


def extract_embedded_jpeg(raw_bytes):
    """Return the largest structurally complete embedded JPEG, or None."""
    raw = bytes(raw_bytes)
    start = end = 0
    for match in re.finditer(_SOI, raw):
        stop = _jpeg_end(raw, match.start() + 2)
        if stop is not None and stop - match.start() > end - start:
            start, end = match.start(), stop
    return raw[start:end] or None
