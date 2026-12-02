"""Nikon Z30 acquisition via Windows Shell, a mounted card, or FTP/FTPS."""
from contextlib import contextmanager
from dataclasses import dataclass
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
import time
from uuid import uuid4

from .library import MEDIA


def _run(files, ingest, library, job_id):
    counts = dict(job_id=job_id or str(uuid4()), added=0, skipped=0, failed=0, errors=[])
    try:
        for label, item in files:
            try:
                result = ingest(item)
                counts["added" if result and result["added"] else "skipped"] += 1
            except (ValueError, RuntimeError, OSError) as exc:
                counts["failed"] += 1
                counts["errors"].append(dict(file=label, error=str(exc)))
            library.events.publish("sync_progress", file=label, **{k:v for k,v in counts.items() if k != "errors"})
    except Exception as exc:
        counts["errors"].append(dict(error=str(exc)))
        counts["failed"] += 1
    library.events.publish("sync_done", **counts)
    return counts


def import_from_folder(folder_path, library, job_id=None):
    folder = Path(folder_path).resolve()
    if not folder.is_dir() or folder.is_relative_to(library.root):
        raise ValueError("请选择照片库之外的源目录")
    def files():
        for directory, dirs, names in folder.walk():
            dirs[:] = [d for d in dirs if not (directory / d).resolve().is_relative_to(library.root)]
            for name in names:
                path = directory / name
                if path.suffix.lower() in MEDIA and not path.is_symlink():
                    yield name, path
    def ingest(path):
        return library.ingest_file(path, "folder", path.relative_to(folder), source_root=str(folder))
    return _run(files(), ingest, library, job_id)


@dataclass
class CameraFile:
    relative_path: Path
    size: int
    modified: object
    item: object
    taken: object = None
    camera_model: str = ""


@contextmanager
def shell_namespace():
    if os.name != "nt":
        raise RuntimeError("USB MTP 需要 Windows Shell")
    try:
        import pythoncom
        from win32com.client import Dispatch
    except ImportError as exc:
        raise RuntimeError("USB MTP 需要 pywin32") from exc
    pythoncom.CoInitialize()
    try:
        yield Dispatch("Shell.Application")
    finally:
        pythoncom.CoUninitialize()


class ShellAdapter:
    def __init__(self, shell):
        self.shell = shell

    def devices(self):
        for item in self.shell.NameSpace(0x11).Items():
            path = str(item.Path).lower()
            if item.IsFolder and ("6ac27878-a6fa-4155-ba85-f98f491d4f33" in path or "vid_" in path):
                yield item

    def files(self, device_path):
        root = next((i for i in self.devices() if i.Path == device_path), None)
        if root is None:
            raise ValueError("相机未连接")
        def walk(folder, parent):
            for item in folder.Items():
                name = str(item.Name)
                if Path(name).name != name:
                    continue
                path = parent / name
                if item.IsFolder:
                    yield from walk(item.GetFolder, path)
                elif path.suffix.lower() in MEDIA:
                    def prop(key):
                        try:
                            return item.ExtendedProperty(key)
                        except Exception:
                            return None
                    size = prop("System.Size")
                    yield name, CameraFile(path, int(size or item.Size or 0),
                                           prop("System.DateModified"), item,
                                           prop("System.Photo.DateTaken"), str(root.Name))
        yield from walk(root.GetFolder, Path())

    def copy(self, item, directory):
        self.shell.NameSpace(str(directory)).CopyHere(item.item, 0x614)


def _exclusive_size(path):
    if os.name == "nt":
        import win32con
        import win32file
        import pywintypes
        try:
            handle = win32file.CreateFile(str(path), win32con.GENERIC_READ, 0, None,
                                          win32con.OPEN_EXISTING, 0, None)
            try:
                return win32file.GetFileSize(handle)
            finally:
                handle.Close()
        except pywintypes.error:
            return None
    try:
        with path.open("rb") as f:
            return os.fstat(f.fileno()).st_size
    except OSError:
        return None


def wait_for_copy(path, expected, timeout=180, interval=.4):
    end = time.monotonic() + timeout
    previous, stable = None, 0
    while time.monotonic() < end:
        size = _exclusive_size(path)
        if size and size == previous and (not expected or size == expected):
            stable += 1
            if stable >= 2:
                return
        else:
            stable = 0
        previous = size
        time.sleep(interval)
    raise TimeoutError(f"相机拷贝未完成：{path.name}")


@contextmanager
def transfer_directory(staging_root):
    # CopyHere has no cancellation handle. A timed-out writer on Windows may
    # keep the private file locked until the shell operation actually exits.
    owner = TemporaryDirectory(dir=staging_root, ignore_cleanup_errors=True)
    directory = Path(owner.name)
    try:
        yield directory
    finally:
        owner.cleanup()
        if directory.exists():
            Thread(target=_cleanup_transfer, args=(directory,), daemon=True,
                   name="mtp-staging-cleanup").start()


def _cleanup_transfer(directory):
    delay = .4
    while directory.exists():
        try:
            shutil.rmtree(directory)
        except OSError:
            time.sleep(delay)
            delay = min(60, 2*delay)


