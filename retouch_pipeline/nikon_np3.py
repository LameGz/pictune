"""Nikon Picture Control TLV reader, writer and display-space LUT fitter.

SPDX-License-Identifier: MIT. Field layouts cross-checked against ssssota's
Flexible Color codec, b-z's NP3 reader and traditional Picture Control records.
Original files live separately in the library; conversions author a new file.
"""
import io
import json
from pathlib import Path
import struct
import zipfile

import cv2
import numpy as np
from pydantic import BaseModel, Field, computed_field

from . import darkroom
from .color import CubeLUT, display_highlights, linear_to_srgb, luminance, srgb_to_linear
from .presets import HUES, STYLES, film_table
from .recipe import RecipeV2

TONES = ("contrast", "highlights", "shadows", "whites", "blacks", "saturation")
CLASSIC = {"sharpening": 6, "clarity": 7, "contrast": 8, "brightness": 9,
           "saturation": 10, "hue": 11, "mid_sharpening": 22}
COLORS = ("red", "orange", "yellow", "green", "cyan", "blue", "purple", "magenta")
ZONES = darkroom.WHEELS
MAX_PC = 1024 * 1024


class NikonRecipeSpec(BaseModel):
    name: str
    version: str = "0310"
    base: int = 32
    sharpening: float = 0
    mid_sharpening: float = 0
    clarity: float = 0
    contrast: float = 0
    brightness: float = 0
    saturation: float = 0
    hue: float = 0
    highlights: float = 0
    shadows: float = 0
    whites: float = 0
    blacks: float = 0
    blender: dict[str, tuple[int, int, int]] = Field(default_factory=dict)
    grading: dict[str, tuple[int, int, int]] = Field(default_factory=dict)
    blending: int = 50
    balance: int = 0
    curve_points: list[tuple[int, int]] = Field(default_factory=list)
    curve_raw: list[int] = Field(default_factory=list)
    comment: str = ""

    @computed_field
    @property
    def flexible(self) -> bool:
        return self.version == "0310" and self.base == 32

    @property
    def format(self):
        return "ncp" if self.version == "0100" else "np3_" + self.version


def _records(data):
    if len(data) > MAX_PC or data[:4] not in (b"NCP\0", b"NP3\0"):
        raise ValueError("无效的 Nikon Picture Control 文件")
    records = {}
    pos = 4
    while pos + 4 <= len(data):
        tag = int.from_bytes(data[pos:pos+4], "big")
        if tag == 0 and pos + 4 == len(data):
            return records
        if not tag or pos + 8 > len(data):
            break
        length = int.from_bytes(data[pos+4:pos+8], "big")
        pos += 8
        if pos + length > len(data) or tag in records:
            break
        records[tag] = data[pos:pos+length]
        pos += length
    raise ValueError("配方记录不完整或重复")


def _string(value):
    return value.partition(b"\0")[0].decode("utf-8", "replace")


def _number(byte, scale=1):
    # Auto, custom-curve, and unsupported slots have no manual slider value.
    return 0 if byte in (0, 1, 255) else (byte - 128) / scale


