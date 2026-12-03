"""Payload, fitting and mock-camera acceptance for the Z30 export workflow."""
import base64
import io
import json
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import pytest
import uvicorn

from retouch_pipeline.nikon_ptpip import NikonPtpIpClient
from retouch_pipeline.z30_curve import (PACK, _delta_e2000, decode_payload, decode_slot, encode_payload,
                                        extract_embedded_jpeg, fit_lut_to_z30_curve, fit_photo_to_z30_curve,
                                        preset_pack)
from server.app import app
from test_nikon_ptpip import camera

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "server/static/z30_curve.js"
STREET = ROOT / "server/static/mobile/samples/street.jpg"
LUT = [round(32767 * (i / 255) ** .85) for i in range(256)]


def b64(data):
    return base64.b64encode(data).decode("ascii")


def photo_bytes(width, height):
    data = np.broadcast_to(np.linspace(15, 222, width, dtype=np.uint8), (height, width))
    with io.BytesIO() as output:
        Image.fromarray(data).save(output, format="JPEG")
        return output.getvalue()


def parameter_slot():
    data = bytearray(36)
    data[:2] = b"\x01\0"
    data[2:9] = b"Classic"
    struct.pack_into("6b", data, 0x1b, 8, -2, 3, 4, 0, -12)
    return bytes(data)


def test_payload_codecs_and_slot_layout():
    params = {"quick_sharp": -2, "sharp": 9, "mid_sharp": 5, "clarity": -5,
              "contrast": -3, "brightness": 2, "saturation": 3}
    payload = encode_payload("Café 相机 📷", LUT, params)
    assert len(payload) == 614 and payload[:2] == b"\2\0"
    assert payload[2:22] == b"Cafe ?? ?".ljust(20, b"\0")
    assert struct.unpack_from("7b", payload, 0x18) == (-2, 36, 20, -20, 0, 0, 12)
    assert payload[0x23:0x2d] == bytes.fromhex("01 49 30 00 ff 00 ff 01 0f 05")
    assert payload[0x37:0x66] == bytes(47)
    decoded = decode_payload(payload)
    assert decoded["lut"] == LUT and decoded["monotone"]
    assert encode_payload(decoded["name"], decoded["lut"], decoded["params"], decoded["control_points"]) == payload
    assert decode_slot(b"")["state"] == decode_slot(bytes(36))["state"] == "empty"
    assert decode_slot(b"\x00\x01" + bytes(34))["state"] == "unknown"
    fields = decode_slot(parameter_slot())
    assert fields["name"] == "Classic" and fields["status"] == 1 and fields["length"] == 36
    assert fields["raw_params"] == [8, -2, 3, 4, 0, -12]
    assert fields["params"]["saturation"] == -3
    with pytest.raises(ValueError):
        encode_payload("Invalid", LUT[::-1])


def test_all_vendored_presets_round_trip():
    pack = preset_pack()
    rows = pack["presets"]
    assert len(rows) == pack["count"] == len({p["id"] for p in rows}) == 121
    for row in rows:
        raw = base64.b64decode(row["payload"], validate=True)
        fields = decode_payload(raw)
        assert fields["name"] == row["cam"]
        assert fields["monotone"] and fields["family"] == 5
        assert encode_payload(fields["name"], fields["lut"], fields["params"], fields["control_points"]) == raw


def test_lut_modes_and_ciede2000():
    assert _delta_e2000(np.array([[50, 2.6772, -79.7751]]), np.array([[50, 0, -82.7485]]))[0] == pytest.approx(2.0425, abs=.0001)
    fit = fit_lut_to_z30_curve(lambda rgb: rgb)
    assert fit["metrics"]["deltaE2000"]["p95"] < .003
    assert fit["tone"]["black"] == 0 and fit["tone"]["white"] == 1
    def hue_and_tone(rgb):
        return np.stack((rgb[..., 0] ** .75, rgb[..., 2] ** .75, rgb[..., 1] ** .75), axis=-1)
    automatic = fit_lut_to_z30_curve(hue_and_tone)
    assert automatic["score"] == min(automatic["candidates"].values())
    for mode in ("neutral", "channels", "hybrid"):
        result = fit_lut_to_z30_curve(hue_and_tone, mode)
        assert result["mode"] == mode and result["lut"] == sorted(result["lut"])
        assert result["metrics"]["deltaE2000"]["p95"] > 10
        assert result["metrics"]["rgb"]["mean"] > 1
        assert result["metrics"]["samples"] == 729


