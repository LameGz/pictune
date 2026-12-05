"""Offline distribution and browser acceptance. Real Chromium, SQLite and HTTP servers."""
import base64
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
from threading import Thread
import time
import zipfile

from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient
from fastapi.middleware.cors import CORSMiddleware
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
import pytest
import uvicorn

from retouch_pipeline.camera_sync import WindowsShellCameraSync
from retouch_pipeline.color import CubeLUT
from retouch_pipeline.library import PhotoLibrary
from retouch_pipeline.nikon_np3 import NikonRecipeSpec, _encode, parse_nikon_pc
from server.app import app
from server.sync_cloud import Backend

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "tests/fixtures/grace_hopper.jpg"
PC = ROOT / "retouch_pipeline/assets/nikon_recipes/kodak-portra-400.NP3"


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    # A subdirectory exercises Pages-style URLs, including SW scope and offline navigation.
    base = tmp_path_factory.mktemp("pages")
    dest = base / "pictune"
    subprocess.run([sys.executable, str(ROOT/"scripts/build_offline_web.py"), "--output", str(dest)], check=True)
    return dest


def test_manifests_and_static_routes(bundle):
    client = TestClient(app)
    catalog = client.get("/static/offline_manifest.json").json()
    manifest = client.get("/static/manifest.json").json()
    assert manifest["start_url"] == "./" and manifest["display"] == "standalone"
    assert len(catalog["film_luts"]) == 8
    assert len(catalog["nikon_recipes"]) == 6
    html = (bundle/"index.html").read_text(encoding="utf-8")
    assert len(re.findall(r'\bid="([^"]+)"', html)) == len(set(re.findall(r'\bid="([^"]+)"', html)))
    references = re.findall(r'(?:src|href)="([^"]+)"', html)
    references += re.findall(r'url\(["\']?([^"\')]+)', (bundle/"studio.css").read_text(encoding="utf-8"))
    references += ["sw.js", *catalog["credits"], *catalog["samples"].values()]
    references += [r["path"] for k in ("film_luts", "nikon_recipes") for r in catalog[k]]
    references += [r["path"] for r in catalog["styles"].values()] + [i["src"] for i in manifest["icons"]]
    for path in references:
        assert not path.startswith(("/", "http:", "https:"))
        local = bundle/path
        assert local.resolve().is_relative_to(bundle) and local.is_file(), path
        res = client.get("/static/"+path.removeprefix("./"))
        assert res.status_code == 200 and res.content == local.read_bytes()
    for r in catalog["film_luts"]:
        asset = bundle / r["path"]
        if asset.suffix == ".gz":
            assert CubeLUT.from_plut(asset.read_bytes()).table.shape == (33, 33, 33, 3)
        else:
            assert "LUT_3D_SIZE 33" in asset.read_text(encoding="utf-8")
    for r in catalog["nikon_recipes"]:
        assert parse_nikon_pc((bundle/r["path"]).read_bytes()).name
    for n in (192,512):
        assert Image.open(bundle/f"icon-{n}.png").size == (n,n)


