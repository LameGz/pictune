"""Rebuild the local evidence panels from the audited CURL examples and optional RAW."""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retouch_pipeline import color_transfer
from retouch_pipeline.color import display_transform, linear_to_srgb, proxy_codes
from retouch_pipeline.presets import STYLES, film_table
from retouch_pipeline.raw_io import decode
from retouch_pipeline.studio_engine import SessionStore


def photo(rgb):
    return Image.fromarray(np.rint(np.clip(rgb, 0, 1)*255).astype(np.uint8))


def panel(path, images, names, columns):
    w = max(im.width for im in images)
    h = max(im.height for im in images)
    canvas = Image.new("RGB", (w*columns, (h+30)*((len(images)+columns-1)//columns)), "#17191b")
    for i, (im, name) in enumerate(zip(images, names)):
        x, y = i%columns*w, i//columns*(h+30)
        canvas.paste(im, (x+(w-im.width)//2, y+(h-im.height)//2))
        ImageDraw.Draw(canvas).text((x+10, y+h+6), name, fill="white")
    canvas.save(path, quality=95, subsampling=0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("examples", type=Path, help="CURL/adobe5k_dpe/curl_example_test_input")
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path, default=Path("runs/v3_visual_proof"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    store = SessionStore()
    def open_sample(prefix):
        path = next(args.examples.glob(prefix+"*.png"))
        with path.open("rb") as f:
            return store.create(f, path.name)
    def original(s):
        return photo(linear_to_srgb(s.frame.linear))
    def proof(s, preset):
        s.commit({"preset_id":preset}, preset)
        return photo(s.result.rgb)
    portrait = open_sample("a4723")
    panel(args.out/"proof_ai_auto.jpg", [original(portrait), proof(portrait, "ai_auto")],
          ["Original / a4723", "AI Auto / 80%"], 2)
    street = open_sample("a4714")
    styles = ["portra_portrait", "gold_film", "velvia_landscape"]
    panel(args.out/"proof_film_styles.jpg", [original(street)] + [proof(street,p) for p in styles],
          ["Original / a4714", "Kodak Portra 400", "Kodak Gold 200", "Fujifilm Velvia 50"], 2)
    lake = open_sample("a3102")
    target_path = next(args.examples.parent.joinpath("curl_example_test_output").glob("a3232*.png"))
    target, _ = decode(target_path)
    lake.tables["example"] = color_transfer.measure(target)
    # Isolate the effect of MKL from that of the default AI look.
    lake.commit({"strength":0,"reference_id":"example","reference_strength":85}, "参考图 85%")
    panel(args.out/"proof_reference_match.jpg", [original(lake),photo(linear_to_srgb(target)),photo(lake.result.rgb)],
          ["Original / a3102", "Reference / a3232 Expert C", "Reference match / 85%"], 3)
    metrics = {"proof_sources":[portrait.name, street.name, lake.name, target_path.name]}
    before = linear_to_srgb(street.frame.linear)
    variants = {}
    for key in STYLES:
        street.commit({"preset_id": key}, key)
        after = street.result.rgb
        diff = after - before
        newly_white = (after.min(-1) > .996) & (before.min(-1) <= .996)
        newly_black = (after.max(-1) < .004) & (before.max(-1) >= .004)
        variants[key] = dict(mean_abs_codes=round(float(np.abs(diff).mean()*255), 2),
                             psnr_db=round(float(-10*np.log10(np.mean(diff**2))), 2),
                             new_endpoint_pct=round(float((newly_white|newly_black).mean()*100), 2))
    metrics["street_vs_original"] = variants
    metrics["portrait_engine"] = portrait.result.color_engine
    if args.raw:
        with args.raw.open("rb") as f:
            s = store.create(f, args.raw.name)
        pixels = proxy_codes(display_transform(s.frame.linear))
        panel(args.out/"proof_raw_ai_auto.jpg", [Image.fromarray(pixels), photo(s.result.rgb)],
              ["Camera development / "+s.meta["camera_model"], "AI Auto / 80%"], 2)
        draws = []
        for _ in range(5):
            s.preview(s.recipe)
            draws.append(round(s.seconds*1000, 2))
        start = time.perf_counter()
        encoded = s.export("tiff16")
        elapsed = time.perf_counter()-start
        decoded = cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_UNCHANGED)
        metrics["raw"] = dict(source=s.name, size=s.size, proxy_size=s.frame.linear.shape[1::-1],
            camera=s.meta["camera_model"], fallback=s.meta["fallback_embedded_jpeg"],
            superwhite=s.meta["has_superwhite"], preview_ms=draws, median_ms=statistics.median(draws),
            tiff_seconds=round(elapsed, 3), tiff_bytes=len(encoded), tiff_dtype=str(decoded.dtype),
            tiff_levels=int(np.unique(decoded[:,:,1]).size))
    pixels = cv2.resize(proxy_codes(street.frame.linear), (1280, 853))
    lut = film_table("kodak-gold-200")
    lut.apply(pixels, 100)
    samples = []
    for _ in range(9):
        start = time.perf_counter()
        lut.apply(pixels, 100)
        samples.append(round(1000*(time.perf_counter()-start), 2))
    metrics["glassmeter_1280x853_rgb8_ms"] = samples
    metrics["glassmeter_median_ms"] = statistics.median(samples)
    text = json.dumps(metrics, ensure_ascii=False, indent=2)
    (args.out/"measurements.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
