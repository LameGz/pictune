"""Local darkroom operators in linear sRGB and OKLab. SPDX-License-Identifier: MIT."""
import cv2
import numpy as np

from .color import from_oklab, luminance, to_oklab
from .presets import HUES


def auto_tone(rgb, amount):
    if not amount:
        return rgb
    y = np.maximum(luminance(rgb), 0)
    p1, p50, p99 = np.percentile(y, [1, 50, 99])
    if p99 - p1 < .005:
        return rgb
    log_mean = np.exp(np.mean(np.log(np.maximum(y, .0005))))
    meter = max(.001, .55*p50 + .45*log_mean)
    # Reduce intervention on developed, full-range photographs.
    adaptation = amount * np.clip(1.22 - (p99 - p1), .22, 1)
    ev = np.clip(np.log2(.18 / meter), -.8, 1.75) * adaptation
    black = min(.042, max(0, p1 - .004)*.72) * adaptation
    # Smooth black anchoring avoids trimming fine shadow gradations.
    target = y * (1 - black/(y + max(black, .001)))
    target *= np.exp2(ev * np.maximum(1-y, 0)**1.4)
    white_gain = np.clip(.84/max(p99, .1), 1, 1.35)
    target *= 1 + (white_gain-1)*adaptation*np.minimum(y/.35, 1)
    # Remeasure the rendered proxy: black anchoring and highlight protection
    # change the exposure that actually reaches the median.
    intended = max(.0005, p50 * np.exp2(ev))
    measured = max(.0005, float(np.median(target)))
    residual_ev = np.clip(np.log2(intended/measured), -.35, .35)
    target *= np.exp2(residual_ev * adaptation * np.maximum(1-y, 0)**1.4)
    return rgb * (target / np.maximum(y, 1e-8)).astype(np.float32)[..., None]


def tone_zones(rgb, recipe, amount):
    y = np.maximum(luminance(rgb), 0)
    log_y = np.log2(np.maximum(y, .0002)).astype(np.float32)
    # Bilateral weights in stops avoid bleeding a sky adjustment into a dark roof.
    guide = np.exp2(cv2.bilateralFilter(log_y, 7, .75, 3))
    x = np.clip(guide, 0, 1)
    shadow = np.exp(-x/.15) * (1-np.exp(-x/.018))
    highlight = np.exp(-((x-.56)/.27)**2)
    ev = (recipe.shadows*shadow + recipe.highlights*highlight + recipe.whites*x**2)*amount*.014
    out = rgb * np.exp2(ev)[..., None]
    black = recipe.blacks * amount / 100
    toe = np.exp(-x/.075)[..., None]
    if black > 0:
        out += .045 * black * toe
    elif black < 0:
        out *= 1 + .88 * black * toe
    return np.maximum(out, 0)


def atmosphere(rgb, clarity, dehaze, skin):
    if dehaze > 0:
        dark = np.min(rgb, axis=-1)
        local_dark = cv2.erode(dark, np.ones((9, 9), np.uint8))
        bright = local_dark >= np.percentile(local_dark, 98)
        air = np.maximum(np.mean(rgb[bright], axis=0), .20)
        # Dark-channel veil estimate with bounded transmission.
        veil = np.minimum(.48, local_dark/max(.15, float(air.min()))) * dehaze
        veil = cv2.GaussianBlur(veil, (0, 0), 2)
        if skin is not None:
            veil *= 1-skin
        corrected = (rgb - veil[..., None]*air) / (1-veil[..., None])
        # In deep shadows the dark channel is an unreliable haze estimate.
        rgb = np.maximum(corrected, rgb * (1-.72*dehaze))
    if clarity:
        y = np.maximum(luminance(rgb), 0)
        log_y = np.log2(y+.008).astype(np.float32)
        mid = cv2.GaussianBlur(log_y, (0, 0), 1) - cv2.GaussianBlur(log_y, (0, 0), 5)
        weight = clarity
        if skin is not None:
            weight = (clarity*(1-skin) - abs(clarity)*skin) if clarity>0 else clarity*skin
        rgb = rgb * np.exp2(np.clip(mid, -.85, .85)*weight)[..., None]
    return rgb


CENTERS = np.array([29, 62, 110, 145, 195, 264, 300, 332, 389], np.float32)


