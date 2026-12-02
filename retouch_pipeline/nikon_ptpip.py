"""PTP/IP initiator for still-image import (CIPA DC-005, little endian)."""
import socket
import struct
import threading
from contextlib import suppress
from datetime import datetime
from uuid import uuid4


DEFAULT_HOST = "192.168.1.1"
DEFAULT_PORT = 15740
MAX_DATA = 128 * 1024 * 1024
PROBE_INTERVAL = 8
FORMATS = {"all": 0, "jpeg": 0x3801, "raw": 0x3000}
INIT_COMMAND, COMMAND_ACK, INIT_EVENT, EVENT_ACK = 1, 2, 3, 4
REQUEST, RESPONSE, EVENT = 6, 7, 8
START_DATA, DATA, END_DATA, PROBE, REPLY = 9, 10, 12, 13, 14
OPEN, CLOSE = 0x1002, 0x1003
HANDLES, INFO, OBJECT, THUMB = range(0x1007, 0x100B)
PROPERTY, LARGE, LSS = 0x1015, 0x90C4, 0x9522
BATTERY, OBJECT_ADDED, OK = 0x5001, 0x4002, 0x2001


class CameraResponse(RuntimeError):
    def __init__(self, op, code):
        super().__init__(f"相机操作 0x{op:04X} 返回 0x{code:04X}")
        self.code = code


def _read(sock, size):
    buf = bytearray(size)
    view = memoryview(buf)
    while view:
        count = sock.recv_into(view)
        if not count:
            raise ConnectionError("相机已关闭连接")
        view = view[count:]
    return buf


def _packet(sock):
    size, kind = struct.unpack("<II", _read(sock, 8))
    if not 8 <= size <= MAX_DATA + 12:
        raise ConnectionError("PTP/IP 数据包长度异常")
    return kind, _read(sock, size - 8)


def _send(sock, kind, data=b""):
    sock.sendall(struct.pack("<II", len(data) + 8, kind) + data)


def _expect(sock, kind):
    received, data = _packet(sock)
    if received != kind:
        raise ConnectionError(f"相机握手失败（包类型 {received}），请确认相机配对提示")
    return data


def _string(data, pos):
    if pos >= len(data):
        raise ValueError("ObjectInfo 缺少字符串")
    end = pos + 1 + data[pos] * 2
    if end > len(data):
        raise ValueError("ObjectInfo 字符串不完整")
    return data[pos + 1:end].decode("utf-16le").rstrip("\0"), end


def object_info(handle, data):
    if len(data) < 53:
        raise ValueError("ObjectInfo 数据不完整")
    fmt, _, size = struct.unpack_from("<HHI", data, 4)
    name, offset = _string(data, 52)
    date, _ = _string(data, offset)
    try:
        date = datetime.strptime(date[:15], "%Y%m%dT%H%M%S").isoformat()
    except ValueError:
        date = ""
    raw = name.lower().endswith((".nef", ".nrw"))
    return dict(handle=handle, filename=name, captureDate=date, size=size, format=fmt,
                isRaw=raw, isPhoto=fmt != 0x3001 and (fmt == 0x3801 or raw or
                                                      name.lower().endswith((".jpg", ".jpeg"))))


