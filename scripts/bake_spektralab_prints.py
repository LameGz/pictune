"""Bake PicTune's display-sRGB film/print pairs using the external SpektraLab host."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from retouch_pipeline.color import CubeLUT, save_pixels
from scripts.sync_film_pack import DEST, encode

RENDERER_COMMIT = "44d05315268a1392f322b9503021b285cacd74ff"
SOURCE = "JamesQiu2005/SpektraLab"
PATCH = 9


def request(host, method, **params):
    # Protocol 1 has ordered requests and may interleave progress events.
    header = json.dumps(dict(id=1, method=method, params=params)).encode()
    host.stdin.write(struct.pack("<II", len(header), 0) + header)
    host.stdin.flush()
    while True:
        prefix = host.stdout.read(8)
        if len(prefix) != 8:
            raise RuntimeError(f"SpektraLab closed its stream during {method}")
        header_size, data_size = struct.unpack("<II", prefix)
        reply = json.loads(host.stdout.read(header_size))
        data = host.stdout.read(data_size)
        if "id" in reply:
            if not reply["ok"]:
                raise RuntimeError(f"{method}: {reply['error']}")
            return reply["result"], data


def sample_patches(host, path, codes, row):
    # Isolate patches from the scanner's edge sharpening. TIFF carries an sRGB
    # ICC profile; the host decodes it to linear ProPhoto before film exposure.
    chart = np.repeat(np.repeat(codes, PATCH, axis=0), PATCH, axis=1)
    save_pixels(path, chart)
    settings = dict(film_stock=row["film_stock"], print_stock=row["print_stock"],
                    input_color_space="ProPhoto RGB", input_cctf_decoding=False,
                    output_color_space="sRGB", output_cctf_encoding=True,
                    film_format_mm=200, auto_exposure=False, grain_active=False,
                    glare_active=False, halation_active=False, lens_blur_um=0, scanner_lens_blur=0)
    opened, _ = request(host, "open", path=str(path), params=settings)
    session = opened["session"]
    try:
        result, data = request(host, "render", session=session, tier="full", format="rgba16")
        image = result["image"]
        height, width = chart.shape[:2]
        if ((image["height"], image["width"], image["color_space"], image["format"])
                != (height, width, "sRGB", "rgba16")):
            raise ValueError(f"Unexpected SpektraLab output: {image}")
        rgba = np.frombuffer(data, "<u2").reshape(height, image["row_bytes"] // 8, 4)
        return rgba[PATCH//2::PATCH, PATCH//2:width:PATCH, :3].astype(np.float32) / 65535
    finally:
        request(host, "close", session=session)


def bake(package, check):
    build = json.loads((package / "host/windows-build.json").read_bytes())
    if build["commit"] != RENDERER_COMMIT:
        raise ValueError(f"Use the SpektraLab Windows build at {RENDERER_COMMIT}")
    rows = [r for r in json.loads((DEST / "catalog.json").read_bytes()) if r["source"] == SOURCE]
    if not rows:
        raise ValueError("No SpektraLab pairs in the film catalog")
    levels = np.rint(np.linspace(0, 65535, 33)).astype(np.uint16)
    red, green = np.meshgrid(levels, levels)
    probe = np.random.default_rng(2383).integers(0, 65536, (24, 24, 3), dtype=np.uint16)
    command = [package / "spektralab-host.exe", "--resources", package / "host/engine"]
    with TemporaryDirectory() as tmp, subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as host:
        try:
            path = Path(tmp) / "chart.tif"
            for row in rows:
                planes = []
                for blue in levels:
                    codes = np.stack((red, green, np.full_like(red, blue)), axis=-1)
                    planes.append(sample_patches(host, path, codes, row))
                reference = np.stack(planes)
                target = DEST / row["file"]
                packed = target.read_bytes() if check else encode(CubeLUT.from_table(reference), cross_axis=True)
                lut = CubeLUT.from_plut(packed)
                node_error = np.max(np.abs(lut.table - reference))
                direct = sample_patches(host, path, probe, row)
                error = np.abs(lut.apply(probe.astype(np.float32) / 65535) - direct) * 255
                print(f"{row['id']}: {len(packed):,} bytes, max node error {node_error:.6f}, "
                      f"held-out channel MAE {error.mean():.3f}/255, p99 {np.quantile(error, .99):.3f}/255")
                if node_error > 1 / 4095 or np.quantile(error, .99) > 2:
                    raise ValueError(f"{row['id']}: LUT differs from the reference render")
                if not check:
                    target.write_bytes(packed)
            request(host, "shutdown")
        finally:
            if host.poll() is None:
                host.stdin.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Extracted SpektraLab Windows 2.0.0-alpha.3 portable directory")
    parser.add_argument("--check", action="store_true", help="Compare shipped LUTs to fresh upstream renders")
    args = parser.parse_args()
    bake(args.package.resolve(), args.check)
