import gzip
import io
import struct
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps
from PIL import ImageFilter
from scipy.ndimage import map_coordinates

WEIGHTS = np.array([0.2126, 0.7152, 0.0722], np.float32)
LMS = np.array([[.4122214708,.5363325363,.0514459929],[.2119034982,.6806995451,.1073969566],[.0883024619,.2817188376,.6299787005]], np.float32)
LAB = np.array([[.2104542553,.793617785,-.0040720468],[1.9779984951,-2.428592205,.4505937099],[.0259040371,.7827717662,-.808675766]], np.float32)
INV_LMS = np.linalg.inv(LMS)
INV_LAB = np.linalg.inv(LAB)
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
ICC = SRGB.tobytes()
FORMATS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}


def luminance(rgb):
    return rgb @ WEIGHTS


def srgb_to_linear(rgb):
    x = np.asarray(rgb, np.float32)
    return np.where(x <= .04045, x / 12.92, ((np.maximum(x, 0) + .055) / 1.055) ** 2.4)


def linear_to_srgb(rgb):
    x = np.asarray(rgb, np.float32)
    return np.where(x <= .0031308, 12.92*x, 1.055*np.maximum(x, 0)**(1/2.4)-.055)


def to_oklab(rgb):
    return np.cbrt(rgb @ LMS.T) @ LAB.T


def from_oklab(lab):
    return ((lab @ INV_LAB.T)**3) @ INV_LMS.T


# Bounded display-only conversion for the RGB8 interactive LUT path.
_TO_RGB8 = np.rint(linear_to_srgb(np.linspace(0, 1, 65536, dtype=np.float32))*255).astype(np.uint8)
_FROM_RGB8 = srgb_to_linear(np.arange(256, dtype=np.float32)/255)


def proxy_codes(linear):
    return _TO_RGB8[np.rint(np.clip(linear, 0, 1)*65535).astype(np.uint16)]


def proxy_linear(codes):
    return _FROM_RGB8[codes]


def _ifd(data):
    endian = "<" if data[:2] == b"II" else ">"
    offset = struct.unpack_from(endian+"I", data, 4)[0]
    count = struct.unpack_from(endian+"H", data, offset)[0]
    return endian, offset, count


def _tag_tiff(data):
    # OpenCV writes a lossless RGB strip but omits ICC. Append a new classic
    # TIFF directory pointing at the same strips and a standard ICC tag.
    endian, offset, count = _ifd(data)
    start = offset + 2
    entries = [data[i:i+12] for i in range(start, start+12*count, 12)
               if struct.unpack_from(endian+"H", data, i)[0] != 34675]
    result = bytearray(data)
    result.extend(b"\0" * (len(result) % 2))
    entries.append(struct.pack(endian+"HHII", 34675, 7, len(ICC), len(result)))
    result.extend(ICC)
    result.extend(b"\0" * (len(result) % 2))
    struct.pack_into(endian+"I", result, 4, len(result))
    result.extend(struct.pack(endian+"H", len(entries)))
    result.extend(b"".join(sorted(entries, key=lambda e: struct.unpack_from(endian+"H", e)[0])))
    result.extend(data[start+12*count:start+12*count+4])
    return result


def read_pixels(path):
    data = Path(path).read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in {"JPEG", "PNG", "TIFF", "WEBP"}:
            raise ValueError("仅支持 JPG、PNG、WebP 和 TIFF")
        if min(im.size) < 2:
            raise ValueError("图像短边至少需要 2 像素")
        orientation = im.getexif().get(274, 1)
        profile = im.info.get("icc_profile")
        if im.mode == "CMYK":
            raise ValueError("请先将 CMYK 图像转换为 RGB")
        if orientation != 1 and im.format == "TIFF":
            data = bytearray(data)
            endian, offset, count = _ifd(data)
            for i in range(offset+2, offset+2+12*count, 12):
                if struct.unpack_from(endian+"H", data, i)[0] == 274:
                    struct.pack_into(endian+"H", data, i+8, 1)
                    break
    pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if pixels is None or pixels.dtype not in (np.uint8, np.uint16):
        raise ValueError("无法解码为 8/16 位图像")
    rgb = (cv2.cvtColor(pixels, cv2.COLOR_GRAY2RGB) if pixels.ndim == 2
           else cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB))
    if orientation != 1:
        planes = []
        for channel in rgb.transpose(2, 0, 1):
            plane = Image.fromarray(channel)
            plane.getexif()[274] = orientation
            planes.append(np.asarray(ImageOps.exif_transpose(plane)))
        rgb = np.stack(planes, axis=-1)
    return rgb, profile