class NikonPtpIpClient:
    def __init__(self, publish=lambda event, **payload: None, guid=None):
        self.publish = publish
        self.guid = guid or uuid4().bytes
        self.lock = threading.RLock()
        self.event_write = threading.Lock()
        self.cmd = self.evt = None
        self.connection_id = None
        self.stop = threading.Event()
        self.host, self.port = DEFAULT_HOST, DEFAULT_PORT
        self.camera = ""
        self.battery = None
        self.tx = 0
        self.albums = {}

    def status(self):
        with self.lock:
            return dict(state="connected" if self.connection_id else "disconnected", cameraName=self.camera,
                        battery=self.battery, host=self.host, port=self.port, connectionId=self.connection_id)

    def _reset(self, message):
        self.stop.set()
        for sock in (self.cmd, self.evt):
            if sock:
                with suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)
                sock.close()
        self.cmd = self.evt = None
        self.connection_id = None
        self.albums.clear()
        self.camera, self.battery = "", None
        self.publish("connectionChanged", **self.status(), message=message)

    def connect(self, host=DEFAULT_HOST, port=DEFAULT_PORT, deviceName="PicTune Pocket"):
        with self.lock:
            self.disconnect()
            self.host, self.port = host, port
            self.stop = threading.Event()
            self.tx = 0
            try:
                self.cmd = socket.create_connection((host, port), timeout=8)
                _send(self.cmd, INIT_COMMAND, self.guid + (deviceName + "\0").encode("utf-16le") +
                      struct.pack("<I", 0x10000))
                ack = _expect(self.cmd, COMMAND_ACK)
                if len(ack) < 26 or len(ack) % 2 or ack[-6:-4] != b"\0\0":
                    raise ConnectionError("相机握手响应不完整")
                self.camera = ack[20:-4].decode("utf-16le").rstrip("\0")
                self.evt = socket.create_connection((host, port), timeout=8)
                _send(self.evt, INIT_EVENT, ack[:4])
                _expect(self.evt, EVENT_ACK)
                self.evt.settimeout(24)
                self.cmd.settimeout(30)
                self._operation(OPEN, 1)
                self.connection_id = uuid4().hex
                for worker in (self._listen, self._heartbeat):
                    threading.Thread(target=self._worker, args=(worker, self.evt, self.stop),
                                     daemon=True).start()
                with suppress(CameraResponse):
                    value = self._operation(PROPERTY, BATTERY)
                    self.battery = value[0] if value and value[0] <= 100 else None
                status = self.status()
                self.publish("connectionChanged", **status, message="已连接")
                return status
            except Exception:
                if self.cmd:
                    self._reset("连接失败")
                raise

    def disconnect(self):
        with self.lock:
            if self.cmd:
                with suppress(OSError, RuntimeError):
                    self._operation(CLOSE)
                if self.cmd:
                    self._reset("已断开")
            return self.status()

    def _worker(self, fn, sock, stop):
        try:
            fn(sock, stop)
        except (OSError, ValueError) as exc:
            with self.lock:
                if sock is self.evt:
                    self._reset(str(exc))

    def _heartbeat(self, sock, stop):
        while not stop.wait(PROBE_INTERVAL):
            with self.event_write:
                _send(sock, PROBE)

    def _listen(self, sock, stop):
        while not stop.is_set():
            kind, data = _packet(sock)
            if kind == PROBE:
                with self.event_write:
                    _send(sock, REPLY)
            if kind == EVENT and len(data) >= 10 and struct.unpack_from("<H", data)[0] == OBJECT_ADDED:
                handle, = struct.unpack_from("<I", data, 6)
                with self.lock:
                    if sock is not self.evt:
                        return
                    try:
                        row = self.info(handle)
                    except CameraResponse:
                        continue
                    if row["isPhoto"]:
                        self.publish("photoAdded", **row, connectionId=self.connection_id)

    def _operation(self, op, *params):
        with self.lock:
            if not self.cmd:
                raise RuntimeError("请先连接 Z30 相机")
            tid = self.tx
            self.tx = (tid + 1) & 0xffffffff
            try:
                _send(self.cmd, REQUEST, struct.pack("<IHI" + "I" * len(params), 1, op, tid, *params))
                result = bytearray()
                expected, ended = None, False
                while True:
                    kind, data = _packet(self.cmd)
                    if kind == RESPONSE and len(data) >= 6:
                        code, returned = struct.unpack_from("<HI", data)
                        if returned != tid:
                            raise ConnectionError("PTP 响应事务号不匹配")
                        if code != OK:
                            raise CameraResponse(op, code)
                        if expected is not None and not ended:
                            raise ConnectionError("相机数据传输未完成")
                        return result
                    if len(data) < 4 or struct.unpack_from("<I", data)[0] != tid:
                        raise ConnectionError("PTP 数据事务号不匹配")
                    if kind == START_DATA and len(data) == 12 and expected is None:
                        expected, = struct.unpack_from("<Q", data, 4)
                        if expected != 0xffffffffffffffff and expected > MAX_DATA:
                            raise ConnectionError("照片超出传输大小限制")
                    elif kind in (DATA, END_DATA) and expected is not None and not ended:
                        if len(result) + len(data) - 4 > min(expected, MAX_DATA):
                            raise ConnectionError("相机数据长度异常")
                        result.extend(memoryview(data)[4:])
                        ended = kind == END_DATA
                        if ended and expected not in (len(result), 0xffffffffffffffff):
                            raise ConnectionError("相机数据不完整")
                    else:
                        raise ConnectionError("PTP 数据顺序异常")
            except OSError as exc:
                self._reset(str(exc))
                raise

    def info(self, handle):
        return object_info(handle, self._operation(INFO, handle))

    def list_photos(self, format="all", limit=200, offset=0):
        with self.lock:
            if offset and format in self.albums:
                return self.albums[format][offset:offset + limit]
            connection = self.connection_id
            formats = (FORMATS[format], 0) if format == "raw" else (FORMATS[format],)
            handles = {}
            for fmt in formats:
                try:
                    data = self._operation(HANDLES, 0xffffffff, fmt, 0)
                except CameraResponse as exc:
                    if not fmt or exc.code != 0x2014:
                        raise
                    data = self._operation(HANDLES, 0xffffffff, 0, 0)
                if len(data) < 4 or len(data) != 4 + 4 * struct.unpack_from("<I", data)[0]:
                    raise ValueError("照片句柄列表不完整")
                handles.update(dict.fromkeys(handle for (handle,) in struct.iter_unpack("<I", data[4:])))
        rows = []
        for handle in handles:
            with self.lock:
                if connection != self.connection_id:
                    raise RuntimeError("相机连接已更换，请刷新相册")
                try:
                    row = self.info(handle)
                except CameraResponse as exc:
                    if exc.code == 0x2009:  # Removed from card while enumerating
                        continue
                    raise
            if row["isPhoto"] and (format == "all" or row["isRaw"] == (format == "raw")):
                rows.append(row)
        rows.sort(key=lambda r: (r["captureDate"], r["handle"]), reverse=True)
        with self.lock:
            if connection != self.connection_id:
                raise RuntimeError("相机连接已更换，请刷新相册")
            self.albums[format] = rows
        return rows[offset:offset + limit]

    def thumb(self, handle, large=False):
        with self.lock:
            if large:
                try:
                    data = self._operation(LARGE, handle)
                    if data.startswith(b"\xff\xd8"):
                        return data
                except CameraResponse:
                    pass
            data = self._operation(THUMB, handle)
            if not data.startswith(b"\xff\xd8"):
                raise ValueError("相机未提供 JPEG 缩略图")
            return data

    def fetch(self, handle, mode, connection=None):
        with self.lock:
            if connection is not None and connection != self.connection_id:
                raise RuntimeError("相机连接已更换，请刷新相册")
            row = self.info(handle)
            if not row["isPhoto"]:
                raise ValueError("请选择静态照片")
            if mode == "preview_fhd" or row["isRaw"] and mode != "archive":
                for op, params in ((LSS, (handle, 3)), (LARGE, (handle,))):
                    try:
                        data = self._operation(op, *params)
                    except CameraResponse:
                        continue
                    if data.startswith(b"\xff\xd8"):
                        return row, data, True
                if row["isRaw"]:
                    data = self.thumb(handle)
                    if data.startswith(b"\xff\xd8"):
                        return row, data, True
                    raise ValueError("相机未提供可用的 RAW JPEG 预览")
            data = self._operation(OBJECT, handle)
            if row["size"] and len(data) != row["size"]:
                raise ValueError("原图大小与 ObjectInfo 不一致")
            return row, data, False
