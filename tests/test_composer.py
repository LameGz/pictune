"""Photo layout acceptance in the two real distributions, including offline reloads."""

import base64
import io
import json
import sys
import wave
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import sync_playwright

from scripts.build_offline_web import build
from scripts.gear_pack import INDEX, PACK, bundled_catalog
from server.app import app

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "server/static/mobile/samples"
CATALOG = json.loads(INDEX.read_bytes())


def test_catalog_and_distribution():
    cameras = CATALOG["cameras"]
    assert len({c["id"] for c in cameras}) == 95
    assert sum("screen" in c for c in cameras) == 81
    assert len(CATALOG["fonts"]) == 9
    assert len({s["name"] for s in CATALOG["stocks"]}) == 25
    end = 0
    for a in cameras + CATALOG["fonts"]:
        assert a["offset"] == end
        end += a["size"]
    assert end == CATALOG["size"]
    client = TestClient(app)
    for prefix in ["/mobile/", "/static/"]:
        for file in INDEX.parent.iterdir():
            response = client.get(prefix + "composer/" + file.name)
            assert response.status_code == 200
            if file.name == "catalog.json":
                assert response.json()["sha256"] == CATALOG["sha256"]
            else:
                assert response.content == file.read_bytes()
    if PACK.exists():
        assert json.loads(bundled_catalog())["bundled"]
        pack = PACK.read_bytes()
        for camera in cameras:
            data = pack[camera["offset"] : camera["offset"] + camera["size"]]
            with Image.open(io.BytesIO(data)) as im:
                im.load()
                assert im.format == "WEBP" and im.width > 100


def test_pocket_compact_recipes_preserve_all_originals(tmp_path):
    from scripts.build_mobile_app import build as build_pocket

    assert build_pocket(tmp_path) < 4_000_000
    recipes = json.loads((tmp_path / "cloud.json").read_bytes())
    assert len(recipes) == 35
    for recipe in recipes:
        folder = "nikon_cloud_pack" if recipe["category"] == "cloud" else "nikon_gr_pack"
        raw = ROOT / "retouch_pipeline/assets" / folder / recipe["file"]
        assert base64.b64decode(recipe["data"]) == raw.read_bytes()
        assert not (tmp_path / "assets" / folder / raw.name).exists()
    films = json.loads((tmp_path / "films.json").read_bytes())
    assets = ROOT / "retouch_pipeline/assets"
    original = json.loads((assets / "film_pack/catalog.json").read_bytes())
    for old, new in zip(original, films, strict=True):
        assert {k: new[k] for k in old} == old
    for folder in ["nikon_cloud_pack", "nikon_gr_pack"]:
        assert (tmp_path / "assets" / folder / "catalog.json").read_bytes() == (
            assets / folder / "catalog.json"
        ).read_bytes()


def test_host_png_preserves_dimensions_and_pixels():
    client = TestClient(app)
    res = client.post("/api/v2/session", data={"demo_type": "landscape"})
    assert res.status_code == 200
    session = res.json()
    path = f"/api/v2/session/{session['session_id']}/export"
    result = client.post(path + "?format=png")
    assert result.status_code == 200 and result.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(result.content)) as im:
        assert im.format == "PNG" and list(im.size) == session["size"]
        assert im.mode == "RGB" and np.std(np.asarray(im)) > 20


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    path = tmp_path_factory.mktemp("layout")
    build(path / "app", with_gear=PACK.exists())
    build(path / "lite")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=path)) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with (
                sync_playwright() as pw,
                pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None) as browser,
            ):
                yield browser, f"http://127.0.0.1:{server.server_port}/app/"
        finally:
            server.shutdown()
            worker.join()


@pytest.fixture
def page(site, request):
    mobile = getattr(request, "param", True)
    browser, url = site
    size = {"width": 390, "height": 844} if mobile else {"width": 1380, "height": 940}
    with browser.new_context(viewport=size, has_touch=mobile) as context:
        page = context.new_page()
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(url + ("mobile/" if mobile else ""))
        page.evaluate("navigator.serviceWorker.ready")
        page.wait_for_function("!!navigator.serviceWorker.controller")
        context.set_offline(True)
        page.reload()
        page.wait_for_load_state("networkidle")
        yield page
        assert not errors


def button(page, name):
    return page.locator(f'[data-do="{name}"]').first


def mode(page, key):
    page.locator(f'[data-do="mode"][value="{key}"]').click()
    page.locator(f'#preview[data-mode="{key}"]').wait_for()


