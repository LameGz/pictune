"""Build a local PicTune asset pack from a known GearLab tree, without running upstream code."""

import argparse
import io
import json
import re
import urllib.request
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

REVISION = "7c73eb80d2f092665b7a84c3e5c9ad78092ffcfd"
ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "server/static/composer/catalog.json"
PACK = ROOT / "data" / f"GearLab-{REVISION[:8]}.ptgear"


def number(term):
    numerator, _, denominator = term.strip().partition("/")
    return round(float(numerator) / float(denominator or "1"), 8)


def collect(read):
    data = bytearray()
    cameras, stocks, fonts = [], [], []

    def append(path):
        asset = read("assets/" + path)
        position = len(data)
        data.extend(asset)
        return {"file": path, "offset": position, "size": len(asset)}

    for line in read("lib/domain/catalog.dart").decode().splitlines():
        spec = re.match(r"\s*_([df])\('([\w-]+)', '(.*?)', '(.*?)', ([\d /]+)", line)
        if not spec:
            continue
        kind, key, brand, model, aspect = spec.groups()
        filename = re.search(r"asset: 'assets/cameras/([\w.-]+)'", line)
        part = append("cameras/" + (filename[1] if filename else key + ".webp"))
        camera = dict(part, id=key, brand=brand, model=model, aspect=number(aspect))
        if kind == "d":
            rect = re.search(r"fromLTWH\((.*?)\)", line)[1]
            camera["screen"] = [number(t) for t in rect.split(",")]
            inset = re.search(r"screenInset: ([\d.]+)", line)
            camera["inset"] = float(inset[1]) if inset else 0.06
        finish = re.search(r"CameraFinish\.(\w+)", line)
        if finish:
            camera["finish"] = finish[1]
        cameras.append(camera)

    for family in ("Montserrat", "Lora", "JetBrainsMono"):
        for style in ("Regular", "Bold", "Italic"):
            fonts.append(dict(append(f"fonts/{family}-{style}.ttf"), family=family, style=style))

    source = read("lib/domain/film_edge_renderer.dart").decode().replace("\r\n", "\n")
    for values in re.findall(r"FilmStockSpec\(\s*id:(.*?)\n    \),", source, re.DOTALL):
        info = dict(re.findall(r"(\w+): (.*?),\n", values + "\n"))
        stock = {
            "name": info["displayName"].strip("'"),
            "brand": info["brandLine"].strip("'"),
            "tag": info["codeTag"].strip("'"),
            "category": info["category"].split(".")[-1],
            "layout": info["layout"].split(".")[-1],
            "dx": int(info["dxBits"], 16),
        }
        for key in ("marking", "base", "fog"):
            stock[key] = "#" + info[key + "Color"][-7:-1]
        stocks.append(stock)
    if (len(cameras), sum("screen" in row for row in cameras), len(stocks)) != (95, 81, 25):
        raise ValueError("Unexpected catalog. Check the GearLab revision.")
    return {
        "revision": REVISION,
        "sha256": sha256(data).hexdigest(),
        "size": len(data),
        "cameras": cameras,
        "fonts": fonts,
        "stocks": stocks,
    }, data


def build(source=None, *, update_index=False):
    if source:
        index, data = collect(lambda path: (source / "flutter_app" / path).read_bytes())
    else:
        url = f"https://codeload.github.com/vacate0506/GearLab/zip/{REVISION}"
        with (
            urllib.request.urlopen(url, timeout=120) as response,
            ZipFile(io.BytesIO(response.read())) as archive,
        ):
            index, data = collect(lambda path: archive.read(f"GearLab-{REVISION}/flutter_app/{path}"))
    if update_index:
        INDEX.write_text(
            json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
        )
    if index != json.loads(INDEX.read_bytes()):
        raise ValueError("GearLab pack differs from the pinned catalog. No files installed.")
    PACK.parent.mkdir(exist_ok=True)
    temp = PACK.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(PACK)
    return PACK


def bundled_catalog():
    catalog = json.loads(INDEX.read_bytes())
    if PACK.stat().st_size != catalog["size"] or sha256(PACK.read_bytes()).hexdigest() != catalog["sha256"]:
        raise ValueError("Invalid GearLab pack. Run python scripts/gear_pack.py again.")
    return json.dumps(dict(catalog, bundled=True), ensure_ascii=False, separators=(",", ":")).encode()


BUNDLED_WORKER_ASSETS = b'self.pictuneExtraFiles = ["composer/gear.ptgear"];\n'


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, help="Local checkout of vacate0506/GearLab (otherwise fetch pinned ZIP)"
    )
    parser.add_argument(
        "--update-index", action="store_true", help="Regenerate catalog when maintaining the pin"
    )
    args = parser.parse_args()
    print(build(args.source, update_index=args.update_index))
