import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from ftplib import FTP
import io
import json
import os
from pathlib import Path
import struct
import threading
import time
from types import SimpleNamespace
import zipfile

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from retouch_pipeline import camera_sync, darkroom
from retouch_pipeline.camera_sync import CameraFile, NikonFTPReceiver, WindowsShellCameraSync, import_from_folder
from retouch_pipeline.library import BUILTINS, PhotoLibrary
from retouch_pipeline.nikon_np3 import (NikonRecipeSpec, export_ncp, export_np3_0300,
    export_np3_0310_from_lut, export_with_report, np3_to_recipe_patch, parse_nikon_pc)
from retouch_pipeline.presets import film_table
from retouch_pipeline.recipe import RecipeV2
from server.app import app
from server.sync_cloud import Backend, backend
from test_v2_studio import dng_bytes


def photo(path, color=(64,80,128), date=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    exif = Image.Exif()
    if date:
        exif[34665] = {36867:date}
        exif[272] = "NIKON Z 30"
    Image.new("RGB",(603,257),color).save(path,format="JPEG",exif=exif)
    return path


@pytest.fixture
def library(tmp_path):
    return PhotoLibrary(tmp_path/"数据库"/"pictune.db")


def test_archive_dates_pair_thumbnail_restart_and_race(library,tmp_path):
    src = tmp_path/"读卡器"/"DCIM"/"101NIKON"
    jpg = photo(src/"DSC_0001.JPG",date="2021:09:01 14:00:03")
    raw = src/"DSC_0001.NEF"
    raw.write_bytes(dng_bytes())
    stamp = datetime(2021,9,1,14,0,4).timestamp()
    os.utime(raw,(stamp,stamp))
    report = import_from_folder(src.parent,library)
    assert (report["added"],report["failed"]) == (2,0), report
    rows = library.assets()
    assert {r["media_type"] for r in rows} == {"raw","photo"}
    assert rows[0]["pair_key"] == rows[1]["pair_key"]
    assert rows[0]["paired_ids"] == [rows[1]["id"]]
    assert all(r["file_path"].startswith("2021-09-01/") for r in rows)
    jpeg = next(r for r in rows if r["media_type"] == "photo")
    assert jpeg["shot_at"] == "2021-09-01T14:00:03" and jpeg["camera_model"] == "NIKON Z 30"
    assert (jpeg["width"],jpeg["height"]) == (603,257)
    with Image.open(library.root/jpeg["thumb_path"]) as thumb:
        assert max(thumb.size) == 400
    assert import_from_folder(src.parent,library)["skipped"] == 2
    clone = tmp_path/"重复.JPG"
    clone.write_bytes(jpg.read_bytes())
    with ThreadPoolExecutor(3) as pool:
        ids = list(pool.map(lambda _:PhotoLibrary(library.db_path).ingest_file(clone)["id"],range(3)))
    assert ids == [jpeg["id"]]*3
    assert library.dates() == [{"date":"2021-09-01","count":2}]
    library.update(jpeg["id"],5,True,{"warmth":44})
    reopened = PhotoLibrary(library.db_path)
    row, = reopened.assets(date="2021-09-01",favorite=True,min_rating=5,search="dsc")
    assert json.loads(row["recipe_json"])["warmth"] == 44


def test_same_size_different_bytes_and_outside_file(library,tmp_path):
    file = photo(tmp_path/"one"/"A.JPG",date="2020:01:01 00:00:00")
    dest = library.root/"2020-01-01"/file.name
    dest.parent.mkdir()
    dest.write_bytes(b"other application owns this path")
    first = library.ingest_file(file)
    second = bytearray(file.read_bytes())
    second[-5] ^= 1
    file.write_bytes(second)
    another = library.ingest_file(file)
    assert another["added"] and another["file_size"] == first["file_size"]
    assert dest.read_bytes() == b"other application owns this path"
    assert (library.root/first["file_path"]).read_bytes() != second
    file.write_bytes(b"")
    with pytest.raises(ValueError):
        library.ingest_file(file)
    assert len(library.assets()) == 2


class FakeCamera:
    def __init__(self, file):
        self.data = file.read_bytes()
        self.path = Path("DCIM")/file.name
        self.count = 0
        self.workers = []
        self.taken = datetime(2022,5,6)


    def devices(self):
        return [SimpleNamespace(Name="Nikon Z30",Path="mock-camera")]

    def files(self, device_path):
        assert device_path == "mock-camera"
        yield self.path.name, CameraFile(self.path,len(self.data),self.taken,None,self.taken,"Nikon Z30")

    def copy(self,item,directory):
        assert not (directory/item.relative_path.name).exists()
        self.count += 1
        def write():
            with (directory/item.relative_path.name).open("xb") as f:
                middle = len(self.data)//2
                f.write(self.data[:middle])
                f.flush()
                time.sleep(.08)
                f.write(self.data[middle:])
        worker = threading.Thread(target=write)
        worker.start()
        self.workers.append(worker)


def test_shell_incremental_exclusive_copy_and_collision(library,tmp_path):
    file = photo(tmp_path/"DSC_0001.JPG",date="2022:05:06 00:00:00")
    old = library.ingest_file(file)
    original = file.read_bytes()
    adapter = FakeCamera(photo(file,(90,59,14),date="2022:05:06 00:00:00"))
    sync = WindowsShellCameraSync(adapter,interval=.01,timeout=2)
    def run(**opts):
        return sync.import_device("mock-camera",library,**opts)
    assert run(dates=["2022-05-05"])["skipped"] == 1 and adapter.count == 0
    assert run(dates=["2022-05-06"])["added"] == 1
    assert (library.root/old["file_path"]).read_bytes() == original
    new, = [r for r in library.assets() if r["id"] != old["id"]]
    assert (library.root/new["file_path"]).read_bytes() == adapter.data
    assert run()["skipped"] == 1 and adapter.count == 2
    assert run(skip_existing=False)["skipped"] == 1 and adapter.count == 3
    modified = bytearray(adapter.data)
    modified[-5] ^= 1
    adapter.data = bytes(modified)
    assert run()["added"] == 1 and adapter.count == 4
    assert not any(library.staging_root.iterdir())


def test_copy_size_stability_and_timeout(monkeypatch,tmp_path):
    probes = iter((None,12,12,None,21,21,21))
    seen = []
    def size(path):
        seen.append(next(probes))
        return seen[-1]
    monkeypatch.setattr(camera_sync,"_exclusive_size",size)
    camera_sync.wait_for_copy(tmp_path/"a",21,1,.001)
    assert len(seen)==7
    monkeypatch.setattr(camera_sync,"_exclusive_size",lambda _:12)
    with pytest.raises(TimeoutError):
        camera_sync.wait_for_copy(tmp_path/"a",21,.03,.001)


def test_ftp_complete_and_incomplete(library,tmp_path):
    receiver = NikonFTPReceiver(library)
    outside = photo(tmp_path/"已归档.JPG")
    with pytest.raises(ValueError):
        receiver.on_incomplete_file_received(outside)
    assert outside.exists()
    partial = library.staging_root/"半截.JPG"
    partial.write_bytes(b"\xff\xd8")
    receiver.on_incomplete_file_received(partial)
    assert not partial.exists() and not library.assets()
    rejected = library.staging_root/"bad.JPG"
    rejected.write_bytes(b"unsupported")
    with pytest.raises(ValueError):
        receiver.on_file_received(rejected)
    assert next((library.staging_root/"ftp-failed").rglob("bad.JPG")).read_bytes()==b"unsupported"
    assert not library.assets()
    file = photo(tmp_path/"完整.JPG")
    status = receiver.start("camera","test-only",port=0)
    try:
        with FTP() as client:
            client.connect("127.0.0.1",status["port"],timeout=5)
            client.login("camera","test-only")
            client.mkd("DCIM")
            with file.open("rb") as f:
                client.storbinary("STOR DCIM/相机.JPG",f)
        deadline = time.monotonic()+5
        while not library.assets() and time.monotonic()<deadline:
            time.sleep(.01)
        asset, = library.assets()
        assert asset["relative_source_path"] == "DCIM/相机.JPG"
        assert (library.root/asset["file_path"]).read_bytes() == file.read_bytes()
    finally:
        assert not receiver.stop()["running"]


def record(tag,data):
    return struct.pack(">II",tag,len(data))+data


@pytest.mark.parametrize("version",["0100","0300","0310"])
def test_independently_packed_settings(version):
    if version == "0100":
        data = record(1,b"0100"+b"Fixture".ljust(20,b"\0")+bytes.fromhex("000102ff8381848280ffffff"))
    else:
        hdr = [(1,version.encode()),(2,b"Fixture".ljust(20,b"\0")),(3,b"\0\x20" if version=="0310" else b"\0\1"),
               (6,b"\x8c\x04"),(8,b"\x84\x04"),(10,b"\x88\x04")]
        if version == "0310":
            hdr += [(tag,bytes((tag+106,1))) for tag in range(25,31)]
            hdr += [(31,bytes(range(128,152))+b"\1\1\1\0"),(32,bytes.fromhex("8103848280c886898032a08801010100b2018001"))]
        data = b"".join(record(k<<8,v) for k,v in hdr)
    spec = parse_nikon_pc(b"NCP\0"+data+bytes(4))
    assert spec.version==version and spec.sharpening==3
    if spec.flexible:
        assert spec.blender["magenta"]==(21,22,23) and spec.grading["highlight"]==(259,4,2)
        assert spec.saturation==8 and spec.contrast==3
    else:
        assert spec.contrast==1 and spec.saturation==2


@pytest.mark.parametrize("fmt",["0100","0300","0310"])
def test_codec_roundtrip(fmt):
    spec = NikonRecipeSpec(name="Camera",version=fmt,base=32 if fmt=="0310" else 1,
                           sharpening=2,clarity=2,saturation=2,hue=1,
                           curve_points=[(0,0),(70,90),(255,255)],comment="调色",
                           blender={"aqua":(0,0,0),"red":(25,-14,12)},
                           grading={"highlight":(270,50,-2),"midtone":(25,20,10)})
    if fmt=="0100":
        data = export_ncp(spec,"Camera")
    elif fmt=="0300":
        data = export_np3_0300(spec,"Camera")
    else:
        data,_ = export_np3_0310_from_lut(spec,"Camera")
    parsed = parse_nikon_pc(data)
    assert parsed.version==fmt and parsed.comment=="调色" and parsed.curve_points==spec.curve_points
    assert len(parsed.curve_raw)==257 and parsed.saturation==2 and parsed.sharpening==2
    if parsed.flexible:
        assert parsed.grading["highlight"]==(270,50,-2) and parsed.blender["red"]==(25,-14,12)
    recipe = RecipeV2(**np3_to_recipe_patch(parsed))
    assert len(recipe.tone_curve_points)==257
    with pytest.raises(ValueError):
        parse_nikon_pc(data[:-1])


def test_builtin_lut_fit_curves_and_measurement():
    lut = film_table("kodak-portra-400")
    data, report = export_np3_0310_from_lut(lut,"Portra 400")
    assert data == (BUILTINS/"kodak-portra-400.NP3").read_bytes() and len(data)==978
    original = parse_nikon_pc(data)
    assert original.flexible and len(original.blender)==8 and len(original.grading)==3
    assert any(any(values) for values in original.blender.values())
    assert len(original.curve_raw)==257
    assert 0<report["mean_delta_rgb"]<15 and report["mean_delta_rgb"]<report["p95_delta_rgb"]<35
    classic, loss = export_with_report(lut,original.name,"z30_0300")
    parsed = parse_nikon_pc(classic)
    assert parsed.version=="0300" and parsed.base==1 and parsed.curve_raw
    assert loss["loss_report"] and loss["card_path"].endswith("PICCON01.NP3")
    ramp = np.linspace(0,1,257,dtype=np.float32).reshape(257,1,1).repeat(3,axis=2)
    rendered = darkroom.point_curve(ramp,RecipeV2(**np3_to_recipe_patch(original)).tone_curve_points)
    np.testing.assert_allclose(rendered[:,0,0],np.asarray(original.curve_raw)/32767,atol=1e-6)


def test_all_api_routes_and_persistence(library,tmp_path):
    file = photo(tmp_path/"照片"/"人像.JPG",date="2020:02:03 04:05:06")
    api = Backend(library,WindowsShellCameraSync(FakeCamera(file),interval=.005,timeout=3))
    app.dependency_overrides[backend] = lambda:api
    client = TestClient(app)
    v = "/api/v2"
    try:
        report = client.post(v+"/sync/folder",json={"folder_path":str(file.parent)}).json()
        assert report["added"]==1
        assert client.get(v+"/library/dates").json()==[{"date":"2020-02-03","count":1}]
        row, = client.get(v+"/library/assets",params={"search":"人像","date":"2020-02-03"}).json()
        asset = v+"/library/assets/"+row["id"]
        assert client.get(asset+"/thumb").headers["content-type"]=="image/jpeg"
        session = client.post(asset+"/open").json()
        sid = v+"/session/"+session["session_id"]
        assert client.get(v+"/sync/usb/devices").json()[0]["device_path"]=="mock-camera"
        assert client.post(v+"/sync/usb/import",json={"device_path":"mock-camera"}).status_code==202
        assert not client.get(v+"/sync/ftp/status").json()["running"]
        assert client.post(v+"/sync/ftp/start",json={"username":"camera","password":"test-only","port":0}).json()["running"]
        assert not client.post(v+"/sync/ftp/stop").json()["running"]
        recipes = v+"/nikon/recipes"
        builtins = client.get(recipes).json()
        assert sum(r["source"] == "builtin" for r in builtins) == 6
        assert sum(r["source"] == "Timor88/NikonNP3" for r in builtins) == 32
        portra = next(r for r in builtins if r["name"]=="Portra 400")
        download = recipes+"/"+portra["id"]+"/download"
        original = client.get(download).content
        custom = original[:-4]+record(0x3700,b"opaque")+bytes(4)
        imported = client.post(recipes+"/import",files={"file":("原创.np3",custom)}).json()["imported"][0]
        assert client.get(recipes+"/"+imported["id"]+"/download").content==custom
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("一.NP3",original)
            z.writestr("nested/two.NCP",export_ncp(parse_nikon_pc(original),"Two"))
            z.writestr("ignore.txt","notes")
            z.writestr("bad.np3",b"x")
        batch = client.post(recipes+"/import",files={"file":("相机.zip",archive.getvalue())}).json()
        assert len(batch["imported"])==2 and len(batch["errors"])==1
        applied = client.post(sid+"/apply-np3/"+portra["id"]).json()
        assert applied["color_engine"]=="nikon_picture_control" and applied["preview"]!=session["preview"]
        assert client.post(sid+"/undo").json()["preview"]==session["preview"]
        assert client.post(sid+"/redo").json()["recipe"]==applied["recipe"]
        for target, version in (("z30_0300","0300"),("fc_0310","0310")):
            assert parse_nikon_pc(client.get(download,params={"target":target}).content).version==version
            response = client.post(sid+"/export-np3",json={"target":target,"name":"Studio"})
            assert parse_nikon_pc(response.content).version==version
            assert json.loads(response.headers["X-Nikon-Report"])["samples"]==4913
            assert "PICCON01.NP3" in response.headers["Content-Disposition"]
        assert client.patch(asset,json={"rating":6}).status_code==422
        update = client.patch(asset,json={"recipe":applied["recipe"],"rating":4,"favorite":True})
        assert update.status_code==200
        assert client.get(v+"/library/assets",params={"favorite":True,"min_rating":5}).json()==[]
        api.library = PhotoLibrary(library.db_path)
        restored = client.post(asset+"/open").json()
        assert restored["recipe"]==applied["recipe"] and restored["preview"]==applied["preview"]
        assert client.post(v+"/sync/folder",json={"folder_path":str(tmp_path/"missing")}).status_code==422
        assert client.post(recipes+"/import",files={"file":("bad.zip",b"broken")}).status_code==422
        assert client.delete(asset).status_code==204 and file.exists()
        uploaded = client.post(v+"/library/assets",files={"file":(file.name,file.read_bytes())})
        assert uploaded.json()["source_kind"]=="upload" and uploaded.json()["added"]
        assert not client.post(v+"/library/assets",files={"file":(file.name,file.read_bytes())}).json()["added"]
        ncp = client.post(sid+"/export-np3",json={"target":"ncp","name":"Classic"})
        assert "PICCON01.NCP" in ncp.headers["Content-Disposition"] and parse_nikon_pc(ncp.content).version=="0100"
        assert client.get(asset+"/thumb").status_code==404 and client.post(asset+"/open").status_code==404
    finally:
        client.close()
        api.ftp.stop()
        app.dependency_overrides.pop(backend)


def test_real_photo_nikon_preview_strength_and_master():
    from retouch_pipeline.studio_engine import SessionStore
    source = Path(__file__).parent/"fixtures"/"grace_hopper.jpg"
    with source.open("rb") as stream:
        session = SessionStore().create(stream, source.name)
    spec = parse_nikon_pc((BUILTINS/"kodak-portra-400.NP3").read_bytes())
    patch = np3_to_recipe_patch(spec)
    session.commit(patch | {"strength":0}, "original")
    before = session.result.rgb.copy()
    session.commit({"strength":100}, "Portra 400")
    after = session.result.rgb
    assert np.abs(after-before).mean()*255 > 4
    with Image.open(io.BytesIO(session.export("jpg"))) as master:
        assert master.size == session.size
    session.move(-1)
    np.testing.assert_array_equal(session.result.rgb,before)
    session.commit({"preset_id":"ai_auto"},"恢复工作台预设")
    assert session.recipe.nikon_base is None and session.recipe.ai_lut and not session.recipe.tone_curve_points


def test_persist_uploaded_lut_and_reference(library,tmp_path):
    from retouch_pipeline.color_transfer import Distribution
    key = library.ingest_file(photo(tmp_path/"A.JPG"))["id"]
    r = RecipeV2(lut_id="lut", reference_id="reference")
    reference = Distribution(np.array([.5,0,0]),np.eye(3))
    table = film_table("kodak-portra-400")
    with pytest.raises(ValueError):
        library.update(key,4,recipe=r.model_dump())
    assert library.asset(key)["rating"]==0
    library.update(key,4,recipe=r.model_dump(),tables={"lut":table,"reference":reference})
    restored = PhotoLibrary(library.db_path).recipe_tables(key)
    np.testing.assert_array_equal(restored["lut"].table,table.table)
    np.testing.assert_array_equal(restored["reference"].mean,reference.mean)
    library.update(key,recipe=RecipeV2().model_dump())
    assert not library.recipe_tables(key)


def test_usb_timeout_preserves_sources(library,tmp_path):
    file = photo(tmp_path/"A.JPG")
    class Interrupted(FakeCamera):
        def copy(self,item,directory):
            (directory/item.relative_path.name).write_bytes(self.data[:60])
    report = WindowsShellCameraSync(Interrupted(file),interval=.001,timeout=.03).import_device("mock-camera",library)
    assert report["failed"]==1 and report["added"]==0
    assert file.stat().st_size>60 and not library.assets() and not any(library.staging_root.iterdir())


def test_authenticated_ftps(library,tmp_path):
    import ssl
    from datetime import timedelta, timezone
    from ftplib import FTP_TLS
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"localhost")])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                   .public_key(key.public_key()).serial_number(1).not_valid_before(now-timedelta(hours=1))
                   .not_valid_after(now+timedelta(hours=1))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]),critical=False)
                   .sign(key,hashes.SHA384()))
    pem = tmp_path/"test.pem"
    pem.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    private = tmp_path/"test.key"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    receiver = NikonFTPReceiver(library)
    status = receiver.start("camera","test-only",port=0,certfile=str(pem),keyfile=str(private))
    try:
        assert status["tls"]
        context = ssl.create_default_context(cafile=str(pem))
        with FTP_TLS(context=context) as client:
            client.connect("localhost",status["port"],timeout=5)
            client.login("camera","test-only")
            client.prot_p()
            with photo(tmp_path/"test.jpg").open("rb") as f:
                client.storbinary("STOR test.jpg",f)
        assert len(library.assets())==1
    finally:
        receiver.stop()


