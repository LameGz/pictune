from dataclasses import dataclass
import cv2
import numpy as np

from .color import luminance


@dataclass
class Baseline:
    linear: np.ndarray
    base: np.ndarray
    texture: np.ndarray
    edge: np.ndarray
    direction: np.ndarray


def gradient(y):
    return (cv2.Sobel(y, cv2.CV_32F, 1, 0, ksize=3, scale=.125),
            cv2.Sobel(y, cv2.CV_32F, 0, 1, ksize=3, scale=.125))


def guided_filter(rgb, radius):
    guide = luminance(rgb)
    kernel = (2*radius+1,)*2
    def box(a):
        return cv2.boxFilter(a, -1, kernel, borderType=cv2.BORDER_REFLECT)
    mu = box(guide)
    mean = box(rgb)
    var = np.maximum(box(guide*guide)-mu*mu, 0)
    cov = box(rgb*guide[...,None])-mean*mu[...,None]
    slope = cov/(var[...,None]+.00016)
    return box(slope)*guide[...,None] + box(mean-slope*mu[...,None])


def lock(linear, config):
    linear = np.array(linear, np.float32, copy=True)
    base = guided_filter(linear, max(1, round(min(linear.shape[:2])*config.lowpass_radius_pct/100)))
    texture = linear-base
    if np.max(np.abs(base+texture-linear)) > 2e-6:
        raise ArithmeticError("频率分解重组失败")
    dx, dy = gradient(luminance(linear))
    result = Baseline(linear, base, texture, cv2.magnitude(dx,dy), np.arctan2(dy,dx))
    for arr in vars(result).values():
        arr.flags.writeable = False
    return result
