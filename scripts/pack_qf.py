"""Rebuild the optional Qingkuangying browser bundle from its plugin js directory.

Usage: python scripts/pack_qf.py PATH_TO_JS PATH_TO_TERSER_CLI
Requires Node and terser 5 for repacking only. Normal Pocket builds use the bundled bytes.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys


def pack(folder, terser):
    def source(name):
        return (folder / (name + ".js")).read_text("utf-8-sig")

    presets = json.loads(source("presets-bundle").split("=", 1)[1].strip().rstrip(";"))
    presets = [p for p in presets if p.get("puzzle", {}).get("layout") != "flow"]
    assert len(presets) == 91
    engine = source("engine").split("// ── 拼图渲染")[0]
    engine = engine[:engine.index("function renderAiLayerStyle")] + engine[engine.index("function layerCornerRadii"):]
    engine = engine[:engine.index("if (aiLayersOf(template) && window.AiLayers)")] + engine[engine.index("const pfStyle = template.photoFrameStyle"):]
    engine += "\nwindow.__render=renderToCanvas;window.photoSrc=photoSrc;window.drawCornerDecor=drawCornerDecor;"
    styles = source("engine-styles")
    # The plugin invents example camera settings when metadata is missing.
    # Never print its simulated exposures, or silently return an unframed export.
    a = styles.index("function cameraFor")
    b = styles.index("const rnd = javaRandom", a)
    head = styles[a:b].replace("if (camHasData(exif)) {", "{")
    for value in ("50mm", "f/2.8", "ISO 400", "1/125"):
        head = head.replace("|| '" + value + "'", "|| ''")
    styles = styles[:a] + head + styles[styles.index("\n    }", b):]
    a = styles.index("console.error('[engine-styles] 风格渲染失败:")
    styles = styles[:a] + "throw e;" + styles[styles.index("\n        }", a):]
    styles = styles.replace("const NOW = new Date();", "let NOW;").replace(
        "function renderPhotoFrame(app) {", "function renderPhotoFrame(app) { NOW = app.date;")
    styles = styles.replace("new Date()", "NOW")
    code = "\n;".join([source("focal-eq"), source("style-caps"), engine, styles])
    mini = subprocess.run(["node", terser, "-c", "-m"], input=("(function(){\n" + code +
                          "\n})();").encode(), stdout=subprocess.PIPE, check=True).stdout
    payload = mini + b";window.QF_PRESETS=" + json.dumps(
        presets, ensure_ascii=False, separators=(",", ":")).encode()
    target = Path(__file__).resolve().parents[1] / "server/static/mobile/qf_engine.bin"
    data = gzip.compress(payload, mtime=0)
    if not target.exists() or target.read_bytes() != data:
        target.write_bytes(data)
    print(len(data), "bytes")


if __name__ == "__main__":
    pack(Path(sys.argv[1]), sys.argv[2])
