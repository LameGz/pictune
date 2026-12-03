"""Offline acceptance for Pocket USB media, Nikon EXIF frames and photo culling."""

import base64
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
import shutil
import struct
import subprocess

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from playwright.sync_api import expect
import pytest

from retouch_pipeline.exif_meta import parse_exif, read_exif
from server.app import app
from server.sync_cloud import backend
from test_mobile_pocket import pocket

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "server/static"
NATIVE = ROOT / "android_shell/native"


def tiff(order, make_ifds):
    pack = lambda fmt, *values: struct.pack(order + fmt, *values)
    data = bytearray(b"II" if order == "<" else b"MM") + bytearray(pack("HI", 42, 0))

    def ifd(tags):
        offset = len(data)
        data.extend(pack("H", len(tags)) + b"\0" * (12 * len(tags) + 4))
        for index, (tag, kind, count, value) in enumerate(sorted(tags)):
            entry = offset + 2 + index * 12
            data[entry:entry + 8] = pack("HHI", tag, kind, count)
            if len(value) > 4:
                data[entry + 8:entry + 12] = pack("I", len(data))
                data.extend(value)
            else:
                data[entry + 8:entry + 8 + len(value)] = value
        return offset

    struct.pack_into(order + "I", data, 4, make_ifds(ifd, pack))
    return bytes(data)


def z30_tiff(order="<", mechanical=True, lens=True, orientation=1):
    # Synthetic serial 1234567 and total count 1001. Lens ID 11 is encrypted at bytes 48–49.
    encrypted_lens = b"0802" + bytes.fromhex(
        "e5185eb723a234d9915c3a2b2f4670adfd60d65ffbaa6c412924325387ce289515a84e07"
        "d3b2a4a9c1ec2a7bd456e07d2df0c6afabbadc1159b422a337de986545383e5783c21479"
        "f17c1acb8f66504d5d80b6ff5bca4ce1894412f3e7ee083575c82ea733d28449"
    )
    pc = b"03000300" + b"FLAT".ljust(20, b"\0") + bytes(80)

    def nikon_directory(ifd, pack):
        tags = [(0x001D, 2, 8, b"1234567\0"), (0x0023, 7, len(pc), pc),
                (0x0098, 7, len(encrypted_lens), encrypted_lens), (0x00A7, 4, 1, pack("I", 1001))]
        if mechanical:
            tags.append((0x0037, 4, 1, pack("I", 904)))
        return ifd(tags)

    note = b"Nikon\0\x02\x10\0\0" + tiff("<", nikon_directory)

    def photo_directories(ifd, pack):
        gps = ifd([(1, 2, 2, b"N\0"), (2, 5, 3, pack("IIIIII", 31, 1, 15, 1, 0, 1))])
        tags = [(0x829A, 5, 1, pack("II", 1, 250)), (0x829D, 5, 1, pack("II", 56, 10)),
                (0x8827, 3, 1, pack("H", 640)), (0x9003, 2, 20, b"2026:12:03 11:45:32\0"),
                (0x920A, 5, 1, pack("II", 35, 1)), (0xA405, 3, 1, pack("H", 52)),
                (0x927C, 7, len(note), note)]
        if lens:
            tags.append((0xA434, 2, 13, b"StandardLens\0"))
        exif = ifd(tags)
        return ifd([(0x010F, 2, 18, b"NIKON CORPORATION\0"), (0x0110, 2, 11, b"NIKON Z 30\0"),
                    (0x0112, 3, 1, pack("H", orientation)), (0x8769, 4, 1, pack("I", exif)),
                    (0x8825, 4, 1, pack("I", gps))])

    return tiff(order, photo_directories)


def jpeg(image, metadata=b""):
    out = BytesIO()
    image.save(out, "JPEG", quality=93, **({"exif": b"Exif\0\0" + metadata} if metadata else {}))
    return out.getvalue()