def parse_nikon_pc(data: bytes) -> NikonRecipeSpec:
    records = _records(data)
    if 1 in records:
        block = records[1]
        if len(block) != 36 or block[:4] != b"0100":
            raise ValueError("不支持的传统 NCP 版本")
        spec = NikonRecipeSpec(name=_string(block[4:24]), version="0100",
                               base=int.from_bytes(block[24:26], "big"))
        for i, field in enumerate(("sharpening", "contrast", "brightness", "saturation", "hue"), 28):
            setattr(spec, field, _number(block[i]))
    else:
        def field(tag, size):
            value = records.get(tag << 8, b"")
            if len(value) != size:
                raise ValueError(f"缺少或损坏的配方字段 {tag:02x}")
            return value
        version = _string(field(1, 4))
        if version not in {"0300", "0310"}:
            raise ValueError("不支持的 NP3 版本")
        spec = NikonRecipeSpec(name=_string(field(2, 20)), version=version,
                               base=int.from_bytes(field(3, 2), "big"))
        for attr, tag in CLASSIC.items():
            if tag << 8 in records:
                value, units = field(tag, 2)
                setattr(spec, attr, _number(value, 4 if units == 4 else 1))
        if spec.flexible:
            for tag, attr in enumerate(TONES, 25):
                setattr(spec, attr, _number(field(tag, 2)[0]))
            mixer = field(31, 28)
            for i, color in enumerate(COLORS):
                spec.blender[color] = tuple(v - 128 for v in mixer[3*i:3*i+3])
            wheels = field(32, 20)
            for i, zone in enumerate(ZONES):
                hi, lo, sat, lum = wheels[4*i:4*i+4]
                spec.grading[zone] = (((hi & 15)*256 + lo) % 360, sat-128, lum-128)
            spec.blending, spec.balance = wheels[16]-128, wheels[18]-128
    spec.comment = _string(records.get(0x10100, b""))
    if 2 in records:
        curve = records[2]
        if len(curve) != 578 or curve[8] > 27:
            raise ValueError("无效的色调曲线")
        spec.curve_points = [(curve[9+2*i], curve[10+2*i]) for i in range(curve[8])]
        spec.curve_raw = list(struct.unpack_from(">257H", curve, 64))
        if max(spec.curve_raw) > 32767:
            raise ValueError("曲线采样值超出范围")
    return spec


def bundled_cloud_recipes():
    """Yield the upstream metadata and unchanged camera bytes for library seeding."""
    folder = Path(__file__).parent / "assets/nikon_cloud_pack"
    for item in json.loads((folder / "catalog.json").read_text(encoding="utf-8")):
        yield item, (folder / item["file"]).read_bytes()


def bundled_gr_recipes():
    """Yield the GR recipes with their source names and original 0310 files."""
    folder = Path(__file__).parent / "assets/nikon_gr_pack"
    for item in json.loads((folder / "catalog.json").read_text(encoding="utf-8")):
        yield item, (folder / item["file"]).read_bytes()


def limit(value, low, high):
    return max(low, min(high, round(value)))


def np3_to_recipe_patch(spec: NikonRecipeSpec) -> dict:
    scale = 1 if spec.flexible else 100/3
    patch = dict(preset_id="ai_auto", nikon_base=spec.base, strength=100, ai_lut=False,
                 auto_tone=0, clarity=limit(spec.clarity*20, -100, 100),
                 sharpening=float(np.clip(spec.sharpening, -3, 9)),
                 mid_sharpening=float(np.clip(spec.mid_sharpening, -5, 5)),
                 contrast=limit(spec.contrast*scale, -100, 100), brightness=limit(spec.brightness*50, -100, 100),
                 global_hue=limit(spec.hue*5, -180, 180), saturation=limit(spec.saturation*scale, -100, 100),
                 grading_blending=limit(spec.blending, 0, 100), grading_balance=limit(spec.balance, -100, 100))
    for name in TONES[1:5]:
        patch[name] = limit(getattr(spec, name), -100, 100)
    for name, color in zip(HUES, COLORS):
        hue, sat, lum = spec.blender.get(color, (0, 0, 0))
        patch.update({f"{name}_hue": hue*.6, f"{name}_sat": limit(sat, -100, 100),
                      f"{name}_lum": limit(lum, -100, 100)})
    for zone in ZONES:
        hue, sat, lum = spec.grading.get(zone, (0, 0, 0))
        patch[zone+"_hue"] = (hue + (180 if sat < 0 else 0)) % 360
        patch[zone+"_sat"] = limit(abs(sat), 0, 100)
        patch[zone+"_lum"] = limit(lum, -100, 100)
    if spec.curve_raw:
        patch["tone_curve_points"] = [(i/(len(spec.curve_raw)-1), v/32767) for i,v in enumerate(spec.curve_raw)]
    else:
        patch["tone_curve_points"] = [(x/255, y/255) for x,y in spec.curve_points]
    # A newly applied camera look replaces previous style controls and session-only LUT IDs.
    return RecipeV2.model_validate(patch).model_dump()


