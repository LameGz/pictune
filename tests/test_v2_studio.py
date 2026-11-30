import io
import json
import struct
import time
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import retouch_pipeline.raw_io as raw_io
from retouch_pipeline.ai_director import APIConfig, direct, offline, test_connection as probe
from retouch_pipeline.color import CubeLUT, display_transform, quantize, srgb_to_linear, to_oklab
from retouch_pipeline.landscape import grade_landscape, landscape_masks
from retouch_pipeline.portrait import guard_skin, restore_detail, split_bands
from retouch_pipeline.presets import STYLES
from retouch_pipeline.recipe import RecipeV2
from retouch_pipeline.scene_classifier import classify
from retouch_pipeline.studio_engine import Frame, SessionStore, jpeg, render
from retouch_pipeline.studio_samples import sample
from server.app import app


def dng_bytes():
    """Small uncompressed Bayer DNG, encoded independently of the decoder."""
    w,h = 128,96
    pixels = np.tile(np.linspace(800,60000,w,dtype="<u2"), (h,1))
    tags = {}
    def tag(key, typ, fmt, values):
        raw = struct.pack("<"+fmt, *values)
        tags[key] = (typ, len(raw)//{1:1,2:1,3:2,4:4,5:8,10:8}[typ], raw)
    def short(k,v): tag(k,3,"H",[v])
    def long(k,v): tag(k,4,"I",[v])
    long(256,w);long(257,h);short(258,16);short(259,1);short(262,32803)
    tag(272,2,"12s",[b"Studio Test\0"])
    long(273,0);short(277,1);long(278,h);long(279,pixels.nbytes)
    tag(33421,3,"2H",[2,2]);tag(33422,1,"4B",[0,1,1,2])
    tag(50706,1,"4B",[1,4,0,0]);tag(50707,1,"4B",[1,1,0,0])
    tag(50708,2,"12s",[b"Studio Test\0"])
    short(50714,0);long(50717,65535);short(50778,21)
    tag(50721,10,"18i",[v for i in range(9) for v in (int(i%4==0),1)])
    tag(50728,5,"6I",[1,2,1,1,2,3])
    offset = 8+2+12*len(tags)+4
    blocks,entries = bytearray(),[]
    for key,(typ,count,data) in sorted(tags.items()):
        if len(data)>4:
            value=struct.pack("<I",offset+len(blocks));blocks.extend(data)
        else:
            value=data.ljust(4,b"\0")
        entries.append((key,typ,count,value))
    start=offset+len(blocks)
    return (b"II*\0"+struct.pack("<IH",8,len(tags))+
            b"".join(struct.pack("<HHI4s",k,t,n,struct.pack("<I",start) if k==273 else v)
                     for k,t,n,v in entries)+bytes(4)+blocks+pixels.tobytes())


def test_real_libraw_dng_and_bad_file(tmp_path):
    path=tmp_path/"中文相机底片.DNG";path.write_bytes(dng_bytes())
    if raw_io.rawpy is None:
        with pytest.raises(ValueError,match="rawpy"):raw_io.decode(path)
        return
    linear,meta=raw_io.decode(path)
    assert linear.shape==(96,128,3) and linear.dtype==np.float32
    assert meta["headroom_ev"]==2 and not meta["fallback_embedded_jpeg"]
    assert linear.max()>linear.min() and np.isfinite(linear).all()
    path.write_bytes(b"invalid raw")
    with pytest.raises(ValueError, match="无法读取"):raw_io.decode(path)


def test_raw_parameters_and_embedded_fallback(tmp_path,monkeypatch):
    path=tmp_path/"样片.NEF";path.write_bytes(b"mock")
    observed={}
    preview=io.BytesIO();Image.new("RGB",(24,16),"orange").save(preview,"JPEG")
    class Fixture:
        broken=False
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def open_buffer(self,data): pass
        def unpack(self):
            if self.broken: raise ValueError("unsupported compression")
        def postprocess(self,**kwargs):
            observed.update(kwargs)
            return np.full((7,9,3),49151,np.uint16)
        def extract_thumb(self):return SimpleNamespace(format=1,data=preview.getvalue())
    module=SimpleNamespace(RawPy=Fixture,LibRawError=RuntimeError,
        HighlightMode=SimpleNamespace(Blend=2,ReconstructDefault=5),ColorSpace=SimpleNamespace(sRGB=1),
        DemosaicAlgorithm=SimpleNamespace(AHD=3),ThumbFormat=SimpleNamespace(JPEG=1))
    monkeypatch.setattr(raw_io,"rawpy",module)
    rgb,meta=raw_io.decode(path,"reconstruct")
    assert observed==dict(demosaic_algorithm=3,use_camera_wb=True,no_auto_bright=True,
                          gamma=(1,1),output_color=1,output_bps=16,exp_shift=.25,
                          exp_preserve_highlights=1.,highlight_mode=5)
    assert np.allclose(rgb,3,atol=.0001) and meta["has_superwhite"]
    Fixture.broken=True
    rgb,meta=raw_io.decode(path)
    assert meta["fallback_embedded_jpeg"] and meta["headroom_ev"]==0 and rgb.shape==(16,24,3)
    monkeypatch.setattr(raw_io,"rawpy",None)
    with pytest.raises(ValueError,match="rawpy"):raw_io.decode(path)
    photo=tmp_path/"手机图像.jpg";photo.write_bytes(preview.getvalue())
    assert raw_io.decode(photo)[0].shape==(16,24,3)


def test_display_highlights_and_lut():
    line=np.linspace(0,4,513,dtype=np.float32)[None,:,None]*np.array([1,.6,.2],np.float32)
    for op in ("sigmoid","filmic"):
        out=display_transform(line,op)
        assert (np.diff(out[0,:,0])>0).all() and out.max()<1
        np.testing.assert_allclose(out[...,0]*.6,out[...,1],atol=1e-6)
    txt='TITLE "swap red and blue"\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\nLUT_3D_SIZE 2\n'
    txt+="\n".join(f"{b} {g} {r}" for b in range(2) for g in range(2) for r in range(2))
    lut=CubeLUT(txt); x=np.array([[[.22,.37,.89]]],np.float32)
    np.testing.assert_allclose(lut.apply(x,100),x[...,::-1],atol=1e-6)
    np.testing.assert_allclose(lut.apply(x,50),(x+x[...,::-1])/2,atol=1e-6)
    with pytest.raises(ValueError):CubeLUT("LUT_3D_SIZE 2\n0 0 0")


def test_landscape_masks_and_range():
    rgb=sample("landscape",480);m=landscape_masks(rgb)
    assert set(m)=={"sky","water","foliage","ground","luma"}
    assert m["sky"][:60].mean()>m["sky"][-60:].mean()+.25
    assert m["water"][-90:].mean()>m["water"][:60].mean()+.08
    assert m["foliage"][-60:].max()>.3
    graded=grade_landscape(rgb,m,RecipeV2(sky_ev=-1,foliage_hue=13,water_ev=.5),1)
    display=display_transform(graded)
    assert np.isfinite(display).all() and display.min()>=0 and display.max()<=1
    assert np.abs(display-rgb).mean()>.001


def test_portrait_detail_and_hue_guard():
    rgb=sample("portrait",440)
    low,mid,high=split_bands(rgb)
    assert not high.flags.writeable
    np.testing.assert_allclose(low+mid+high,rgb,atol=1e-7)
    base=np.clip(low+mid+.018,.02,.95)
    out=restore_detail(base,high)
    reserved=np.clip(base,np.maximum(0,-high),np.minimum(1,1-high))
    ratio=np.linalg.norm(out-reserved)/np.linalg.norm(high)
    assert .99999<ratio<1.00001
    src=np.tile(np.float32([.48,.23,.15]),(17,23,1))
    weird=src*np.float32([.55,1,2.7]); fixed=guard_skin(src,weird,np.ones(src.shape[:2],np.float32))
    def hue(x):
        a=to_oklab(x);return np.arctan2(a[...,2],a[...,1])
    assert np.abs(hue(fixed)-hue(src)).max()<.091
    assert np.abs(hue(weird)-hue(src)).mean()>.5
    assert np.array_equal(guard_skin(src,weird,1,enabled=False),weird)


@pytest.mark.parametrize(("kind","expected"),[("portrait","portrait"),("landscape","landscape"),
                                              ("commercial","commercial_coaxial")])
def test_sample_scene_detection(kind,expected):
    assert classify(sample(kind,520)).mode==expected


@pytest.mark.parametrize("mode", ["portrait", "landscape", "commercial_coaxial"])
def test_1280_proxy_interactive_budget(mode):
    source = sample("portrait" if mode=="portrait" else "landscape",1280)
    frame = Frame(source,classify(source))
    recipe = RecipeV2(scene_mode=mode)
    render(frame,recipe,{},audit=False)
    start = time.perf_counter()
    proof = render(frame,recipe.patch({"brightness":7}),{},audit=False)
    jpeg(proof.rgb)
    elapsed = time.perf_counter()-start
    assert proof.rgb.shape==source.shape and elapsed<1, (mode,elapsed)
    if mode=="portrait":
        fine,high = frame.cache["native_fine"]
        # Replay the same low-frequency corrections with the signed bypass muted.
        frame.cache["native_fine"] = fine,np.zeros_like(high)
        without = render(frame,recipe.patch({"brightness":7}),{},audit=False)
        low = srgb_to_linear(without.rgb)
        # The bypass reserves channel headroom before adding signed texture.
        # Compare against that bounded low layer, including bright/dark edges.
        low = np.clip(low, np.maximum(0,-high), np.minimum(1,1-high))
        actual = srgb_to_linear(proof.rgb)-low
        np.testing.assert_allclose(actual, high, atol=6e-7)
        assert .99999 < np.linalg.norm(actual)/np.linalg.norm(high) < 1.00001


@pytest.mark.parametrize(("phrase","key","sign"),[
    ("亮一点","brightness",1),("再暗一些","brightness",-1),("再通透些","clarity",1),
    ("天空更蓝更有层次","sky_ev",-1),("人脸红润白皙一点","skin_rosy",1),
    ("别太假淡一点","strength",-1),("胶片暖一点","warmth",1),("冷一点","warmth",-1),
    ("背景压暗","background_ev",-1)])
def test_offline_instruction(phrase,key,sign):
    recipe=RecipeV2();p=offline(phrase,recipe)
    assert (p.patch[key]-getattr(recipe,key))*sign>0 and p.summary and p.regions


@pytest.fixture(scope="module")
def studio():
    s=SessionStore();return s.create(demo_type="landscape")


def test_remote_stats_clamp_timeout_and_validation(studio):
    recorded=[]
    def handler(req):
        payload=json.loads(req.content);recorded.append(payload)
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(
            dict(patch={"brightness":999},summary="已提亮",regions=["全图"]))}}]})
    config=APIConfig(privacy="stats_only",api_key="test-only",model="example",base_url="http://example.test/v1")
    studio.api_config=config
    try:
        p,driver=direct(studio,"亮一点",httpx.MockTransport(handler))
        assert driver=="api" and p.patch=={"brightness":100}
        assert "image_url" not in json.dumps(recorded) and "data:image" not in json.dumps(recorded)
        assert "histogram" in recorded[0]["messages"][1]["content"]
        assert "test-only" not in str(config) and "test-only" not in repr(recorded)
        def timeout(request):raise httpx.ReadTimeout("test")
        p,driver=direct(studio,"亮一点",httpx.MockTransport(timeout))
        assert driver=="offline_fallback" and p.patch["brightness"]==14
        def malformed(req):
            return httpx.Response(200,json={"choices":[{"message":{"content":'{"patch":{"lut_id":"oops"},"summary":"test","regions":[]}'}}]})
        assert direct(studio,"亮一点",httpx.MockTransport(malformed))[1]=="offline_fallback"
        studio.api_config=APIConfig()
        assert direct(studio,"亮一点",httpx.MockTransport(timeout))[1]=="offline"
        assert probe(APIConfig(),httpx.MockTransport(timeout))[0]
    finally:studio.api_config=None