def node(script, *args):
    process = subprocess.run(["node", "-e", script, *map(str, args)], cwd=ROOT, capture_output=True)
    assert process.returncode == 0, process.stderr.decode("utf-8", errors="replace")
    return json.loads(process.stdout) if process.stdout else None


@pytest.mark.parametrize("extension,order,mechanical,lens", [
    ("tiff", ">", True, True), ("jpg", "<", False, True), ("nef", "<", True, False),
])
def test_nikon_exif_parity(tmp_path, extension, order, mechanical, lens):
    binary = z30_tiff(order, mechanical, lens, orientation=6)
    image = Image.new("RGB", (960, 640), "#909090")
    if extension == "jpg":
        binary = jpeg(image, binary)
    elif extension == "nef":
        binary += jpeg(image)
    path = tmp_path / ("camera." + extension)
    path.write_bytes(binary)
    actual = read_exif(path)
    js = node("const fs=require('fs'), e=require('./server/static/exif_frame.js');"
              "console.log(JSON.stringify(e.parse(fs.readFileSync(process.argv[1]))));", path)
    assert js == actual
    expected = dict(make="NIKON CORPORATION", model="NIKON Z 30", orientation=6,
                    focalLength=35, focalLength35mm=52, fNumber=5.6, exposureTime=0.004, iso=640,
                    dateTimeOriginal="2026:12:03 11:45:32", totalShutterCount=1001,
                    pictureControl="FLAT", pictureControlVersion="0300", lensDataVersion="0802",
                    lensModel="StandardLens" if lens else "NIKKOR Z DX 16-50mm f/3.5-6.3 VR")
    if mechanical:
        expected["mechanicalShutterCount"] = 904
    assert actual == expected


@pytest.mark.parametrize("data", [b"", b"II*\0\xff\xff\xff\xff", b"\xff\xd8\xff\xe1\x00\xffExif\0\0broken"])
def test_missing_or_truncated_exif(tmp_path, data):
    image = tmp_path / "missing.jpg"
    image.write_bytes(data)
    assert parse_exif(data) == {}
    assert node("const fs=require('fs'),e=require('./server/static/exif_frame.js');"
                "console.log(JSON.stringify(e.parse(fs.readFileSync(process.argv[1]))));", image) == {}


def test_library_exif_endpoint(tmp_path, monkeypatch):
    path = tmp_path / "camera.nef"
    path.write_bytes(z30_tiff(lens=False))
    library = SimpleNamespace(root=tmp_path, asset=lambda asset_id: {"file_path": path.name})
    monkeypatch.setitem(app.dependency_overrides, backend, lambda: SimpleNamespace(library=library))
    result = TestClient(app).get("/api/v2/library/assets/camera/exif")
    assert result.status_code == 200
    assert result.json() == read_exif(path)


