"""Photo library, camera acquisition and Nikon Picture Control API."""
import asyncio
import base64
from contextlib import contextmanager
from datetime import date
from ipaddress import ip_address
import json
from pathlib import Path, PureWindowsPath
import shutil
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from retouch_pipeline.color import CubeLUT
from retouch_pipeline.camera_sync import NikonFTPReceiver, WindowsShellCameraSync, import_from_folder
from retouch_pipeline.exif_meta import read_exif
from retouch_pipeline.library import PhotoLibrary, photo_preview
from retouch_pipeline.nikon_np3 import (MAX_PC, export_with_report, import_recipes,
                                        np3_to_recipe_patch, parse_nikon_pc)
from retouch_pipeline.nikon_ptpip import DEFAULT_HOST, DEFAULT_PORT, NikonPtpIpClient
from retouch_pipeline.recipe import RecipeV2
from .studio import master_slot, session, store

router = APIRouter(prefix="/api/v2")
_init = Lock()
Target = Literal["z30_0300", "fc_0310", "ncp"]


class Backend:
    def __init__(self, library=None, usb=None):
        self.library = library or PhotoLibrary()
        self.usb = usb or WindowsShellCameraSync()
        self.ftp = NikonFTPReceiver(self.library)
        self.ptpip = NikonPtpIpClient(self.library.events.publish, backup_dir=self.library.root / "z30_backups")


def backend(request: Request):
    with _init:
        if not hasattr(request.app.state, "sync_cloud"):
            request.app.state.sync_cloud = Backend()
        return request.app.state.sync_cloud


@contextmanager
def checked():
    try:
        yield
    except KeyError:
        raise HTTPException(404, "找不到指定资产或配方") from None
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Edit(Input):
    rating: int | None = Field(None, ge=0, le=5)
    favorite: bool | None = None
    recipe: RecipeV2 | None = None
    session_id: str | None = None


class USB(Input):
    device_path: str = Field(min_length=1)
    dates: list[date] = Field(default_factory=list)
    skip_existing: bool = True


class Folder(Input):
    folder_path: str = Field(min_length=1)


class FTP(Input):
    host: str = "127.0.0.1"
    port: int = Field(2121, ge=0, le=65535)
    username: str = Field(min_length=1)
    password: SecretStr
    certfile: str | None = None
    keyfile: str | None = None


class PtpConnect(Input):
    host: str = Field(DEFAULT_HOST, min_length=1, max_length=64)
    port: int = Field(DEFAULT_PORT, ge=1, le=65535)
    deviceName: str = Field("PicTune Pocket", min_length=1, max_length=80)


PtpHandle = Annotated[int, Field(ge=1, le=0xffffffff)]


class PtpImport(Input):
    handles: list[PtpHandle] = Field(min_length=1, max_length=200)


class Export(Input):
    target: Target = "z30_0300"
    name: str = Field("Pictune", min_length=1, max_length=64)


@router.get("/library/assets")
def assets(date: date | None=None, favorite: bool | None=None, min_rating: int=Query(0,ge=0,le=5),
           search: str="", api=Depends(backend)):
    return api.library.assets(date.isoformat() if date else None, favorite, min_rating, search)


@router.post("/library/assets")
def upload_asset(file: UploadFile=File(...), api=Depends(backend)):
    with checked(), TemporaryDirectory(dir=api.library.staging_root) as temp:
        filename = Path(file.filename or "").name
        if not filename or filename in (".", ".."):
            raise ValueError("缺少照片文件名")
        path = Path(temp) / filename
        with path.open("xb") as dest:
            shutil.copyfileobj(file.file, dest)
        return api.library.ingest_file(path, "upload")


@router.get("/library/dates")
def dates(api=Depends(backend)):
    return api.library.dates()


@router.get("/library/assets/{asset_id}/thumb")
def thumb(asset_id: str, api=Depends(backend)):
    with checked():
        row = api.library.asset(asset_id)
        return FileResponse(api.library.root / row["thumb_path"],media_type="image/jpeg")


