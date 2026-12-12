"""Proxy and master use the same renderer and the same immutable recipe."""
import base64
import copy
import io
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image

from . import adaptive_lut, color_transfer, darkroom
from .color import (proxy_codes, proxy_linear, display_highlights, CubeLUT, ICC, _tag_tiff, display_transform, linear_to_srgb,
                    luminance, quantize, srgb_to_linear)
from .config import RetouchConfig
from .landscape import grade_landscape, landscape_masks
from .portrait import guard_skin, portrait_base, portrait_masks, restore_detail, split_bands
from .presets import HUES, STYLES, film_table
from .raw_io import RAW_FORMATS, decode, downsize
from .recipe import RecipeV2
from .runner import finish_commercial
from .scene_classifier import classify
from .stage0_baseline import guided_filter, lock
from .stage1_analysis import analyze
from .stage2_cleanup import clean
from .stage3_coaxial import global_field
from .stage4_sculpt import sculpt
from .stage5_tone import compose
from .studio_samples import sample


def jpeg(rgb, quality=90):
    pixels = np.rint(np.clip(rgb, 0, 1)*255).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "JPEG", quality=quality, subsampling=0, icc_profile=ICC)
    return out.getvalue()


def image_url(encoded):
    return "data:image/jpeg;base64," + base64.b64encode(encoded).decode("ascii")


@dataclass
class Frame:
    linear: np.ndarray
    scene: object
    cache: dict = field(default_factory=dict)

    raw: bool = False

    def scene_referred(self):
        if "scene_referred" not in self.cache:
            self.cache["scene_referred"] = self.raw or self.linear.max() > 1.02
        return self.cache["scene_referred"]

    def landscape(self):
        if "landscape" not in self.cache:
            self.cache["landscape"] = landscape_masks(self.linear)
        return self.cache["landscape"]

    def portrait(self):
        if "portrait" not in self.cache:
            self.cache["portrait"] = (split_bands(self.linear), portrait_masks(self.linear, self.scene.faces))
        return self.cache["portrait"]

    def texture(self, fine):
        # A superwhite sensor residual is not a bounded display quantity.
        # Measure it against the same reference view used by the original pane.
        if self.scene_referred():
            detail = display_transform(self.linear)-display_transform(fine)
        else:
            detail = self.linear-fine
        detail.flags.writeable = False
        return detail


@dataclass
class Result:
    rgb: np.ndarray  # display-encoded sRGB float32
    layers: dict
    qa: dict | None = None
    color_engine: str | None = None


def scene_for(frame, recipe):
    if recipe.preset_id == "commercial_noir":
        return "commercial_coaxial"
    if recipe.scene_mode != "auto":
        return recipe.scene_mode
    if recipe.preset_id in {"portra_portrait", "fresh_jp_portrait"}:
        return "portrait_outdoor" if frame.scene.mode in {"landscape", "portrait_outdoor"} else "portrait"
    if frame.scene.mode == "commercial_coaxial":
        return "general"
    return frame.scene.mode