@pytest.mark.parametrize("style", ["classic", "blur", "polaroid", "film", "gallery"])
def test_exif_frame_geometry_and_privacy(style):
    node(r"""
        const assert = require('node:assert/strict'), e = require('./server/static/exif_frame.js');
        const style = process.argv[1];
        const meta = { model: 'NIKON Z 30', lensModel:'DX 16-50mm', focalLength:50,
          fNumber:6.3, exposureTime:1/60, iso:800, dateTimeOriginal:'2026:12:03 13:48:50',
          gpsLatitude:31.23, gpsLongitude:121.47, totalShutterCount:1001,
          mechanicalShutterCount:904, serialNumber:'1234567' };
        function record(w,h,frame) {
          const ops = [], target = { textAlign: 'start', measureText: text => ({width: text.length * 10}) };
          const gradient = { addColorStop: (...args) => ops.push(['stop', ...args]) };
          const ctx = new Proxy(target, {
            get(obj, key) {
              if (key in obj) return obj[key];
              return (...args) => {
                ops.push([key, ...args]);
                if (key.startsWith('create') && key.endsWith('Gradient')) return gradient;
              };
            },
            set(obj, key, value) {
              ops.push(['set', key, value === gradient ? 'gradient' : value]);
              obj[key] = value;
              return true;
            }
          });
          const scratch = e.paintBackground(ctx,w,h,style,frame);
          ctx.drawImage('photo',frame.x,frame.y,w,h);
          e.paint(ctx,w,h,style,frame,scratch);
          scratch.dispose();
          return ops;
        }
        for (const [w,h] of [[1800,1200],[1200,1800]]) {
          const layout = e.layout(w,h,style,meta,{date:true,filter:'Portra'});
          assert.equal(layout.width, w + 2*layout.x);
          assert.equal(layout.height, h + layout.y + layout.footer);
          assert.equal(layout.left[0], 'Nikon Z 30');
          const ops = record(w,h,layout);
          assert.deepEqual(ops.find(op => op[0] === 'drawImage'), ['drawImage','photo',layout.x,layout.y,w,h]);
          assert.deepEqual(ops, record(w,h,e.layout(w,h,style,meta,{date:true,filter:'Portra'})));
          const captions = ops.filter(op => op[0] === 'fillText').map(op => op[1]).join(' ');
          assert.match(captions, /ISO 800/);
          assert.match(captions, /Portra/i);
          assert.doesNotMatch(captions, /31\.23|121\.47|1001|904|1234567|undefined|NaN/);
          assert.equal(layout.lcd, '');
          assert.equal(e.layout(w,h,style,{}, {lcd:true}).lcd, '');
          assert.equal(e.layout(w,h,style,meta,{lcd:true}).lcd, "'26 12 03");
          const noDate = e.layout(w,h,style,meta,{date:false});
          assert.ok(!record(w,h,noDate).some(op => op[0] === 'fillText' && op[1].includes('2026.12.03')));
          assert.equal(e.layout(w,h,style,{dateTimeOriginal:'2026:02:30'},{lcd:true}).lcd, '');
          if (style === 'film') {
            assert.ok(w > h ? layout.y > layout.x : layout.x > layout.y);
            for (const side of ['top','bottom']) {
              const perfs = layout.perfs.filter(perf => perf.side === side);
              assert.ok(perfs.length >= 8);
              perfs.forEach((perf,i) => assert.ok(Math.abs(perf.x + perf.w
                + perfs[perfs.length-1-i].x - Math.max(layout.width,layout.height)) <= 1));
            }
          }
          if (style === 'blur' || style === 'gallery') assert.ok(layout.radius > 0);
          if (style === 'polaroid') assert.ok(layout.footer >= 4*layout.y);
          const empty = e.layout(w,h,style,{});
          assert.deepEqual(empty.left.concat(empty.right), []);
          const emptyOps = record(w,h,empty);
          assert.ok(!emptyOps.some(op => op[0] === 'fillText'));
          assert.ok(!emptyOps.flat().some(value => value === undefined || Number.isNaN(value)));
          assert.equal(empty.footer, style === 'polaroid' ? .27*Math.min(w,h) : empty.y);
        }
    """, style)


@pytest.mark.parametrize("style", ["none", ""])
def test_exif_frame_identity(style):
    node("""
        const assert = require('node:assert/strict'), e = require('./server/static/exif_frame.js');
        const style = process.argv[1];
        for (const [w, h] of [[1800, 1200], [1200, 1800]]) {
          const f = e.layout(w,h,style,{iso:800},{filter:'Portra'});
          assert.deepEqual([f.width,f.height,f.x,f.y,f.footer], [w,h,0,0,0]);
          const ctx = new Proxy({}, {get() { throw Error('Unexpected canvas operation'); }});
          const scratch = e.paintBackground(ctx,w,h,style,f);
          e.paint(ctx,w,h,style,f,scratch);
          scratch.dispose();
        }
    """, style)