@router.get("/library/assets/{asset_id}/photo")
def mobile_photo(asset_id: str, api=Depends(backend)):
    from io import BytesIO
    with checked():
        row = api.library.asset(asset_id)
        path = api.library.root / row["file_path"]
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            return FileResponse(path)
        with BytesIO() as out:
            photo_preview(path, out, edge=4096)
            return Response(out.getvalue(), media_type="image/jpeg")


@router.get("/library/assets/{asset_id}/exif")
def asset_exif(asset_id: str, api=Depends(backend)):
    with checked():
        row = api.library.asset(asset_id)
        return read_exif(api.library.root / row["file_path"])


@router.post("/library/assets/{asset_id}/open")
def open_asset(asset_id: str, api=Depends(backend)):
    with checked(), master_slot:
        row = api.library.asset(asset_id)
        with (api.library.root / row["file_path"]).open("rb") as stream:
            s = store.create(stream,row["original_name"])
        with s.lock:
            if row["recipe_json"]:
                s.tables.update(api.library.recipe_tables(asset_id))
                s.commit(json.loads(row["recipe_json"]), "恢复照片库配方。")
            return dict(s.payload(True),asset_id=asset_id)


@router.patch("/library/assets/{asset_id}")
def edit_asset(asset_id: str, edit: Edit, api=Depends(backend)):
    tables = {}
    if edit.recipe and (edit.recipe.lut_id or edit.recipe.reference_id):
        if edit.session_id:
            s = session(edit.session_id)
            with s.lock:
                tables = s.tables.copy()
        else:
            # Existing clients submit only the recipe. Resource IDs are session-generated UUIDs.
            with store.lock:
                sessions = list(store.sessions.values())
            for s in sessions:
                with s.lock:
                    tables.update({k:s.tables[k] for k in (edit.recipe.lut_id,edit.recipe.reference_id)
                                   if k in s.tables})
    with checked():
        return api.library.update(asset_id, edit.rating, edit.favorite,
                                  edit.recipe.model_dump() if edit.recipe else None, tables)


@router.delete("/library/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: str, api=Depends(backend)):
    with checked():
        api.library.delete(asset_id)
    return Response(status_code=204)


@router.get("/sync/usb/devices")
def devices(api=Depends(backend)):
    with checked():
        return api.usb.devices()


@router.get("/sync/usb/dates")
def camera_dates(device_path: str, api=Depends(backend)):
    with checked():
        return api.usb.capture_dates(device_path)


@router.post("/sync/usb/import", status_code=202)
def usb_import(body: USB, background: BackgroundTasks, api=Depends(backend)):
    job = str(uuid4())
    def run():
        try:
            api.usb.import_device(body.device_path, api.library, [d.isoformat() for d in body.dates],
                                  body.skip_existing, job)
        except Exception as exc:
            api.library.events.publish("sync_done",job_id=job,added=0,skipped=0,failed=1,
                                       errors=[dict(error=str(exc))])
    background.add_task(run)
    return dict(job_id=job)


@router.post("/sync/folder")
def folder_import(body: Folder, api=Depends(backend)):
    with checked():
        return import_from_folder(body.folder_path,api.library)


@router.get("/sync/ftp/status")
def ftp_status(api=Depends(backend)):
    return api.ftp.status()


@router.post("/sync/ftp/start")
def ftp_start(body: FTP, api=Depends(backend)):
    with checked():
        return api.ftp.start(**(body.model_dump() | {"password":body.password.get_secret_value()}))


@router.post("/sync/ftp/stop")
def ftp_stop(api=Depends(backend)):
    return api.ftp.stop()


@router.post("/sync/ptpip/connect")
def ptpip_connect(body: PtpConnect, api=Depends(backend)):
    with checked():
        host = ip_address(body.host.strip())
        if host.is_global or host.is_multicast or host.is_unspecified or "\0" in body.deviceName:
            raise ValueError("请输入相机的局域网 IP 地址和有效设备名称")
        return api.ptpip.connect(str(host), body.port, body.deviceName)


@router.post("/sync/ptpip/disconnect")
def ptpip_disconnect(api=Depends(backend)):
    return api.ptpip.disconnect()


@router.get("/sync/ptpip/status")
def ptpip_status(api=Depends(backend)):
    return api.ptpip.status()


@router.get("/sync/ptpip/photos")
def ptpip_photos(format: Literal["all", "jpeg", "raw"] = "all",
                 limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0),
                 api=Depends(backend)):
    with checked():
        return api.ptpip.list_photos(format, limit, offset)