def commercial(frame, r, tables, style, amount, audit):
    # At the recommended settings the original S0–S6 configuration is exact.
    styled = r.preset_id != "ai_auto"
    delta = (amount-.80)*.7
    exposure = r.brightness*.012 + (style.exposure*amount if styled else 0)
    cfg = RetouchConfig(theta_deg=r.theta_deg, feather_width_pct=r.feather_width_pct,
                        dark_ev=np.clip(r.dark_ev-delta+r.background_ev+exposure, -2.5, -.5),
                        bright_ev=np.clip(r.bright_ev+delta+exposure, .25, 1.5),
                        dehaze_strength=np.clip(.12+r.clarity*.0012, 0, .25))
    temp = r.warmth*.0026+(style.warmth*.16*amount if styled else 0)
    key = (r.exposure_ev, r.wb_temp, r.wb_tint, cfg.theta_deg, cfg.dehaze_strength, r.display_curve)
    prepared = frame.cache.get("commercial")
    if prepared is None or key != prepared[0]:
        wb = r.wb_temp*.18
        rgb = frame.linear * (2**r.exposure_ev*np.array([2**wb, 2**(r.wb_tint*.15), 2**-wb], np.float32))
        if frame.scene_referred():
            rgb = display_transform(rgb, r.display_curve)
        else:
            rgb = display_highlights(rgb, frame.linear)
        baseline = lock(rgb, cfg)
        analysis = analyze(baseline, cfg)
        base, cleanup = clean(baseline, analysis, cfg)
        prepared = key, baseline, analysis, base, cleanup
        frame.cache["commercial"] = prepared
    _, baseline, analysis, base, cleanup = prepared
    # Keep the commercial default exact. Professional grading, when requested,
    # modifies only the low band, so every S6 retry audits the actual proof.
    creative = r.preset_id == "commercial_noir" and any((
        r.ai_lut, r.auto_tone, r.highlights, r.shadows, r.whites, r.blacks,
        r.dehaze, r.grain, r.shadow_sat, r.highlight_sat,
        any(getattr(r, f"{h}_{op}") for h in HUES for op in ("hue", "sat", "lum")),
    ))
    def finish_proof(tone):
        low = tone.low
        if temp:
            balanced = low*np.array([2**temp,1,2**-temp], np.float32)
            low = balanced*(luminance(low)/np.maximum(luminance(balanced),1e-8))[...,None]
        if creative:
            low = darkroom.auto_tone(low, amount*r.auto_tone/100)
            low = darkroom.tone_zones(low, r, amount)
            low = darkroom.atmosphere(low, 0, amount*r.dehaze/100, None)
            low = darkroom.color_mixer(low, r, amount)
            low = display_highlights(low, tone.low)
            if r.ai_lut:
                if "commercial_adaptive" not in frame.cache:
                    frame.cache["commercial_adaptive"] = adaptive_lut.predict(linear_to_srgb(baseline.base))
                table = frame.cache["commercial_adaptive"]
                if table is not None:
                    low = srgb_to_linear(table.apply(linear_to_srgb(low), r.strength))
            if r.grain:
                low = srgb_to_linear(darkroom.add_grain(linear_to_srgb(low), amount*r.grain/100,
                                                       np.random.default_rng(7981)))
        if r.lut_id:
            low = srgb_to_linear(tables[r.lut_id].apply(linear_to_srgb(low), r.lut_strength))
        if r.reference_id:
            target = tables[r.reference_id]
            mapping = color_transfer.transport(color_transfer.measure(low), target)
            low = color_transfer.match(low, mapping, r.reference_strength)
        tone.low = np.clip(low, np.minimum(baseline.base,1e-5-baseline.texture),
                           np.maximum(baseline.base,1-1e-5-baseline.texture))
        tone.candidate = tone.low+baseline.texture
        tone.proof16 = quantize(tone.candidate, 16)
        return tone
    transform = finish_proof if creative or temp or r.lut_id or r.reference_id else None
    if audit:
        g, sc, tone, cfg, report = finish_commercial(baseline, analysis, base, cleanup, cfg, transform)
    else:
        g = global_field(base.shape[:2], analysis.plan.theta_deg, cfg)
        sc = sculpt(analysis, g, cfg)
        tone = compose(baseline, base, g, sc, cfg, .72, analysis)
        if transform:
            tone = transform(tone)
        report = None
    layers = dict(light=(g-cfg.dark_ev)/(cfg.bright_ev-cfg.dark_ev), sculpt=.5+sc/.5,
                  mask=analysis.masks["subject"])
    return Result(tone.proof16.astype(np.float32)/65535, layers, report)