def test_sse_http_events_and_unsubscribe(library,tmp_path):
    file = photo(tmp_path/"SSE.JPG")
    app.dependency_overrides[backend] = lambda:Backend(library)
    async def read():
        messages = []
        incoming = asyncio.Queue()
        async def send(message):
            if message["type"]=="http.response.start":
                assert message["status"]==200 and (b"content-type",b"text/event-stream; charset=utf-8") in message["headers"]
                return
            body = message.get("body",b"").decode()
            if body.startswith(": connected"):
                await asyncio.to_thread(import_from_folder,file.parent,library)
            if body.startswith("event:"):
                messages.append(json.loads(body.split("data: ",1)[1]))
                if messages[-1]["type"]=="sync_done":
                    await incoming.put({"type":"http.disconnect"})
        scope = {"type":"http","asgi":{"version":"3.0","spec_version":"2.3"},
                 "method":"GET","scheme":"http","path":"/api/v2/sync/events","query_string":b"",
                 "headers":[],"client":("127.0.0.1",1),"server":("localhost",80),"http_version":"1.1"}
        await asyncio.wait_for(app(scope,incoming.get,send),5)
        assert [m["type"] for m in messages]==["asset_added","sync_progress","sync_done"]
    try:
        asyncio.run(read())
    finally:
        app.dependency_overrides.pop(backend)