def _record(tag, payload):
    return struct.pack(">II", tag, len(payload)) + payload


def _encode(spec, version, name):
    flexible = version == "0310"
    title = name.encode("ascii", "replace")[:19].ljust(20, b"\0")
    curve = spec.curve_raw or spec.curve_points
    base = 32 if flexible else (1 if spec.flexible else spec.base)
    records = []
    def slider(value, scale, lo, hi):
        return 128 + limit(value*scale, lo*scale, hi*scale)
    if version == "0100":
        row = b"0100" + title + struct.pack(">H", base) + bytes((2,255,
            slider(spec.sharpening,1,0,9), 1 if curve else slider(spec.contrast,1,-3,3),
            1 if curve else slider(spec.brightness,1,-1,1), slider(spec.saturation,1,-3,3),
            slider(spec.hue,1,-3,3),255,255,255))
        records.append(_record(1, row))
    else:
        tags = {1:version.encode("ascii"), 2:title, 3:struct.pack(">H", base),
                4:b"\0\0", 5:b"\xff\x01", 12:b"\xff\0", 13:b"\xff\0", 14:b"\xff\x04",
                21:b"\xff\x0a"}
        tags.update({i:b"\xff\x01" for i in range(15,21)})
        for attr, tag in CLASSIC.items():
            lo, hi = {"sharpening":(-3,9), "mid_sharpening":(-5,5), "clarity":(-5,5),
                      "brightness":(-1.5,1.5)}.get(attr, (-3,3))
            value = slider(getattr(spec, attr),4,lo,hi)
            if flexible and tag in (8,9,10,11):
                value = 255
            elif curve and tag in (8,9):
                value = 1
            tags[tag] = bytes((value,4))
        if flexible:
            tags.update({20:b"\x80\x01",23:b"\xff\x04",24:b"\xff\x04"})
            for i, attr in enumerate(TONES,25):
                value = 1 if curve and attr != "saturation" else slider(getattr(spec,attr),1,-100,100)
                tags[i] = bytes((value,1))
            tags[31] = bytes(128+limit(v,-100,100) for color in COLORS
                             for v in spec.blender.get(color,(0,0,0))) + b"\1\1\1\0"
            wheels = bytearray()
            for zone in ZONES:
                hue, sat, lum = spec.grading.get(zone,(0,0,0))
                wheels.extend(struct.pack(">HBB", 0x8000 + hue%360, 128+limit(sat,-100,100), 128+limit(lum,-100,100)))
            tags[32] = wheels + bytes((1,1,1,0,128+limit(spec.blending,0,100),1,128+limit(spec.balance,-100,100),1))
        records.extend(_record(i<<8, tags[i]) for i in sorted(tags))
    if spec.comment:
        comment = spec.comment[:256].encode("utf-8") + b"\0"
        records.append(_record(0x10100, comment + b"\0"*(len(comment)%2)))
    if curve:
        body = bytearray(578)
        body[:8] = b"I0\0\xff\0\xff\1\0"
        points = spec.curve_points
        if len(points) > 20:
            points = [points[i] for i in np.linspace(0,len(points)-1,20,dtype=int)]
        body[8] = len(points)
        for i,(x,y) in enumerate(points):
            body[9+2*i:11+2*i] = bytes((x,y))
        raw = spec.curve_raw
        if not raw:
            x,y = np.asarray(points).T
            raw = np.rint(np.interp(np.linspace(0,255,257), x,y) * (32767/255)).astype(int)
        struct.pack_into(">257H", body, 64, *raw)
        records.append(_record(2, body))
    return b"NCP\0" + b"".join(records) + bytes(4)


def _curve(spec, values):
    spec.curve_raw = np.rint(np.clip(values,0,1)*32767).astype(int).tolist()
    x = np.rint(np.linspace(0,255,17)).astype(int)
    spec.curve_points = [(int(i), int(round(float(values[round(i*256/255)])*255))) for i in x]