def test_nef_largest_valid_jpeg_and_photo_fit():
    large = photo_bytes(640, 360)
    small = photo_bytes(64, 40)
    nef = b"II*\0RAW\xff\xd8\xff\x00noise\xff\xd9" + small + b"Nikon data" + large + large[:-2]
    assert extract_embedded_jpeg(nef) == large
    assert extract_embedded_jpeg(large[:-2]) is None
    assert extract_embedded_jpeg(b"\xff\xd8\xff\xe1\x00\x02\xff\xd9") is None
    fitted = fit_photo_to_z30_curve(nef)
    assert fitted["lut"] == fit_photo_to_z30_curve(large)["lut"]
    assert fitted["tone"]["white"] < .92 and fitted["tone"]["black"] > .03
    assert fitted["lut"] == sorted(fitted["lut"])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node 用于验证字节一致性")
def test_python_and_browser_payload_parity():
    params = {"quick_sharp": -1.5, "sharp": 4.125, "mid_sharp": -2.125, "clarity": 2,
              "saturation": -.75, "brightness": 1}
    points = [[12, 2], [60, 72], [134, 148], [241, 255]]
    jpeg = photo_bytes(80, 60)
    fixture = dict(name="  Àe\u0301 尼康 🎞️ PicTune long ", lut=LUT, params=params, points=points,
                   slot=b64(parameter_slot()), raw=b64(b"raw" + jpeg))
    source = """
const z = require(process.argv[1]), t = JSON.parse(require("fs").readFileSync(0, "utf8"));
const payload = z.encodePayload(t.name, t.lut, t.params, t.points);
console.log(JSON.stringify({
  payload: z.base64(payload), slot: z.decodeSlot(z.fromBase64(t.slot)),
  jpeg: z.base64(z.extractEmbeddedJpegFromRaw(z.fromBase64(t.raw))),
}));
"""
    result = subprocess.run(["node", "-e", source, str(JS)], input=json.dumps(fixture), text=True,
                            capture_output=True, check=True)
    out = json.loads(result.stdout)
    assert out["payload"] == b64(encode_payload(fixture["name"], LUT, params, points))
    assert out["slot"] == decode_slot(parameter_slot())
    assert out["jpeg"] == b64(jpeg)


def test_rest_presets_and_both_fit_sources():
    import pillow_heif

    client = TestClient(app)
    assert client.get("/api/z30/presets").json()["count"] == 121
    cloud = json.loads((PACK.parent / "nikon_cloud_pack/catalog.json").read_bytes())[0]["id"]
    for key in ("kodak-portra-400", cloud):
        result = client.post("/api/z30/fit-filter", data={"filter_id": key, "name": "Client"})
        assert result.status_code == 200, result.text
        decoded = decode_payload(base64.b64decode(result.json()["payloadBase64"]))
        assert decoded["name"] == "Client" and decoded["monotone"]
    result = client.post("/api/z30/fit-photo", files={"image": ("sample.nef", b"wrapped" + photo_bytes(90, 60))})
    assert result.status_code == 200, result.text
    assert decode_payload(base64.b64decode(result.json()["payloadBase64"]))["monotone"]
    with Image.open(io.BytesIO(photo_bytes(90, 60))) as jpg, io.BytesIO() as file:
        pillow_heif.from_pillow(jpg.convert("RGB")).save(file)
        response = client.post("/api/z30/fit-photo", files={"image": ("sample.heic", file.getvalue())})
        assert response.status_code == 200, response.text
        assert decode_payload(base64.b64decode(response.json()["payloadBase64"]))["monotone"]
    assert client.post("/api/z30/fit-filter", data={"filter_id": "../not-a-filter"}).status_code == 422


