"""Refresh the 32 camera files and join creator metadata using upstream cover IDs."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from retouch_pipeline.nikon_np3 import parse_nikon_pc

REPO = "Timor88/NikonNP3"
DEST = ROOT / "retouch_pipeline/assets/nikon_cloud_pack"


def fetch(url):
    with urlopen(url, timeout=45) as response:
        return response.read()


def category(name, tags):
    for key, pattern in [("cinema", "电影|Filmic|2383"), ("portrait", "Portrait|暖|粉色"),
                         ("vintage", "复古|胶片|Film|Vintage|颗粒"), ("color", "负片|撞色|色彩模式|青蓝")]:
        if re.search(pattern, name + tags, re.I):
            return key
    return "fresh"


def main():
    readme = fetch(f"https://raw.githubusercontent.com/{REPO}/main/README.md").decode()
    directory = json.loads(fetch(f"https://api.github.com/repos/{REPO}/contents/NP3?ref=main"))
    urls = {r["name"]: r["download_url"] for r in directory if r["name"].lower().endswith(".np3")}
    rows, names = {}, {}
    for line in readme.splitlines():
        match = re.search(r'NP3/covers/([A-Z0-9]+)\.JPG', line)
        if not match:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        key = match[1]
        if cells[0].startswith("`"):
            names[cells[0].strip("`")] = key
        elif len(cells) == 6:
            name = re.search(r'\*\*(.+?)\*\*', cells[1])[1]
            rows[key] = dict(name=name, creator=cells[2], category=category(name, cells[4]),
                             tags=cells[4].split("、"), scenes=cells[5].split("、"))
    if len(urls) != 32 or urls.keys() != names.keys():
        raise ValueError("上游文件与 README 对照表不一致")
    catalog = []
    with TemporaryDirectory() as temp, ThreadPoolExecutor(6) as pool:
        stage = Path(temp)
        for filename, data in zip(urls, pool.map(fetch, urls.values())):
            spec = parse_nikon_pc(data)
            (stage / filename).write_bytes(data)
            key = names[filename]
            catalog.append(dict(id="cloud-" + key, **rows[key], file=filename,
                                format=spec.version, source=REPO))
        (stage / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        subprocess.run(["node", str(ROOT / "scripts/bake_mobile_previews.mjs"), temp], check=True)
        notice = ["# 尼康云创配方署名", "", f"文件与目录来源 https://github.com/{REPO} 。",
                  "配方权利归原创作者及相应权利人。仅供个人学习和离线自用。公开分发或商用请自行取得授权。",
                  "标签和场景来自上游编辑整理。手机版类别由 PicTune 归纳。", ""]
        notice.extend(f"- {r['name']} — {r['creator']} （{r['file']}）" for r in catalog)
        (stage / "NOTICE.md").write_text("\n".join(notice)+"\n", encoding="utf8")
        DEST.mkdir(parents=True, exist_ok=True)
        for p in stage.iterdir():
            target = DEST / p.name
            data = p.read_bytes()
            if not target.exists() or target.read_bytes() != data:
                target.write_bytes(data)
    print(f"Validated {len(catalog)} camera recipes in Python and JavaScript")


if __name__ == "__main__":
    main()