def test_culling_pairs_bursts_and_ranks():
    node("""
        const assert = require('node:assert/strict'), c = require('./server/static/cull_engine.js');
        const day = '2026-12-03', rows = [
          ['DSC_101.NEF','11:00:00'], ['dsc_101.JPG','11:00:00'], ['DSC_102.JPG','11:00:02'],
          ['DSC_103.JPG','11:00:04'], ['DSC_104.JPG','11:00:11']
        ].map(([name,time], id) => ({name,time:day+'T'+time,date:day,id}));
        rows.push({...rows[0],date:'2026-12-02',time:'2026-12-02T11:00:00',id:5});
        const cards = c.pair(rows), by = (name) => cards.find(x => x.first.name === name);
        const pair = by('dsc_101.JPG');
        assert.equal(cards.length,5);
        assert.equal(pair.paired,true);
        assert.deepEqual(c.originals(pair,'both').map(x => x.id),[1,0]);
        assert.equal(c.originals(pair,'nef')[0].id,0);
        assert.equal(c.originals(pair,'jpg')[0].id,1);
        assert.equal(c.dateTime('2026:12:03 11:00:00.20'),'2026-12-03T11:00:00.20');
        function sample(edge, flip=false) {
          const data = new Uint8ClampedArray(64*64*4);
          for (let i=0; i<4096; i++) {
            const x = i%64;
            const value = 45 + (flip ? x : 63-x) * 2 + (edge && Math.floor(i/64)%2 ? 60 : 0);
            data.fill(value,i*4,i*4+3);
            data[i*4+3] = 255;
          }
          return c.score(data,64,64);
        }
        const sharp=sample(true), blurry=sample(false), distinct=sample(true,true);
        assert.ok(sharp.sharpness > blurry.sharpness);
        const ranked=c.rank(cards,new Map([[pair.key,sharp],[by('DSC_102.JPG').key,blurry],
          [by('DSC_103.JPG').key,distinct],[by('DSC_104.JPG').key,sharp]]));
        assert.deepEqual([ranked.get(pair.key).burstSize,ranked.get(pair.key).recommended],[2,true]);
        assert.equal(ranked.get(by('DSC_102.JPG').key).blurry,true);
        assert.equal(ranked.get(by('DSC_103.JPG').key).burstSize,1);
        assert.equal(ranked.get(by('DSC_104.JPG').key).burstSize,1);
    """)


@pytest.fixture(scope="module")
def usb_java(tmp_path_factory):
    bin_dir = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else None
    compiler = str(bin_dir / "javac") if bin_dir else shutil.which("javac")
    if not compiler:
        cache = Path(os.environ.get("TEMP", ".")) / "pictune-pocket-toolchain/corretto"
        compiler = next(iter(cache.glob("*/bin/javac.exe")), None)
    if not compiler:
        pytest.skip("JDK 17 unavailable")
    java = str(Path(compiler).with_name("java" + Path(compiler).suffix))
    if not Path(java).is_absolute():
        java = str(bin_dir / "java") if bin_dir else shutil.which("java")
    out = tmp_path_factory.mktemp("usb_ptp_jvm")
    subprocess.run([str(compiler), "-encoding", "UTF-8", "-d", str(out), str(NATIVE / "PtpUsbMedia.java"),
                    str(ROOT / "tests/fixtures/PtpUsbMediaHarness.java")], check=True)
    return java, out


@pytest.mark.parametrize("scenario", ["datasets", "stream"])
def test_usb_media_protocol(usb_java, scenario):
    java, classes = usb_java
    subprocess.run([java, "-Xmx256m", "-cp", str(classes), "com.pictune.studio.PtpUsbMediaHarness", scenario], check=True)


def test_usb_has_no_live_view_opcode_and_download_is_native():
    source = "\n".join((NATIVE / name).read_text(encoding="utf-8").lower()
                       for name in ("NikonPtpUsb.java", "PtpUsbMedia.java", "Z30Slots.java"))
    assert f"0x{37070:04x}" not in source
    assert "fileoutputstream(partial)" in source and "partial.renameto(completed)" in source
    assert "uri.fromfile(completed)" in source and 'notifylisteners("downloadprogress"' in source