@router.get("/sync/ptpip/thumb/{handle}")
def ptpip_thumb(handle: PtpHandle, large: bool = False, api=Depends(backend)):
    with checked():
        return Response(bytes(api.ptpip.thumb(handle, large)), media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})


@router.get("/sync/ptpip/preview/{handle}")
def ptpip_preview(handle: PtpHandle, mode: Literal["preview_fhd", "original", "embedded", "archive"] = "preview_fhd",
                  api=Depends(backend)):
    with checked():
        row, data, preview = api.ptpip.fetch(handle, mode)
        mime = "image/x-nikon-nef" if row["isRaw"] and not preview else "image/jpeg"
        return Response(bytes(data), media_type=mime,
                        headers={"Cache-Control": "no-store", "X-PicTune-Preview": str(int(preview))})


class Z30SlotWrite(Input):
    slot: int = Field(ge=1, le=9, strict=True)
    payloadBase64: str = Field(max_length=824)
    force: bool = False
    expectedBase64: str | None = Field(default=None, max_length=824)


class Z30Restore(Input):
    slot: int = Field(ge=1, le=9, strict=True)
    backupFile: str = Field(max_length=80)
    force: bool = False
    expectedBase64: str | None = Field(default=None, max_length=824)


@router.get("/sync/ptpip/z30/slots")
def ptpip_z30_slots(api=Depends(backend)):
    with checked():
        return api.ptpip.read_picture_control_slots()


@router.post("/sync/ptpip/z30/write")
def ptpip_z30_write(body: Z30SlotWrite, api=Depends(backend)):
    with checked():
        data = base64.b64decode(body.payloadBase64, validate=True)
        expected = None if body.expectedBase64 is None else base64.b64decode(body.expectedBase64, validate=True)
        return api.ptpip.write_picture_control_slot(body.slot, data, body.force, expected)


@router.get("/sync/ptpip/z30/backups")
def ptpip_z30_backups(api=Depends(backend)):
    with checked():
        return api.ptpip.list_picture_control_backups()


@router.post("/sync/ptpip/z30/restore")
def ptpip_z30_restore(body: Z30Restore, api=Depends(backend)):
    with checked():
        expected = None if body.expectedBase64 is None else base64.b64decode(body.expectedBase64, validate=True)
        return api.ptpip.restore_picture_control_backup(body.slot, body.backupFile, body.force, expected)


@router.post("/sync/ptpip/import")
def ptpip_import(body: PtpImport, api=Depends(backend)):
    job = str(uuid4())
    assets, errors = [], []
    status = api.ptpip.status()
    if status["state"] != "connected":
        raise HTTPException(503, "请先连接 Z30 相机")
    origin = f"ptpip/{status['host']}/{status['port']}"
    for handle in dict.fromkeys(body.handles):
        try:
            row, data, _ = api.ptpip.fetch(handle, "archive", connection=status["connectionId"])
            filename = PureWindowsPath(row["filename"]).name
            if (not filename or filename != row["filename"] or
                    any(ch in '<>:"/\\|?*' or ord(ch) < 32 for ch in filename)):
                raise ValueError("相机返回了无效的照片文件名")
            with TemporaryDirectory(dir=api.library.staging_root) as temp:
                path = Path(temp) / filename
                path.write_bytes(data)
                assets.append(api.library.ingest_file(path, "wifi_z30", camera_model=status["cameraName"],
                                                       source_root=origin, capture_date=row["captureDate"]))
        except (ValueError, RuntimeError, OSError) as exc:
            errors.append(dict(handle=handle, error=str(exc)))
    added = sum(asset["added"] for asset in assets)
    result = dict(job_id=job, added=added, skipped=len(assets)-added, failed=len(errors), errors=errors)
    api.library.events.publish("sync_done", **result)
    return dict(result, assets=assets)