def render(frame, r, tables, audit=True):
    if r.lut_id and not isinstance(tables.get(r.lut_id), CubeLUT):
        raise ValueError("当前会话没有这份 LUT")
    if r.reference_id and not isinstance(tables.get(r.reference_id), color_transfer.Distribution):
        raise ValueError("当前会话没有这张参考图")
    if r.nikon_base is not None:
        linear = display_transform(frame.linear, r.display_curve) if frame.scene_referred() else frame.linear
        amount = r.strength / 100
        linear = darkroom.atmosphere(linear, r.clarity * amount / 100, r.dehaze * amount / 100, None)
        encoded = linear_to_srgb(linear)
        for sigma, gain in ((.7, r.sharpening), (2.0, r.mid_sharpening)):
            if gain:
                encoded += (encoded - cv2.GaussianBlur(encoded, (0, 0), sigma)) * (gain * .12 * amount)
        output = np.clip(encoded, 0, 1, out=encoded)
        # Evaluate the static color transform in strips on full-size Z30 masters.
        for start in range(0, len(output), 192):
            rows = slice(start, start+192)
            output[rows] = darkroom.nikon_display(output[rows], r)
        if r.lut_id:
            output = tables[r.lut_id].apply(output, r.lut_strength)
        if r.reference_id:
            linear = srgb_to_linear(output)
            mapping = color_transfer.transport(color_transfer.measure(linear), tables[r.reference_id])
            output = linear_to_srgb(color_transfer.match(linear, mapping, r.reference_strength))
        output = darkroom.add_grain(output, amount*r.grain/100, np.random.default_rng(7981))
        return Result(output, {}, color_engine="nikon_picture_control")
    scene = scene_for(frame, r)
    if scene == "commercial_coaxial" and (audit or max(frame.linear.shape[:2]) <= 512):
        return commercial(frame, r, tables, STYLES[r.preset_id], r.strength/100, audit)
    edge = 320 if scene == "commercial_coaxial" else 448
    key = ("analysis_frame", edge)
    if key not in frame.cache:
        frame.cache[key] = Frame(downsize(frame.linear, edge), frame.scene, raw=frame.scene_referred())
    small = frame.cache[key]
    if scene == "commercial_coaxial":
        # Interactive proof while the native proxy S6 job is running. Transfer
        # the low-frequency exposure field; keep the original signed detail.
        proof = commercial(small, r, tables, STYLES[r.preset_id], r.strength/100, False)
        h,w = frame.linear.shape[:2]
        if "coaxial_bands" not in frame.cache:
            base = guided_filter(frame.linear, max(1, round(min(w,h)*.008)))
            residual = frame.texture(base)
            frame.cache["coaxial_bands"] = (base+.003, residual, np.maximum(0,-residual),
                                            np.minimum(1,1-residual))
        offset_base, residual, lower, upper = frame.cache["coaxial_bands"]
        ratio = (srgb_to_linear(proof.rgb)+.003)/(small.linear+.003)
        corrected = cv2.resize(ratio, (w,h))
        corrected *= offset_base
        corrected -= .003
        np.clip(corrected, lower, upper, out=corrected)
        corrected += residual
        return Result(linear_to_srgb(corrected), proof.layers)
    return render_photo(frame, small, scene, r, tables, precise=audit)


