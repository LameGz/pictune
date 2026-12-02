"""Exercise the actual Pocket UI, bundled camera files and exported image data."""
import base64
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import socket
import time
from threading import Thread
import zipfile

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
import pytest
import uvicorn

from retouch_pipeline import darkroom
from retouch_pipeline.nikon_np3 import parse_nikon_pc, np3_to_recipe_patch
from retouch_pipeline.recipe import RecipeV2
from scripts.build_mobile_app import build
from server.app import app
from server.sync_cloud import Backend, backend
from retouch_pipeline.library import PhotoLibrary

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "retouch_pipeline/assets/nikon_cloud_pack"
CATALOG = json.loads((PACK / "catalog.json").read_text(encoding="utf-8"))
PHOTO = ROOT / "tests/fixtures/grace_hopper.jpg"


@pytest.mark.parametrize("row", CATALOG, ids=[r["file"] for r in CATALOG])
def test_cloud_backend(row):
    raw = (PACK / row["file"]).read_bytes()
    spec = parse_nikon_pc(raw)
    assert len(raw) in (392, 978) and spec.version == row["format"]
    with Image.open(PHOTO) as im:
        source = np.asarray(im.convert("RGB").resize((160,160)), dtype=np.float32) / 255
    result = darkroom.nikon_display(source, RecipeV2(**np3_to_recipe_patch(spec)))
    assert np.isfinite(result).all() and result.std() > .03
    assert np.abs(result - source).mean() * 255 > 1


@pytest.fixture(scope="module")
def pocket(tmp_path_factory):
    root = tmp_path_factory.mktemp("pocket")
    assert build(root / "pocket") < 4_000_000
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=root)) as httpd:
        worker = Thread(target=httpd.serve_forever,daemon=True)
        worker.start()
        try:
            with sync_playwright() as pw:
                with pw.chromium.launch(channel="msedge" if sys.platform=="win32" else None) as browser:
                    yield browser, f"http://127.0.0.1:{httpd.server_port}/pocket/"
        finally:
            httpd.shutdown()
            worker.join()


@pytest.fixture
def page(pocket):
    browser, url = pocket
    with browser.new_context(viewport={"width":390,"height":844},has_touch=True) as ctx:
        page = ctx.new_page()
        errors, api_calls = [], []
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("console",lambda m: errors.append(m.text) if m.type=="error" else None)
        page.on("request",lambda r: api_calls.append(r.url) if "/api/" in r.url else None)
        page.on('requestfailed', lambda r: errors.append(r.url + ' ' + str(r.failure)))
        page.goto(url)
        page.wait_for_function("document.body.dataset.ready || document.getElementById('notice')?.textContent")
        assert page.locator('body').get_attribute('data-ready'), (page.locator('#notice').text_content(), errors)
        page.evaluate("navigator.serviceWorker.ready")
        page.wait_for_function("!!navigator.serviceWorker.controller")
        ctx.set_offline(True)
        page.reload()
        page.wait_for_function("document.body.dataset.ready || document.getElementById('notice')?.textContent")
        assert page.locator("body").get_attribute("data-ready"), (page.locator("#notice").text_content(), errors)
        page.wait_for_selector('body[data-ready="true"]',state="attached")
        yield page
        assert not errors and not api_calls, (errors,api_calls)


def pixels(page):
    url = page.locator("#graded").evaluate("c=>c.toDataURL()")
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("RGB"))


def difference(left, right):
    return np.abs(left.astype(float)-right).mean()


def download(page, selector):
    with page.expect_download(timeout=60000) as pending:
        page.locator(selector).click()
    return pending.value.suggested_filename, pending.value.path().read_bytes()


def test_pocket_routes_and_count():
    client = TestClient(app)
    assert client.get("/mobile").status_code == 200
    assert "PicTune Pocket" in client.get("/",headers={"user-agent":"Android Mobile"}).text
    assert len(client.get("/mobile/assets/nikon_cloud_pack/catalog.json").json()) == 32
    assert len(list(PACK.glob("*.NP3"))) == 32


