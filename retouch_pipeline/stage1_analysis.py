from dataclasses import dataclass
from threading import Lock

import cv2
import numpy as np

from .color import linear_to_srgb, luminance, read_pixels
from .stage0_baseline import gradient

_GRABCUT_LOCK = Lock()


@dataclass
class LightPlan:
    theta_deg: float
    confidence: float
    source_contrast_ev: float
    p90_p10: float
    shadow_headroom: float
    haze_level: float
    target_contrast_ev: float
    auto_angle: bool


@dataclass
class Analysis:
    masks: dict
    depth: np.ndarray
    normals: np.ndarray
    valid: np.ndarray
    roi: np.ndarray
    plan: LightPlan
    backend: str
    note: str


def blur(a, sigma):
    return cv2.GaussianBlur(a, (0,0), max(.6, sigma))


def contrast(y, roi):
    values = y[roi]
    if values.size == 0:
        return 0.
    lo, hi = np.percentile(values, [10,90])
    return float(np.log2(max(hi,1e-6)/max(lo,1e-6)))


def fast_subject(rgb):
    h,w = rgb.shape[:2]
    yy,xx = np.mgrid[:h,:w].astype(np.float32)
    prior = np.exp(-2.6*((2*xx/max(w-1,1)-1)**2+(1.8*yy/max(h-1,1)-.87)**2))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    background = np.median(lab[prior<.18], axis=0) if np.any(prior<.18) else lab[0,0]
    diff = np.linalg.norm(lab-background, axis=2)
    saliency = np.clip(diff/max(5,np.percentile(diff,92)),0,1).astype(np.float32)
    score = .53*prior+.47*saliency
    seeds = np.where(score>.48,cv2.GC_PR_FGD,cv2.GC_PR_BGD).astype(np.uint8)
    seeds[prior<.09] = cv2.GC_BGD
    seeds[(prior>.60)&(score>.70)] = cv2.GC_FGD
    if min(h,w)>=12 and np.any(seeds==1) and np.any(seeds==0):
        with _GRABCUT_LOCK:
            cv2.setRNGSeed(13)
            cv2.grabCut(np.uint8(rgb*255), seeds, None, np.zeros((1,65)), np.zeros((1,65)), 2, cv2.GC_INIT_WITH_MASK)
        hard = seeds % 2
    else:
        hard = (score>.53).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(5,5))
    return blur(cv2.morphologyEx(hard,cv2.MORPH_CLOSE,kernel).astype(np.float32),1.3)


def read_mask(path, shape):
    rgb, _ = read_pixels(path)
    if rgb.shape[:2] != shape:
        raise ValueError("主体蒙版方向校正后的尺寸必须与原图一致")
    return luminance(rgb.astype(np.float32))/np.iinfo(rgb.dtype).max


def analyze(s, config, external_subject_mask=None, ai_provider=None):
    y = luminance(s.base)
    h,w = y.shape
    scale = min(1.,320/max(h,w))
    size = (max(2,round(w*scale)),max(2,round(h*scale)))
    small = cv2.resize(s.base,size,interpolation=cv2.INTER_AREA)
    rgb = np.clip(linear_to_srgb(small),0,1)
    def full(a):
        return cv2.resize(a,(w,h),interpolation=cv2.INTER_LINEAR)
    note, backend = "离线显著性与 GrabCut，几何为单图估计。", "fast"
    subject = external_subject_mask
    if config.backend=="ai" and subject is None:
        if ai_provider is None:
            note = "未配置本地分割模型，已回退 fast。"
        else:
            try:
                subject = np.asarray(ai_provider(rgb), np.float32)
                if subject.shape != rgb.shape[:2] or not np.isfinite(subject).all():
                    raise ValueError("无效模型输出")
                subject = full(np.clip(subject,0,1))
                note, backend = "使用本地分割提供器。","ai"
            except Exception as exc:  # Optional provider libraries use their own exception types.
                note, subject = f"本地模型不可用，已回退 fast（{type(exc).__name__}）。", None
    if external_subject_mask is not None:
        note, backend = "主体来自外部蒙版，其余分析使用 fast。","external_mask"
    if subject is None:
        subject = full(fast_subject(rgb))
    if subject.shape!=(h,w) or not np.isfinite(subject).all():
        raise ValueError("主体蒙版尺寸或数值无效")
    subject = np.clip(subject,0,1).astype(np.float32)
    ys = luminance(small)
    lo,hi = map(float,np.percentile(ys,[4,96]))
    smooth = blur(np.clip(ys,lo,hi),max(1,min(size)*.045))
    dx,dy = gradient(smooth)
    mag = np.hypot(dx,dy)
    # Product contours and specular bands can dominate a gradient-magnitude
    # vote. Cap their leverage and give the broad background more influence.
    subject_small = cv2.resize(subject,size,interpolation=cv2.INTER_AREA)
    weight = 1-.85*blur(subject_small,max(1,min(size)*.045))
    weight *= np.minimum(1,float(np.percentile(mag,75))/np.maximum(mag,1e-8))
    norm = float(np.sum(weight*mag))+1e-10
    vote = np.array([(weight*dx).sum(),(weight*dy).sum()])/norm
    yy,xx = np.mgrid[:size[1],:size[0]].astype(np.float32)
    low,high = np.percentile(smooth,[25,75])
    light,dark = smooth>=high,smooth<=low
    center = np.array([xx[light].mean()-xx[dark].mean(),yy[light].mean()-yy[dark].mean()])
    center /= max(1,np.linalg.norm(center))
    direction = .65*vote+.35*center
    confidence = float(np.clip(np.linalg.norm(direction)*min(1,float(hi-lo)/.04),0,1))
    theta = float(np.degrees(np.arctan2(direction[1],direction[0]))%360) if config.theta_deg=="auto" else float(config.theta_deg)
    ground = full(np.clip((yy/max(1,size[1]-1)-.65)/.17,0,1))*(1-subject)
    highlight = np.clip((y-max(.35,hi))/(max(.05,1-max(.35,hi))*.6),0,1).astype(np.float32)
    tex = np.abs(luminance(s.texture))
    material = np.clip(blur(tex,1.3)/max(.001,float(np.percentile(tex[::3,::3],90))),0,1)
    reflection = np.clip((y-full(smooth)) / max(.025,float(hi)*.32),0,1)*np.maximum(ground,subject)
    dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(7,7))
    contour = cv2.dilate(subject,dil)-cv2.erode(subject,dil)
    depth_s = blur(.52*cv2.resize(subject,size)+.32*yy/max(1,size[1]-1)+.16*smooth, max(1,min(size)*.025))
    nx,ny = gradient(depth_s)
    ns = np.stack([-nx*min(size),-ny*min(size),np.ones_like(nx)],-1)
    normals = full(ns)
    normals /= np.maximum(np.linalg.norm(normals,axis=2,keepdims=True),1e-7)
    roi = (y>.0005)&(highlight<.25)&(reflection<.65)
    ratio = contrast(luminance(s.linear),roi)
    plan = LightPlan(theta,confidence,ratio,2**ratio,float(max(0,lo)),float(np.clip(lo/.16,0,1)),ratio+1.,config.theta_deg=="auto")
    masks = dict(subject=subject,contour=contour,highlight=highlight,reflection=reflection,
                 ground=ground,background=1-subject,material=material)
    return Analysis(masks,full(depth_s),normals,np.isfinite(normals).all(2),roi,plan,backend,note)