def render_photo(frame, small, scene, r, tables, precise):
    amount = r.strength/100
    style = STYLES[r.preset_id]
    # Establish a common display-linear reference before creative grading.
    if small.scene_referred():
        key = ("developed", r.display_curve)
        if key not in small.cache:
            small.cache[key] = Frame(display_transform(small.linear, r.display_curve), small.scene)
        small = small.cache[key]
    src = small.linear
    rgb = src
    layers = {}
    masks = None
    if scene in {"portrait", "portrait_outdoor"}:
        bands, masks = small.portrait()
        rgb = portrait_base(bands, masks, r, amount)
        layers.update(sculpt=masks["shape"], mask=masks["skin"])
    reference = bands[0]+bands[1] if masks is not None else src
    skin = masks["skin"] if masks is not None else None
    if scene in {"landscape", "portrait_outdoor"}:
        land = small.landscape()
        graded = grade_landscape(rgb, land, r if masks is None else r.patch({"background_ev": 0}),
                                 amount*(.72 if r.preset_id=="velvia_landscape" else .20))
        rgb = graded if masks is None else rgb+(graded-rgb)*(1-np.maximum(skin, masks["face"]))[..., None]
        layers.update(sky=land["sky"], water=land["water"], foliage=land["foliage"])
        layers.setdefault("mask", land["sky"])
    theta = small.scene.theta if r.theta_deg=="auto" else r.theta_deg
    light = global_field(src.shape[:2], theta, r)
    layers["light"] = (light-r.dark_ev)/(r.bright_ev-r.dark_ev)
    temp = r.warmth*.003 + r.wb_temp*.24 + style.warmth*amount*.32
    ev = r.exposure_ev + r.brightness*.014 + style.exposure*amount + light*(style.light*amount)
    looks = []
    if r.ai_lut and amount:
        if "adaptive" not in small.cache:
            small.cache["adaptive"] = adaptive_lut.predict(linear_to_srgb(src))
        if small.cache["adaptive"] is not None:
            looks.append((small.cache["adaptive"], r.strength))
    rgb = darkroom.auto_tone(rgb, amount*r.auto_tone/100*(.10 if looks else 1))
    rgb = rgb*np.exp2([temp, r.wb_tint*.18, -temp]).astype(np.float32)*np.exp2(ev)[..., None]
    rgb = darkroom.tone_zones(rgb, r, amount)
    rgb = darkroom.atmosphere(rgb, amount*r.clarity/100, amount*r.dehaze/100, skin)
    rgb = darkroom.color_mixer(rgb, r, amount)
    if style.film and amount:
        looks.append((film_table(style.film), amount*style.film_mix))
    if r.lut_id:
        looks.append((tables[r.lut_id], r.lut_strength))

    def apply_looks(linear, original, mask, high_precision):
        if looks:
            pre_lut = linear
            if high_precision:
                encoded = linear_to_srgb(linear)
                for lut, mix in looks:
                    encoded = lut.apply(encoded, mix)
                linear = srgb_to_linear(encoded)
            else:
                pixels = proxy_codes(linear)
                for lut, mix in looks:
                    pixels = lut.apply8(pixels, mix)
                linear = proxy_linear(pixels)
            if r.ai_lut and not style.film and not r.lut_id:
                # The learned look may dim even a neutral white card. Anchor the
                # upper neutral ramp to the metered base (including manual EV).
                neutral = np.minimum(np.minimum(pre_lut[..., 0], pre_lut[..., 1]), pre_lut[..., 2])
                blend = np.clip((neutral-.68)/.31, 0, 1)
                blend = blend*blend*(3-2*blend)
                linear = linear + np.maximum(pre_lut-linear, 0)*blend[..., None]
        if mask is not None and (r.skin_guard or r.skin_rosy):
            # Gamut protection only affects covered skin pixels.
            active = mask > .001
            if active.any():
                linear = linear.copy()
                linear[active] = guard_skin(original[active], linear[active], mask[active],
                                            r.skin_rosy, r.skin_guard)
        return linear

    mapping = None
    if r.reference_id and r.reference_strength:
        graded = apply_looks(display_highlights(rgb, reference), reference, skin, True)
        mapping = color_transfer.transport(color_transfer.measure(graded), tables[r.reference_id])
    height, width = frame.linear.shape[:2]
    native = frame.linear
    if frame.scene_referred():
        native = display_transform(native, r.display_curve)
    residual = None
    if masks is not None:
        key = r.display_curve if frame.scene_referred() else "display"
        if frame.cache.get("fine_curve") != key:
            fine = cv2.GaussianBlur(native, (0, 0), max(.5, min(height,width)*.0018))
            frame.cache["native_fine"] = fine, native-fine
            frame.cache["fine_curve"] = key
        native, residual = frame.cache["native_fine"]
        skin = cv2.resize(skin, (width,height))
    # Apply neighborhood gains at native resolution, then evaluate each actual
    # input pixel in the LUT. Master interpolation never passes through RGB8.
    gain = cv2.resize((rgb+.004)/(reference+.004), (width, height))
    output = np.empty_like(native)
    rng = np.random.default_rng(7981)
    for start in range(0, height, 192):
        rows = slice(start, start+192)
        base = native[rows]
        linear = display_highlights((base+.004)*gain[rows]-.004, base)
        mask = None if skin is None else skin[rows]
        linear = apply_looks(linear, base, mask, precise)
        if mapping is not None:
            linear = color_transfer.match(linear, mapping, r.reference_strength, mask)
        if residual is not None:
            linear = restore_detail(linear, residual[rows])
        encoded = linear_to_srgb(linear)
        encoded += (darkroom.point_curve(encoded, r.tone_curve_points) - encoded) * amount
        output[rows] = darkroom.add_grain(encoded, amount*r.grain/100, rng)
    engine = "adaptive_3dlut" if r.ai_lut and small.cache.get("adaptive") is not None and amount else "darkroom"
    return Result(np.clip(output, 0, 1), layers, color_engine=engine)


