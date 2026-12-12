from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .color import quantize
from .raw_io import downsize


@dataclass(frozen=True)
class Scene:
    mode: str
    message: str
    faces: tuple
    sky_fraction: float
    foliage_fraction: float
    histogram: tuple
    theta: float


MESSAGES = {
    "landscape": "检测到风光照片，已为天空保留层次，让远景更通透。",
    "portrait": "检测到人像，已柔和脸部光影，保留皮肤纹理。",
    "portrait_outdoor": "检测到外景人像，已同时照顾天空层次和自然肤色。",
    "commercial_coaxial": "检测到静物，已沿原有光向勾勒主体轮廓。",
}


def skin_probability(rgb8):
    y, cr, cb = cv2.split(cv2.cvtColor(rgb8, cv2.COLOR_RGB2YCrCb).astype(np.float32))
    return np.clip(1-((cr-151)/25)**2-((cb-109)/26)**2, 0, 1)*np.clip((y-22)/50, 0, 1)


def classify(linear):
    rgb = quantize(downsize(linear, 384), 8)
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    boxes = []
    if min(h, w) >= 24:
        if hasattr(cv2, "CascadeClassifier"):
            detector = cv2.CascadeClassifier(str(Path(__file__).with_name("haarcascade_frontalface_default.xml")))
            boxes = detector.detectMultiScale(gray, 1.13, 5, minSize=(24, 24))
        else:
            # OpenCV's Windows file API can fail on non-ASCII project paths.
            model = Path(__file__).with_name("face_detection_yunet_2023mar.onnx")
            detector = cv2.FaceDetectorYN.create("onnx", np.frombuffer(model.read_bytes(), np.uint8),
                                                 np.empty(0, np.uint8), (w, h), .78)
            _, found = detector.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
            if found is not None:
                boxes = found[:, :4]
    r, g, b = cv2.split(rgb.astype(np.float32))
    top = np.s_[:max(1, h//3)]
    sky = float(((b[top]>r[top]+14) & (b[top]>g[top]*.96) & (b[top]>100)).mean())
    foliage = float(((g>r*1.04) & (g>b*1.10)).mean())
    if len(boxes) == 0:
        mask = (skin_probability(rgb)>.56).astype(np.uint8)
        _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
        boxes = [(x, y, bw, bh) for (x,y,bw,bh,n),(cx,cy) in zip(stats[1:], centers[1:])
                 if .035*h*w < n < .55*h*w and .70 < bw/bh < 1.4 and n/(bw*bh)>.38
                 and .15*w < cx < .85*w and cy < h*.68]
    faces = tuple((float(x/w), float(y/h), float(bw/w), float(bh/h)) for x,y,bw,bh in boxes)
    border = np.r_[gray[:, 0], gray[:, -1], gray[0]]
    center = gray[h//4:max(h//4+1, 3*h//4), w//3:max(w//3+1, 2*w//3)]
    if faces:
        mode = "portrait_outdoor" if sky>.34 or foliage>.16 else "portrait"
    elif sky < .32 and foliage < .12 and np.median(border)<115 and center.mean()>border.mean()+3:
        mode = "commercial_coaxial"
    else:
        mode = "landscape"
    blurred = cv2.blur(gray.astype(np.float32), (9, 9))
    dx = float((blurred[:, -1]-blurred[:, 0]).mean())
    dy = float((blurred[-1]-blurred[0]).mean())
    theta = float(np.degrees(np.arctan2(dy, dx)) % 360)
    hist = tuple(int(v) for v in np.histogram(gray, bins=16, range=(0, 256))[0])
    return Scene(mode, MESSAGES[mode], faces, sky, foliage, hist, theta)
