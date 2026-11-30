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

from .color import (ICC, _tag_tiff, display_transform, linear_to_srgb,
                    luminance, quantize, srgb_to_linear)
from .config import RetouchConfig
from .landscape import grade_landscape, landscape_masks
from .portrait import guard_skin, portrait_base, portrait_masks, restore_detail, split_bands
from .presets import STYLES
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
        if self.linear.max() > 1:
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


def scene_for(frame, recipe):
    if recipe.scene_mode != "auto":
        return recipe.scene_mode
    if recipe.preset_id == "commercial_noir":
        return "commercial_coaxial"
    return frame.scene.mode


def commercial(frame, r, tables, style, amount, audit):
    # At the recommended settings the original S0–S6 configuration is exact.
    styled = r.preset_id != "smart_natural"
    delta = (amount-.75)*.7
    exposure = r.brightness*.012 + (style.exposure*amount if styled else 0)
    cfg = RetouchConfig(theta_deg=r.theta_deg, feather_width_pct=r.feather_width_pct,
                        dark_ev=np.clip(r.dark_ev-delta+r.background_ev+exposure, -2.5, -.5),
                        bright_ev=np.clip(r.bright_ev+delta+exposure, .25, 1.5),
                        dehaze_strength=np.clip(.12+r.clarity*.0012, 0, .25))
    temp = r.warmth*.0026+(style.warmth*.16*amount if styled else 0)
    key = (r.exposure_ev, r.wb_temp, r.wb_tint, cfg.theta_deg, cfg.dehaze_strength)
    prepared = frame.cache.get("commercial")
    if prepared is None or key != prepared[0]:
        wb = r.wb_temp*.18
        rgb = frame.linear * (2**r.exposure_ev*np.array([2**wb, 2**(r.wb_tint*.15), 2**-wb], np.float32))
        if rgb.max() > 1:
            rgb = display_transform(rgb)
        baseline = lock(rgb, cfg)
        analysis = analyze(baseline, cfg)
        base, cleanup = clean(baseline, analysis, cfg)
        prepared = key, baseline, analysis, base, cleanup
        frame.cache["commercial"] = prepared
    _, baseline, analysis, base, cleanup = prepared
    def finish_proof(tone):
        low = tone.low
        if temp:
            balanced = low*np.array([2**temp,1,2**-temp], np.float32)
            low = balanced*(luminance(low)/np.maximum(luminance(balanced),1e-8))[...,None]
        if r.display_curve == "filmic":
            low = display_transform(low, "filmic")
        if r.lut_id:
            low = srgb_to_linear(tables[r.lut_id].apply(linear_to_srgb(low), r.lut_strength))
        tone.low = np.clip(low, np.minimum(baseline.base,1e-5-baseline.texture),
                           np.maximum(baseline.base,1-1e-5-baseline.texture))
        tone.candidate = tone.low+baseline.texture
        tone.proof16 = quantize(tone.candidate, 16)
        return tone
    transform = finish_proof if temp or r.display_curve == "filmic" or r.lut_id else None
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
    if r.lut_id and r.lut_id not in tables:
        raise ValueError("当前会话没有这份 LUT")
    scene = scene_for(frame, r)
    if (scene == "commercial_coaxial" and audit) or max(frame.linear.shape[:2]) <= 512:
        return render_layers(frame, r, tables, audit=audit)
    # Estimate broad light/color corrections at a fixed angular scale. Apply those
    # corrections to native pixels; shadows, highlights and the texture bypass are
    # never enlarged from the analysis image. Master and proxy share this path.
    edge = 320 if scene == "commercial_coaxial" else 512
    key = ("analysis_frame", edge)
    if key not in frame.cache:
        frame.cache[key] = Frame(downsize(frame.linear, edge), frame.scene)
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
    is_portrait = scene in {"portrait", "portrait_outdoor"}
    graded = render_layers(small, r.patch({"lut_id": None}) if r.lut_id else r, tables,
                           return_linear_base=True)
    if is_portrait:
        bands, masks = small.portrait()
        reference = bands[0]+bands[1]
    else:
        reference = small.linear
    reference = display_transform(reference, r.display_curve)
    gain = (graded.rgb+.004)/(reference+.004)
    height, width = frame.linear.shape[:2]
    if is_portrait and "native_fine" not in frame.cache:
        fine = cv2.GaussianBlur(frame.linear, (0,0), max(.5, min(height,width)*.0018))
        frame.cache["native_fine"] = (fine, frame.texture(fine))
    native, residual = frame.cache["native_fine"] if is_portrait else (frame.linear, None)
    key = (is_portrait, r.display_curve)
    cached = frame.cache.get("native_display")
    if cached is None or cached[0] != key:
        cached = key, display_transform(native, r.display_curve)
        frame.cache["native_display"] = cached
    base = cached[1]
    gain = cv2.resize(gain, (width, height), interpolation=cv2.INTER_LINEAR)
    base = np.clip((base+.004)*gain-.004, 0, 1)
    if r.lut_id:
        before_lut = base
        base = srgb_to_linear(tables[r.lut_id].apply(linear_to_srgb(base), r.lut_strength))
        if is_portrait:
            skin = cv2.resize(masks["skin"], (width,height))
            base = guard_skin(before_lut, base, skin, enabled=r.skin_guard)
    if is_portrait:
        base = restore_detail(base, residual)
    return Result(np.clip(linear_to_srgb(base),0,1), graded.layers)


