import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from .color import read_image, quantize, save_pixels
from .config import RetouchConfig, SPEC
from .demo import generate_demo_image
from .stage0_baseline import lock
from .stage1_analysis import analyze, read_mask
from .stage2_cleanup import clean
from .stage3_coaxial import global_field, axis, projection, line_samples
from .stage4_sculpt import sculpt
from .stage5_tone import compose
from .stage6_qa import assess

FILES = {"final_16bit.tif","proof_review_16bit.tif","preview_before.png","preview_after.png",
         "vis_global_ev.png","vis_sculpt_ev.png","vis_masks.png","axis_profile.json","qa_report.json"}


def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")


def retry(report,cfg,shoulder):
    issues = set(report.issues)
    rows = [r for r in report.redlines+report.additional_checks if not r["passed"]]
    if issues & {"direction_confidence","cleanup_texture","edge_distance_p95"} or any(r["status"]=="review" for r in rows):
        return None
    changes = {}
    stage = 3 if 'global_formula_error' in issues else min((r["stage"] for r in rows),default=5)
    if issues & {"R02","R10","R11","components_per_side"} and report.metrics["global_cross_error"]<=1e-5:
        stage = 4
    if stage==3:
        changes["feather_width_pct"] = min(80,cfg.feather_width_pct+5)
        if "R04" in issues or "contrast_gain" in issues:
            changes["bright_ev"] = min(1.5,cfg.bright_ev+.3)
            changes["dark_ev"] = max(-2.5,cfg.dark_ev-.12)
        else:
            changes["bright_ev"] = max(.25,cfg.bright_ev-.15)
    if stage<=4:
        changes["sculpt_limit_ev"] = cfg.sculpt_limit_ev*.55
    if stage==5:
        changes["midtone_compress_pct"] = cfg.midtone_compress_pct*.6
        shoulder = max(.5,shoulder-.08)
    return stage,RetouchConfig(**(cfg.model_dump()|changes)),shoulder


def heat(v):
    return cv2.cvtColor(cv2.applyColorMap(np.uint8(255*np.clip(v,0,1)),cv2.COLORMAP_VIRIDIS),cv2.COLOR_BGR2RGB)


