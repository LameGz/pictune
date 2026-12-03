"""Independent PTP/IP responder on real loopback sockets and Pocket UI checks."""
import asyncio
import base64
from contextlib import aclosing, suppress
import io
import json
import socket
import struct
import sys
import threading
import time

from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import pytest
import uvicorn

from retouch_pipeline.library import PhotoLibrary
from retouch_pipeline.nikon_ptpip import NikonPtpIpClient
from server.app import app
from server.sync_cloud import Backend, backend, stream_events


def recv_frame(stream):
    header = stream.read(8)
    if not header:
        raise EOFError
    length, kind = struct.unpack("<II", header)
    assert length >= 8
    data = stream.read(length - 8)
    assert len(data) == length - 8
    return kind, data


def make_frame(kind, data=b""):
    return struct.pack("<II", len(data) + 8, kind) + data


def ptp_string(text):
    return bytes([len(text) + 1]) + (text + "\0").encode("utf-16le") if text else b"\0"


def object_dataset(fmt, size, name, date=""):
    base = bytearray(52)
    struct.pack_into("<IHHI", base, 0, 0x00010001, fmt, 0, size)
    return base + ptp_string(name) + ptp_string(date) + ptp_string("") + ptp_string("")


def jpeg(width, height):
    with io.BytesIO() as output:
        Image.new("RGB", (width, height), "#a36b57").save(output, "JPEG")
        return output.getvalue()