def render_layers(frame, r, tables, return_linear_base=False, audit=True):
    scene = scene_for(frame, r)
    style, amount = STYLES[r.preset_id], r.strength/100
    if scene == "commercial_coaxial":
        return commercial(frame, r, tables, style, amount, audit)
    rgb = frame.linear
    layers = {}
    bands = masks = None
    if scene in {"portrait", "portrait_outdoor"}:
        bands, masks = frame.portrait()
        rgb = portrait_base(bands, masks, r, amount)
        layers.update(sculpt=masks["shape"], mask=masks["skin"])
    if scene in {"landscape", "portrait_outdoor"}:
        land = frame.landscape()
        scenic = amount*(1 if r.preset_id=="cinematic_landscape" else .38)
        if masks is None:
            rgb = grade_landscape(rgb, land, r, scenic)
        else:
            # The portrait pass already exposed the background. Apply sky and
            # foliage decisions outside the protected face in an outdoor portrait.
            outside = (1-np.maximum(masks["skin"], masks["face"]))[...,None]
            landscape = grade_landscape(rgb, land, r.patch({"background_ev":0}), scenic)
            rgb = rgb+(landscape-rgb)*outside
        layers.update(sky=land["sky"], water=land["water"], foliage=land["foliage"])
        layers.setdefault("mask", land["sky"])
    theta = frame.scene.theta if r.theta_deg=="auto" else r.theta_deg
    light = global_field(rgb.shape[:2], theta, r)
    layers["light"] = (light-r.dark_ev)/(r.bright_ev-r.dark_ev)
    temp = r.warmth*.003+r.wb_temp*.24+style.warmth*amount*.32
    gains = np.exp2([temp, r.wb_tint*.18, -temp]).astype(np.float32)
    ev = r.exposure_ev+r.brightness*.014+style.exposure*amount + light*(style.light*amount)
    rgb = rgb*gains*np.exp2(ev)[..., None]
    y = luminance(rgb)
    contrast = style.contrast*amount+r.clarity*.002
    rgb *= np.exp2(contrast*np.tanh(np.log2(np.maximum(y, .0001)/.18)))[...,None]
    rgb += (rgb-luminance(rgb)[...,None])*style.color*amount
    base = display_transform(rgb, r.display_curve)
    if r.lut_id:
        base = srgb_to_linear(tables[r.lut_id].apply(linear_to_srgb(base), r.lut_strength))
    if bands is not None:
        base = guard_skin(bands[0]+bands[1], base, masks["skin"], r.skin_rosy, r.skin_guard)
    if return_linear_base:
        return Result(base, layers)
    if bands is not None:
        detail = frame.texture(bands[0]+bands[1]) if frame.linear.max()>1 else bands[2]
        base = restore_detail(base, detail)
    return Result(np.clip(linear_to_srgb(base), 0, 1), layers)


@dataclass(frozen=True)
class Revision:
    recipe: RecipeV2
    summary: str


class Session:
    def __init__(self, owner, source, name, master, meta):
        self.owner, self.source, self.name = owner, source, name
        self.size = tuple(reversed(master.shape[:2]))
        self.id = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.tables = {}
        self.origin_meta = meta
        proxy = downsize(master, 1280)
        self.scene = classify(proxy)
        self.frame = Frame(proxy, self.scene)
        self.highlight_mode = "blend"
        self.meta = meta
        self.original = image_url(jpeg(linear_to_srgb(display_transform(proxy)) if meta["kind"]=="RAW"
                                              else linear_to_srgb(proxy)))
        self.history = [Revision(RecipeV2(), self.scene.message)]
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
            frame = Frame(downsize(linear, 1280), self.scene)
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
            frame = Frame(self.frame.linear, self.scene, self.frame.cache.copy())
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
                       render_ms=round(self.seconds*1000), summary=self.history[self.cursor].summary,
                       can_undo=self.cursor>0, can_redo=self.cursor<len(self.history)-1,
                       revision=self.revision_number, history=[n.summary for n in self.history],
                       cursor=self.cursor, layers=list(self.result.layers), qa=self.result.qa)
        if include_original:
            payload["original"] = self.original
        return payload

    def full_result(self):
        linear, _ = self.master(self.recipe)
        frame = Frame(linear, self.scene)
        return linear, render(frame, self.recipe, self.tables)

    def export(self, fmt):
        _, result = self.full_result()
        if result.qa and result.qa["status"] != "pass":
            raise QualityReview(result.qa)
        if fmt == "jpg":
            return jpeg(result.rgb, 96)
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
            session.frame = Frame(template.frame.linear, template.scene, template.frame.cache.copy())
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
            session = Session(owner, source, Path(filename).name, master, meta)
        except BaseException:
            owner.cleanup()
            raise
        return session

    def get(self, sid):
        with self.lock:
            session = self.sessions[sid]
            self.sessions.move_to_end(sid)
            return session
