import cv2
import numpy as np

from .color import from_oklab, luminance, quantize, to_oklab
from .landscape import guided_mask
from .scene_classifier import skin_probability
from .stage0_baseline import guided_filter


def split_bands(rgb):
    side = min(rgb.shape[:2])
    fine = cv2.GaussianBlur(rgb, (0, 0), max(.5, side*.0018))
    low = guided_filter(fine, max(2, round(side*.035)))
    high = rgb-fine
    high.flags.writeable = False
    return low, fine-low, high


def portrait_masks(rgb, faces):
    h, w = rgb.shape[:2]
    y, x = np.ogrid[:h, :w]
    geometry = {k: np.zeros((h, w), np.float32) for k in ("face", "eyes", "lips", "hair", "shape")}
    likelihood = skin_probability(quantize(rgb, 8))
    lab = to_oklab(rgb)
    for fx, fy, fw, fh in faces:
        u, v = (x/w-fx)/fw, (y/h-fy)/fh
        def ellipse(cx, cy, rx, ry):
            return np.clip((1-((u-cx)/rx)**2-((v-cy)/ry)**2)*4, 0, 1).astype(np.float32)
        def add(key, m):
            np.maximum(geometry[key], m, out=geometry[key])
        face = ellipse(.5, .51, .54, .60)
        add("face", face)
        add("hair", ellipse(.5, .07, .53, .15))
        add("eyes", np.maximum(ellipse(.31, .40, .17, .085), ellipse(.69, .40, .17, .085)))
        add("lips", ellipse(.5, .75, .19, .082))
        add("shape", ellipse(.61, .55, .24, .26)*.5+ellipse(.49, .53, .065, .19)*.5)
        cheek = ellipse(.32, .58, .12, .10)>.8
        if cheek.any():
            ref = np.median(lab[cheek, 1:], axis=0)
            adaptive = np.exp(-((lab[..., 1]-ref[0])**2+(lab[..., 2]-ref[1])**2)/.0018)
            likelihood = np.maximum(likelihood, .9*adaptive*face)
    guide = luminance(rgb)
    protection = np.maximum.reduce([geometry[k] for k in ("eyes", "lips", "hair")])
    face = geometry["face"] if faces else likelihood
    skin = guided_mask(guide, face*likelihood)*(1-protection)
    return geometry | dict(skin=skin, background=1-guided_mask(guide, face))


def portrait_base(bands, masks, recipe, amount):
    low, mid, _ = bands
    skin = masks["skin"]
    radius = max(1, round(min(skin.shape)*.045))
    smooth = cv2.boxFilter(low, -1, (2*radius+1,)*2)
    even = low + (smooth-low)*(.48*recipe.low_evenness*skin)[..., None]
    base = even + mid*(1-.48*recipe.mid_blemish*skin)[..., None]
    ev = skin*(recipe.skin_ev+.10*amount+.08*amount*masks["shape"])
    ev += recipe.eye_clarity*.38*masks["eyes"] + recipe.background_ev*masks["background"]
    return np.maximum(base*np.exp2(ev)[..., None], 0)


def guard_skin(reference, graded, mask, rosy=0., enabled=True):
    if not enabled and rosy == 0:
        return graded
    target = to_oklab(graded)
    src = to_oklab(reference)
    a, b = target[..., 1], target[..., 2]
    hue = np.arctan2(b, a)
    chroma = np.hypot(a, b)
    if enabled:
        ref_h = np.arctan2(src[..., 2], src[..., 1])
        delta = np.arctan2(np.sin(hue-ref_h), np.cos(hue-ref_h))
        hue = ref_h+np.clip(delta, -.09, .09)
        ref_c = np.hypot(src[..., 1], src[..., 2])
        # OKLab chroma scales with lightness; scale reference chroma by the
        # lightness ratio so brightening dark portraits never desaturates skin
        # into gray patches beside eyes or forehead.
        l_ratio = np.clip(target[..., 0] / np.maximum(src[..., 0], 1e-4), .5, 3.0)
        scaled_c = ref_c * l_ratio
        chroma = np.clip(chroma, scaled_c*.82, scaled_c*1.25+.004)
    hue -= rosy*.10
    chroma *= 1+.10*rosy
    target[..., 1] = a+(chroma*np.cos(hue)-a)*mask
    target[..., 2] = b+(chroma*np.sin(hue)-b)*mask
    return np.maximum(from_oklab(target), 0)


def restore_detail(base, high):
    # Reserve per-channel room first. The signed pore/lash residual has unit gain.
    return np.clip(base, np.maximum(0, -high), np.minimum(1, 1-high)) + high