@pytest.fixture(scope="module")
def addresses(bundle, tmp_path_factory):
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=bundle.parent))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    root = tmp_path_factory.mktemp("camera-library")
    previous = getattr(app.state, "sync_cloud", None)
    app.state.sync_cloud = Backend(PhotoLibrary(root/"photos.db"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    remote_app = CORSMiddleware(app, allow_origins=[f"http://127.0.0.1:{httpd.server_port}"],
                                allow_methods=["GET","POST","PATCH"], allow_headers=["Content-Type"])
    server = uvicorn.Server(uvicorn.Config(remote_app, log_level="error", lifespan="off", ws="none", timeout_graceful_shutdown=2))
    host_thread = Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
    host_thread.start()
    try:
        deadline = time.monotonic()+15
        while not server.started:
            assert time.monotonic()<deadline, "FastAPI failed to start"
            time.sleep(.05)
        yield {"offline":f"http://127.0.0.1:{httpd.server_port}/pictune/", "online":f"http://127.0.0.1:{port}/"}
    finally:
        server.should_exit = True
        host_thread.join(10)
        sock.close()
        httpd.shutdown()
        httpd.server_close()
        thread.join()
        if previous is None:
            del app.state.sync_cloud
        else:
            app.state.sync_cloud = previous


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        channel = "msedge" if sys.platform=="win32" else None
        browser = pw.chromium.launch(channel=channel)
        yield browser
        browser.close()


def tab(page, name):
    page.locator(f'#tabs [data-tab="{name}"]').click()
    page.wait_for_function("name => document.body.dataset.tab === name", arg=name)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def pixels(page):
    data = page.locator("#offlineCanvas").evaluate("c => c.toDataURL().split(',')[1]")
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB"), dtype=float)


def downloaded(page, control):
    with page.expect_download(timeout=60000) as result:
        control.click()
    return result.value.suggested_filename, result.value.path().read_bytes()


@pytest.mark.parametrize("mode", ["offline","online"])
@pytest.mark.parametrize("size", [(390,844),(1280,800)], ids=["phone","desktop"])
def test_browser_workbench(browser, addresses, mode, size):
    context = browser.new_context(viewport=dict(zip(("width","height"), size)), has_touch=size[0]<768)
    errors = []
    page = context.new_page()
    page.set_default_timeout(30000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type=="error" else None)
    try:
        page.goto(addresses[mode], wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]', state="attached")
        assert page.locator("body").get_attribute("data-connected") == str(mode=="online").lower()
        for name in ("sync","nikon","studio","library"):
            tab(page,name)
        if size[0]<768:
            assert page.locator("#tabs").evaluate("el=>getComputedStyle(el).position")== "fixed"
        if mode=="online":
            page.locator('[data-demo="landscape"]').click()
            page.wait_for_selector("#editor", timeout=60000)
        else:
            page.evaluate("navigator.serviceWorker.ready")
            page.wait_for_function("!!navigator.serviceWorker.controller")
            context.set_offline(True)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector('body[data-ready="true"]', state="attached")
            page.locator("#file").set_input_files(PHOTO)
            page.wait_for_selector("#offlineCanvas")
            baseline = pixels(page)
            page.locator("#styles button[data-id=portra_portrait]").click()
            page.wait_for_function("state.recipe.preset_id==='portra_portrait'")
            film = pixels(page)
            assert np.abs(film-baseline).mean()>1
        tab(page,"nikon")
        cards = page.locator("#recipeCards article")
        page.wait_for_function("document.querySelectorAll('#recipeCards article').length>=6")
        if mode=="offline":
            page.locator("#pcFiles").set_input_files(PC)
            imported = cards.filter(has_text="本机导入")
            imported.wait_for()
            _, raw = downloaded(page, imported.get_by_text("下载原件"))
            assert raw == PC.read_bytes()
            imported.get_by_text("立即套用",exact=False).click()
        else:
            cards.first.get_by_text("立即套用",exact=False).click()
        page.wait_for_selector("#nikonBadge")
        assert page.locator("#nikonBadge").inner_text().strip()
        if mode=="offline":
            nikon = pixels(page)
            assert np.abs(film-nikon).mean()>1
            slider = page.get_by_role("slider",name="整体明暗")
            slider.fill("32")
            page.wait_for_function("state.recipe.brightness===32")
            final = pixels(page)
            assert np.abs(final-nikon).mean()>2
            name, jpg = downloaded(page,page.locator("#saveJpg"))
            assert name.endswith(".jpg") and Image.open(io.BytesIO(jpg)).size == Image.open(PHOTO).size
            decoded = np.asarray(Image.open(io.BytesIO(jpg)).convert("RGB"),dtype=float)
            assert np.abs(decoded-final).mean()<5
        name, raw = downloaded(page,page.locator("#exportPC"))
        spec = parse_nikon_pc(raw)
        assert name=="PICCON01.NP3" and spec.version=="0300" and len(spec.curve_raw)==257
        if mode=="offline":
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#recent button")
            page.locator("#recent button").first.click()
            page.wait_for_selector("#nikonBadge")
            assert page.get_by_role("slider",name="整体明暗").input_value()=="32"
            assert np.abs(pixels(page)-final).max()==0
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
    except Exception:
        print("Browser state:", page.url, errors, page.locator("#notice").text_content(),
              page.evaluate("""({tab:document.body.dataset.tab, mode:document.body.dataset.connected,
                session:typeof state === 'undefined' ? null : state?.session_id, ready:document.body.dataset.ready})"""))
        raise
    finally:
        context.close()


def test_browser_codec_and_zip(browser, addresses):
    page=browser.new_page()
    try:
        page.goto(addresses["offline"],wait_until="domcontentloaded")
        page.wait_for_function("typeof NikonPC !== 'undefined'")
        for version in ("0100","0300","0310"):
            source=NikonRecipeSpec(name="Codec",version=version,base=32 if version=="0310" else 1,
                clarity=1.5,hue=-2,curve_points=[(0,12),(104,118),(255,245)],blender={"blue":(9,12,-17)},
                grading={"midtone":(271,18,3)},balance=-10)
            raw=_encode(source,version,source.name)
            spec=page.evaluate("b=>NikonPC.parse(Uint8Array.from(b))",list(raw))
            assert spec==json.loads(parse_nikon_pc(raw).model_dump_json())
            if version=="0300":
                encoded=page.evaluate("s=>Array.from(NikonPC.encode0300(s))",spec)
                assert bytes(encoded)==raw
        with io.BytesIO() as stream:
            with zipfile.ZipFile(stream,"w") as archive:
                for method in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
                    archive.writestr(f"folder/{method}.NP3",raw,compress_type=method)
            entries=page.evaluate("""async b=>(await NikonPC.unpack(new File([Uint8Array.from(b)],'recipes.zip')))
                .map(e=>Array.from(e.data))""",list(stream.getvalue()))
        assert [bytes(e) for e in entries]==[raw,raw]
    finally:
        page.close()

def test_offline_editing_tools_and_proxy_budget(browser, addresses):
    page = browser.new_page(viewport={"width":390,"height":844})
    try:
        page.goto(addresses["offline"],wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]',state="attached")
        page.locator("#file").set_input_files(PHOTO)
        page.wait_for_selector("#offlineCanvas")
        baseline = pixels(page)
        page.locator("#referenceCard summary").click()
        page.locator("#referenceFile").set_input_files(ROOT/"server/static/previews/landscape.jpg")
        page.wait_for_function("Boolean(state.recipe.reference)")
        assert np.abs(pixels(page)-baseline).mean()>2
        page.locator("#undo").click()
        page.wait_for_function("!state.recipe.reference")
        assert np.abs(pixels(page)-baseline).max()==0
        page.locator("#redo").click()
        page.wait_for_function("Boolean(state.recipe.reference)")
        page.locator("#prompt").fill("暖一点，淡一点")
        page.locator("#instruction button").click()
        page.wait_for_function("state.recipe.warmth===18 && state.recipe.strength===62")
        timings=page.evaluate("""async () => {
          const c=Offline.canvas(1280,853),context=c.getContext("2d",{willReadFrequently:true});
          context.drawImage(localPhoto.bmp,0,0,c.width,c.height);
          const input=context.getImageData(0,0,c.width,c.height),source=Offline.stats(input);
          const cases={Portra:{...Offline.defaults,preset_id:"portra_portrait"},
            Nikon:{...Offline.defaults,nikon:NikonPC.parse(await (await fetch(catalog.nikon_recipes[0].path)).arrayBuffer())},
            reference:{...state.recipe}};
          const results={};
          for(const [name,recipe] of Object.entries(cases)){
            const ms=[];
            for(let i=0;i<6;i++){
              recipe.brightness=i;
              const start=performance.now(),table=await Offline.compile(recipe,catalog,source);
              context.putImageData(Offline.render(input,table,Offline.sharp(recipe)),0,0);
              if(i)ms.push(Math.round(performance.now()-start));
            }
            results[name]=ms;
          }
          return results;
        }""")
        print("1280x853 compile + render + canvas (ms):",timings)
        for values in timings.values():
            assert np.median(values)<250
    finally:
        page.close()

def test_custom_host_and_persistent_library(browser, addresses):
    page = browser.new_page()
    try:
        page.goto(addresses["offline"], wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]', state="attached")
        tab(page, "sync")
        page.locator("#hostUrl").fill(addresses["online"])
        page.locator("#hostForm button").click()
        page.wait_for_selector('body[data-connected="true"]', state="attached")
        tab(page,"library")
        page.locator("#file").set_input_files(PHOTO)
        page.wait_for_selector("#editor")
        page.get_by_role("slider",name="整体明暗").fill("20")
        page.wait_for_function("state.recipe.brightness===20")
        tab(page,"library")
        page.locator("#assets article").filter(has_text=PHOTO.name).get_by_text("☆ 收藏").click()
        page.locator("#favFilter").click()
        page.locator("#assets").get_by_role("button",name=PHOTO.name).click()
        page.wait_for_selector("#editor")
        assert page.get_by_role("slider",name="整体明暗").input_value()=="20"
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"][data-connected="true"]', state="attached")
        tab(page,"sync")
        page.locator("#hostUrl").fill("")
        page.locator("#hostForm button").click()
        page.wait_for_selector('body[data-connected="false"]', state="attached")
    finally:
        page.close()

def test_usb_capture_date_choices():
    class Camera:
        def files(self, device_path):
            assert device_path == "Z30"
            for day in (1,2,2,None):
                yield "photo", SimpleNamespace(taken=datetime(2026,10,day) if day else None)
    assert WindowsShellCameraSync(adapter=Camera()).capture_dates("Z30")==["2026-10-02","2026-10-01"]