class Camera:
    def __init__(self, listener):
        self.listener = listener
        self.host, self.port = listener.getsockname()
        self.name = "Nikon Z 30 模拟机"
        self.original, self.full_hd = jpeg(800, 600), jpeg(1920, 1080)
        self.thumb, self.large = jpeg(120, 80), jpeg(320, 240)
        self.raw = b"simulated NEF original"
        self.objects = {
            16: (0x3801, "DSC_0016.JPG", "20261128T143501", self.original),
            3: (0x3001, "DCIM", "", b""),
            24: (0xB103, "DSC_0024.NEF", "20261201T094502", self.raw),
            68: (0x3000, "CLIP.MOV", "20261201T094502", b"fake video"),
        }
        self.channels = []
        self.errors = []
        self.ops = []
        self.disabled = set()
        self.slots = {i: bytes(36) for i in range(0xc9, 0xd2)}
        self.corrupt_slot_readback = False
        self.reject_init = False
        self.corrupt_object_transaction = False
        self.pings = []
        self.opened = threading.Event()
        self.closed = threading.Event()
        self.probed = threading.Event()
        self.replied = threading.Event()
        self.stopping = threading.Event()
        self.event_write = threading.Lock()
        self.workers = [self.start(self.serve)]

    def start(self, target, *args):
        def work():
            try:
                target(*args)
            except (EOFError, ConnectionError):
                pass
            except BaseException as error:
                self.errors.append(error)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread

    def accept(self):
        while not self.stopping.is_set():
            try:
                connection, _ = self.listener.accept()
                return connection
            except TimeoutError:
                continue
        raise EOFError

    def serve(self):
        command = self.accept()
        self.channels.append(command)
        command.settimeout(30)
        with command, command.makefile("rb") as read:
            kind, handshake = recv_frame(read)
            assert kind == 1 and any(handshake[:16])
            assert handshake[16:-4].decode("utf-16le") == "PicTune Pocket\0"
            assert handshake[-4:] == b"\x00\x00\x01\x00"
            if self.reject_init:
                command.sendall(make_frame(5, struct.pack("<I", 2)))
                return
            number = b"\x25\x31\x00\x00"
            ack = make_frame(2, number + b"NIKON-CAMERA-Z30" + (self.name + "\0").encode("utf-16le") +
                             b"\x00\x00\x01\x00")
            command.sendall(ack[:5])
            command.sendall(ack[5:])
            self.events = self.accept()
            self.channels.append(self.events)
            self.events.settimeout(30)
            with self.events, self.events.makefile("rb") as read_events:
                assert recv_frame(read_events) == (3, number)
                self.events.sendall(make_frame(4))
                self.event_worker = self.start(self.serve_events, read_events)
                self.serve_commands(command, read)

    def serve_events(self, read):
        while True:
            kind, body = recv_frame(read)
            assert not body
            if kind == 13:
                self.pings.append(time.monotonic())
                self.emit(14)
                self.probed.set()
            else:
                assert kind == 14
                self.replied.set()

    def serve_commands(self, command, read):
        expected_tx = 0
        while True:
            kind, body = recv_frame(read)
            assert kind == 6
            phase, op, tx = struct.unpack_from("<IHI", body)
            assert phase == (2 if op == 0x90CD else 1) and tx == expected_tx
            args = struct.unpack("<" + "I" * ((len(body) - 10) // 4), body[10:])
            self.ops.append((op, args))
            expected_tx += 1
            data = None
            code = 0x2001
            if op in self.disabled:
                code = 0x2005
            elif op == 0x1002:
                assert args == (1,) and tx == 0
                self.open_time = time.monotonic()
                self.opened.set()
            elif op == 0x1003:
                assert not args
            elif op == 0x1015:
                assert args == (0x5001,)
                data = b"\x49"
            elif op == 0x1007:
                assert args[0] == 0xffffffff and args[2] == 0
                handles = [h for h, row in self.objects.copy().items() if args[1] in (0, row[0])]
                data = struct.pack("<" + "I" * (1 + len(handles)), len(handles), *handles)
            elif op in (0x90CC, 0x90CD):
                assert len(args) == 2 and args[1] == 0 and args[0] in self.slots
                if op == 0x90CC:
                    data = self.slots[args[0]]
                else:
                    assert recv_frame(read) == (9, struct.pack("<IQ", tx, 614))
                    kind, transfer = recv_frame(read)
                    assert kind == 12 and len(transfer) == 618 and transfer[:4] == struct.pack("<I", tx)
                    data_in = transfer[4:]
                    self.slots[args[0]] = data_in[:-1] + bytes([data_in[-1] ^ 1]) if self.corrupt_slot_readback else data_in
            elif args[0] not in self.objects:
                code = 0x2009
            elif op == 0x1008:
                fmt, name, date, original = self.objects[args[0]]
                data = object_dataset(fmt, len(original), name, date)
            elif op == 0x100A:
                data = self.thumb
            elif op == 0x90C4:
                data = self.large
            elif op == 0x9522:
                assert args[1:] == (3,)
                data = self.full_hd
            elif op == 0x1009:
                data = self.objects[args[0]][3]
            else:
                raise AssertionError(hex(op))
            frames = b""
            if data is not None:
                txid = struct.pack("<I", tx)
                index = len(data) // 2
                frames = (make_frame(9, struct.pack("<IQ", tx, len(data))) +
                          make_frame(10, txid + data[:index]) + make_frame(12, txid + data[index:]))
            response_tx = tx + 1 if op == 0x1009 and self.corrupt_object_transaction else tx
            command.sendall(frames + make_frame(7, struct.pack("<HI", code, response_tx)))
            if op == 0x1003:
                self.closed.set()
                return

    def emit(self, kind, data=b""):
        with self.event_write:
            self.events.sendall(make_frame(kind, data))

    def take(self, handle=96):
        self.objects[handle] = (0x3801, f"DSC_{handle:04d}.JPG", "20261202T161802", self.original)
        self.emit(8, struct.pack("<HII", 0x4002, 0xffffffff, handle))


@pytest.fixture
def camera():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        assert listener.getsockname()[1] != 8765
        listener.listen(2)
        listener.settimeout(.2)
        responder = Camera(listener)
        yield responder
        responder.stopping.set()
        for connection in responder.channels:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)
        for thread in responder.workers + [getattr(responder, "event_worker", None)]:
            if thread:
                thread.join(3)
                assert not thread.is_alive()
        assert not responder.errors


def test_dual_channels_probes_and_camera_features(camera):
    observed = []
    photo_added = threading.Event()

    def notify(event, **data):
        observed.append((event, data))
        if event == "photoAdded":
            photo_added.set()

    client = NikonPtpIpClient(notify)
    try:
        status = client.connect(camera.host, camera.port)
        assert status["state"] == "connected" and status["cameraName"] == camera.name
        assert status["battery"] == 73
        assert camera.opened.is_set()
        rows = client.list_photos()
        assert [r["handle"] for r in rows] == [24, 16]
        assert rows[0]["captureDate"] == "2026-12-01T09:45:02"
        assert rows[0]["isRaw"] and rows[0]["size"] == len(camera.raw)
        assert [row["handle"] for row in client.list_photos("jpeg")] == [16]
        assert [row["handle"] for row in client.list_photos("raw", 1)] == [24]
        assert (0x1007, (0xffffffff, 0x3801, 0)) in camera.ops
        assert (0x1007, (0xffffffff, 0x3000, 0)) in camera.ops
        assert client.thumb(16) == camera.thumb
        assert client.thumb(16, large=True) == camera.large
        assert client.fetch(16, "preview_fhd")[1:] == (camera.full_hd, True)
        assert client.fetch(16, "original")[1:] == (camera.original, False)
        assert client.fetch(24, "original")[1:] == (camera.full_hd, True)
        assert client.fetch(24, "archive")[1:] == (camera.raw, False)
        camera.disabled.add(0x9522)
        assert client.fetch(16, "preview_fhd")[1:] == (camera.large, True)
        camera.disabled.add(0x90C4)
        assert client.fetch(16, "preview_fhd")[1:] == (camera.original, False)
        assert client.fetch(24, "preview_fhd")[1:] == (camera.thumb, True)
        camera.emit(13)
        assert camera.replied.wait(2)
        camera.take()
        assert photo_added.wait(2)
        event = next(data for event, data in observed if event == "photoAdded")
        assert (event["filename"], event["captureDate"], event["isRaw"]) == (
            "DSC_0096.JPG", "2026-12-02T16:18:02", False)
        assert camera.probed.wait(10)
        assert 7.9 <= camera.pings[0] - camera.open_time < 10
    finally:
        assert client.disconnect()["state"] == "disconnected"
    assert camera.closed.wait(2)
    assert [data["state"] for event, data in observed if event == "connectionChanged"] == [
        "connected", "disconnected"]


def test_pairing_rejection_closes_the_command_socket(camera):
    camera.reject_init = True
    client = NikonPtpIpClient()
    with pytest.raises(ConnectionError, match="配对"):
        client.connect(camera.host, camera.port)
    assert client.status()["state"] == "disconnected"
    assert client.cmd is None and client.evt is None
    assert not camera.opened.is_set()


def test_event_socket_loss_closes_both_channels_and_notifies(camera):
    disconnected = threading.Event()

    def notify(event, **data):
        if event == "connectionChanged" and data["state"] == "disconnected":
            disconnected.set()

    client = NikonPtpIpClient(notify)
    try:
        client.connect(camera.host, camera.port)
        camera.events.shutdown(socket.SHUT_RDWR)
        assert disconnected.wait(2)
        assert client.status()["state"] == "disconnected"
        assert client.cmd is None and client.evt is None
    finally:
        client.disconnect()


@pytest.fixture
def service(tmp_path, monkeypatch):
    state = Backend(PhotoLibrary(tmp_path / "pictune.db"))
    monkeypatch.setitem(app.dependency_overrides, backend, lambda: state)
    yield state
    state.ptpip.disconnect()


API = "/api/v2/sync/ptpip"


def test_api_original_archive_dedup_and_sse(camera, service):
    client = TestClient(app)
    assert client.get(API + "/status").json()["state"] == "disconnected"
    assert client.get(API + "/photos").status_code == 503
    assert client.post(API + "/connect", json={"host": "https://example.org"}).status_code == 422
    assert client.post(API + "/connect", json={"host": camera.host, "port": camera.port}).json()["battery"] == 73
    assert client.get(API + "/photos", params={"limit": 1}).json()[0]["handle"] == 24
    assert client.get(API + "/photos", params={"limit": 1, "offset": 1}).json()[0]["handle"] == 16
    assert client.get(API + "/thumb/16").content == camera.thumb
    assert client.get(API + "/thumb/16", params={"large": True}).content == camera.large
    assert client.get(API + "/preview/24").content == camera.full_hd
    assert client.get(API + "/preview/16", params={"mode": "original"}).content == camera.original
    assert client.get(API + "/thumb/-1").status_code == 422
    async def import_and_read_events():
        async with aclosing(stream_events(service.library.events)) as events:
            assert await anext(events) == ": connected\n\n"
            camera.take()
            added = await asyncio.wait_for(anext(events), 2)
            assert "event: photoAdded" in added and "DSC_0096.JPG" in added
            response = await asyncio.to_thread(client.post, API + "/import", json={"handles": [16, 16, 999]})
            assert response.status_code == 200, response.text
            result = response.json()
            assert (result["added"], result["skipped"], result["failed"]) == (1, 0, 1)
            row = result["assets"][0]
            assert row["source_kind"] == "wifi_z30" and row["shot_at"] == "2026-11-28T14:35:01"
            assert (service.library.root / row["file_path"]).read_bytes() == camera.original
            assert "event: asset_added" in await asyncio.wait_for(anext(events), 2)
            assert "event: sync_done" in await asyncio.wait_for(anext(events), 2)
            repeated = await asyncio.to_thread(client.post, API + "/import", json={"handles": [16]})
            assert repeated.json()["skipped"] == 1 and repeated.json()["assets"][0]["id"] == row["id"]

    asyncio.run(import_and_read_events())
    assert len(client.get("/api/v2/library/assets").json()) == 1
    assert client.post(API + "/disconnect").json()["state"] == "disconnected"


def test_import_rejects_mismatched_transaction_without_archiving(camera, service):
    camera.corrupt_object_transaction = True
    client = TestClient(app)
    assert client.post(API + "/connect", json={"host": camera.host, "port": camera.port}).status_code == 200
    result = client.post(API + "/import", json={"handles": [16]}).json()
    assert result["added"] == 0 and result["failed"] == 1
    assert "事务号" in result["errors"][0]["error"]
    assert client.get("/api/v2/library/assets").json() == []
    assert client.get(API + "/status").json()["state"] == "disconnected"


@pytest.fixture
def web_origin(service):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        assert listener.getsockname()[1] != 8765
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off", ws="none"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            until = time.monotonic() + 10
            while not server.started:
                assert time.monotonic() < until
                time.sleep(.05)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(10)
            assert not worker.is_alive()


@pytest.mark.parametrize("native", [False, True], ids=["windows-api", "capacitor-plugin"])
def test_pocket_wireless_flow_390x844(web_origin, camera, native):
    mock_data = json.dumps({
        "status": dict(state="connected", cameraName=camera.name, battery=73, connectionId="native-test"),
        "rows": [dict(handle=16, filename="DSC_0016.JPG", captureDate="2026-11-28T14:35:01", isRaw=False),
                 dict(handle=24, filename="DSC_0024.NEF", captureDate="2026-12-01T09:45:02", isRaw=True)],
        "thumb": "data:image/jpeg;base64," + base64.b64encode(camera.thumb).decode(),
        "preview": "data:image/jpeg;base64," + base64.b64encode(camera.full_hd).decode(),
    })
    with sync_playwright() as playwright, playwright.chromium.launch(
        channel="msedge" if sys.platform == "win32" else None, headless=True,
    ) as browser, browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True) as context:
        page = context.new_page()
        errors, api_calls = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: api_calls.append(request.url) if "/api/" in request.url else None)
        if native:
            page.add_init_script("""
                const mock = """ + mock_data + """;
                const callbacks = {};
                window.cameraMockEvents = callbacks;
                let state = {state:"disconnected"};
                const plugin = {
                    addListener: async (name, fn) => { callbacks[name] = fn; },
                    getStatus: async () => state,
                    connect: async () => (state = mock.status),
                    disconnect: async () => (state = {state:"disconnected"}),
                    listPhotos: async () => ({photos: mock.rows}),
                    getThumb: async () => ({dataUrl: mock.thumb}),
                    fetchPhoto: async () => ({dataUrl: mock.preview, preview: true}),
                };
                window.Capacitor = {isNativePlatform: () => true, Plugins: {
                    NikonPtpWifi: plugin, PhotoExport: {}
                }};
            """)
        page.goto(web_origin + "/mobile/")
        page.wait_for_selector('body[data-ready="true"]', state="attached")
        page.locator('[data-tab="sync"]').click()
        expect(page.locator("#ptpTitle")).to_have_text("📶 Wi-Fi 直连尼康 Z30")
        assert page.evaluate("document.documentElement.scrollWidth === 390 && innerHeight === 844")
        if not native:
            page.locator("#ptpConnect summary").click()
            page.locator("#ptpHost").fill(camera.host)
            page.locator("#ptpPort").fill(str(camera.port))
        page.locator("#ptpConnectButton").click()
        expect(page.locator("#ptpStatus")).to_have_text(f"已连接 · {camera.name} · 电量 73%")
        pics = page.locator("#ptpAlbum button")
        expect(pics).to_have_count(2)
        page.locator("#ptpDate").select_option("2026-11-28")
        expect(pics).to_have_count(1)
        page.wait_for_function("document.querySelector('#ptpAlbum img')?.naturalWidth === 120")
        pics.first.click()
        expect(page.locator('[data-tab="filter"]')).to_have_attribute("aria-current", "page")
        expect(page.locator("#photoTitle")).to_contain_text("DSC_0016.JPG")
        assert page.evaluate("photo.bitmap.width") == 1920
        page.locator('[data-tab="sync"]').click()
        page.locator("#ptpDate").select_option("")
        page.locator("#ptpAuto").check()
        if native:
            page.evaluate("cameraMockEvents.photoAdded({handle:96, filename:'DSC_0096.JPG', " +
                          "captureDate:'2026-12-02T16:18:02',isRaw:false,connectionId:'native-test'})")
        else:
            camera.take()
        expect(page.locator("#photoTitle")).to_contain_text("DSC_0096.JPG")
        expect(page.locator('[data-tab="filter"]')).to_have_attribute("aria-current", "page")
        page.locator('[data-tab="sync"]').click()
        page.locator("#ptpDisconnect").click()
        expect(page.locator("#ptpConnected")).to_be_hidden()
        assert not errors
        if native:
            assert not api_calls