def test_second_visual_look_is_local_and_transactional(studio):
    import base64
    calls=[]
    def handler(req):
        body=json.loads(req.content)
        content=body["messages"][1]["content"];url=content[1]["image_url"]["url"]
        data=base64.b64decode(url.split(",")[1])
        with Image.open(io.BytesIO(data)) as im:assert max(im.size)==768 and not im.getexif()
        calls.append(data);n=len(calls)
        patch={"brightness":15} if n==1 else {"warmth":5}
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(
            dict(patch=patch,summary="调整了光色",regions=["全图"]))}}]})
    studio.api_config=APIConfig(privacy="preview_768",second_look=True)
    cursor=studio.cursor
    try:
        p,driver=direct(studio,"调整",httpx.MockTransport(handler))
        assert driver=="api" and p.patch=={"brightness":15,"warmth":5}
        assert len(calls)==2 and calls[0]!=calls[1] and studio.cursor==cursor
    finally:studio.api_config=None


def test_full_api_recipe_history_detail_exports(tmp_path):
    client=TestClient(app)
    pixels=quantize(sample("landscape",1620),8)
    name="高山 日落.jpg";data=io.BytesIO();Image.fromarray(pixels).save(data,"JPEG",quality=96)
    res=client.post("/api/v2/session",files={"image":(name,data.getvalue(),"image/jpeg")})
    assert res.status_code==200,res.text
    state=res.json();base="/api/v2/session/"+state["session_id"]
    assert state["size"]==[1620,1080] and max(state["preview_size"])==1280
    assert state["recipe"]["strength"]==75 and state["source"]["kind"]=="JPG"
    for preset in STYLES:
        resp=client.post(base+"/update",json={"preset_id":preset})
        assert resp.status_code==200 and resp.json()["recipe"]["preset_id"]==preset
    state=client.post(base+"/update",json={"preset_id":"smart_natural","brightness":11}).json()
    assert state["render_ms"]<1000
    draft=client.post(base+"/preview",params={"revision":state["revision"]},json={"brightness":25}).json()
    assert draft["preview"]!=state["preview"] and draft["revision"]==state["revision"]
    instruct=client.post(base+"/instruct",json={"text":"再通透些，天空更蓝"}).json()
    assert instruct["driver"]=="offline" and instruct["changed"] and "天空" in instruct["regions"]
    undo=client.post(base+"/undo").json();assert undo["recipe"]==state["recipe"] and undo["can_redo"]
    redo=client.post(base+"/redo").json();assert redo["recipe"]==instruct["recipe"]
    assert client.post(base+"/update",json={"high_freq_gain":.6}).status_code==422
    assert client.post(base+"/update",json={"lut_id":"missing"}).status_code==422
    assert client.get(base+"/layer/sky").headers["content-type"]=="image/jpeg"
    detail=client.get(base+"/detail?x=.7&y=.3").json()
    assert detail["size"]==240 and detail["original"]!=detail["preview"]
    j=client.post(base+"/export?format=jpg")
    assert j.status_code==200 and Image.open(io.BytesIO(j.content)).size==(1620,1080)
    tif=client.post(base+"/export?format=tiff16")
    a=cv2.imdecode(np.frombuffer(tif.content,np.uint8),cv2.IMREAD_UNCHANGED)
    assert a.shape==(1080,1620,3) and a.dtype==np.uint16
    import base64
    prev=cv2.imdecode(np.frombuffer(base64.b64decode(redo["preview"].split(",")[1]),np.uint8),1)
    small=cv2.resize(a.astype(np.float32)/257,prev.shape[1::-1],interpolation=cv2.INTER_AREA)
    assert np.abs(small-prev).mean()<2.5
    client.post(base+"/undo");branch=client.post(base+"/update",json={"warmth":11}).json()
    assert not branch["can_redo"]
    assert client.post(base+"/api-config",json={"privacy":"stats_only","api_key":"secret-test"}).json()=={"privacy":"stats_only","configured":True}
    assert client.post("/api/v2/api-config/test",json={"privacy":"offline"}).json()["ok"]


def test_commercial_gate_and_session_isolation():
    c=TestClient(app);base="/api/v2/session"
    s=c.post(base,data={"demo_type":"commercial"}).json();url=base+"/"+s["session_id"]
    checked=c.get(url+"/qa",params={"revision":s["revision"]}).json()
    assert checked["qa"]["status"]=="pass" and len(checked["qa"]["redlines"])==13
    assert c.post(url+"/export?format=tiff16").status_code==200
    lut=b"LUT_3D_SIZE 2\n"+b"1 0 0\n"*8
    changed=c.post(url+"/lut",files={"file":("red.cube",lut)}).json()
    assert changed["recipe"]["lut_id"]
    rejected=c.post(url+"/export?format=jpg")
    assert rejected.status_code==409 and rejected.json()["detail"]["qa"]["status"]=="review"
    assert not c.get(url+"/qa",params={"revision":s["revision"]}).json()
    assert c.post(url+"/undo").json()["recipe"]["lut_id"] is None
    other=c.post(base,data={"demo_type":"commercial"}).json()
    assert not other["can_undo"] and other["session_id"]!=s["session_id"]