def thumb_images():
    image = Image.new("RGB", (576, 384), "#4d5256")
    draw = ImageDraw.Draw(image)
    for x in range(0, 576, 16):
        color = 200 - x // 5
        draw.rectangle((x, 0, x + 15, 384), fill=(color, color, color))
    for y in range(12, 384, 48):
        draw.line((0, y, 576, y), fill="#f4f4f4", width=6)
    return image, image.filter(ImageFilter.GaussianBlur(13))


def test_combo_a_usb_offline_390x844(pocket):
    browser, url = pocket
    sharp, blurred = thumb_images()
    preview = sharp.resize((1152, 768))
    raw = z30_tiff(lens=False) + jpeg(preview)
    files = {41: jpeg(preview, z30_tiff()), 42: raw, 43: jpeg(blurred, z30_tiff())}

    def encoded(binary):
        return base64.b64encode(binary).decode("ascii")

    mock = {
        "assets": {key: encoded(value) for key, value in files.items()},
        "thumbs": {41: encoded(jpeg(sharp)), 42: encoded(jpeg(sharp)), 43: encoded(jpeg(blurred))},
        "photos": [
            dict(handle=41, filename="DSC_0041.JPG", captureDate="2026-12-03T11:45:32"),
            dict(handle=42, filename="DSC_0041.NEF", captureDate="2026-12-03T11:45:32"),
            dict(handle=43, filename="DSC_0042.JPG", captureDate="2026-12-03T11:45:34"),
        ],
    }
    with browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True) as context:
        page = context.new_page()
        errors, api = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: api.append(request.url) if "/api/" in request.url else None)
        page.add_init_script("const mock = " + json.dumps(mock) + ";\n" + """
          if (sessionStorage.getItem('combo-usb')) {
            const objects = new Map();
            const callbacks = {};
            const check = window.usbTest = { released: [], downloaded: [], saved: [], allowed: false };
            const bytes = value => Uint8Array.from(atob(value), c => c.charCodeAt(0));
            const camera = {
              getStatus: async () => ({devices:[{permission:check.allowed}]}),
              requestPermission: async () => ({granted:check.allowed=true}),
              connectCamera: async () => ({sessionOpen:true}),
              disconnect: async () => ({sessionOpen:false}),
              addListener: async (name, fn) => { callbacks[name]=fn; return {}; },
              listPhotos: async () => ({photos:mock.photos,hasMore:false}),
              getThumb: async ({handle}) => ({dataUrl:'data:image/jpeg;base64,'+mock.thumbs[handle]}),
              downloadPhoto: async ({handle}) => {
                const uri='file:///cache/z30_usb/'+handle;
                const asset=bytes(mock.assets[handle]), mime=handle===42?'image/x-nikon-nef':'image/jpeg';
                check.downloaded.push(handle);
                objects.set(uri,URL.createObjectURL(new Blob([asset],{type:mime})));
                for (const received of [0,Math.floor(asset.length/2),asset.length]) {
                  callbacks.downloadProgress({received,total:asset.length,filename:mock.photos.find(p=>p.handle===handle).filename});
                }
                return {uri,mime};
              },
              releasePhoto: async ({uri}) => {
                check.released.push(uri);
                URL.revokeObjectURL(objects.get(uri));
                objects.delete(uri);
              },
            };
            window.Capacitor = { isNativePlatform: () => true, convertFileSrc: uri => objects.get(uri),
              Plugins: { NikonPtpUsb: camera, PhotoExport: { save: async (args) => { check.saved.push(args); } } } };
          }
        """)
        page.goto(url)
        page.wait_for_selector('body[data-ready="true"]', state="attached")
        page.evaluate("navigator.serviceWorker.ready")
        page.wait_for_function("!!navigator.serviceWorker.controller")
        page.evaluate("sessionStorage.setItem('combo-usb','1')")
        context.set_offline(True)
        page.reload()
        page.wait_for_selector('body[data-ready="true"]', state="attached")
        page.locator('[data-tab="sync"]').click()
        page.locator("#usbConnect").click()
        expect(page.locator("#usbDate")).to_contain_text("2026-12-03")
        page.locator("#usbDate").select_option("2026-12-03")
        album = page.locator("#usbAlbum")
        expect(album.locator(".cull-card")).to_have_count(2)
        expect(album.get_by_text("JPG+NEF")).to_have_count(1)
        cull = page.locator("#usbCull")
        cull.get_by_role("button", name="一键全选推荐").click()
        expect(album.get_by_text("最清晰", exact=True)).to_have_count(1)
        expect(album.get_by_label("选择 DSC_0041.JPG")).to_be_checked()
        expect(album.get_by_label("选择 DSC_0042.JPG")).not_to_be_checked()
        album.get_by_label("星标 DSC_0041.JPG").check()
        cull.get_by_role("button", name="已星标").click()
        expect(album.locator(".cull-card:visible")).to_have_count(1)
        assert page.evaluate("JSON.parse(localStorage.getItem('pocket-photo-stars')).length") == 1
        cull.get_by_role("combobox").select_option("both")
        cull.get_by_role("button", name="保存所选原片 · 2").click()
        expect(cull.get_by_role("status")).to_have_text("已保存 2 个原片")
        assert page.evaluate("usbTest.saved.map(x => [x.name, !!x.uri, !!x.data])") == [
            ["DSC_0041.JPG", True, False], ["DSC_0041.NEF", True, False]]
        cull.get_by_role("combobox").select_option("nef")
        album.get_by_role("button", name="DSC_0041.JPG").click()
        expect(page.locator("#photoTitle")).to_contain_text("DSC_0041.NEF · NEF 内嵌预览")
        assert page.evaluate("[photo.bitmap.width, photo.bitmap.height]") == [1152, 768]
        assert page.evaluate("usbTest.downloaded") == [41, 42, 42]
        assert page.evaluate("usbTest.released.length") == 3
        page.locator('[data-tab="out"]').click()
        page.get_by_text("快门数 / EXIF 信息").click()
        expect(page.locator("#exifDetails")).to_contain_text("总拍摄次数1001")
        expect(page.locator("#exifDetails")).to_contain_text("机械快门次数904")
        expect(page.locator("#exifDetails")).to_contain_text("FLAT · 0300")
        expect(page.locator("#exifDetails")).to_contain_text("NIKKOR Z DX 16-50mm")
        page.locator('[data-tab="filter"]').click()
        page.locator('#toolbar [data-tool="frame"]').click()
        page.locator('#frameCards [data-frame="classic"]').click()
        page.locator("#frameDate").check()
        dimensions = set()
        for index, style in enumerate(("classic", "blur", "polaroid", "film"), start=3):
            page.locator(f'#frameCards [data-frame="{style}"]').click()
            expect(page.locator("#framePreview")).to_be_visible()
            page.wait_for_function("""style => {
              const c=document.querySelector('#framePreview'), p=document.querySelector('#graded');
              const f=ExifFrame.layout(p.width,p.height,style,photo.meta,{date:true});
              return c.width===f.width && c.height===f.height;
            }""", arg=style)
            dimensions.add(tuple(page.locator("#framePreview").evaluate("c => [c.width,c.height]")))
            page.locator("#save").click()
            page.wait_for_function("n => usbTest.saved.length === n", arg=index)
            payload = page.evaluate("usbTest.saved.at(-1).data")
            expected = page.evaluate("""style => {
              const f=ExifFrame.layout(1152,768,style,photo.meta,{date:true});return [f.width,f.height];
            }""", style)
            with Image.open(BytesIO(base64.b64decode(payload))) as output:
                assert output.format == "JPEG" and output.size == tuple(expected)
                assert not output.getexif()
        assert len(dimensions) == 4
        page.locator('#frameCards [data-frame="none"]').click()
        expect(page.locator("#framePreview")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth === 390 && innerHeight === 844")
        assert not errors and not api