def test_ptpip_guard_backup_restore_and_readback(camera, tmp_path):
    payload = encode_payload("New curve", LUT)
    original = encode_payload("Old curve", LUT)
    camera.slots[0xc9] = parameter_slot()
    camera.slots[0xd1] = original
    client = NikonPtpIpClient(backup_dir=tmp_path)
    client.connect(camera.host, camera.port)
    try:
        rows = client.read_picture_control_slots()["slots"]
        assert [r["state"] for r in rows] == ["params"] + ["empty"] * 7 + ["curve"]
        guard = client.write_picture_control_slot(9, payload)
        assert not guard["ok"] and guard["slotOccupied"]["name"] == "Old curve"
        assert not list(tmp_path.iterdir()) and all(op != 0x90CD for op, _ in camera.ops)
        assert client.write_picture_control_slot(9, payload, True, expected=b"stale")["slotOccupied"]
        assert not list(tmp_path.iterdir())
        written = client.write_picture_control_slot(9, payload, True, expected=original)
        assert written["verified"] and camera.slots[0xd1] == payload
        assert (tmp_path / written["backupFile"]).read_bytes() == original
        assert [op for op, _ in camera.ops[-3:]] == [0x90CC, 0x90CD, 0x90CC]
        restored = client.restore_picture_control_backup(9, written["backupFile"], True, payload)
        assert restored["verified"] and camera.slots[0xd1] == original
        first = client.write_picture_control_slot(1, payload, True)
        with pytest.raises(ValueError, match="36 字节"):
            client.restore_picture_control_backup(1, first["backupFile"], True)
        count = sum(op == 0x90CD for op, _ in camera.ops)
        camera.corrupt_slot_readback = True
        with pytest.raises(RuntimeError, match="读回不一致"):
            client.write_picture_control_slot(9, payload, True)
        assert sum(op == 0x90CD for op, _ in camera.ops) == count + 1
        assert len(client.list_picture_control_backups()["backups"]) == 4
        with pytest.raises(ValueError, match="614"):
            client.write_picture_control_slot(9, parameter_slot(), True)
        camera.disabled.add(0x90CC)
        assert {s["state"] for s in client.read_picture_control_slots()["slots"]} == {"error"}
        with pytest.raises(RuntimeError, match="90CC"):
            client.write_picture_control_slot(9, payload, True)
        forbidden = 0x90CE
        assert all(op != forbidden for op, _ in camera.ops)
        paths = [ROOT / "retouch_pipeline/nikon_ptpip.py", *ROOT.glob("android_shell/native/*.java")]
        assert all(hex(forbidden) not in path.read_text(encoding="utf-8").lower() for path in paths)
    finally:
        client.disconnect()


Z30_USB_MOCK = """
() => {
  const slots = Array.from({length: 9}, (_, i) => ({slot: i + 1, state: 'empty', length: 0, name: ''}));
  slots[0] = {slot: 1, state: 'params', length: 36, name: 'Classic'};
  slots[8] = {slot: 9, state: 'curve', length: 614, name: 'Existing',
    payloadBase64: btoa('E'.repeat(614))};
  const calls = window.z30MockCalls = [];
  const backups = [];
  window.Capacitor = {isNativePlatform: () => true, Plugins: {NikonPtpUsb: {
    getStatus: async () => ({devices: [{permission: false}]}),
    requestPermission: async () => { calls.push('permission'); return {granted: true}; },
    readSlots: async () => ({slots, log: ['mock GET nine slots']}),
    listBackups: async () => ({backups}),
    writeSlot: async (args) => {
      calls.push(structuredClone(args));
      const current = slots[args.slot - 1];
      if (current.state !== 'empty' && (!args.force || args.expectedBase64 !== current.payloadBase64))
        return {ok: false, slotOccupied: current};
      const received = atob(args.payloadBase64);
      if (received.length !== 614 || received.charCodeAt(0) !== 2) throw Error('bad payload');
      backups.push({...current, backupFile: 'backup_C9_001.bin'});
      slots[args.slot - 1] = {slot: args.slot, state: 'curve', length: 614, name: 'Written',
        payloadBase64: args.payloadBase64};
      return {ok: true, verified: slots[args.slot - 1].payloadBase64 === args.payloadBase64,
        slot: args.slot, log: ['mock SET', 'mock GET byte match']};
    }
  }}};
}
"""