def export(out,s,a,g,sc,tone,cfg,report):
    save_pixels(out/"preview_before.png",quantize(s.linear,8))
    save_pixels(out/"preview_after.png",np.rint(tone.proof16.astype(np.float32)/257).astype(np.uint8))
    save_pixels(out/("final_16bit.tif" if report["status"]=="pass" else "proof_review_16bit.tif"),tone.proof16)
    h,w = g.shape
    th = a.plan.theta_deg
    t = projection(g.shape,th)
    pic = heat((g-cfg.dark_ev)/(cfg.bright_ev-cfg.dark_ev))
    for level in [.2,.35,.5,.65,.8]:
        contours,_ = cv2.findContours((t>=level).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(pic,contours,-1,(171,197,169),1)
    ux,uy = axis(th)
    reach = .40*min(w/max(abs(ux),1e-9),h/max(abs(uy),1e-9))
    def at(sign):
        return round(w/2+sign*reach*ux),round(h/2+sign*reach*uy)
    cv2.arrowedLine(pic,at(-1),at(1),(255,244,215),2,cv2.LINE_AA,tipLength=.045)
    cv2.putText(pic,f"u {th:.1f} deg",(10,22),cv2.FONT_HERSHEY_SIMPLEX,.52,(255,255,255),1,cv2.LINE_AA)
    save_pixels(out/"vis_global_ev.png",pic)
    save_pixels(out/"vis_sculpt_ev.png",heat(.5+sc/.5))
    m = a.masks
    base = quantize(s.linear,8).astype(np.float32)
    for key,color in [("subject",[32,176,164]),("contour",[247,184,62]),("highlight",[252,244,191]),("reflection",[115,135,241])]:
        k = m[key][...,None]*.65
        base = base*(1-k)+np.asarray(color)*k
    save_pixels(out/"vis_masks.png",base.astype(np.uint8))
    # Lines through the center in physical pixel coordinates.
    def profile(angle):
        dx,dy = axis(angle)
        distance = min((w-1)/max(abs(dx),1e-12),(h-1)/max(abs(dy),1e-12))/2
        z = np.linspace(-1,1,129,dtype=np.float32)*distance
        return cv2.remap(g,((w-1)/2+dx*z)[None,:],((h-1)/2+dy*z)[None,:],cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE).ravel().tolist()
    dump(out/"axis_profile.json",dict(theta_deg=th,position=np.linspace(-1,1,129).tolist(),axis=profile(th),
        cross=line_samples(g,th,[.5],129)[0].tolist(),unit="EV"))
    dump(out/"qa_report.json",report)


def publish(staging, out):
    # CLI callers can select the same destination. Hide its release manifest
    # first, then publish the new manifest only after every asset is in place.
    lock_path = out/".retouch-publish.lock"
    temporary = getattr(os,"O_TEMPORARY",0)
    try:
        fd = os.open(lock_path,os.O_CREAT|os.O_EXCL|os.O_RDWR|temporary)
    except FileExistsError as exc:
        raise OSError("另一个任务正在提交到该目录，请稍后重试") from exc
    previous = staging/"previous"
    saved,installed = [],[]
    try:
        previous.mkdir()
        names = ["qa_report.json",*sorted(FILES-{"qa_report.json"})]
        for name in names:
            if (out/name).exists():
                if not (out/name).is_file() or (out/name).is_symlink():
                    raise OSError(f"输出位置已有目录或链接：{out/name}")
                os.replace(out/name,previous/name)
                saved.append(name)
        for name in [*names[1:],names[0]]:
            if (staging/name).exists():
                os.replace(staging/name,out/name)
                installed.append(name)
    except BaseException:
        for name in reversed(installed):
            (out/name).unlink(missing_ok=True)
        for name in reversed(saved):
            os.replace(previous/name,out/name)
        raise
    finally:
        os.close(fd)
        if not temporary:
            lock_path.unlink(missing_ok=True)


def run_pipeline(source, out_dir, config=None, external_subject_mask=None, ai_provider=None):
    start = time.perf_counter()
    cfg = config or RetouchConfig()
    out = Path(out_dir)
    for path in (source,external_subject_mask):
        if isinstance(path,(str,Path)) and Path(path).resolve().parent==out.resolve() and Path(path).name in FILES:
            raise ValueError("输出文件会覆盖输入，请更换目录")
    linear = read_image(source) if isinstance(source,(str,Path)) else source
    s = lock(linear,cfg)
    mask = read_mask(external_subject_mask,s.base.shape[:2]) if isinstance(external_subject_mask,(str,Path)) else external_subject_mask
    a = analyze(s,cfg,mask,ai_provider)
    base,cleanup = clean(s,a,cfg)
    g,sc,tone,cfg,report = finish_commercial(s,a,base,cleanup,cfg)
    out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        staging = Path(tmp)
        export(staging,s,a,g,sc,tone,cfg,report)
        report["seconds"] = round(time.perf_counter()-start,4)
        dump(staging/"qa_report.json",report)
        publish(staging,out)
    return report


def finish_commercial(s, a, base, cleanup, cfg, proof_transform=None):
    start = time.perf_counter()
    initial = cfg
    stage,shoulder = 3,.72
    attempts = []
    for attempt in range(cfg.max_retries+1):
        ts = time.perf_counter()
        if stage<=3:
            g = global_field(base.shape[:2],a.plan.theta_deg,cfg)
        if stage<=4:
            sc = sculpt(a,g,cfg)
        tone = compose(s,base,g,sc,cfg,shoulder,a)
        if proof_transform is not None:
            tone = proof_transform(tone)
        qa = assess(s,a,base,cleanup,g,sc,tone,cfg,shoulder)
        attempts.append(dict(index=attempt,start_stage=stage,config=cfg.model_dump(),shoulder=shoulder,
            status=qa.status,issues=qa.issues,metrics=qa.metrics,seconds=round(time.perf_counter()-ts,4)))
        if qa.status=="pass" or attempt==cfg.max_retries:
            break
        nxt = retry(qa,cfg,shoulder)
        if nxt is None:
            break
        attempts[-1]["status"]="retry"
        stage,cfg,shoulder = nxt
    report = asdict(qa)|dict(spec_version=SPEC["version"],size=[s.base.shape[1],s.base.shape[0]],
        light_plan=asdict(a.plan),backend=a.backend,backend_note=a.note,requested_config=initial.model_dump(),
        effective_config=cfg.model_dump(),attempts=attempts,retries=len(attempts)-1,
        cleanup_pixels=int(cleanup.sum()),cleanup_mask_xy=np.argwhere(cleanup)[:,::-1].tolist(),seconds=round(time.perf_counter()-start,4))
    return g,sc,tone,cfg,report
