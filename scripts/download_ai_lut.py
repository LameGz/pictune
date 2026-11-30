"""Install the official paired sRGB checkpoints locally for research."""
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

DEST = Path(__file__).resolve().parents[1] / "models" / "adaptive_3dlut"
BASE = "https://raw.githubusercontent.com/HuiZeng/Image-Adaptive-3DLUT/master/pretrained_models/sRGB/"
FILES = {"LUTs.pth": 1294452, "classifier.pth": 1083261}


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=DEST) as tmp:
        for name, size in FILES.items():
            path = Path(tmp) / name
            with urlopen(BASE + name, timeout=60) as source, path.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            if path.stat().st_size != size:
                raise ValueError(f"官方文件大小与已验证版本不符，请核实来源后重试：{name}")
        for name in FILES:
            (Path(tmp) / name).replace(DEST / name)
    print(f"已准备两份 FiveK sRGB 研究权重：{DEST}")


if __name__ == "__main__":
    main()