@dataclass(frozen=True)
class Revision:
    recipe: RecipeV2
    summary: str


class Session:
    def __init__(self, owner, source, name, master, meta, initial_preset="ai_auto"):
        self.owner, self.source, self.name = owner, source, name
        self.size = tuple(reversed(master.shape[:2]))
        self.id = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.tables = {}
        self.origin_meta = meta
        proxy = downsize(master, 1280)
        self.scene = classify(proxy)
        self.frame = Frame(proxy, self.scene, raw=meta["kind"]=="RAW" and not meta["fallback_embedded_jpeg"])
        self.highlight_mode = "blend"
        self.meta = meta
        self.original = image_url(jpeg(linear_to_srgb(display_transform(proxy)) if self.frame.scene_referred()
                                              else linear_to_srgb(proxy)))
        self.history = [Revision(RecipeV2(preset_id=initial_preset), self.scene.message)]
        self.cursor = 0
        self.api_config = None
        self.revision_number = 0
        self.preview(self.recipe)

    @property
    def recipe(self):
        return self.history[self.cursor].recipe

    def master(self, recipe):
        return decode(self.source, recipe.highlight_mode)

    def frame_for(self, recipe):
        frame, meta = self.frame, self.meta
        if self.source.suffix.lower() in RAW_FORMATS and recipe.highlight_mode != self.highlight_mode:
            linear, meta = self.master(recipe)
            frame = Frame(downsize(linear, 1280), self.scene, raw=not meta["fallback_embedded_jpeg"])
        return frame, meta

    def preview(self, recipe):
        start = time.perf_counter()
        frame, meta = self.frame_for(recipe)
        result = render(frame, recipe, self.tables, audit=False)
        encoded = jpeg(result.rgb)
        self.seconds = time.perf_counter()-start
        self.frame, self.meta, self.highlight_mode = frame, meta, recipe.highlight_mode
        self.result, self.encoded = result, encoded
        self.revision_number += 1

    def audit_preview(self, revision):
        with self.lock:
            if revision != self.revision_number or scene_for(self.frame,self.recipe)!="commercial_coaxial":
                return None
            if self.result.qa:
                return self.payload()
            frame = Frame(self.frame.linear, self.scene, self.frame.cache.copy(), self.frame.raw)
            recipe, tables = self.recipe, self.tables.copy()
        result = render(frame, recipe, tables)
        with self.lock:
            if revision != self.revision_number:
                return None
            self.result, self.encoded = result, jpeg(result.rgb)
            return self.payload()

    def commit(self, patch, summary):
        recipe = self.recipe.patch(patch)
        if recipe != self.recipe:
            self.preview(recipe)
            self.history[self.cursor+1:] = [Revision(recipe, summary)]
            self.cursor += 1

    def move(self, step):
        cursor = int(np.clip(self.cursor+step, 0, len(self.history)-1))
        if cursor != self.cursor:
            self.preview(self.history[cursor].recipe)
            self.cursor = cursor

    def payload(self, include_original=False):
        payload = dict(session_id=self.id, filename=self.name, size=self.size, source=self.meta,
                       scene=scene_for(self.frame, self.recipe), detected_scene=self.scene.mode,
                       diagnosis=self.scene.message, recipe=self.recipe.model_dump(),
                       preview=image_url(self.encoded), preview_size=self.frame.linear.shape[1::-1],
                       color_engine=self.result.color_engine or "commercial_s6",
                       render_ms=round(self.seconds*1000), summary=self.history[self.cursor].summary,
                       can_undo=self.cursor>0, can_redo=self.cursor<len(self.history)-1,
                       revision=self.revision_number, history=[n.summary for n in self.history],
                       cursor=self.cursor, layers=list(self.result.layers), qa=self.result.qa)
        if include_original:
            payload["original"] = self.original
        return payload

    def full_result(self):
        linear, meta = self.master(self.recipe)
        frame = Frame(linear, self.scene, raw=meta["kind"]=="RAW" and not meta["fallback_embedded_jpeg"])
        return linear, render(frame, self.recipe, self.tables)

    def export(self, fmt):
        _, result = self.full_result()
        if result.qa and result.qa["status"] != "pass":
            raise QualityReview(result.qa)
        if fmt == "jpg":
            return jpeg(result.rgb, 96)
        if fmt == "png":
            pixels = np.rint(result.rgb * 255).astype(np.uint8)
            ok, data = cv2.imencode(".png", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))
            if not ok:
                raise ValueError("PNG 编码失败")
            return data.tobytes()
        pixels = np.rint(result.rgb*65535).astype(np.uint16)
        ok, data = cv2.imencode(".tif", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))
        if not ok:
            raise ValueError("TIFF 编码失败")
        return bytes(_tag_tiff(data.tobytes()))


