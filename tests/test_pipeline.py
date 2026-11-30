import io
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from retouch_pipeline.color import (ICC, read_image, read_pixels, save_pixels, quantize,
    srgb_to_linear, linear_to_srgb, to_oklab, from_oklab)
from retouch_pipeline.config import ROOT, SPEC, RetouchConfig
from retouch_pipeline.runner import generate_demo_image, publish, run_pipeline
from retouch_pipeline.stage0_baseline import lock
from retouch_pipeline.stage1_analysis import analyze
from retouch_pipeline.stage2_cleanup import clean
from retouch_pipeline.stage3_coaxial import curve, global_field, projection, line_samples
from retouch_pipeline.stage4_sculpt import sculpt
from retouch_pipeline.stage5_tone import compose,tone_curve
from retouch_pipeline.stage6_qa import assess
from server import app as server


@pytest.fixture(scope="module")
def stages():
    cfg = RetouchConfig(theta_deg=0)
    s = lock(generate_demo_image(width=360,height=240),cfg)
    a = analyze(s,cfg)
    b,cl = clean(s,a,cfg)
    g = global_field(cl.shape,a.plan.theta_deg,cfg)
    sc = sculpt(a,g,cfg)
    o = compose(s,b,g,sc,cfg,analysis=a)
    return s,a,b,cl,g,sc,o,cfg


def test_config_matches_contract():
    cfg = RetouchConfig()
    assert cfg.theta_deg=="auto" and cfg.max_retries==3 and not cfg.enable_cleanup
    for key,value in dict(theta_deg=361,lowpass_radius_pct=.2,feather_width_pct=39,
            dark_ev=0,bright_ev=.2,sculpt_limit_ev=.26,subject_bias_limit_ev=.04,
            dehaze_strength=.26,midtone_compress_pct=21,max_retries=4,backend="remote").items():
        with pytest.raises(ValidationError):
            RetouchConfig(**{key:value})


def test_color_and_baseline(stages):
    s,*_ = stages
    x = np.linspace(0,1,1024,dtype=np.float32)
    np.testing.assert_allclose(linear_to_srgb(srgb_to_linear(x)),x,atol=2e-7)
    np.testing.assert_allclose(from_oklab(to_oklab(s.linear)),s.linear,atol=2e-6)
    assert s.linear.dtype==s.texture.dtype==np.float32
    assert not s.texture.flags.writeable and not s.edge.flags.writeable
    assert np.max(np.abs(s.linear-s.base-s.texture))==0
    assert np.max(np.abs((s.base+s.texture)-s.linear))<=2e-6


@pytest.mark.parametrize("theta",[0,33,90,137,221,305,360])
def test_coaxial_field(theta):
    cfg = RetouchConfig(theta_deg=theta)
    shape = (321,515)
    g = global_field(shape,theta,cfg)
    t = projection(shape,theta)
    assert np.diff(g.ravel()[np.argsort(t,axis=None)]).min()>=-5e-7
    yy,xx = np.indices(shape)
    r = np.radians(theta)
    p = xx*np.cos(r)+yy*np.sin(r)
    # Independent double-precision corner projection checks every raster pixel.
    expected = curve((p-p.min())/np.ptp(p),cfg)
    assert np.max(np.abs(g-expected))<=1e-5
    if theta in (0,90,360):
        assert np.max(np.ptp(line_samples(g,theta,[.2,.35,.5,.7]),axis=1))<=1e-5


def test_analysis_and_external_mask(stages):
    s,a,*_ = stages
    assert set(a.masks)==set("subject contour highlight reflection ground background material".split())
    assert all(m.shape==s.base.shape[:2] and np.all((m>=0)&(m<=1)) for m in a.masks.values())
    np.testing.assert_allclose(np.linalg.norm(a.normals,axis=2),1,atol=2e-6)
    assert a.depth.shape==a.valid.shape==s.edge.shape
    mask=np.zeros_like(a.depth)
    mask[20:100,50:160]=1
    external=analyze(s,RetouchConfig(backend="ai"),mask)
    np.testing.assert_array_equal(mask,external.masks["subject"])
    assert external.backend=="external_mask"
    def oom(_):
        raise RuntimeError("out of memory")
    for provider in [None,oom]:
        fallback=analyze(s,RetouchConfig(backend="ai"),ai_provider=provider)
        assert fallback.backend=="fast" and "回退" in fallback.note