def test_pocket_offline_edit_and_export(page):
    nav = page.locator("nav button")
    assert nav.count() == 3
    for name in ("同步","云创库","滤镜"):
        page.get_by_role("button",name=name,exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    source_photo = ROOT / "server/static/mobile/samples/street.jpg"
    page.locator("#photoFile").set_input_files(source_photo)
    page.wait_for_selector('#graded[data-filter="original"]')

    original = pixels(page)
    page.locator('[data-tab="library"]').click()
    assert page.locator("#cards article").count() == 38
    page.locator("#categories").get_by_text("胶片 LUT").click()
    assert page.locator("#cards article").count() == 6
    page.locator("#categories").get_by_text("全部").click()
    page.locator("#search").fill("AirGreen_Gunji")
    card = page.locator("#cards article")
    assert card.count() == 1 and "Takumi Gunji" in card.inner_text()
    card.get_by_role("button",name="收藏 Air Green").click()
    card.get_by_text("套用",exact=True).click()
    air = next(r["id"] for r in CATALOG if r["file"] == "AirGreen_Gunji.NP3")
    page.wait_for_selector(f'#graded[data-filter="{air}"]')
    green = pixels(page)
    stage = page.locator("#stage").bounding_box()
    page.mouse.move(stage["x"]+stage["width"]/2,stage["y"]+stage["height"]/2)
    page.mouse.down()
    assert page.locator("#before").is_visible()
    page.mouse.up()
    assert page.locator("#before").is_hidden()
    assert difference(green,original)>2
    page.locator("#split").click()
    assert page.locator("#divider").is_visible()
    page.locator("#split").click()
    page.locator('#looks [data-id="kodak-portra-400"]').click()
    page.wait_for_selector('#graded[data-filter="kodak-portra-400"]')
    portra = pixels(page)
    assert difference(portra,original)>2 and difference(portra,green)>2
    _, graded_jpg = download(page,"#save")
    with Image.open(io.BytesIO(graded_jpg)) as saved:
        assert saved.size == (960,640)
        thumb = np.asarray(saved.convert("RGB").resize((portra.shape[1],portra.shape[0])))
        assert difference(thumb,portra)<5 and difference(thumb,original)>2
    page.locator("#strength").fill("0")
    page.wait_for_function("""() => {
      const a=document.querySelector('#graded'), b=document.querySelector('#before');
      return a.toDataURL()===b.toDataURL();
    }""")
    name,data = download(page,"#save")
    with Image.open(io.BytesIO(data)) as out, Image.open(source_photo) as source:
        assert name.endswith(".jpg") and out.size == source.size
        assert difference(np.asarray(out.convert("RGB")),np.asarray(source.convert("RGB")))<3
    name,data = download(page,"#export")
    assert name=="PICCON01.NP3" and parse_nikon_pc(data).version=="0300"


def test_all_browser_recipes_and_proof(page):
    page.locator("#photoFile").set_input_files(PHOTO)
    page.wait_for_selector('#graded[data-filter="original"]')
    original = pixels(page)
    reference = [("Original",Image.fromarray(original))]
    files = ["AirGreen_Gunji","Japanesque_Arashida","24Look 24Frames","Filmic_Fabio","VINTAGEPort_Fuji"]
    images, outputs, times = {}, [], []
    for row in CATALOG:
        measured = page.evaluate("""async id=>{
          const row=filters.find(r=>r.id===id),start=performance.now();
          await select(row);
          const elapsed=performance.now()-start;
          const table=await Offline.compile(recipe(row),catalog);
          let deviation=0;
          for(let i=0;i<table.length;i++) deviation=Math.max(deviation,Math.abs(row.previewGrid[i]*255-table[i]));
          return {elapsed,finite:table.every(Number.isFinite),deviation,spec:row.spec};
        }""",row["id"])
        assert measured["spec"] == json.loads(parse_nikon_pc((PACK/row["file"]).read_bytes()).model_dump_json())
        assert measured["finite"] and measured["deviation"] < .126
        times.append(measured["elapsed"])
        result=pixels(page)
        assert result.std()>5 and difference(result,original)>1
        small = np.asarray(Image.fromarray(result).resize((96,96)))
        outputs.append(small)
        stem=Path(row["file"]).stem
        if stem in files:
            images[stem]=Image.fromarray(result)
    pairwise=[difference(a,b) for i,a in enumerate(outputs) for b in outputs[:i]]
    assert min(pairwise)>0.5
    assert max(times) < 100
    print(f"32 first selections (ms): median {np.median(times):.1f}, max {max(times):.1f}; "
          f"496 pairs: minimum RGB difference {min(pairwise):.2f}/255")
    tiles = reference + [(f,images[f]) for f in files]
    proof=Image.new("RGB",(3*300,2*365),"#151916")
    pen=ImageDraw.Draw(proof)
    for i,(title,photo) in enumerate(tiles):
        photo.thumbnail((294,326))
        x,y=i%3*300,i//3*365
        proof.paste(photo,(x+(300-photo.width)//2,y))
        pen.text((x+12,y+336),title,fill="#eef2e8")
    out=ROOT/"runs/mobile_np3_proof.jpg"
    out.parent.mkdir(exist_ok=True)
    if out.exists(): out.read_bytes()
    proof.save(out,quality=94,subsampling=0)


def test_pocket_import_and_batch(page):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.write(PACK/"AirGreen_Gunji.NP3","pack/AirGreen.NP3")
        z.write(ROOT/"retouch_pipeline/assets/film_luts/kodak-portra-400.cube","film/Local.cube")
    page.locator('[data-tab="library"]').click()
    page.locator("#recipeFiles").set_input_files({"name":"camera.zip","mimeType":"application/zip","buffer":buf.getvalue()})
    page.wait_for_function("document.querySelector('#count').textContent==='2 套'")
    page.reload()
    page.wait_for_selector('body[data-ready="true"]',state="attached")
    page.locator('[data-tab="library"]').click()
    page.locator("#categories").get_by_text("我的导入").click()
    assert page.locator("#cards article").count()==2
    page.locator('[data-tab="sync"]').click()
    page.locator("#batchFiles").set_input_files([PHOTO,ROOT/"server/static/mobile/samples/street.jpg"])
    page.wait_for_selector("#localAlbum button")
    assert page.locator("#localAlbum button").count()==2
    page.locator("#localAlbum button").first.click()
    page.wait_for_selector('#graded[data-filter="original"]')


def test_connected_pocket_album_and_usb(pocket, tmp_path, monkeypatch):
    library = PhotoLibrary(tmp_path / "photos.db")
    jpg = ROOT / "server/static/mobile/samples/street.jpg"
    library.ingest_file(jpg)
    synced = []

    class TestCamera:
        def devices(self):
            return [{"name":"Nikon Z 30","device_path":"test-camera"}]

        def import_device(self, device, *args):
            synced.append(device)

    service = Backend(library, TestCamera())
    monkeypatch.setitem(app.dependency_overrides, backend, lambda: service)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app,log_level="error",lifespan="off",ws="none"))
        thread = Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline = time.monotonic()+10
            while not server.started:
                assert time.monotonic()<deadline
                time.sleep(.05)
            browser,_ = pocket
            with browser.new_context(viewport={"width":390,"height":844}) as ctx:
                page = ctx.new_page()
                page.goto(origin+"/mobile/")
                page.wait_for_selector('body[data-ready="true"]',state="attached")
                page.locator('[data-tab="sync"]').click()
                page.locator("#computerSync summary").click()
                page.locator("#connect button").click()
                page.locator("#scan").click()
                page.locator("#browse").click()
                page.locator("#remoteAlbum button").first.click()
                page.wait_for_selector('#graded[data-filter="original"]')
                assert page.evaluate("photo.bitmap.width")==960 and synced==["test-camera"]
                page.locator('[data-tab="library"]').click()
                page.locator("#recipeFiles").set_input_files(ROOT/"retouch_pipeline/assets/film_luts/kodak-gold-200.cube")
                page.locator("#cards").get_by_text("同步到电脑",exact=True).click()
                page.wait_for_function("document.getElementById('notice').textContent==='已同步到电脑'")
                assert next((library.root/"cubes").glob("*.cube")).read_bytes()==(
                    ROOT/"retouch_pipeline/assets/film_luts/kodak-gold-200.cube").read_bytes()
        finally:
            server.should_exit=True
            thread.join(10)