@pytest.mark.parametrize("scenario", ["overwrite", "one-tap", "preset"])
def test_edge_mobile_z30_offline_and_mock_usb(scenario):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        assert port != 8765
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(.02)
            assert server.started
            with sync_playwright() as pw, pw.chromium.launch(channel="msedge" if sys.platform == "win32" else None) as browser:
                with browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True,
                                         accept_downloads=True) as ctx:
                    ctx.add_init_script(f"({Z30_USB_MOCK})()")
                    page = ctx.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{port}/mobile/")
                    page.wait_for_selector('body[data-ready="true"]', state="attached")
                    page.wait_for_function("!!navigator.serviceWorker.controller")
                    ctx.set_offline(True)
                    page.reload()
                    page.wait_for_selector('body[data-ready="true"]', state="attached")
                    if scenario != "overwrite":
                        page.locator("#photoFile").set_input_files(STREET)
                        expect(page.locator("#graded")).to_have_attribute("data-filter", "original")
                        page.locator("#pills").get_by_text("Z30 机身 (121)", exact=True).click()
                        expect(page.locator("#looks button")).to_have_count(121)
                        preset = page.locator("#looks button").first
                        preset_id = preset.get_attribute("data-id")
                        preset.click()
                        expect(page.locator("#graded")).to_have_attribute("data-filter", preset_id)
                        page.locator("#z30Open").click()
                        expect(page.locator("#z30Note")).to_be_hidden()
                        if scenario == "preset":
                            page.locator("#z30Advanced > summary").click()
                            with page.expect_download() as pending:
                                page.locator("#z30SaveBin").click()
                            payload = next(row["payload"] for row in preset_pack()["presets"] if "z30-" + row["id"] == preset_id)
                            assert pending.value.path().read_bytes() == base64.b64decode(payload)
                            assert page.evaluate("z30MockCalls") == []
                        else:
                            tile = page.locator('#z30SlotGrid [data-slot="8"][data-state="unread"]')
                            tile.click()
                            page.locator("#z30Write").click()
                            expect(page.locator("#z30Status")).to_have_text("C8 写入成功 · 读回校验一致")
                            expect(page.locator("#z30Confirm")).to_be_hidden()
                            permission, write = page.evaluate("z30MockCalls")
                            assert permission == "permission"
                            assert (write["slot"], write["force"]) == (8, False)
                        assert not errors, errors
                        return
                    nef = b"synthetic RAW" + photo_bytes(40, 20) + STREET.read_bytes()
                    fits = page.evaluate("""async () => {
                      const results = [];
                      for (const row of filters) {
                        const settings = {...recipe(row), previewGrid: row.previewGrid};
                        const transform = await Offline.transform(settings, catalog, null, true);
                        const result = Z30Curve.fitFilter(rgb => {
                          const [r, g, b] = rgb.map(v => Math.round(v * 32));
                          return transform(rgb, 3 * (r + 33*g + 33*33*b));
                        });
                        results.push(Z30Curve.encodePayload(row.id, result.lut).length);
                      }
                      return results;
                    }""")
                    assert fits == [614] * 65
                    page.locator("#photoFile").set_input_files(
                        {"name": "Z30-test.NEF", "mimeType": "application/octet-stream", "buffer": nef})
                    expect(page.locator("#photoTitle")).to_contain_text("NEF 内嵌预览")
                    expect(page.locator("#graded")).to_have_attribute("data-filter", "original")
                    page.locator("#pills").get_by_text("Z30 机身 (121)", exact=True).click()
                    expect(page.locator("#looks button")).to_have_count(121)
                    original = page.locator("#graded").evaluate("(canvas) => canvas.toDataURL()")
                    preview_id = page.locator("#looks button").nth(9).get_attribute("data-id")
                    page.locator("#looks button").nth(9).click()
                    expect(page.locator("#graded")).to_have_attribute("data-filter", preview_id)
                    assert page.locator("#graded").evaluate("(canvas) => canvas.toDataURL()") != original
                    page.locator("#z30Search").fill("淡彩")
                    assert 0 < page.locator("#looks button").count() < 121
                    page.locator("#pills").get_by_text("全部", exact=True).click()
                    page.locator('#looks [data-id="kodak-portra-400"]').click()
                    expect(page.locator("#graded")).to_have_attribute("data-filter", "kodak-portra-400")
                    page.locator("#z30Open").click()
                    expect(page.locator("#z30Note")).to_contain_text("机身仅保存影调曲线")
                    expect(page.locator("#z30Metrics")).to_contain_text("ΔE₀₀")
                    page.locator("#z30Advanced > summary").click()
                    with page.expect_download() as pending:
                        page.locator("#z30SaveRecipe").click()
                    assert decode_payload(pending.value.path().read_bytes())["monotone"]
                    page.locator("#z30Source").select_option("preset")
                    expect(page.locator("#z30Preset option")).to_have_count(121)
                    with page.expect_download() as pending:
                        page.locator("#z30SaveBin").click()
                    assert pending.value.path().read_bytes() == base64.b64decode(preset_pack()["presets"][0]["payload"])
                    page.locator("#z30Source").select_option("photo")
                    page.locator("#z30Reference").set_input_files(STREET)
                    expect(page.locator("#z30Metrics")).to_contain_text("灰阶拟合偏差")
                    expect(page.locator("#z30PhotoPreview")).to_be_visible()
                    with page.expect_download() as pending:
                        page.locator("#z30SaveBin").click()
                    assert decode_payload(pending.value.path().read_bytes())["monotone"]
                    page.locator('#z30SlotGrid [data-slot="9"]').click()
                    page.locator("#z30Read").click()
                    expect(page.locator("#z30Status")).to_contain_text("已读取 9")
                    expect(page.locator('#z30SlotGrid [data-slot="9"][data-state="curve"][aria-checked="true"]')).to_have_count(1)
                    expect(page.locator('#z30SlotGrid [data-slot="8"][data-state="empty"]')).to_have_count(1)
                    expect(page.locator("#z30Slot")).to_have_value("9")
                    expect(page.locator('#z30Slot option[value="1"]')).to_contain_text("36B 仅参数")
                    expect(page.locator('#z30Slot option[value="8"]')).to_contain_text("空")
                    expect(page.locator('#z30Slot option[value="9"]')).to_contain_text("614B 曲线")
                    page.locator("#z30Write").click()
                    page.locator("#z30ConfirmNo").click()
                    expect(page.locator("#z30Status")).to_contain_text("已取消覆盖 C9")
                    assert [c["force"] for c in page.evaluate("z30MockCalls.slice(1)")] == [False]
                    page.locator("#z30Write").click()
                    page.locator("#z30ConfirmYes").click()
                    expect(page.locator("#z30Status")).to_have_text("C9 写入成功 · 读回校验一致")
                    commands = page.evaluate("z30MockCalls")
                    assert commands[0] == "permission"
                    assert [c["force"] for c in commands[1:]] == [False, False, True]
                    assert commands[-1]["slot"] == 9
                    assert commands[-1]["expectedBase64"] == b64(b"E" * 614)
                    assert not errors, errors
        finally:
            server.should_exit = True
            worker.join(10)
