"""Build the same offline Pocket app for FastAPI, Pages and Capacitor (stdlib only)."""
import argparse
import base64
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "server/static"
MOBILE = STATIC / "mobile"
ASSETS = ROOT / "retouch_pipeline/assets"


def resources():
    paths = {p.relative_to(MOBILE).as_posix(): p for p in MOBILE.rglob("*") if p.is_file()}
    # Android's asset packager expands files ending in .gz and strips that suffix.
    paths["nikon_preview.bin"] = paths.pop("nikon_preview.gz")
    for name in ("offline_engine.js", "np3_browser.js", "icon-192.png", "icon-512.png", "icon.svg"):
        paths[name] = STATIC / name
    for folder in ("film_luts", "nikon_recipes", "nikon_cloud_pack"):
        for p in (ASSETS / folder).iterdir():
            if p.is_file():
                paths[f"assets/{folder}/{p.name}" + (".bin" if p.suffix == ".cube" else "")] = p
    paths["offline_manifest.json"] = STATIC / "offline_manifest.json"
    result = {}
    for key, path in paths.items():
        raw = path.read_bytes()
        result[key] = gzip.compress(raw, compresslevel=9, mtime=0) if path.suffix == ".cube" else raw
    # Read the tiny camera files together on startup (one request on slow card/HTTP storage).
    cloud = json.loads(result["assets/nikon_cloud_pack/catalog.json"])
    result["cloud.json"] = json.dumps([dict(row, data=base64.b64encode(
        result["assets/nikon_cloud_pack/" + row["file"]]).decode("ascii")) for row in cloud],
        ensure_ascii=False, separators=(",", ":")).encode()
    library = json.loads(result.pop("offline_manifest.json"))
    for row in library["film_luts"]:
        row["path"] += ".bin"
    result["films.json"] = json.dumps(library["film_luts"], ensure_ascii=False).encode()
    worker = result["sw.js"].decode()
    # Time-based release identifier keeps old and new offline installs separate.
    version = max([Path(__file__).stat().st_mtime_ns] + [p.stat().st_mtime_ns for p in paths.values()])
    result["sw.js"] = worker.replace("__RELEASE__", json.dumps(str(version))).replace(
        "__PRECACHE__", json.dumps(sorted(k for k in result if k != "sw.js"))).encode()
    return result


def build(destination):
    files = resources()
    total = sum(map(len, files.values()))
    if total >= 4_000_000:
        raise ValueError(f"Pocket 静态包超过 4 MB ({total} bytes)")
    for key, data in files.items():
        target = destination / key
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist_mobile")
    args = parser.parse_args()
    print(f"{args.output}: {build(args.output):,} bytes")
