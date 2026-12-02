"""Build the self-contained PicTune web directory using only the standard library."""
import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "server" / "static"


def build(destination):
    destination = Path(destination).resolve()
    catalog = json.loads((STATIC / "offline_manifest.json").read_text(encoding="utf-8"))
    distribution = {p.relative_to(STATIC): p for p in STATIC.rglob("*")
                    if p.is_file() and "mobile" not in p.relative_to(STATIC).parts}
    assets = [asset["path"] for kind in ("film_luts", "nikon_recipes") for asset in catalog[kind]]
    for relative in assets + catalog["credits"]:
        distribution[Path(relative)] = ROOT / "retouch_pipeline" / relative
    for relative, src in distribution.items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != src.read_bytes():
            shutil.copyfile(src, target)
    from build_mobile_app import build as build_mobile
    build_mobile(destination / "mobile")
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist_offline")
    print(build(parser.parse_args().output))
