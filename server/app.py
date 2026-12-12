import json
import mimetypes
import os
import platform
import re
import shutil
import subprocess
import uuid
from functools import lru_cache
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from threading import Semaphore

import cv2
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from retouch_pipeline.config import RetouchConfig,ROOT,SPEC
from retouch_pipeline.runner import FILES,generate_demo_image,run_pipeline
from scripts.build_mobile_app import resources as pocket_resources
from scripts.gear_pack import BUNDLED_WORKER_ASSETS, PACK, bundled_catalog
from .studio import router as studio_router, store
from .sync_cloud import router as sync_router
from .z30 import router as z30_router


@asynccontextmanager
async def lifespan(app):
    store.warm_samples()
    try:
        yield
    finally:
        if hasattr(app.state, "sync_cloud"):
            app.state.sync_cloud.ftp.stop()
            await run_in_threadpool(app.state.sync_cloud.ptpip.disconnect)

RUNS = ROOT/"runs"
app = FastAPI(title="光影工作台", version="3.0", lifespan=lifespan)
app.include_router(studio_router)
app.include_router(sync_router)
app.include_router(z30_router)
# Static deployments may opt into access from an explicitly trusted frontend.
origins = [s.strip() for s in os.getenv("PICTUNE_WEB_ORIGINS", "").split(",") if s.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])
for collection in ("film_luts", "nikon_recipes"):
    app.mount("/static/assets/" + collection,
              StaticFiles(directory=ROOT/"retouch_pipeline/assets"/collection), name=collection)
if PACK.is_file():
    @app.get("/static/sw-assets.js")
    def gear_worker_assets():
        return Response(BUNDLED_WORKER_ASSETS, media_type="text/javascript")

    @app.get("/static/composer/catalog.json")
    def gear_catalog():
        return Response(bundled_catalog(), media_type="application/json")

    @app.get("/static/composer/gear.ptgear")
    def gear_assets():
        return FileResponse(PACK, media_type="application/octet-stream")

app.mount("/static", StaticFiles(directory=ROOT/"server/static", html=True), name="static")
slot = Semaphore(1)


mobile_files = lru_cache(maxsize=1)(pocket_resources)


@app.get("/mobile")
def mobile_entry():
    return RedirectResponse("/mobile/")


@app.get("/mobile/{asset:path}")
def mobile(asset: str):
    key = asset or "index.html"
    data = mobile_files(with_gear=PACK.is_file()).get(key)
    if data is None:
        raise HTTPException(404)
    mime = "text/javascript" if key.endswith(".js") else mimetypes.guess_type(key)[0]
    return Response(data, media_type=mime or "application/octet-stream")


@app.get("/studio")
def desktop():
    return RedirectResponse("/static/")


@app.get("/")
def index(request: Request):
    phone = re.search(r"Android|iPhone|Mobile", request.headers.get("user-agent", ""), re.I)
    return RedirectResponse("/mobile/" if phone else "/static/")


@app.get("/architecture")
def architecture():
    return FileResponse(ROOT/"ai_retouch_pipeline.html",media_type="text/html")


@app.get("/api/spec")
def spec():
    return SPEC


@lru_cache(maxsize=1)
def hardware():
    try:
        torch_version = version("torch")
    except PackageNotFoundError:
        torch_version = None
    gpu = None
    try:
        flags = getattr(subprocess,"CREATE_NO_WINDOW",0)
        result = subprocess.run(["nvidia-smi","--query-gpu=name,memory.total","--format=csv,noheader"],
                                capture_output=True,timeout=3,creationflags=flags)
        if result.returncode==0:
            gpu = result.stdout.decode(errors="replace").strip()
    except (OSError,subprocess.TimeoutExpired):
        pass
    return dict(python=platform.python_version(),opencv=cv2.__version__,torch=torch_version,
                cpu=platform.processor() or platform.machine(),cpu_threads=os.cpu_count(),gpu=gpu)


@app.get("/api/health")
def health():
    return dict(status="ok",backend="fast",device="cpu",**hardware())


def store_upload(upload, dest):
    with dest.open("wb") as stream:
        shutil.copyfileobj(upload.file,stream,length=1024*1024)


def execute(cfg,image=None,subject_mask=None):
    job = uuid.uuid4().hex
    dest = RUNS/job
    with slot:
        dest.mkdir(parents=True)
        try:
            source = dest/("input.image" if image else "demo_source.tif")
            if image:
                store_upload(image, source)
            else:
                generate_demo_image(source)
            mask = None
            if subject_mask:
                mask = dest/"subject.mask"
                store_upload(subject_mask,mask)
            report = run_pipeline(source,dest,cfg,mask)
        except (ValueError, OSError, cv2.error, Image.DecompressionBombError) as exc:
            shutil.rmtree(dest)
            raise HTTPException(422,f"无法处理图像或蒙版：{exc}") from exc
        except Exception:
            shutil.rmtree(dest)
            raise
    return dict(job_id=job,files={n:f"/api/jobs/{job}/files/{n}" for n in sorted(FILES) if (dest/n).is_file()},
                qa_report=report)


@app.post("/api/retouch")
def retouch(image: UploadFile=File(...),params: str=Form("{}"),subject_mask: UploadFile|None=File(None)):
    try:
        config = RetouchConfig.model_validate_json(params)
    except ValidationError as exc:
        raise HTTPException(422,str(exc)) from exc
    return execute(config,image,subject_mask)


@app.post("/api/demo")
def demo(config: RetouchConfig=RetouchConfig()):
    return execute(config)


@app.get("/api/jobs/{job_id}/files/{filename}")
def artifact(job_id:str,filename:str):
    if not re.fullmatch(r"[0-9a-f]{32}",job_id) or filename not in FILES:
        raise HTTPException(404,"产物不存在")
    path = RUNS/job_id/filename
    if not path.is_file():
        raise HTTPException(404,"产物不存在")
    if filename.endswith(".tif"):
        return FileResponse(path,media_type="image/tiff",filename=filename)
    return FileResponse(path)