def _grid(n):
    axis = np.linspace(0,1,n,dtype=np.float32)
    return np.stack(np.meshgrid(axis,axis,axis,indexing="ij"),axis=-1).reshape(n*n,n,3)


def _source(source, tables=None):
    if isinstance(source, NikonRecipeSpec):
        source = RecipeV2(**np3_to_recipe_patch(source))
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    if isinstance(source, (str, Path)):
        contents = str(source)
        source = CubeLUT(contents if "\n" in contents else Path(source).read_text(encoding="utf-8-sig"))
    if isinstance(source, CubeLUT):
        return source.apply, []
    r = source if isinstance(source, RecipeV2) else RecipeV2.model_validate(source)
    style = STYLES[r.preset_id]
    omitted = []
    if r.nikon_base is None:
        omitted.extend(["scene masks and local retouch", "spatial lighting"])
    for name in ("ai_lut", "reference_id", "auto_tone", "dehaze", "grain"):
        if getattr(r, name):
            omitted.append(name)
    def transform(grid):
        if r.nikon_base is not None:
            rgb = darkroom.nikon_display(grid, r)
        else:
            amount = r.strength / 100
            original = srgb_to_linear(grid)
            temp = r.warmth*.003 + r.wb_temp*.24 + style.warmth*amount*.32
            ev = r.exposure_ev + r.brightness*.014 + style.exposure*amount
            linear = original * np.exp2([temp, r.wb_tint*.18, -temp]).astype(np.float32) * 2**ev
            # Sample spatially independent parts of the normal studio pipeline.
            if any((r.highlights,r.shadows,r.whites,r.blacks)):
                linear = darkroom.tone_zones(linear, r, amount)
            linear = darkroom.color_mixer(linear, r, amount)
            rgb = linear_to_srgb(display_highlights(linear, original))
            if style.film:
                rgb = film_table(style.film).apply(rgb, style.film_mix*amount)
            rgb += (darkroom.point_curve(rgb,r.tone_curve_points)-rgb)*amount
        if r.lut_id:
            if not tables or r.lut_id not in tables:
                raise ValueError("缺少会话 LUT")
            rgb = tables[r.lut_id].apply(rgb,r.lut_strength)
        return rgb
    return transform, omitted


def _refine_blender(spec, grid, target):
    """Minimize display-RGB residuals inside the camera's eight band limits."""
    from scipy.optimize import least_squares

    recipe = RecipeV2(**np3_to_recipe_patch(spec))
    fields = [f"{h}_{k}" for h in HUES for k in ("hue","sat","lum")]
    scale = np.tile([.6, 1, 1], 8)
    initial = np.array([spec.blender[color] for color in COLORS], dtype=float).ravel()

    def residual(params):
        candidate = recipe.model_copy(update=dict(zip(fields, params*scale)))
        return (darkroom.nikon_display(grid,candidate)-target).ravel().astype(float)

    def jacobian(params):
        # A Nikon slider tick is large enough to measure in float32 display RGB.
        baseline = residual(params)
        return np.column_stack([residual(params+step)-baseline for step in np.eye(len(params))])

    fit = least_squares(residual,initial,jac=jacobian,bounds=(-100,100),max_nfev=7)
    rounded = np.rint(fit.x)
    if np.linalg.norm(residual(rounded)) < np.linalg.norm(residual(initial)):
        spec.blender = {name:tuple(map(int,row)) for name,row in zip(COLORS,rounded.reshape(8,3))}


