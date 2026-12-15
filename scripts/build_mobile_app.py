"""Build the same offline Pocket app for FastAPI, Pages and Capacitor (stdlib only)."""
import argparse
import base64
import gzip
import json
from pathlib import Path

if __package__:
    from .gear_pack import PACK, bundled_catalog
else:
    from gear_pack import PACK, bundled_catalog

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "server/static"
MOBILE = STATIC / "mobile"
ASSETS = ROOT / "retouch_pipeline/assets"


def resources(*, with_gear=False, compact=False):
    paths = {p.relative_to(MOBILE).as_posix(): p for p in MOBILE.rglob("*") if p.is_file()}
    for asset in (STATIC / "composer").iterdir():
        if asset.is_file():
            paths["composer/" + asset.name] = asset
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
    if with_gear:
        result["composer/catalog.json"] = bundled_catalog()
        result["composer/gear.ptgear"] = PACK.read_bytes()
    # Pocket reads the lossless base64 payloads from cloud.json. Ship each recipe
    # only once, keeping catalog metadata and attribution files alongside it.
    nikon = []
    for folder, category in (("nikon_cloud_pack", "cloud"), ("nikon_gr_pack", "gr")):
        prefix = f"assets/{folder}/"
        for row in json.loads(result[prefix + "catalog.json"]):
            key = prefix + row["file"]
            data = result.pop(key) if compact else result[key]
            nikon.append(dict(row, category=category, data=base64.b64encode(data).decode("ascii")))
    result["cloud.json"] = json.dumps(nikon, ensure_ascii=False, separators=(",", ":")).encode()
    prefix = "assets/film_pack/"
    films = json.loads(result[prefix + "catalog.json"])
    for row in films:
        row["path"] = prefix + Path(row["file"]).with_suffix(".bin").name
    result["films.json"] = json.dumps(films, ensure_ascii=False, separators=(",", ":")).encode()
    if compact:
        # films.json is a superset of the film catalog. Retain both Nikon
        # catalogs since their original category differs from the app's.
        result.pop(prefix + "catalog.json")
        # The 121 preset records share long identical byte sequences. Compress
        # them together without re-encoding a single camera payload.
        key = "assets/z30_tone_pack/builtin_presets.json"
        pack = json.loads(result[key])
        rows = json.dumps(pack.pop("presets"), ensure_ascii=False, separators=(",", ":")).encode()
        pack["gzipRows"] = "assets/z30_tone_pack/rows.bin"
        result[pack["gzipRows"]] = gzip.compress(rows, mtime=0)
        result[key] = json.dumps(pack, ensure_ascii=False, separators=(",", ":")).encode()
        for key in ("manifest.json", "composer/catalog.json"):
            result[key] = json.dumps(json.loads(result[key]), ensure_ascii=False, separators=(",", ":")).encode()
    worker = result["sw.js"].decode()
    # Time-based release identifier keeps old and new offline installs separate.
    version = max([Path(__file__).stat().st_mtime_ns] + [p.stat().st_mtime_ns for p in paths.values()])
    release = str(version) + ("-gear" if with_gear else "")
    result["sw.js"] = worker.replace("__RELEASE__", json.dumps(release)).replace(
        "__PRECACHE__", json.dumps(sorted(k for k in result if k != "sw.js"))).encode()
    return result


def build(destination, *, with_gear=False):
    files = resources(with_gear=with_gear, compact=True)
    total = sum(map(len, files.values()))
    core = total - len(files.get("composer/gear.ptgear", b""))
    if core >= 4_000_000:
        raise ValueError(f"Pocket 静态包超过 4 MB ({core} bytes)")
    if not with_gear:
        (destination / "composer/gear.ptgear").unlink(missing_ok=True)
    # Remove redundant copies from older builds only when the bytes match.
    for folder in ("film_pack", "nikon_cloud_pack", "nikon_gr_pack"):
        for source in (ASSETS / folder).iterdir():
            if (folder != "film_pack" or source.name != "catalog.json") and source.suffix.lower() != ".np3":
                continue
            previous = destination / "assets" / folder / source.name
            if (previous.is_file() and not previous.resolve().is_relative_to(ASSETS.resolve())
                    and previous.read_bytes() == source.read_bytes()):
                previous.unlink()
    for key, data in files.items():
        target = destination / key
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist_mobile")
    parser.add_argument("--with-gear", action="store_true", help="Include the verified local camera and font pack")
    args = parser.parse_args()
    print(f"{args.output}: {build(args.output, with_gear=args.with_gear):,} bytes")