def color_mixer(rgb, recipe, amount):
    controls = np.array([[getattr(recipe, f"{h}_{k}") for k in ("hue", "sat", "lum")]
                         for h in HUES], np.float32)
    if not amount or not (controls.any() or recipe.shadow_sat or recipe.highlight_sat):
        return rgb
    lab = to_oklab(rgb)
    light, a, b = lab.transpose(2, 0, 1)
    chroma = np.hypot(a, b)
    hue = (np.rad2deg(np.arctan2(b, a))-29) % 360 + 29
    if controls.any():
        # Linear interpolation around a closed hue circle, attenuated near neutral.
        extended = np.vstack((controls, controls[:1]))
        weight = np.clip(chroma/.045, 0, 1)*amount
        dh, ds, dl = [np.interp(hue, CENTERS, axis).astype(np.float32)*weight
                      for axis in extended.T]
        angle = np.deg2rad(hue+dh)
        chroma *= 1+ds*.01
        light += dl*.0035*np.minimum(1, 3*(1-np.clip(light, 0, 1)))
        a[:], b[:] = chroma*np.cos(angle), chroma*np.sin(angle)
    # Smooth grading wheels use perceptual lightness, leaving endpoints neutral.
    l = np.clip(light, 0, 1)
    for hue_deg, saturation, weight in (
        (recipe.shadow_hue, recipe.shadow_sat, (1-l)**2),
        (recipe.highlight_hue, recipe.highlight_sat, l**2),
    ):
        delta = saturation*.0033*amount*weight*(4*l*(1-l))
        angle = np.deg2rad(hue_deg)
        a += np.cos(angle)*delta
        b += np.sin(angle)*delta
    # Contract highlight chroma before conversion back to the RGB gamut.
    lab[..., 1:] *= (1-.55*np.clip((l-.82)/.18, 0, 1)**2)[..., None]
    return np.maximum(from_oklab(lab), 0)


def point_curve(rgb, points):
    if not points:
        return rgb
    x, y = np.asarray(points).T
    return np.interp(rgb, x, y).astype(np.float32)


# Blender bands and grading are display-space approximations to Nikon processing.
DISPLAY_HUES = (0, 30, 60, 120, 180, 240, 270, 315)
WHEELS = ("highlight", "midtone", "shadow")


def nikon_display(rgb, r):
    """Static display-sRGB transform shared by the camera fitter and live preview."""
    adjusted = rgb * np.exp2(r.exposure_ev + r.brightness / 100 +
                             np.array([1, 0, -1], np.float32) * (r.warmth * .003 + r.wb_temp * .24))
    adjusted[..., 1] *= 2 ** (r.wb_tint * .18)
    adjusted = point_curve(adjusted, r.tone_curve_points)
    adjusted = (adjusted - .5) * (1 + r.contrast * .008) + .5
    light = np.clip(luminance(adjusted), 0, 1)
    lift = (r.blacks * (1-light)**5 + r.shadows * 4*light*(1-light)**3 +
            r.highlights * 4*light**3*(1-light) + r.whites * light**5) * .003
    adjusted = np.clip(adjusted + lift[..., None], 0, 1).astype(np.float32)
    hsv = cv2.cvtColor(adjusted, cv2.COLOR_RGB2HSV)
    hue, sat, value = cv2.split(hsv)
    bands = np.array([[getattr(r, f"{h}_{op}") for h in HUES] for op in ("hue", "sat", "lum")])
    dh, ds, dl = [np.interp(hue, DISPLAY_HUES, band, period=360).astype(np.float32) for band in bands]
    hsv[..., 0] = (hue + dh + r.global_hue) % 360
    hsv[..., 1] = np.clip(sat * (1 + (ds+r.saturation)*.01), 0, 1)
    hsv[..., 2] = np.clip(value + dl*.004*sat, 0, 1)
    output = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    if r.nikon_base in (0x64d, 0x0d):
        output = np.repeat(luminance(output)[..., None], 3, axis=-1)
    level = np.clip(light - r.grading_balance * .003, 0, 1)
    exponent = 3 - r.grading_blending * .02
    for zone, weight in zip(WHEELS, (level**exponent, 4*level*(1-level), (1-level)**exponent)):
        angle = getattr(r, zone + "_hue")
        tint = cv2.cvtColor(np.array([[[angle, 1, 1]]], np.float32), cv2.COLOR_HSV2RGB)[0, 0]
        tint -= luminance(tint)
        delta = tint * (getattr(r, zone + "_sat") * .003) + getattr(r, zone + "_lum") * .0025
        output += weight[..., None] * delta
    return np.clip(rgb + (output - rgb) * (r.strength / 100), 0, 1)


def add_grain(srgb, amount, rng):
    if not amount:
        return srgb
    y = np.clip(luminance(srgb), 0, 1)
    noise = rng.standard_normal(y.shape, dtype=np.float32)
    return np.clip(srgb + (noise * amount*.035 * (4*y*(1-y)))[..., None], 0, 1)