def test_sculpt_cleanup_and_tone(stages):
    s,a,b,cl,g,sc,o,cfg=stages
    assert not cl.any()
    sub=a.masks["subject"]
    assert np.any(np.abs(sc)>.0001)
    assert np.max(np.abs(sc))<=cfg.sculpt_limit_ev
    assert np.all(sc[sub<=.5]==0)
    assert abs(sc[sub>.5].mean())<=cfg.subject_bias_limit_ev
    assert np.max(np.abs(o.candidate-o.low-s.texture))<=2e-6
    assert (np.diff(tone_curve(np.linspace(0,5,10000,dtype=np.float32),20))>=0).all()
    _,mask=clean(s,a,RetouchConfig(enable_cleanup=True))
    assert mask.sum()<=.001*mask.size
    assert not np.any(mask[sub>0])


def test_positive_all_gates(stages):
    report=assess(*stages)
    assert report.status=="pass",report.issues
    assert [r["id"] for r in report.redlines]==[f"R{i:02}" for i in range(1,14)]
    assert len(report.additional_checks)==len(SPEC["qa"]["additional_checks"])
    assert all(r["passed"] and r["value"] is not None for r in report.redlines+report.additional_checks)
    assert report.metrics["global_cross_error"]<=1e-5
    assert 2<=report.metrics["dark_display_p10_pct"]<=6


@pytest.mark.parametrize("defect,redline",[("vignette","R09"),("spot","R11"),("sharp","R13")])
def test_output_defect_injection(stages,defect,redline):
    s,a,b,cl,g,sc,o,cfg=stages
    y,x=np.mgrid[-1:1:complex(0,g.shape[0]),-1:1:complex(0,g.shape[1])]
    if defect=="vignette":
        candidate=o.candidate*np.exp2(-.65*(x*x+y*y))[...,None]
    elif defect=="spot":
        candidate=o.candidate*np.exp2(.8*np.exp(-((x-.22)**2+(y+.32)**2)/.028))[...,None]
    else:
        candidate=o.candidate+.6*s.texture
    candidate=candidate.astype(np.float32)
    damaged=replace(o,candidate=candidate,proof16=quantize(candidate,16))
    report=assess(s,a,b,cl,g,sc,damaged,cfg)
    row=next(r for r in report.redlines if r["id"]==redline)
    assert report.status=="review" and not row["passed"]
    assert row["value"]>row["threshold"]


def test_qa_audits_delivered_proof_and_low_layer(stages):
    s,a,b,cl,g,sc,o,cfg = stages
    y,x = np.mgrid[-1:1:complex(0,g.shape[0]),-1:1:complex(0,g.shape[1])]
    gain = np.exp2(-.8*(x*x+y*y)).astype(np.float32)
    bad_low = o.low*gain[...,None]
    candidate = bad_low+s.texture
    damaged = replace(o,low=bad_low,candidate=candidate,proof16=quantize(candidate,16))
    assert "R09" in assess(s,a,b,cl,g,sc,damaged,cfg).issues
    bad_proof = replace(o,proof16=quantize(o.candidate+.6*s.texture,16))
    assert "R13" in assess(s,a,b,cl,g,sc,bad_proof,cfg).issues


def test_failed_publish_restores_previous_release(tmp_path,monkeypatch):
    import os
    staging = tmp_path/"staging"
    staging.mkdir()
    names = ["qa_report.json","preview_after.png","final_16bit.tif"]
    for name in names:
        (tmp_path/name).write_bytes(b"previous")
        (staging/name).write_bytes(b"replacement")
    replace_file = os.replace
    def fail_one(source,dest):
        if Path(source)==staging/"preview_after.png":
            raise PermissionError("simulated locked file")
        return replace_file(source,dest)
    monkeypatch.setattr(os,"replace",fail_one)
    with pytest.raises(PermissionError):
        publish(staging,tmp_path)
    assert all((tmp_path/name).read_bytes()==b"previous" for name in names)


def test_retry_then_release(tmp_path):
    cfg=RetouchConfig(theta_deg=270,dark_ev=-.5,bright_ev=.25)
    r=run_pipeline(generate_demo_image(width=360,height=240),tmp_path,cfg)
    assert 1<=r["retries"]<=3 and r["attempts"][0]["status"]=="retry"
    assert "contrast_gain" in r["attempts"][0]["issues"]
    assert r["attempts"][-1]["start_stage"]==3 and r["status"]=="pass",r["issues"]
    assert (tmp_path/"final_16bit.tif").is_file()
    # Rerun into the same output; an unmeasurable image cannot retain an old release.
    review=run_pipeline(np.full((80,128,3),.15,np.float32),tmp_path)
    assert review["status"]=="review" and review["retries"]==0
    assert not (tmp_path/"final_16bit.tif").exists()
    assert (tmp_path/"proof_review_16bit.tif").is_file()


