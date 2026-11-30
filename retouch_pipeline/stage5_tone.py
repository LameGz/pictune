from dataclasses import dataclass
import numpy as np

from .color import luminance, to_oklab, from_oklab, quantize
from .stage1_analysis import blur


@dataclass
class Tone:
    graded: np.ndarray
    low: np.ndarray
    candidate: np.ndarray
    proof16: np.ndarray


def tone_curve(y, mid, shoulder=.72):
    # Smooth toe, a log exposure contraction around 18% gray, then a
    # rational shoulder with matching value and unit slope at the join.
    toe = y*(.91+.09*y/(y+.018))
    log_ev = np.log2(np.maximum(toe,1e-9)/.18)
    mapped = toe*np.exp2(-mid/100*np.tanh(log_ev))
    excess = np.maximum(mapped-shoulder,0)
    return np.minimum(mapped,shoulder)+excess/(1+excess/(1-shoulder))


def shadow_toe(mapped, analysis, global_ev, config):
    if analysis is None:
        return mapped
    masks = analysis.masks
    weight = masks["background"]*(1-np.maximum.reduce([masks["highlight"],masks["reflection"],masks["contour"]]))
    weight *= np.clip(global_ev/config.dark_ev,0,1)
    # Calibrate on diffuse shadow pixels, preserving the original silhouettes.
    patch = mapped[::3,::3][weight[::3,::3]>.95]
    if patch.size<32:
        return mapped
    p10 = float(np.percentile(patch,10))
    target = ((.04+.055)/1.055)**2.4
    knee = .06
    if not target<p10<knee:
        return mapped
    strength = min(.95,(1-target/p10)/(1-p10/knee)**2)
    return mapped*(1-strength*weight*np.maximum(1-mapped/knee,0)**2)


def compose(s, base, global_ev, sculpt_ev, config, shoulder=.72, analysis=None):
    graded = base*np.exp2(global_ev+sculpt_ev)[...,None]
    y = luminance(graded)
    mapped = shadow_toe(tone_curve(y,config.midtone_compress_pct,shoulder),analysis,global_ev,config)
    low = graded*(mapped/np.maximum(y,1e-9))[...,None]
    lab = to_oklab(low)
    shadows = .12*np.clip(1-y/.055,0,1)**2
    for i in (1,2):
        lab[...,i] += shadows*(blur(lab[...,i],1.3)-lab[...,i])
    low = from_oklab(lab)
    # Preserve headroom at both ends *before* adding the signed bypass.
    guard = np.float32(1e-5)
    low = np.clip(low, np.minimum(s.base,guard-s.texture),
                  np.maximum(s.base,1-guard-s.texture))
    candidate = low+s.texture
    return Tone(graded,low,candidate,quantize(candidate,16))
