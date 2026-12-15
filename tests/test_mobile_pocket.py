"""Exercise the actual Pocket UI, bundled camera files and exported image data."""
import base64
import io
import json
import socket
import sys
import time
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from retouch_pipeline import darkroom
from retouch_pipeline.color import CubeLUT
from retouch_pipeline.library import PhotoLibrary
from retouch_pipeline.nikon_np3 import (
    _encode,
    bundled_gr_recipes,
    np3_to_recipe_patch,
    parse_nikon_pc,
)
from retouch_pipeline.presets import film_table
from retouch_pipeline.recipe import RecipeV2
from scripts.build_mobile_app import build
from server.app import app
from server.sync_cloud import Backend, backend

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "retouch_pipeline/assets/nikon_cloud_pack"
CATALOG = json.loads((PACK / "catalog.json").read_text(encoding="utf-8"))
FILM_PACK = ROOT / "retouch_pipeline/assets/film_pack"
FILMS = json.loads((FILM_PACK / "catalog.json").read_text(encoding="utf-8"))
PHOTO = ROOT / "tests/fixtures/grace_hopper.jpg"
STREET = ROOT / "server/static/mobile/samples/street.jpg"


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


@pytest.mark.parametrize("row", FILMS, ids=[row["id"] for row in FILMS])
def test_film_pack_render(row):
    lut = CubeLUT.from_plut((FILM_PACK / row["file"]).read_bytes())
    assert lut.table.shape == (33, 33, 33, 3)
    assert np.isfinite(lut.table).all() and 0 <= lut.table.min() < lut.table.max() <= 1
    chroma = np.ptp(lut.table, axis=-1).max()
    if row["monochrome"]:
        assert chroma == 0
    else:
        assert chroma > .1
    with Image.open(STREET) as im:
        source = np.asarray(im.convert("RGB").resize((192, 128)), dtype=np.float32) / 255
    result = lut.apply(source)
    assert np.abs(result - source).mean() * 255 > 1
    if row["monochrome"]:
        assert np.ptp(result, axis=-1).max() < 1e-7
    if not (FILM_PACK.parent / "film_luts" / (row["id"] + ".cube")).exists():
        assert np.array_equal(film_table(row["id"]).table, lut.table)


def test_gr_backend_retains_upstream_bytes(tmp_path):
    library = PhotoLibrary(tmp_path / "library.db", tmp_path / "photos")
    originals = list(bundled_gr_recipes())
    assert len(originals) == 3
    recipes = {row["id"]: row for row in library.recipes()}
    for row, raw in originals:
        spec = parse_nikon_pc(raw)
        assert len(raw) == 392 and spec.version == "0310" and spec.flexible
        assert _encode(spec, spec.version, spec.name) == raw
        assert library.pc_bytes(row["id"]) == raw
        assert recipes[row["id"]]["parsed_json"] == json.loads(spec.model_dump_json())


