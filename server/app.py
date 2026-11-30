import json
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
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import ValidationError

from retouch_pipeline.config import RetouchConfig,ROOT,SPEC
from retouch_pipeline.runner import FILES,generate_demo_image,run_pipeline
from .studio import router as studio_router, store


@asynccontextmanager
async def lifespan(app):
    store.warm_samples()
    yield

RUNS = ROOT/"runs"
app = FastAPI(title="光影工作台", version="3.0", lifespan=lifespan)
app.include_router(studio_router)
app.mount("/static", StaticFiles(directory=ROOT/"server/static"), name="static")
slot = Semaphore(1)


@app.get("/")
def index():
    return FileResponse(ROOT/"server/static/index.html",media_type="text/html")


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