@pytest.mark.parametrize("suffix,bits",[(".png",8),(".tif",16)])
def test_unicode_roundtrip(tmp_path,suffix,bits):
    linear=generate_demo_image(width=155,height=121)
    rgb=quantize(linear,bits)
    path=tmp_path/("电影 光影"+suffix)
    save_pixels(path,rgb)
    out,profile=read_pixels(path)
    np.testing.assert_array_equal(rgb,out)
    if bits==16:
        assert out.dtype==np.uint16 and out.shape==(121,155,3) and profile==ICC
        assert np.unique(out).size>256


def test_exif_orientation(tmp_path):
    src=np.zeros((30,50,3),np.uint8)
    src[2:10,3:12]=255
    exif=Image.Exif()
    exif[274]=6
    for fmt in ["JPEG","TIFF"]:
        buf=io.BytesIO()
        Image.fromarray(src).save(buf,format=fmt,exif=exif)
        p=tmp_path/f"旋转.{fmt}"
        p.write_bytes(buf.getvalue())
        out,_=read_pixels(p)
        assert out.shape==(50,30,3) and out[6,23,0]>220


def cli(*args):
    return subprocess.run([sys.executable,"-X","utf8","-m","retouch_pipeline",*map(str,args)],
                          cwd=ROOT,capture_output=True,encoding="utf-8",timeout=90)


def test_cli_demo_run_batch(tmp_path):
    demo=tmp_path/"测试 影棚"
    result=cli("demo","-o",demo)
    assert result.returncode==0,result.stdout+result.stderr
    expected={"final_16bit.tif","preview_before.png","preview_after.png","vis_global_ev.png","vis_sculpt_ev.png",
              "vis_masks.png","qa_report.json","axis_profile.json","demo_source.tif"}
    assert expected=={f.name for f in demo.iterdir()}
    decoded,_=read_pixels(demo/"final_16bit.tif")
    assert decoded.shape==(560,840,3) and decoded.dtype==np.uint16
    src=tmp_path/"原片"
    src.mkdir()
    path=src/"琥珀 静物.png"
    generate_demo_image(path,width=360,height=240,bits=8)
    out=tmp_path/"交付"
    result=cli("run",path,"-o",out,"--theta-deg","0")
    assert result.returncode==0,result.stdout+result.stderr
    result=cli("batch",src,"-o",tmp_path/"批次","--theta-deg","0")
    assert result.returncode==0,result.stdout+result.stderr
    assert (tmp_path/"批次"/path.name/"final_16bit.tif").is_file()


def test_api(tmp_path,monkeypatch):
    monkeypatch.setattr(server,"RUNS",tmp_path/"jobs")
    client=TestClient(server.app)
    assert client.get("/").status_code==200 and "对比滑杆" in client.get("/").text
    assert client.get("/architecture").content==(ROOT/"ai_retouch_pipeline.html").read_bytes()
    assert client.get("/api/spec").json()==SPEC
    assert client.get("/api/health").json()["backend"]=="fast"
    assert client.post("/api/demo",json={"max_retries":4}).status_code==422
    demo=client.post("/api/demo",json={})
    assert demo.status_code==200,demo.text
    payload=demo.json()
    assert payload["qa_report"]["status"]=="pass"
    assert client.get(payload["files"]["final_16bit.tif"]).headers["content-type"]=="image/tiff"
    profile=client.get(payload["files"]["axis_profile.json"]).json()
    assert len(profile["axis"])==len(profile["cross"])==129
    assert client.get(f"/api/jobs/{payload['job_id']}/files/input.image").status_code==404
    img=tmp_path/"中文原图.png"
    generate_demo_image(img,width=360,height=240,bits=8)
    mask=np.zeros((240,360,3),np.uint8)
    mask[55:190,150:225]=255
    mp=tmp_path/"蒙版.png"
    save_pixels(mp,mask)
    files={"image":("原图.png",img.read_bytes(),"image/png"),"subject_mask":("蒙版.png",mp.read_bytes(),"image/png")}
    ret=client.post("/api/retouch",files=files,data={"params":json.dumps({"theta_deg":0})})
    assert ret.status_code==200,ret.text
    assert ret.json()["qa_report"]["backend"]=="external_mask"
    assert client.post("/api/retouch",files={"image":("bad.png",b"invalid")}).status_code==422
    assert client.post("/api/retouch",files=files,data={"params":"broken"}).status_code==422