def _fit(source, name, flexible, tables=None):
    transform, omitted = _source(source, tables)
    axis = np.linspace(0,1,257,dtype=np.float32)
    neutral = np.broadcast_to(axis[:,None,None],(257,1,3)).copy()
    target_gray = transform(neutral)
    spec = NikonRecipeSpec(name=name, version="0310" if flexible else "0300", base=32 if flexible else 1)
    _curve(spec,luminance(target_gray)[:,0])
    if isinstance(source, (NikonRecipeSpec, RecipeV2)):
        strength = source.strength / 100 if isinstance(source, RecipeV2) else 1
        spec.sharpening = round(source.sharpening*strength*4)/4
        spec.mid_sharpening = round(source.mid_sharpening*strength*4)/4
        spec.clarity = round(source.clarity*strength*(.05 if isinstance(source, RecipeV2) else 1)*4)/4
    grid = _grid(11)
    target = transform(grid)
    if flexible:
        # Fit the chromatic component of the neutral ramp to three overlapping grading wheels.
        light = luminance(target_gray)[:,0]
        basis = np.stack([light**2, 4*light*(1-light), (1-light)**2],axis=1)
        tints = np.linalg.lstsq(basis,target_gray[:,0,:]-light[:,None],rcond=None)[0]
        for zone, tint in zip(ZONES,tints):
            span = float(np.ptp(tint))
            hue = cv2.cvtColor(((tint-tint.min())/max(span,1e-8)).astype(np.float32).reshape(1,1,3),
                               cv2.COLOR_RGB2HSV)[0,0,0]
            spec.grading[zone] = (round(float(hue))%360, limit(span/.003,0,100), 0)
        # Estimate eight smoothly overlapping hue bands against sampled LUT colors.
        baseline = darkroom.nikon_display(grid, RecipeV2(**np3_to_recipe_patch(spec)))
        h,s,v = cv2.split(cv2.cvtColor(baseline,cv2.COLOR_RGB2HSV))
        ht,st,vt = cv2.split(cv2.cvtColor(target,cv2.COLOR_RGB2HSV))
        basis = np.stack([np.interp(h,darkroom.DISPLAY_HUES,b,period=360) for b in np.eye(8)],axis=-1)
        weight = (s * v).ravel()
        design = basis.reshape(-1,8) * weight[:,None]
        diffs = np.stack([((ht-h+180)%360-180)/.6, 100*(st-s)/np.maximum(s,.05),
                          (vt-v)/(.004*np.maximum(s,.05))],axis=-1)
        params = np.linalg.lstsq(design, diffs.reshape(-1,3)*weight[:,None], rcond=None)[0]
        spec.blender = {key:tuple(limit(n,-100,100) for n in row) for key,row in zip(COLORS,params)}
        _refine_blender(spec, grid, target)
    else:
        omitted.extend(["eight-color blender and grading wheels", "color casts outside the neutral curve"])
        # Z30 retains global saturation and hue even when a custom curve disables contrast/brightness.
        base = darkroom.nikon_display(grid,RecipeV2(**np3_to_recipe_patch(spec)))
        h,s,v = cv2.split(cv2.cvtColor(base,cv2.COLOR_RGB2HSV))
        ht,st,_ = cv2.split(cv2.cvtColor(target,cv2.COLOR_RGB2HSV))
        weight = s*v
        spec.saturation = limit(12*np.sum(weight*s*(st-s))/max(np.sum(weight*s*s),1e-8),-12,12)/4
        if float(weight.sum()) > 0:
            spec.hue = limit(4*np.average((ht-h+180)%360-180,weights=weight)/5,-12,12)/4
    return spec, transform, omitted


def _native_settings(r, name, flexible):
    """Return directly representable studio controls, avoiding a second fit."""
    if r.nikon_base is None or r.strength != 100 or any((r.lut_id, r.warmth, r.wb_temp, r.wb_tint,
                                                         r.exposure_ev, r.reference_id)):
        return None
    if flexible != (r.nikon_base == 32):
        return None
    spec = NikonRecipeSpec(name=name, version="0310" if flexible else "0300", base=r.nikon_base,
                           clarity=r.clarity/20, sharpening=r.sharpening, mid_sharpening=r.mid_sharpening)
    if flexible:
        if not r.tone_curve_points or r.brightness or r.global_hue or any(getattr(r,k) for k in TONES[:-1]):
            return None
        for name in TONES:
            setattr(spec,name,getattr(r,name))
        spec.blender = {color:(limit(getattr(r,h+"_hue")/.6,-100,100),getattr(r,h+"_sat"),getattr(r,h+"_lum"))
                        for h,color in zip(HUES,COLORS)}
        spec.grading = {z:tuple(getattr(r,z+"_"+k) for k in ("hue","sat","lum")) for z in ZONES}
        spec.balance, spec.blending = r.grading_balance, r.grading_blending
    else:
        if any(getattr(r,k) for k in ("highlights","shadows","blacks","whites")) or any(
                getattr(r,h+"_"+k) for h in HUES for k in ("hue","sat","lum")) or any(
                getattr(r,z+"_"+k) for z in ZONES for k in ("sat","lum")):
            return None
        if r.tone_curve_points and (r.contrast or r.brightness):
            return None
        spec.contrast, spec.brightness = r.contrast*.03, r.brightness/50
        spec.saturation, spec.hue = r.saturation*.03, r.global_hue/5
    if r.tone_curve_points:
        x,y = np.asarray(r.tone_curve_points).T
        _curve(spec,np.interp(np.linspace(0,1,257),x,y))
    return spec