def wait_paint(page, selector):
    before = page.locator("#preview").get_attribute("data-version")
    page.locator(selector).click()
    page.locator(f'#preview:not([data-version="{before}"])').wait_for()


def enter(page, files=None):
    page.locator("#openComposer").click()
    page.locator("#desk:not(.busy) #controls > :first-child").wait_for()
    if files:
        page.locator("#files").set_input_files(files)
    page.locator("#preview[data-version]").wait_for()


def test_pocket_editor_handoff_and_exif(page):
    img = Image.new("RGB", (560, 320), "#809adf")
    exif = Image.Exif()
    exif[272] = "TEST Z30"
    exif[36867] = "2026:08:15 12:05:03"
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    page.locator("#photoFile").set_input_files(
        {"name": "camera.jpg", "mimeType": "image/jpeg", "buffer": buf.getvalue()}
    )
    page.locator("#graded[data-filter]").wait_for()
    page.locator('[data-tool="adjust"]').click()
    page.locator("#brightness").fill("55")
    enter(page)
    assert page.locator('[data-exif="model"]').input_value() == "TEST Z30"
    page.locator('[data-exif="model"]').fill("X <script>")
    button(page, "restoreExif").click()
    assert page.locator('[data-exif="model"]').input_value() == "TEST Z30"
    page.locator('[data-exif="signature"]').fill("Studio")
    for key in ["mist", "ivory", "rose", "slate"]:
        wait_paint(page, f'[data-bind="mark.mount"][value="{key}"]')
        assert page.locator('[data-exif="signature"]').input_value() == "Studio"
        assert page.locator('[data-exif="model"]').input_value() == "TEST Z30"
    wait_paint(page, '[data-bind="mark.layout"][value="split"]')
    wait_paint(page, '[data-bind="mark.layout"][value="film"]')
    assert page.locator('[data-bind="film.stock"] option').count() == 25
    for key in ["half", "xpan", "120", "135"]:
        wait_paint(page, f'[data-bind="film.format"][value="{key}"]')
    page.locator('[data-bind="date.enabled"]').check()
    page.locator('[data-bind="date.data"]').check()
    page.locator('[data-bind="date.style"][value=led]').click()
    button(page, "save").click()
    page.locator('[data-bind="out.width"]').select_option("1440")
    with page.expect_download() as download:
        button(page, "export").click()
    with Image.open(download.value.path()) as result:
        assert result.width == 1440 and result.getpixel((720, result.height // 2))[0] > 130
    button(page, "close").click()
    assert page.locator("#brightness").input_value() == "55"
    enter(page)
    assert page.locator("#strip button").count() == 1
    assert page.locator("#panel").is_hidden()
    button(page, "save").click()
    assert page.locator('[data-bind="out.width"]').input_value() == "1440"


@pytest.mark.parametrize("page", [True, False], indirect=True)
def test_composer_templates_and_shortcuts(page):
    enter(page, [SAMPLES / "street.jpg", SAMPLES / "portrait.jpg", SAMPLES / "landscape.jpg"])
    mode(page, "collage")
    buttons = page.locator('[data-bind="grid.template"]')
    assert buttons.count() == 18
    page.wait_for_function("""() => [...document.querySelector('#composer').shadowRoot
        .querySelectorAll('canvas.sample')].every(c=>c.width!==300 && c.width>0)""")
    assert buttons.evaluate_all("""els=>new Set(els.slice(0,6)
        .map(el=>el.querySelector('canvas').toDataURL())).size""") == 6
    for key in buttons.evaluate_all("buttons=>buttons.map(b=>b.value)"):
        wait_paint(page, f'[data-bind="grid.template"][value="{key}"]')
        assert page.locator("#preview").evaluate("c=>c.width>0 && c.height>0")
    page.locator('[data-bind="grid.template"][value="grid4"]').click()
    page.locator('[data-bind="grid.gap"]').fill("2")
    page.locator('[data-bind="grid.template"][value="pairH"]').click()
    assert page.locator('[data-bind="grid.gap"]').input_value() == "2"
    page.locator('[data-bind="grid.before"]').fill("第一张")
    button(page, "resetGrid").click()
    assert page.locator('[data-bind="grid.gap"]').input_value() == "0.5"
    page.keyboard.press("Delete")
    assert page.locator("#strip button").count() == 2
    page.keyboard.press("Control+z")
    assert page.locator("#strip button").count() == 3
    page.keyboard.press("ArrowRight")
    assert page.locator('#strip [aria-pressed="true"]').get_attribute("data-index") == "1"
    button(page, "prev").click()
    assert page.locator("#strip button").first.get_attribute("aria-label") == "portrait.jpg"
    assert page.locator("#desk").evaluate("e=>e.scrollWidth===e.clientWidth")
    assert not page.locator("#toast").text_content()


def test_editorial_photos_title_and_export(page):
    enter(page, [SAMPLES / "landscape.jpg", SAMPLES / "street.jpg", SAMPLES / "portrait.jpg"])
    mode(page, "collage")
    assert page.locator('[data-bind="grid.template"][aria-pressed=true]').get_attribute("value") == "journal"
    page.locator('[data-bind="grid.title"]').fill("冬日旅行")
    wait_paint(page, '[data-bind="grid.template"][value="arch"]')
    assert page.locator('[data-bind="grid.title"]').input_value() == "冬日旅行"
    before = page.locator("#preview").evaluate("c=>c.toDataURL()")
    wait_paint(page, '[data-bind="grid.heading"]')
    assert page.locator("#preview").evaluate("c=>c.toDataURL()") != before
    button(page, "save").click()
    page.locator('[data-bind="out.width"]').select_option("1440")
    with page.expect_download() as result:
        button(page, "export").click()
    with Image.open(result.value.path()) as img:
        assert img.size == (1440, 1800)
        # The top left of the arch is cut away to reveal the terracotta stock.
        assert np.max(np.abs(np.array(img.getpixel((90, 90))) - [164, 56, 35])) < 4
        assert np.std(np.asarray(img)[400:1300, 100:800]) > 20


def spread_sources():
    # Channel R identifies the source, G and B increase across its surface.
    files = []
    for i in range(16):
        w, h = [(180, 360), (640, 320), (400, 400), (540, 320)][i % 4]
        a = np.empty((h, w, 3), np.uint8)
        a[:, :, 0] = i * 14 + 20
        a[:, :, 1] = np.linspace(22, 230, w)
        a[:, :, 2] = np.linspace(22, 230, h)[:, None]
        buf = io.BytesIO()
        Image.fromarray(a).save(buf, "PNG")
        files.append({"name": f"strip-{i:02}.png", "mimeType": "image/png", "buffer": buf.getvalue()})
    return files


@pytest.mark.parametrize("frame", ["clean", "instant", "album", "negative"])
def test_swipe_sixteen_photos_nine_exports(page, frame):
    enter(page, spread_sources())
    mode(page, "collage")
    assert page.locator('[data-bind="spread.mode"][value=swipe]').get_attribute("aria-pressed") == "true"
    assert page.locator("#strip button.used").count() == 16
    assert page.locator('[data-bind="spread.pages"]').input_value() == "9"
    assert page.locator('[data-bind="spread.cut"]').input_value() == "50"
    if frame != "clean":
        wait_paint(page, f'[data-bind="spread.frame"][value="{frame}"]')
    assert page.locator('[data-bind="spread.frame"][aria-pressed=true]').get_attribute("value") == frame
    button(page, "swipe").click()
    assert page.locator("#reader canvas").count() == 9
    button(page, "pageNext").click()
    page.locator("#readerNav strong").filter(has_text="02 / 09").wait_for()
    page.locator('#panel [data-do="back"]').first.click()
    downloads = []
    page.on("download", downloads.append)
    button(page, "save").click()
    page.locator('[data-bind="out.width"]').select_option("1440")
    assert "共 9 张" in page.locator("#sizeInfo").text_content()
    button(page, "export").click()
    page.locator("#progress").wait_for(state="hidden", timeout=60000)
    assert "已导出 9 / 9" in page.locator("#toast").text_content()
    page.wait_for_timeout(300)
    assert len(downloads) == 9
    seen = set()
    previous = None
    for i, d in enumerate(sorted(downloads, key=lambda d: d.suggested_filename)):
        assert d.suggested_filename.endswith(f"-swipe-{i + 1:02}.jpg")
        with Image.open(d.path()) as img:
            assert img.size == (1440, 1440)
            a = np.asarray(img).astype(np.int16)
        # The outside quarters of each page cover its two different columns.
        rows = [200, 540, 900, 1240]
        for x in [350, 1090]:
            seen.update(np.rint((a[rows, x, 0] - 20) / 14).astype(int))
        if previous is not None:
            # Test all 8 seams, including the 3→4 and 6→7 overview row wraps.
            assert np.max(np.abs(previous[rows, -1] - a[rows, 0])) < 8
            assert np.max(np.abs(a[rows, 0, 1] - 126)) < 6
            assert (previous[rows, 1040, 1] < a[rows, 380, 1]).all()
        previous = a
    assert seen == set(range(16))


@pytest.mark.parametrize("page", [True, False], indirect=True)
def test_swipe_edit_and_restore(page):
    enter(page, spread_sources())
    mode(page, "collage")
    assert page.locator("#desk").evaluate("el=>el.scrollWidth===el.clientWidth")
    button(page, "swapSpread").click()
    page.locator("#preview").click(
        position={"x": 16, "y": page.locator("#preview").bounding_box()["height"] - 20}
    )
    assert page.locator("#strip button").first.get_attribute("aria-label") != "strip-00.png"
    button(page, "swapSpread").click()
    page.locator("#strip button").first.click()
    assert page.locator("#strip button").first.get_attribute("aria-label") == "strip-00.png"
    page.locator('[data-bind="spread.pages"]').select_option("6")
    page.locator('[data-bind="spread.aspect"]').select_option("4:5")
    page.locator('[data-bind="spread.cut"]').fill("35")
    page.locator('[data-bind="photo.zoom"]').fill("150")
    wait_paint(page, '[data-bind="spread.style"][value=double]')
    wait_paint(page, '[data-bind="spread.style"][value=wide]')
    wait_paint(page, '[data-bind="spread.style"][value=half]')
    button(page, "swipe").click()
    assert page.locator("#reader canvas").count() == 6
    assert page.locator("#reader canvas").first.evaluate("c=>[c.width,c.height]") == [720, 900]
    assert page.locator("#reader").evaluate("r=>Math.abs(r.scrollWidth-6*r.clientWidth)<5")
    page.locator('#panel [data-do="back"]').first.click()
    wait_paint(page, '[data-bind="spread.mode"][value=regular]')
    assert page.locator("#strip button.used").count() == 9
    wait_paint(page, '[data-bind="spread.mode"][value=swipe]')
    assert page.locator("#strip button.used").count() == 16
    button(page, "next").click()
    assert page.locator("#strip button").first.get_attribute("aria-label") == "strip-01.png"
    button(page, "prefs").click()
    page.locator('[data-bind="prefs.remember"]').check()
    page.locator('#panel [data-do="back"]').first.click()
    button(page, "close").click()
    page.wait_for_timeout(400)
    page.reload()
    enter(page)
    assert page.locator('[data-bind="spread.pages"]').input_value() == "6"
    assert page.locator('[data-bind="spread.cut"]').input_value() == "35"
    assert page.locator('[data-bind="photo.zoom"]').input_value() == "150"
    button(page, "resetSpread").click()
    assert page.locator('[data-bind="spread.pages"]').input_value() == "9"
    assert page.locator('[data-bind="photo.zoom"]').input_value() == "100"


def test_independent_slices_preserve_order_and_seam(page):
    stripe = np.zeros((240, 480, 3), np.uint8)
    stripe[:, :, 0] = np.linspace(0, 255, 480).astype(np.uint8)
    stripe[:, :, 1] = 118
    buf = io.BytesIO()
    Image.fromarray(stripe).save(buf, "PNG")
    enter(page, {"name": "strip.png", "mimeType": "image/png", "buffer": buf.getvalue()})
    mode(page, "collage")
    wait_paint(page, '[data-bind="grid.template"][value="slice3"]')
    downloads = []
    page.on("download", downloads.append)
    button(page, "save").click()
    page.locator('[data-bind="out.width"]').select_option("1440")
    button(page, "export").click()
    page.locator("#progress").wait_for(state="hidden")
    page.wait_for_timeout(300)
    assert len(downloads) == 3
    result = []
    for i, d in enumerate(downloads):
        assert d.suggested_filename.endswith(f"-0{i + 1}.jpg")
        with Image.open(d.path()) as im:
            assert im.size == (1440, 2160)
            result.append(np.asarray(im)[1080, :, 0].astype(int))
    assert result[0][0] < 3 and result[-1][-1] > 250
    assert np.max(np.abs(np.diff(np.concatenate(result)))) < 6


def test_lightweight_pack_validation_and_restore(site):
    browser, url = site
    with browser.new_context() as context:
        page = context.new_page()
        page.goto(url.removesuffix("app/") + "lite/mobile/")
        page.evaluate("navigator.serviceWorker.ready")
        page.wait_for_function("!!navigator.serviceWorker.controller")
        context.set_offline(True)
        enter(page, [SAMPLES / "portrait.jpg"])
        button(page, "prefs").click()
        button(page, "loadPack").wait_for()
        page.locator("#pack").set_input_files(
            {
                "name": "bad.ptgear",
                "mimeType": "application/octet-stream",
                "buffer": b"not a pack",
            }
        )
        page.locator("#toast").filter(has_text="素材包不完整").wait_for()
        if PACK.exists():
            button(page, "prefs").click()
            page.locator("#pack").set_input_files(PACK)
            page.locator("#toast").filter(has_text="95 款机身").wait_for()
            page.reload()
            enter(page, [SAMPLES / "portrait.jpg"])
            mode(page, "camera")
            assert page.locator("#cameras button").count() == 95


@pytest.mark.skipif(not PACK.exists(), reason="needs the locally installed GearLab assets")
def test_full_camera_pack_offline(page):
    enter(page, [SAMPLES / "portrait.jpg"])
    mode(page, "camera")
    assert page.locator("#cameras button").count() == 95
    for key in ["paper", "noir", "glass", "sand"]:
        wait_paint(page, f'[data-bind="body.studio"][value="{key}"]')
        assert page.locator('[data-bind="body.studio"][aria-pressed=true]').get_attribute("value") == key
    page.locator("#cameraSearch").fill("尼康z30")
    wait_paint(page, '[data-id="nikon-z30"]')
    button(page, "favorite").click()
    page.locator('[data-bind="ui.type"][value="fav"]').click()
    assert page.locator("#cameras button").count() == 1
    page.locator("#cameraSearch").fill("")
    page.locator('[data-bind="ui.type"][value="film"]').click()
    assert page.locator("#cameras button").count() == 14
    wait_paint(page, '[data-id="leica-m6-film"]')
    page.locator('[data-bind="body.rotation"]').select_option("-90")
    page.locator('[data-bind="body.swap"]').check()
    mode(page, "watermark")
    for font in ["Lora", "JetBrainsMono", "Montserrat"]:
        page.locator('[data-bind="mark.font"]').select_option(font)
        page.wait_for_function(
            "f=>Array.from(document.fonts).some(v=>v.family===f && v.status==='loaded')", arg=font
        )


def test_audio_only_companion_does_not_render_a_blank_tile(page):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as sound:
        sound.setparams((1, 2, 8000, 0, "NONE", ""))
        sound.writeframes(bytes(1600))
    enter(
        page,
        [
            {"name": "a.jpg", "mimeType": "image/jpeg", "buffer": (SAMPLES / "street.jpg").read_bytes()},
            {"name": "a.mp4", "mimeType": "audio/wav", "buffer": audio.getvalue()},
        ],
    )
    mode(page, "collage")
    button(page, "play").click()
    page.locator("#progress").wait_for(state="hidden", timeout=20000)
    assert "实况视频解码失败" in page.locator("#toast").text_content()


def test_motion_export_round_trip(page):
    supported = page.evaluate("MediaRecorder.isTypeSupported('video/mp4;codecs=avc1.420028')")
    if not supported:
        pytest.skip("Browser has no H.264 encoder")
    page.locator("#openComposer").click()
    page.locator("#desk:not(.busy) #controls > :first-child").wait_for()
    page.evaluate("""async () => {
        const cv=document.createElement('canvas');
        cv.width=320; cv.height=240;
        const ctx=cv.getContext('2d');
        const stream=cv.captureStream(25);
        const rec=new MediaRecorder(stream,{mimeType:'video/mp4;codecs=avc1.420028'});
        const chunks=[];
        const ended=new Promise(res=>rec.onstop=res);
        rec.ondataavailable=e=>chunks.push(e.data);
        rec.start();
        for (let i=0;i<24;i++) {
          ctx.fillStyle=i<12?'#ff0000':'#0000ff';
          ctx.fillRect(0,0,320,240);
          await new Promise(r=>setTimeout(r,40));
        }
        rec.stop();
        await ended;
        stream.getTracks().forEach(t=>t.stop());
        const cover=await new Promise(res=>cv.toBlob(res,'image/jpeg'));
        const files=new DataTransfer();
        files.items.add(new File([cover],'a.jpg',{type:'image/jpeg'}));
        files.items.add(new File(chunks,'a.mov',{type:'video/mp4'}));
        files.items.add(new File([cover],'b.jpg',{type:'image/jpeg'}));
        const input=document.getElementById('composer').shadowRoot.getElementById('files');
        input.files=files.files;
        input.dispatchEvent(new Event('change'));
    }""")
    page.locator("#preview[data-version]").wait_for()
    mode(page, "collage")
    button(page, "play").click()
    page.locator("#progress").wait_for(state="hidden")
    button(page, "save").click()
    assert page.locator('[data-bind="out.motion"]').is_checked()
    assert not page.locator('[data-bind="out.audio"]').is_checked()
    with page.expect_download(timeout=30000) as pending:
        button(page, "export").click()
        page.locator("#progress").wait_for(state="hidden", timeout=20000)
        assert "已导出 1 / 1" in page.locator("#toast").text_content()
    path = pending.value.path()
    assert pending.value.suggested_filename.startswith("MVIMG_")
    content = path.read_bytes()
    assert b'Camera:MotionPhoto="1"' in content[:2048]
    assert content.index(b"ftyp") > content.index(b"\xff\xd9")
    assert b"moov" in content and b"mdat" in content and b"avcC" in content
    page.locator("#files").set_input_files({"name": "reopen.jpg", "mimeType": "image/jpeg", "buffer": content})
    page.locator("#strip button").nth(2).wait_for()
    assert page.locator("#strip i").count() == 2
    wait_paint(page, '[data-bind="grid.template"][value=slice4]')
    button(page, "play").click()
    page.locator("#progress").wait_for(state="hidden", timeout=18000)
    assert "失败" not in page.locator("#toast").text_content()


def test_tiff_draft_and_per_photo_styles(page):
    files = []
    for codec in ("raw", "tiff_lzw", "tiff_adobe_deflate", "packbits"):
        data = io.BytesIO()
        exif = Image.Exif()
        exif[272] = "TIFF Z30"
        im = Image.new("RGB", (260, 176), "#388451")
        im.save(data, "TIFF", compression=codec, exif=exif)
        files.append({"name": codec + ".tiff", "mimeType": "image/tiff", "buffer": data.getvalue()})
    enter(page, files)
    assert page.locator("#strip button").count() == 4
    assert page.locator('[data-exif="model"]').input_value() == "TIFF Z30"
    button(page, "prefs").click()
    page.locator('[data-bind="prefs.sync"]').uncheck()
    page.locator('[data-bind="prefs.remember"]').check()
    page.locator('#panel [data-do="back"]').first.click()
    wait_paint(page, '[data-bind="mark.layout"][value="film"]')
    page.locator("#strip button").nth(1).click()
    assert page.locator('[data-bind="mark.layout"][value="center"]').get_attribute("aria-pressed") == "true"
    page.locator('[data-exif="signature"]').fill("Photo Lab")
    page.locator("#strip button").first.click()
    assert page.locator('[data-bind="mark.layout"][value="film"]').get_attribute("aria-pressed") == "true"
    button(page, "close").click()
    page.wait_for_timeout(400)
    page.reload()
    enter(page)
    assert page.locator("#strip button").count() == 4
    assert page.locator('[data-exif="signature"]').input_value() == "Photo Lab"
    assert page.locator('[data-bind="mark.layout"][value="film"]').get_attribute("aria-pressed") == "true"


def test_pan_reorder_and_interrupt(page):
    enter(page, [SAMPLES / "landscape.jpg", SAMPLES / "portrait.jpg", SAMPLES / "street.jpg"])
    mode(page, "collage")
    canvas = page.locator("#preview")

    def snapshot():
        return canvas.evaluate("c=>c.toDataURL('image/jpeg',.5)")

    first = snapshot()
    box = canvas.bounding_box()
    x, y = box["x"] + box["width"] / 4, box["y"] + box["height"] / 4
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 50, y, steps=4)
    page.mouse.up()
    page.wait_for_timeout(200)
    assert snapshot() != first
    button(page, "resetCrop").click()
    page.wait_for_timeout(200)
    assert snapshot() == first
    a, b = [page.locator("#strip button").nth(i) for i in (0, 1)]
    a.drag_to(b)
    assert a.get_attribute("aria-label") == "portrait.jpg"
    mode(page, "watermark")
    button(page, "save").click()
    page.locator('[data-bind="out.scope"][value="all"]').click()
    page.locator('[data-bind="out.width"]').select_option("4096")
    downloads = []
    page.on("download", downloads.append)
    button(page, "export").click()
    button(page, "cancel").click()
    page.locator("#progress").wait_for(state="hidden")
    assert "已中断" in page.locator("#toast").text_content()
    assert len(downloads) < 3