def read_image(path):
    rgb, profile = read_pixels(path)
    x = rgb.astype(np.float32) / np.iinfo(rgb.dtype).max
    if profile:
        src = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        if src.tobytes()[128:] != ICC[128:]:
            # Sample LittleCMS's RGB transform on a 65³ lattice to retain
            # sub-8-bit input gradients through interpolation.
            axis = np.linspace(0, 255, 65).round().astype(np.uint8)
            grid = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), -1)
            lut = ImageCms.profileToProfile(Image.fromarray(grid.reshape(-1,65,3)), src, SRGB)
            lut = np.asarray(lut).reshape(65,65,65,3).astype(np.float32)/255
            coords = np.interp(x.transpose(2,0,1)*255, axis, np.arange(65)).astype(np.float32)
            x = np.stack([map_coordinates(lut[...,i], coords, order=1) for i in range(3)], -1)
    return srgb_to_linear(x)


def quantize(linear, bits):
    top = (1 << bits)-1
    return np.rint(np.clip(linear_to_srgb(linear), 0, 1)*top).astype(np.uint16 if bits==16 else np.uint8)


def save_pixels(path, rgb):
    path = Path(path)
    tiff = path.suffix.lower() in {".tif",".tiff"}
    ok, buf = cv2.imencode(".tif" if tiff else ".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise OSError(f"编码失败 {path}")
    path.write_bytes(_tag_tiff(buf.tobytes()) if tiff else buf.tobytes())


def display_transform(linear, operator="sigmoid"):
    """Map scene RGB to display-linear RGB with one hue-preserving shoulder."""
    rgb = np.maximum(linear, 0)
    peak = cv2.max(cv2.max(rgb[..., 0], rgb[..., 1]), rgb[..., 2]).reshape(rgb.shape[:2])
    knee = .86 if operator == "filmic" else .88
    above = np.maximum(peak - knee, 0)
    # Unit slope at the join, exact middle gray, and room for sensor superwhites.
    x = above / (1-knee)
    if operator == "filmic":
        shoulder = above/(1+x)
    else:
        shoulder = above/np.sqrt(1+x*x)
    toe = .10*peak*np.maximum(1-peak/.18, 0)**2
    mapped = np.minimum(peak, knee) + shoulder - toe
    return rgb * (mapped / np.maximum(peak, 1e-10))[..., None]


def display_highlights(rgb, original):
    """Reserve headroom only where grading lifts a display pixel past its knee."""
    peak = np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])
    previous = np.maximum(np.maximum(original[..., 0], original[..., 1]), original[..., 2])
    knee = np.clip(previous, .96, 1)
    above = np.maximum(peak - knee, 0)
    room = 1 - knee
    mapped = np.minimum(peak, knee) + above * room / np.maximum(room + above, 1e-8)
    return np.maximum(rgb, 0) * (mapped / np.maximum(peak, 1e-10))[..., None]


_PROXY_WORKERS = ThreadPoolExecutor(max_workers=3, thread_name_prefix="cube")


