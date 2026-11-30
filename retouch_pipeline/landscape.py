import cv2
import numpy as np

from .color import from_oklab, luminance, to_oklab


def guided_mask(guide, mask, radius_pct=.012):
    r = max(1, round(min(guide.shape)*radius_pct))
    kernel = (2*r+1, 2*r+1)
    def mean(x):
        return cv2.boxFilter(x, -1, kernel, borderType=cv2.BORDER_REFLECT)
    mu, p = mean(guide), mean(mask)
    slope = (mean(guide*mask)-mu*p)/(np.maximum(mean(guide*guide)-mu*mu, 0)+.00015)
    return np.clip(mean(slope)*guide+mean(p-slope*mu), 0, 1)


def landscape_masks(rgb):
    y = luminance(rgb)
    h, w = y.shape
    pos = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    r, g, b = cv2.split(rgb)
    smooth = cv2.blur(y, (max(1, round(min(h,w)*.012)),)*2)
    quiet = 1/(1+24*np.abs(y-smooth))
    blue = np.clip((b-r)/(y+.025)*2+.18, 0, 1)
    neutral = np.clip((y-.14)*4, 0, 1)*np.clip(1-3*np.abs(b-r)/(y+.04), 0, 1)
    sky = guided_mask(y, np.maximum(blue, neutral)*np.clip((.66-pos)/.22, 0, 1)*quiet)
    water = guided_mask(y, np.maximum(blue, neutral)*np.clip((pos-.48)/.19, 0, 1)*quiet)*(1-sky)
    green = np.clip((g-np.maximum(.86*r, b))/(y+.02)*3, 0, 1)
    foliage = guided_mask(y, green)*(1-sky)*(1-water)
    ground = (1-sky)*(1-water)*(1-foliage)*np.clip((pos-.20)*4, 0, 1)
    return dict(sky=sky, water=water, foliage=foliage, ground=ground, luma=y)


def grade_landscape(rgb, masks, recipe, amount):
    sky, water, leaves = (masks[k] for k in ("sky", "water", "foliage"))
    y = masks["luma"]
    haze = recipe.sky_dehaze + .16*amount
    ev = sky*(recipe.sky_ev-.26*amount-haze*np.clip(.5-y, 0, .5))
    ev += water*recipe.water_ev + masks["ground"]*recipe.background_ev
    lab = to_oklab(rgb*np.exp2(ev)[..., None])
    a, b = lab[..., 1].copy(), lab[..., 2].copy()
    chroma = np.hypot(a, b)
    hue = np.arctan2(b, a)
    # Pull cyan/blue modestly toward a blue-cyan anchor and separate yellow-greens.
    delta = np.arctan2(np.sin(-2.02-hue), np.cos(-2.02-hue))
    hue += delta * sky*np.clip(chroma*12, 0, 1)*(.12*amount+.22*haze)
    hue += np.deg2rad(recipe.foliage_hue+3*amount)*leaves
    chroma *= 1+sky*(recipe.sky_chroma+.10*amount)+leaves*(recipe.foliage_chroma-.08*amount)
    lab[..., 1], lab[..., 2] = chroma*np.cos(hue), chroma*np.sin(hue)
    return np.maximum(from_oklab(lab), 0)