class WindowsShellCameraSync:
    def __init__(self, adapter=None, interval=.4, timeout=180):
        self.adapter = adapter
        self.interval = interval
        self.timeout = timeout

    @contextmanager
    def connected(self):
        if self.adapter:
            yield self.adapter
        else:
            with shell_namespace() as shell:
                yield ShellAdapter(shell)

    def devices(self):
        with self.connected() as adapter:
            return [dict(name=i.Name, device_path=i.Path) for i in adapter.devices()]

    def capture_dates(self, device_path):
        with self.connected() as adapter:
            dates = {file.taken.date().isoformat() for _, file in adapter.files(device_path) if file.taken}
        return sorted(dates, reverse=True)

    def import_device(self, device_path, library, dates=(), skip_existing=True, job_id=None):
        with self.connected() as adapter:
            def ingest(file):
                taken = file.taken
                if dates and taken and taken.date().isoformat() not in dates:
                    return None

                with transfer_directory(library.staging_root) as directory:
                    path = directory / file.relative_path.name
                    adapter.copy(file, directory)
                    wait_for_copy(path, file.size, self.timeout, self.interval)
                    # Shell names, dates and lengths can all survive a card rewrite.
                    # Only matching bytes can skip the second staging copy and decode.
                    if skip_existing:
                        with library.connection() as db:
                            if library.match_file(path, db):
                                return None
                    if file.modified:
                        stamp = file.modified.timestamp()
                        os.utime(path, (stamp, stamp))
                    if dates and not taken:
                        from .library import photo_preview
                        shot, *_ = photo_preview(path, directory / "date-preview.tmp")
                        if shot[:10] not in dates:
                            return None
                    return library.ingest_file(path, "usb_z30", file.relative_path,
                                               camera_model=file.camera_model, source_root=device_path)
            return _run(adapter.files(device_path), ingest, library, job_id)


class NikonFTPReceiver:
    def __init__(self, library):
        self.library = library
        self.server = self.thread = self.directory = None
        self.lock = Lock()
        self.tls = False

    def status(self):
        with self.lock:
            return dict(running=bool(self.thread and self.thread.is_alive()),
                        port=self.server.socket.getsockname()[1] if self.server else None,
                        tls=self.tls)

    def _received_path(self, path):
        path = Path(path).resolve()
        inbox = Path(self.directory.name) if self.directory else self.library.staging_root
        if not path.is_relative_to(inbox) or path == inbox:
            raise ValueError("FTP 回调只能处理收件暂存区内的文件")
        return path

    def on_file_received(self, path, relative=None):
        path = self._received_path(path)
        try:
            result = self.library.ingest_file(path, "ftp", relative or path.name)
        except Exception:
            # A complete upload is recoverable if decoding or catalog insertion fails.
            retained = self.library.staging_root / "ftp-failed" / uuid4().hex
            retained.mkdir(parents=True)
            path.rename(retained / path.name)
            raise
        path.unlink()
        self.library.events.publish("sync_done", source="ftp", added=int(result["added"]),
                                    skipped=int(not result["added"]), failed=0, asset_id=result["id"])
        return result

    def on_incomplete_file_received(self, path):
        self._received_path(path).unlink(missing_ok=True)
        self.library.events.publish("sync_progress", file=Path(path).name, status="incomplete")

    def start(self, username, password, host="127.0.0.1", port=2121, certfile=None, keyfile=None):
        try:
            from pyftpdlib.authorizers import DummyAuthorizer
            from pyftpdlib.handlers import FTPHandler
            from pyftpdlib.ioloop import IOLoop
            from pyftpdlib.servers import FTPServer
        except ImportError as exc:
            raise RuntimeError("FTP 收件箱需要 pyftpdlib") from exc
        if keyfile and not certfile:
            raise ValueError("FTPS 私钥需要搭配证书")
        if not username or not password or username.lower() == "anonymous":
            raise ValueError("请配置专用 FTP 用户和密码")
        receiver = self
        base = FTPHandler
        if certfile:
            try:
                from pyftpdlib.handlers import TLS_FTPHandler
            except ImportError as exc:
                raise RuntimeError("FTPS 需要 pyOpenSSL") from exc
            base = TLS_FTPHandler

        class Handler(base):
            def on_login(self, username):
                private = Path(self.fs.root) / uuid4().hex
                private.mkdir()
                self.fs = self.abstracted_fs(str(private), self)

            def on_file_received(self, file):
                try:
                    receiver.on_file_received(file, Path(file).relative_to(self.fs.root))
                except (ValueError, OSError) as exc:
                    receiver.library.events.publish("sync_progress", status="failed", error=str(exc))

            def on_incomplete_file_received(self, file):
                receiver.on_incomplete_file_received(file)

        with self.lock:
            if self.server:
                raise ValueError("FTP 收件箱已启动")
            directory = TemporaryDirectory(dir=self.library.staging_root)
            loop = IOLoop()
            try:
                authorizer = DummyAuthorizer()
                authorizer.add_user(username, password, directory.name, perm="elwm")
                Handler.authorizer = authorizer
                if certfile:
                    Handler.certfile, Handler.keyfile = certfile, keyfile
                    Handler.tls_control_required = Handler.tls_data_required = True
                server = FTPServer((host, port), Handler, ioloop=loop)
                self.thread = Thread(target=server.serve_forever, kwargs=dict(timeout=.1, handle_exit=False),
                                     daemon=True, name="nikon-ftp")
                self.thread.start()
                self.server, self.directory, self.tls = server, directory, bool(certfile)
            except BaseException:
                loop.close()
                directory.cleanup()
                raise
        return self.status()

    def stop(self):
        with self.lock:
            if self.server:
                self.server.ioloop.call_later(0, self.server.close_all)
                self.thread.join()
                self.directory.cleanup()
                self.server = self.thread = self.directory = None
                self.tls = False
        return self.status()