class QualityReview(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__("这张商业成片需要复核，请查看专业模式中的质检结果。")


class SessionStore:
    """Each live object owns its temporary source, including during concurrent eviction."""
    def __init__(self, capacity=6):
        self.sessions = OrderedDict()
        self.capacity = capacity
        self.lock = threading.Lock()
        self.templates = {}
        self.template_lock = threading.Lock()

    def create(self, upload=None, filename="", demo_type=None):
        if demo_type:
            with self.template_lock:
                if demo_type not in self.templates:
                    self.templates[demo_type] = self.load(None, "", demo_type)
                template = self.templates[demo_type]
            session = copy.copy(template)
            session.id = uuid.uuid4().hex
            session.history = list(template.history)
            session.frame = Frame(template.frame.linear, template.scene, template.frame.cache.copy(), template.frame.raw)
            session.lock, session.tables = threading.RLock(), {}
        else:
            session = self.load(upload, filename, None)
        with self.lock:
            self.sessions[session.id] = session
            if len(self.sessions)>self.capacity:
                self.sessions.popitem(last=False)
        return session

    def warm_samples(self):
        for kind in ("landscape","portrait","commercial"):
            with self.template_lock:
                if kind not in self.templates:
                    self.templates[kind] = self.load(None, "", kind)
                if kind == "commercial":
                    template = self.templates[kind]
                    template.audit_preview(template.revision_number)

    def load(self, upload, filename, demo_type):
        owner = TemporaryDirectory(prefix="retouch-v2-")
        try:
            if demo_type:
                source = Path(owner.name)/"sample.png"
                rgb = sample(demo_type)
                pixels = quantize(rgb, 16)
                ok, data = cv2.imencode(".png", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))
                if not ok:
                    raise ValueError("样片编码失败")
                source.write_bytes(data.tobytes())
                filename = {"landscape":"逆光山湖", "portrait":"棚拍侧光人像", "commercial":"商业静物瓶"}[demo_type]
            else:
                suffix = Path(filename).suffix.lower()
                if suffix not in RAW_FORMATS | {".jpeg",".jpg",".tif",".tiff",".png",".webp"}:
                    raise ValueError("请选择照片或相机 RAW 文件。")
                source = Path(owner.name)/("original"+suffix)
                with source.open("wb") as out:
                    shutil.copyfileobj(upload, out)
            master, meta = decode(source)
            session = Session(owner, source, Path(filename).name, master, meta,
                              "commercial_noir" if demo_type=="commercial" else "ai_auto")
        except BaseException:
            owner.cleanup()
            raise
        return session

    def get(self, sid):
        with self.lock:
            session = self.sessions[sid]
            self.sessions.move_to_end(sid)
            return session