async def stream_events(bus):
    with bus.subscribe() as queue:
        yield ": connected\n\n"
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), 15)
            except TimeoutError:
                yield ": heartbeat\n\n"
            else:
                yield f"event: {event['type']}\ndata: {json.dumps(event,ensure_ascii=False)}\n\n"


@router.get("/sync/events")
async def events(api=Depends(backend)):
    return StreamingResponse(stream_events(api.library.events), media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@router.get("/nikon/recipes")
def recipes(api=Depends(backend)):
    return api.library.recipes()


@router.post("/nikon/cubes/import")
def upload_cube(file: UploadFile=File(...), api=Depends(backend)):
    with checked():
        name = Path(file.filename or "").name
        if Path(name).suffix.lower() != ".cube":
            raise ValueError("请选择 .cube 文件")
        data = file.file.read(32 * MAX_PC + 1)
        if len(data) > 32 * MAX_PC:
            raise HTTPException(413, "色表超过 32 MB")
        CubeLUT(data.decode("utf-8-sig"))
        folder = api.library.root / "cubes"
        folder.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=api.library.staging_root) as stage:
            staged = Path(stage) / "table.cube"
            staged.write_bytes(data)
            dest = folder / (str(uuid4()) + "-" + name)
            staged.replace(dest)
        return {"file": dest.relative_to(api.library.root).as_posix()}


@router.post("/nikon/recipes/import")
def upload_pc(file: UploadFile=File(...), api=Depends(backend)):
    with checked():
        data = file.file.read(32*MAX_PC+1)
        if len(data)>32*MAX_PC:
            raise HTTPException(413, "配方包过大")
        result = import_recipes(file.filename or "",data,api.library)
        if not result["imported"]:
            raise HTTPException(422, result)
        return result


def attachment(data, report=None, ext="NP3"):
    if report and report["target"] == "ncp":
        ext = "NCP"
    headers = {"Content-Disposition":f'attachment; filename="PICCON01.{ext}"'}
    if report:
        headers["X-Nikon-Report"] = json.dumps(report,ensure_ascii=True,separators=(",",":"))
    return Response(data, media_type="application/octet-stream", headers=headers)


@router.get("/nikon/recipes/{recipe_id}/download")
def download(recipe_id: str, target: Target | None=None, api=Depends(backend)):
    with checked():
        original = api.library.pc_bytes(recipe_id)
        spec = parse_nikon_pc(original)
        if not target:
            return attachment(original,ext="NCP" if spec.format=="ncp" else "NP3")
        return attachment(*export_with_report(spec,spec.name,target))


@router.post("/session/{sid}/apply-np3/{recipe_id}")
def apply_pc(sid: str, recipe_id: str, api=Depends(backend)):
    s = session(sid)
    with checked(), s.lock:
        spec = parse_nikon_pc(api.library.pc_bytes(recipe_id))
        s.commit(np3_to_recipe_patch(spec), "应用尼康配方 " + spec.name)
        return s.payload()


@router.post("/session/{sid}/export-np3")
def export_pc(sid: str, body: Export, api=Depends(backend)):
    s = session(sid)
    with checked(), s.lock:
        data, report = export_with_report(s.recipe, body.name, body.target, s.tables)
        report["recipe_id"] = api.library.save_pc(data,"exported")
        return attachment(data,report)