@pytest.fixture(scope="module")
def pocket(tmp_path_factory):
    root = tmp_path_factory.mktemp("pocket")
    assert build(root / "pocket") < 4_000_000
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    # Edge opens parallel connections for the UI and offline precache. The
    # default five pending connections can reject initial requests on Windows.
    class PocketServer(ThreadingHTTPServer):
        request_queue_size = 64

    with PocketServer(("127.0.0.1",0),partial(Quiet,directory=root)) as httpd:
        worker = Thread(target=httpd.serve_forever,daemon=True)
        worker.start()
        try:
            with (
                sync_playwright() as pw,
                pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None) as browser,
            ):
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
    assert nav.all_inner_texts() == ["修图", "同步", "导出"]
    assert page.locator("header #openComposer, header [data-tab=library]").count() == 0
    assert page.locator("#editActions strong").all_inner_texts() == ["选照片", "拼图", "排版", "云创库"]
    for name in ("同步","修图","云创库","导出","修图"):
        page.get_by_role("button",name=name,exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    source_photo = ROOT / "server/static/mobile/samples/street.jpg"
    page.locator("#photoFile").set_input_files(source_photo)
    page.wait_for_selector('#graded[data-filter="original"]')
    page.wait_for_function("document.querySelectorAll('#looks .thumb[data-ready]').length >= 6", timeout=3000)
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")

    original = pixels(page)
    page.locator('[data-tab="library"]').click()
    assert page.locator("#cards article").count() == 65
    page.locator("#categories").get_by_text("富士胶片").click()
    assert page.locator("#cards article").count() == 7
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
    page.locator("#z30Open").click()
    page.locator("#z30Advanced > summary").click()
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


def test_all_65_offline_filters_and_z30_exports(page):
    gr = {row["id"]: raw for row, raw in bundled_gr_recipes()}
    assert page.evaluate("new Set(filters.map(row => row.id)).size") == 65
    assert page.locator("#looks button").count() == 66
    page.locator('[data-tab="library"]').click()
    for label, count in (("富士胶片", 7), ("柯达胶片", 8), ("电影 CineStill", 3),
                         ("理光 GR", 3), ("黑白胶片", 13), ("尼康云创", 32), ("我的导入", 0)):
        page.locator("#categories").get_by_role("button", name=label, exact=True).click()
        assert page.locator("#cards article").count() == count
    page.locator('[data-tab="filter"]').click()
    page.locator("#photoFile").set_input_files(STREET)
    page.wait_for_selector('#graded[data-filter="original"]')
    page.locator("#pills").get_by_role("button", name="富士胶片", exact=True).click()
    assert page.locator("#looks button").count() == 8
    page.locator("#pills").get_by_role("button", name="全部", exact=True).click()
    original = pixels(page)
    proof_ids = ["fuji-industrial-100", "fuji-pro-400h", "kodak-portra-800",
                 "gr-hdf-positive-film", "ilford-hp5-400-v2"]
    shots, times, changes = {}, [], []
    film_rows = {row["id"]: row for row in FILMS}
    ids = page.evaluate("filters.map(row => row.id)")
    # The separate edit test exercises Edge's real download path. Capture the
    # generated file here so browser download scanning does not run 70 times.
    page.evaluate("""() => {
      window.saveBlob = (blob, name) => new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(reader.error);
        reader.onload = () => {
          window.pocketExport = [name, reader.result.split(',')[1]];
          resolve();
        };
        reader.readAsDataURL(blob);
      });
    }""")

    def export(selector):
        result = page.locator(selector).evaluate("""async button => {
          window.pocketExport = null;
          await button.onclick();
          return window.pocketExport;
        }""")
        assert result is not None, (selector, page.locator("#notice").text_content())
        return result[0], base64.b64decode(result[1])

    for key in ids:
        selector = f'#looks [data-id="{key}"]'
        # Time the in-page selection and canvas update without Playwright's scroll/click delay.
        elapsed = page.locator(selector).evaluate("""async button => {
          const start = performance.now();
          await button.onclick();
          return performance.now() - start;
        }""")
        assert page.locator("#graded").get_attribute("data-filter") == key
        times.append(elapsed)
        graded = pixels(page)
        changes.append(difference(graded, original))
        if key in gr:
            parsed = page.evaluate("key => filters.find(r => r.id === key).spec", key)
            assert parsed == json.loads(parse_nikon_pc(gr[key]).model_dump_json())
        monochrome = film_rows.get(key, {}).get("monochrome", False)
        if monochrome:
            assert np.ptp(graded, axis=-1).max() == 0
        name, data = export("#export")
        spec = parse_nikon_pc(data)
        assert name == "PICCON01.NP3" and spec.version == "0300"
        if key in film_rows:
            assert len(spec.curve_raw) == 257
            if monochrome:
                assert spec.base == 0x0D
        if key in proof_ids:
            _, jpg = export("#save")
            with Image.open(io.BytesIO(jpg)) as im:
                assert im.size == (960, 640)
                shots[key] = im.convert("RGB")
    assert min(changes) > 1

    decode_ms = page.evaluate("""async () => {
      const durations = [];
      for (const row of catalog.film_luts) {
        const bytes = await (await fetch(row.path)).arrayBuffer();
        const start = performance.now();
        const decoded = await Offline.parsePLUT(new Blob([bytes]).stream());
        durations.push(performance.now() - start);
        const expected = filters.find(f => f.id === row.id).cube.table;
        if (!decoded.table.every((v, i) => v === expected[i]))
          throw Error(row.id);
      }
      return durations;
    }""")
    print(f"65 Pocket previews (ms): median {np.median(times):.2f}, max {max(times):.2f}; "
          f"30 PLUT decodes (ms): median {np.median(decode_ms):.2f}, max {max(decode_ms):.2f}; "
          f"minimum image change {min(changes):.2f}/255")

    font_path = Path("C:/Windows/Fonts/msyh.ttc")
    localized = font_path.is_file()
    with Image.open(STREET) as im:
        tiles = [("原图 / Original" if localized else "Original", im.convert("RGB"))]
    titles = {key: row["name" if localized else "name_en"] for key, row in film_rows.items()}
    titles["gr-hdf-positive-film"] = "理光 GR 正片" if localized else "GR Positive Film"
    titles["ilford-hp5-400-v2"] += " · 黑白" if localized else " · B&W"
    tiles.extend((titles[key], shots[key]) for key in proof_ids)
    proof = Image.new("RGB", (1296, 656), "#151916")
    pen = ImageDraw.Draw(proof)
    font = ImageFont.truetype(str(font_path), 18) if localized else ImageFont.load_default()
    for i, (title, tile) in enumerate(tiles):
        x, y = 12 + (i % 3) * 432, 12 + (i // 3) * 328
        tile.thumbnail((408, 272), Image.Resampling.LANCZOS)
        proof.paste(tile, (x, y))
        pen.text((x, y + 281), title, font=font, fill="#eef2e8")
    out = ROOT / "runs/film_65_proof.jpg"
    out.parent.mkdir(exist_ok=True)
    if out.exists():
        out.read_bytes()
    proof.save(out, quality=94, subsampling=0)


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



def test_darkroom_frames_offline(page):
    for width in (320, 390):
        page.set_viewport_size({"width": width, "height": 844})
        for tab in ("sync", "out", "filter", "library", "filter"):
            page.locator(f'[data-tab="{tab}"]').click()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.locator('[data-sample="street"]').click()
    page.wait_for_selector("#graded[data-filter]")
    assert page.evaluate("typeof window.__render") == "undefined"
    page.locator('[data-tool="frame"]').click()
    page.wait_for_function("window.QF_PRESETS?.length === 91")
    assert page.locator("#frameGroups button").all_inner_texts() == [
        "留白白框", "参数水印", "光影模糊", "胶片复古", "票根邮票", "杂志拼贴", "艺术质感", "署名头像"]
    seen = []
    for group in page.locator("#frameGroups button").all():
        group.click()
        seen.extend(page.locator("#frameCards button").evaluate_all("bs => bs.map(b=>b.dataset.frame)"))
    assert len(set(seen)) == len(seen) == 95
    assert not page.locator("#frameCards canvas").count()
    page.locator("#frameSearch").fill("浮影白框")
    page.locator("#frameCards button").click()
    page.locator("#frameStar").click()
    page.locator("#frameTune").click()
    assert not page.locator("#frameStrip").is_checked()
    assert page.locator("#frameBlur").is_hidden()
    assert page.locator("#frameEq").is_hidden()
    page.locator("#frameTune").click()
    page.locator('[data-group="收藏"]').click()
    assert page.locator("#frameCards button").all_inner_texts() == ["浮影白框"]
    page.locator('[data-group="全部"]').click()
    for style in ["classic", "film", "blur", "polaroid", "qf-参数横条", "qf-背景模糊-经典"]:
        page.locator(f'[data-frame="{style}"]').click()
    page.locator('[data-group="最近"]').click()
    assert page.locator("#frameCards button").count() == 5
    page.locator("#frameTune").click()
    assert page.locator("#frameBlur").is_visible()
    page.locator("#frameBlur").fill("78")
    assert page.evaluate("""() => JSON.parse(localStorage.getItem("pocket-frame-options"))["qf-背景模糊-经典"]""") == {"blur": 78}
    assert page.locator("#frameLcd").is_hidden()
    for width in (320, 390):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth && stage.offsetHeight >= innerHeight/2")
    page.evaluate("""() => {
      window.calls = 0;
      const render = window.__render;
      window.__render = (a,b) => { if (a.displayMax > 700) calls++; return render(a,b); };
    }""")
    name, data = download(page, "#save")
    assert name.endswith("-EXIF.jpg") and page.evaluate("calls") == 1
    with Image.open(io.BytesIO(data)) as img:
        assert img.width >= 960 and img.height >= 640
    page.reload()
    page.wait_for_selector("body[data-ready]")
    page.locator('[data-sample="street"]').click()
    page.locator('[data-tool="frame"]').click()
    page.wait_for_function("Frames.items.length === 95")
    page.wait_for_function("frameState.style === 'qf-背景模糊-经典' && frameState.blur === 78")
    page.locator('[data-group="收藏"]').click()
    assert page.locator("#frameCards button").all_inner_texts() == ["浮影白框"]


def test_frame_exif_reset_and_all_renderers(page):
    exif = Image.Exif()
    exif[0x0110] = "TEST Z30"
    exif[0x8769] = {0x920A: 35, 0xA405: 53}
    buf = io.BytesIO()
    Image.new("RGB", (600, 400), "#368b91").save(buf, "JPEG", exif=exif)
    page.locator("#photoFile").set_input_files({"name":"camera.jpg", "mimeType":"image/jpeg", "buffer":buf.getvalue()})
    page.wait_for_selector("#graded[data-filter]")
    page.locator('[data-tool="frame"]').click()
    page.wait_for_function("Frames.items.length === 95")
    assert page.locator('[data-frame="qf-参数横条"]').count() == 1
    assert page.evaluate("Frames.find(document.querySelector('[data-frame^=qf-]').dataset.frame).group") == 1
    page.locator('[data-frame="classic"]').click()
    page.locator("#frameTune").click()
    page.locator("#frameEq").check()
    assert page.evaluate("printMeta().focalLength") == 53
    page.locator('[data-frame-exif=model]').fill("Manual")
    page.locator('[data-frame-exif=focalLength]').fill("70")
    assert page.evaluate("printMeta().focalLength") == 106
    page.locator("#photoFile").set_input_files(ROOT / "server/static/mobile/samples/street.jpg")
    page.wait_for_function("photo.name === 'street.jpg'")
    assert page.locator("#frameEq").is_hidden()
    assert page.evaluate("!printMeta().model && !printMeta().focalLength")
    assert page.evaluate("""() => {
      const c = document.createElement('canvas');
      return Frames.items.filter(r=>r.preset).every(({id,preset})=>{
        Frames.render($('graded'), c, preset, {}, Frames.defaults(id));
        return c.width && c.height && c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v);
      });
    }""")
