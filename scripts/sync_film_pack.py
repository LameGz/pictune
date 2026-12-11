"""Convert the 30 GlassMeter sRGB cubes to PicTune PLUT and verify source accuracy."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import sys
from urllib.request import urlopen

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from retouch_pipeline.color import CubeLUT

UPSTREAM = "https://raw.githubusercontent.com/TrondW/glassmeter-film-looks/main/"
DEST = ROOT / "retouch_pipeline/assets/film_pack"
GLASSMETER_SOURCE = "TrondW/glassmeter-film-looks"
LIMIT = 0.5 / 255
FILMS = {
    # Slug: (Chinese display name, English name, temperature, scene tags)
    "fuji-acros-100-ii": ("富士 ACROS 100 II", "Fujifilm ACROS 100 II", "mono", "建筑 街拍"),
    "fuji-industrial-100": ("富士业务卷 Industrial 100", "Fujifilm Industrial 100", "cool", "日常 街拍"),
    "fuji-pro-400h": ("富士 Pro 400H", "Fujifilm Pro 400H", "cool", "人像 自然光"),
    "fuji-provia-100f": ("富士 Provia 100F", "Fujifilm Provia 100F", "neutral", "风光 日常"),
    "fuji-superia-xtra-400": ("富士 Superia X-TRA 400", "Fujifilm Superia X-TRA 400", "neutral", "街拍 日常"),
    "fuji-velvia-100": ("富士 Velvia 100", "Fujifilm Velvia 100", "neutral", "风光 植被"),
    "fuji-velvia-50": ("富士 Velvia 50", "Fujifilm Velvia 50", "neutral", "风光 山野"),
    "kodak-colorplus-200": ("柯达 ColorPlus 200", "Kodak ColorPlus 200", "warm", "日光 街拍"),
    "kodak-ektachrome-e100": ("柯达 Ektachrome E100", "Kodak Ektachrome E100", "cool", "风光 旅行"),
    "kodak-ektar-100": ("柯达 Ektar 100", "Kodak Ektar 100", "warm", "旅行 风光"),
    "kodak-gold-200": ("柯达 Gold 200", "Kodak Gold 200", "warm", "日光 街拍"),
    "kodak-portra-160": ("柯达 Portra 160", "Kodak Portra 160", "warm", "肤色 人像"),
    "kodak-portra-400": ("柯达 Portra 400", "Kodak Portra 400", "warm", "肤色 人像"),
    "kodak-portra-800": ("柯达 Portra 800", "Kodak Portra 800", "warm", "人像 弱光"),
    "kodak-ultramax-400": ("柯达 UltraMax 400", "Kodak UltraMax 400", "warm", "旅行 日常"),
    "cinestill-50d": ("CineStill 50D", "CineStill 50D", "neutral", "日光 电影感"),
    "cinestill-400d": ("CineStill 400D", "CineStill 400D", "warm", "街拍 电影感"),
    "cinestill-800t": ("CineStill 800T", "CineStill 800T", "cool", "夜景 钨丝灯"),
    "kodak-double-x-v2": ("柯达 Double-X", "Kodak Double-X", "mono", "街拍 电影感"),
    "kodak-tmax-100-v2": ("柯达 T-Max 100", "Kodak T-Max 100", "mono", "细节 建筑"),
    "kodak-tmax-400-v2": ("柯达 T-Max 400", "Kodak T-Max 400", "mono", "街拍 纪实"),
    "kodak-tmax-p3200": ("柯达 T-Max P3200", "Kodak T-Max P3200", "mono", "夜景 弱光"),
    "kodak-trix-400-v2": ("柯达 Tri-X 400", "Kodak Tri-X 400", "mono", "街拍 纪实"),
    "ilford-delta-100-v2": ("伊尔福 Delta 100", "Ilford Delta 100", "mono", "细节 风光"),
    "ilford-delta-3200-v2": ("伊尔福 Delta 3200", "Ilford Delta 3200", "mono", "夜景 弱光"),
    "ilford-delta-400": ("伊尔福 Delta 400", "Ilford Delta 400", "mono", "纪实 人像"),
    "ilford-fp4-125-v2": ("伊尔福 FP4 Plus 125", "Ilford FP4 Plus 125", "mono", "风光 日光"),
    "ilford-hp5-400-v2": ("伊尔福 HP5 Plus 400", "Ilford HP5 Plus 400", "mono", "街拍 纪实"),
    "ilford-panf-50": ("伊尔福 Pan F Plus 50", "Ilford Pan F Plus 50", "mono", "明亮日光 细节"),
    "ilford-xp2-super-400": ("伊尔福 XP2 Super 400", "Ilford XP2 Super 400", "mono", "人像 日常"),
}
BRANDS = {"fuji": "Fujifilm", "kodak": "Kodak", "cinestill": "CineStill", "ilford": "Ilford"}


def fetch(path):
    with urlopen(UPSTREAM + path, timeout=60) as response:
        return response.read()


def source_cube(slug, source_dir=None):
    name = slug + ".cube"
    return (source_dir / name).read_bytes() if source_dir else fetch("luts/cube-srgb-33/" + name)


def encode(cube, monochrome=False, *, cross_axis=False):
    if (cube.table.shape != (33, 33, 33, 3) or np.any(cube.low) or np.any(cube.scale != 32)
            or not np.isfinite(cube.table).all() or cube.table.min() < 0 or cube.table.max() > 1):
        raise ValueError("PLUT requires a 33³ sRGB cube in the 0–1 domain")
    table = cube.table
    if monochrome:
        if np.ptp(table, axis=-1).max() >= LIMIT:
            raise ValueError("Monochrome cube has unexpected chroma")
        # The upstream ASCII export rounds some neutral samples differently by channel.
        table = np.repeat(table.mean(axis=-1, keepdims=True), 3, axis=-1)
    values = np.rint(table * 4095).astype(np.uint16)
    # Red is the fastest axis. Restart the predictor for each row and store byte planes.
    delta = np.diff(values, axis=2, prepend=np.zeros_like(values[:, :, :1]))
    if cross_axis:
        # Mixed differences concentrate smooth print transforms around zero.
        # Zigzag packs the signed residuals into the low byte plane.
        delta = np.diff(delta, axis=1, prepend=np.zeros_like(delta[:, :1]))
        delta = np.diff(delta, axis=0, prepend=np.zeros_like(delta[:1]))
        delta = (delta << 1) ^ (delta.view(np.int16) >> 15).astype(np.uint16)
    header = b"PLUT" + bytes((33, 16, 2 if cross_axis else 1, 12))
    payload = (delta & 255).astype(np.uint8).tobytes() + (delta >> 8).astype(np.uint8).tobytes()
    return gzip.compress(header + payload, compresslevel=9, mtime=0)


def catalog_entry(slug, info):
    name, english, temperature, scenes = info
    brand = slug.split("-", 1)[0]
    mono = temperature == "mono"
    categories = [brand] if not mono or brand == "fuji" else []
    if mono:
        categories.append("mono")
    return dict(id=slug, name=name, name_en=english, brand=BRANDS[brand], categories=categories,
                temperature=temperature, monochrome=mono, size=33, scenes=scenes.split(),
                tags=["胶片 LUT", "黑白" if mono else "彩色"], file=slug + ".lut3d.gz",
                creator="GlassMeter by Glass Works", source=GLASSMETER_SOURCE)


def sync(source_dir=None, save_sources=None, check=False):
    def process(row):
        source = save_sources / (row["id"] + ".cube") if save_sources else None
        raw = source.read_bytes() if source and source.is_file() and not source_dir else (
            source_cube(row["id"], source_dir))
        cube = CubeLUT(raw.decode("utf-8"))
        path = DEST / row["file"]
        old = path.read_bytes() if path.exists() else None
        packed = old if check else encode(cube, row["monochrome"])
        decoded = CubeLUT.from_plut(packed)
        error = float(np.max(np.abs(cube.table - decoded.table)))
        if error >= LIMIT:
            raise ValueError(f"{row['id']}: source error {error}")
        if source:
            write(source, raw)
        if not check and packed != old:
            path.write_bytes(packed)
        return len(packed), error

    catalog = [catalog_entry(slug, info) for slug, info in FILMS.items()]
    DEST.mkdir(parents=True, exist_ok=True)
    if save_sources:
        save_sources.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(process, catalog))
    if not check:
        catalog_path = DEST / "catalog.json"
        if catalog_path.is_file():
            catalog.extend(row for row in json.loads(catalog_path.read_bytes())
                           if row["source"] != GLASSMETER_SOURCE)
        write(catalog_path, (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode())
        write(DEST / "LICENSE.txt", fetch("LICENSE"))
    sizes, errors = zip(*results)
    print(f"{len(sizes)} LUTs, {sum(sizes):,} bytes, {min(sizes):,}–{max(sizes):,} each, "
          f"maximum source error {max(errors):.9f}")


def write(path, data):
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Read original cubes from a local directory")
    parser.add_argument("--save-sources", type=Path, help="Keep downloaded originals for later verification")
    parser.add_argument("--check", action="store_true", help="Compare the committed pack with the original cubes")
    args = parser.parse_args()
    sync(args.source_dir, args.save_sources, args.check)
