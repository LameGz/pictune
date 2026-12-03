"""Build the same offline Pocket app for FastAPI, Pages and Capacitor (stdlib only)."""
import argparse
import base64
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
    for name in ("offline_engine.js", "np3_browser.js", "z30_curve.js", "exif_frame.js",
                 "cull_engine.js", "icon-192.png", "icon-512.png", "icon.svg"):
        paths[name] = STATIC / name
    for folder in ("film_pack", "nikon_cloud_pack", "nikon_gr_pack", "z30_tone_pack"):
        for p in (ASSETS / folder).iterdir():
            if p.is_file():
                name = p.with_suffix(".bin").name if p.suffix == ".gz" else p.name
                paths[f"assets/{folder}/{name}"] = p
    result = {key: path.read_bytes() for key, path in paths.items()}
    # Read the tiny camera files together on startup (one request on slow card/HTTP storage).
    nikon = []
    for folder, category in (("nikon_cloud_pack", "cloud"), ("nikon_gr_pack", "gr")):
        prefix = f"assets/{folder}/"
        for row in json.loads(result[prefix + "catalog.json"]):
            nikon.append(dict(row, category=category, data=base64.b64encode(
                result[prefix + row["file"]]).decode("ascii")))
    result["cloud.json"] = json.dumps(nikon, ensure_ascii=False, separators=(",", ":")).encode()
    prefix = "assets/film_pack/"
    films = json.loads(result[prefix + "catalog.json"])
    for row in films:
        row["path"] = prefix + Path(row["file"]).with_suffix(".bin").name
    result["films.json"] = json.dumps(films, ensure_ascii=False).encode()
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