class CubeLUT:
    """Adobe red-fastest 3D table with trilinear interpolation in display sRGB."""
    def __init__(self, source):
        size = None
        rows = []
        low, high = np.zeros(3, np.float32), np.ones(3, np.float32)
        for line in source.splitlines():
            parts = line.partition("#")[0].strip().split()
            if not parts or parts[0] == "TITLE":
                continue
            key = parts[0]
            if key == "LUT_3D_SIZE" and len(parts) == 2:
                size = int(parts[1])
                if not 2 <= size <= 128:
                    raise ValueError("LUT 边长须为 2 到 128")
            elif key in {"DOMAIN_MIN", "DOMAIN_MAX"} and len(parts) == 4:
                bound = low if key == "DOMAIN_MIN" else high
                bound[:] = list(map(float, parts[1:]))
            elif len(parts) == 3:
                rows.append(tuple(map(float, parts)))
            else:
                raise ValueError("仅支持标准三维 .cube 文件")
        if not size or len(rows) != size**3 or not np.all(high > low):
            raise ValueError("LUT 尺寸或输入范围不匹配")
        self.table = np.array(rows, np.float32).reshape(size, size, size, 3)
        if not all(np.isfinite(a).all() for a in (low, high, self.table)):
            raise ValueError("LUT 数值必须有限")
        self.low, self.scale = low, (size-1)/(high-low)

    @classmethod
    def from_plut(cls, packed):
        """Decode a red-fastest 33³ table with red-axis or mixed RGB deltas."""
        raw = gzip.decompress(packed)
        size = 33
        count = size**3 * 3
        if (len(raw) != 8 + 2*count or raw[:6] != b"PLUT\x21\x10"
                or raw[6] not in (1, 2) or raw[7] != 12):
            raise ValueError("无效的 PLUT 33³ 色表")
        low, high = np.frombuffer(raw, np.uint8, offset=8).reshape(2, count).astype(np.uint16)
        values = (low | (high << 8)).reshape(size, size, size, 3)
        axes = (2,)
        if raw[6] == 2:
            values = (values >> 1) ^ (-(values & 1))
            axes = (2, 1, 0)
        for axis in axes:
            np.cumsum(values, axis=axis, dtype=np.uint16, out=values)
        return cls.from_table(values.astype(np.float32) / 4095)

    @classmethod
    def from_table(cls, table):
        obj = cls.__new__(cls)
        obj.table = np.ascontiguousarray(table, dtype=np.float32)
        obj.low = np.zeros(3, np.float32)
        obj.scale = np.full(3, len(table)-1, np.float32)
        return obj

    def apply8(self, pixels, strength=100):
        """RGB8 proxy. Pillow interpolates the three channels together in C."""
        if not 0 <= strength <= 100:
            raise ValueError("LUT 强度须为 0 到 100")
        if strength == 0:
            return pixels
        size = len(self.table)
        if size > 65 or np.any(self.low) or np.any(self.scale != size - 1):
            return np.rint(self.apply(pixels.astype(np.float32)/255, strength)*255).astype(np.uint8)
        filt = self._proxy_filter(strength)

        def apply_strip(strip):
            return np.asarray(Image.fromarray(strip).filter(filt))

        if pixels.shape[0]*pixels.shape[1] < 200000:
            return apply_strip(pixels)
        return np.concatenate(list(_PROXY_WORKERS.map(apply_strip, np.array_split(pixels, 3))))

    @lru_cache(maxsize=16)
    def _proxy_filter(self, strength):
        size = len(self.table)
        values = self.table
        if strength != 100:
            axis = np.linspace(0, 1, size, dtype=np.float32)
            blue, green, red = np.meshgrid(axis, axis, axis, indexing="ij")
            identity = np.stack((red, green, blue), axis=-1)
            values = identity + (values - identity)*(strength/100)
        return ImageFilter.Color3DLUT(size, values.reshape(-1, 3))

    def apply(self, rgb, strength=100):
        if rgb.dtype == np.uint8:
            return self.apply8(rgb, strength)
        if not 0 <= strength <= 100:
            raise ValueError("LUT 强度须为 0 到 100")
        if strength == 0:
            return rgb
        result = np.empty_like(rgb)
        for start in range(0, len(rgb), 128):
            tile = rgb[start:start+128]
            coords = ((tile-self.low)*self.scale).transpose(2, 0, 1)[::-1]
            target = np.stack([map_coordinates(self.table[..., c], coords, order=1,
                                                mode="nearest") for c in range(3)], -1)
            result[start:start+128] = np.clip(tile+(target-tile)*(strength/100), 0, 1)
        return result
