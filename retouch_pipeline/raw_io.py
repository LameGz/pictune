"""Decode into extended linear sRGB. Keep the camera file independent of the proxy."""
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from .color import read_image, srgb_to_linear

try:
    import rawpy
except ImportError:
    rawpy = None

RAW_FORMATS = {".nef", ".cr2", ".cr3", ".arw", ".dng", ".raf", ".orf", ".rw2"}


def camera_name(stream):
    try:
        with Image.open(io.BytesIO(stream.getbuffer())) as image:
            return str(image.getexif().get(272, "")).rstrip("\0").strip()
    except (ValueError, OSError, SyntaxError):
        return ""


def decode(path, highlight_mode="blend"):
    path = Path(path)
    if path.suffix.lower() not in RAW_FORMATS:
        return read_image(path), dict(kind=path.suffix[1:].upper(), camera_model="",
                                      fallback_embedded_jpeg=False, headroom_ev=0, has_superwhite=False)
    if rawpy is None:
        raise ValueError("相机 RAW 需要 rawpy。请安装 rawpy，或上传 JPG、PNG、TIFF。")
    with io.BytesIO(path.read_bytes()) as stream, rawpy.RawPy() as raw:
        meta = dict(kind="RAW", camera_model=camera_name(stream), fallback_embedded_jpeg=False,
                    headroom_ev=2, has_superwhite=False)
        try:
            raw.open_buffer(stream)
            raw.unpack()
            mode = (rawpy.HighlightMode.ReconstructDefault if highlight_mode == "reconstruct"
                    else rawpy.HighlightMode.Blend)
            pixels = raw.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
                                     use_camera_wb=True, no_auto_bright=True, gamma=(1, 1),
                                     output_color=rawpy.ColorSpace.sRGB, output_bps=16,
                                     exp_shift=.25, exp_preserve_highlights=1., highlight_mode=mode)
            linear = pixels.astype(np.float32) * (4. / 65535.)
            meta["has_superwhite"] = bool(linear.max() > 1)
        except (rawpy.LibRawError, ValueError, OSError) as exc:
            try:
                # Opening and unpacking are separate so an unsupported sensor codec
                # can still leave a usable preview directory.
                thumb = raw.extract_thumb()
                if thumb.format != rawpy.ThumbFormat.JPEG:
                    raise ValueError("无内嵌 JPEG")
                with Image.open(io.BytesIO(thumb.data)) as preview:
                    pixels = np.asarray(ImageOps.exif_transpose(preview).convert("RGB"))
                linear = srgb_to_linear(pixels.astype(np.float32) / 255)
                meta.update(fallback_embedded_jpeg=True, headroom_ev=0)
            except (rawpy.LibRawError, ValueError, OSError) as thumb_error:
                raise ValueError("无法读取这张 RAW，也没有可用的内嵌预览。") from thumb_error
        return linear, meta


def downsize(image, edge):
    h, w = image.shape[:2]
    scale = min(1, edge / max(h, w))
    if scale == 1:
        return image
    return cv2.resize(image, (max(1, round(w*scale)), max(1, round(h*scale))),
                      interpolation=cv2.INTER_AREA)