def export_with_report(source, name, target, tables=None):
    if target not in {"fc_0310","z30_0300","ncp"}:
        raise ValueError("未知导出格式")
    flexible = target == "fc_0310"
    version = {"fc_0310":"0310","z30_0300":"0300","ncp":"0100"}[target]
    if isinstance(source, dict):
        source = RecipeV2.model_validate(source)
    spec = None
    if isinstance(source, NikonRecipeSpec) and source.version == version and (not flexible or source.flexible):
        spec = source
    elif isinstance(source, RecipeV2) and target != "ncp":
        spec = _native_settings(source,name,flexible)
    if spec is None:
        spec, transform, omitted = _fit(source, name, flexible, tables)
    else:
        transform, omitted = _source(source, tables)
    if name.encode("ascii","replace")[:19].decode() != name:
        omitted.append("camera name limited to 19 ASCII bytes")
    data = _encode(spec,version,name)
    parsed = parse_nikon_pc(data)
    grid = _grid(17)
    actual = darkroom.nikon_display(grid, RecipeV2(**np3_to_recipe_patch(parsed)))
    errors = np.linalg.norm((actual-transform(grid))*255,axis=-1)
    return data, dict(target=target, mean_delta_rgb=float(errors.mean()), p95_delta_rgb=float(np.percentile(errors,95)),
                      samples=errors.size, metric="Euclidean display sRGB (0-255), pictune approximation",
                      loss_report=omitted, card_path="NIKON/CUSTOMPC/PICCON01." + ("NCP" if target=="ncp" else "NP3"))


def export_np3_0300(recipe_or_spec, name):
    return export_with_report(recipe_or_spec,name,"z30_0300")[0]


def export_np3_0310_from_lut(cube_lut_or_recipe, name):
    return export_with_report(cube_lut_or_recipe,name,"fc_0310")


def export_ncp(recipe_or_spec, name):
    return export_with_report(recipe_or_spec,name,"ncp")[0]


def import_recipes(filename, data, library):
    suffix = Path(filename).suffix.lower()
    result = {"imported": [], "errors": []}
    def add(label, payload):
        try:
            key = library.save_pc(payload)
            result["imported"].append({"file":label, "id":key})
        except ValueError as exc:
            result["errors"].append({"file":label, "error":str(exc)})
    if suffix in (".np3",".ncp"):
        add(filename,data)
    elif suffix == ".zip":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = [e for e in archive.infolist() if not e.is_dir() and
                           Path(e.filename).suffix.lower() in (".np3",".ncp")]
                if len(entries)>1024 or sum(e.file_size for e in entries)>32*MAX_PC:
                    raise ValueError("配方包过大")
                for entry in entries:
                    if entry.file_size>MAX_PC:
                        result["errors"].append(dict(file=entry.filename,error="配方过大"))
                        continue
                    try:
                        add(entry.filename,archive.read(entry))
                    except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
                        result["errors"].append(dict(file=entry.filename,error=str(exc)))
        except zipfile.BadZipFile as exc:
            raise ValueError("ZIP 文件已损坏") from exc
    else:
        raise ValueError("请选择 NP3、NCP 或 ZIP")
    return result

