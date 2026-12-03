"""Disk-backed originals, previews and Nikon Picture Controls."""
import asyncio
from contextlib import contextmanager
from datetime import datetime
import io
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import threading
from uuid import uuid4

from PIL import Image, ImageOps

from .raw_io import RAW_FORMATS, rawpy
from .recipe import RecipeV2

MEDIA = RAW_FORMATS | {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "pictune.db"
BUILTINS = Path(__file__).parent / "assets" / "nikon_recipes"


class EventBus:
    def __init__(self):
        self._lock = threading.Lock()
        self._listeners = {}

    @contextmanager
    def subscribe(self):
        queue = asyncio.Queue(maxsize=256)
        with self._lock:
            self._listeners[queue] = asyncio.get_running_loop()
        try:
            yield queue
        finally:
            with self._lock:
                self._listeners.pop(queue, None)

    def publish(self, event, **payload):
        def deliver(queue):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait({"type": event, **payload})

        with self._lock:
            for queue, loop in self._listeners.items():
                if not loop.is_closed():
                    loop.call_soon_threadsafe(deliver, queue)


def identical(left, right):
    with left.open("rb") as a, right.open("rb") as b:
        while chunk := a.read(1024 * 1024):
            if chunk != b.read(len(chunk)):
                return False
        return not b.read(1)


def photo_preview(path, target, edge=400):
    timestamp = datetime.fromtimestamp(path.stat().st_mtime)
    model = ""
    image = None
    try:
        with Image.open(path) as source:
            exif = source.getexif()
            nested = exif.get_ifd(0x8769)
            model = str(exif.get(272, "")).strip("\0 ")
            for candidate in (nested.get(36867), exif.get(36867), nested.get(36868), exif.get(306)):
                try:
                    timestamp = datetime.strptime(str(candidate).strip("\0 "), "%Y:%m:%d %H:%M:%S")
                    break
                except ValueError:
                    continue
            width, height = source.size
            # Raw TIFF containers often expose a single-channel mosaic through Pillow.
            if path.suffix.lower() not in RAW_FORMATS or source.format not in ("TIFF", None):
                source.load()
                image = ImageOps.exif_transpose(source).convert("RGB")
    except (OSError, ValueError, SyntaxError):
        if path.suffix.lower() not in RAW_FORMATS:
            raise ValueError("无法解码照片") from None
    if image is None:
        if rawpy is None:
            raise ValueError("读取 RAW 预览需要 rawpy")
        try:
            with path.open("rb") as stream, rawpy.imread(stream) as raw:
                width, height = raw.sizes.width, raw.sizes.height
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(io.BytesIO(thumb.data)) as embedded:
                            image = ImageOps.exif_transpose(embedded).convert("RGB")
                    else:
                        image = Image.fromarray(thumb.data)
                except (rawpy.LibRawError, OSError):
                    image = None
                if image is None or (edge > 400 and max(image.size) < min(edge, max(width, height))):
                    half = edge <= max(width, height) // 2
                    image = Image.fromarray(raw.postprocess(half_size=half, use_camera_wb=True))
        except rawpy.LibRawError as exc:
            raise ValueError("无法解码 RAW") from exc
    image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    image.convert("RGB").save(target, format="JPEG", quality=94 if edge > 400 else 85)
    return timestamp.isoformat(timespec="seconds"), model, width, height


class PhotoLibrary:
    def __init__(self, db_path=DEFAULT_DB, library_dir=None):
        self.db_path = Path(db_path)
        self.root = Path(library_dir or self.db_path.parent / "library").resolve()
        self.staging_root = self.root / ".staging"
        self.staging_root.mkdir(parents=True, exist_ok=True)
        (self.root / ".thumbs").mkdir(exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.events = EventBus()
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS assets (
                    id TEXT PRIMARY KEY, source_kind TEXT NOT NULL, camera_model TEXT,
                    original_name TEXT, relative_source_path TEXT, file_path TEXT UNIQUE,
                    file_size INTEGER NOT NULL, media_type TEXT, pair_key TEXT, shot_at TEXT,
                    width INTEGER, height INTEGER, rating INTEGER DEFAULT 0 CHECK(rating BETWEEN 0 AND 5),
                    favorite INTEGER DEFAULT 0, thumb_path TEXT, recipe_json TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS asset_size ON assets(file_size);
                CREATE INDEX IF NOT EXISTS asset_pairs ON assets(pair_key,media_type);
                CREATE TABLE IF NOT EXISTS nikon_recipes (
                    id TEXT PRIMARY KEY, name TEXT, format TEXT, source TEXT, raw_bytes BLOB,
                    parsed_json TEXT, tags TEXT, favorite INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS recipe_tables (
                    asset TEXT REFERENCES assets(id) ON DELETE CASCADE, id TEXT, data BLOB NOT NULL,
                    PRIMARY KEY(asset,id));

            """)
        labels = {"kodak-portra-400":"柔暖人像", "kodak-gold-200":"复古金黄", "fuji-velvia-50":"浓烈风光",
                  "fuji-provia-100f":"清透自然", "cinestill-800t":"青橙电影", "kodak-ektar-100":"鲜明胶片"}
        for file in sorted(BUILTINS.glob("*.NP3")):
            self.save_pc(file.read_bytes(), "builtin", "builtin-" + file.stem, [labels[file.stem]])

        from .nikon_np3 import bundled_cloud_recipes, bundled_gr_recipes
        for item, raw in chain(bundled_cloud_recipes(), bundled_gr_recipes()):
            self.save_pc(raw, item["source"], item["id"], item["tags"])

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.db_path, timeout=60)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def match_file(self, path, db):
        for row in db.execute("SELECT * FROM assets WHERE file_size=?", (path.stat().st_size,)):
            if identical(path, self.root / row["file_path"]):
                return dict(row, added=False)
        return None

    def ingest_file(self, path, source_kind="upload", relative_source_path=None,
                    camera_model="", source_root="", capture_date=""):
        path = Path(path)
        relative = Path(relative_source_path or path.name)
        if path.suffix.lower() not in MEDIA or relative.name != path.name:
            raise ValueError("无效的媒体名称或格式")
        if source_kind not in {"usb_z30", "wifi_z30", "ftp", "folder", "upload"}:
            raise ValueError("未知来源")
        with TemporaryDirectory(dir=self.staging_root) as temp:
            staged = Path(temp) / path.name
            before = path.stat()
            shutil.copy2(path, staged)
            size = staged.stat().st_size
            after = path.stat()
            if size != before.st_size or size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
                raise ValueError("源照片仍在写入，请完成传输后重试")
            if size == 0:
                raise ValueError("照片为空")
            thumb = Path(temp) / "thumbnail.tmp"
            created = []
            try:
                with self.connection(write=True) as db:
                    existing = self.match_file(staged, db)
                    if existing:
                        return existing
                    shot, model, width, height = photo_preview(staged, thumb)
                    if capture_date:
                        shot = datetime.fromisoformat(capture_date).isoformat(timespec="seconds")
                    day = shot[:10]
                    folder = self.root / day
                    folder.mkdir(exist_ok=True)
                    key = str(uuid4())
                    dest = folder / path.name
                    while True:
                        try:
                            # Same volume. Link creation publishes atomically and never overwrites.
                            os.link(staged, dest)
                            break
                        except FileExistsError:
                            dest = folder / f"{path.stem}_{uuid4().hex[:12]}{path.suffix}"
                    created.append(dest)
                    preview = self.root / ".thumbs" / f"{key}.jpg"
                    os.link(thumb, preview)
                    created.append(preview)
                    media = "raw" if path.suffix.lower() in RAW_FORMATS else "photo"
                    origin = (Path(source_root) / relative.parent).as_posix().casefold()
                    group = json.dumps([origin, day, path.stem.casefold()], ensure_ascii=False)
                    # A wrapped filename can occur twice on the same day. Reuse only
                    # an unpaired opposite-format capture, preferring the nearest time.
                    slot = db.execute("""SELECT pair_key FROM assets WHERE
                        (pair_key=? OR substr(pair_key,1,length(?)+1)=? || '#')
                        GROUP BY pair_key HAVING count(*)=1 AND min(media_type)<>?
                        ORDER BY abs(julianday(min(shot_at))-julianday(?)),pair_key LIMIT 1""",
                                      (group,group,group,media,shot)).fetchone()
                    if slot:
                        group = slot[0]
                    elif db.execute("SELECT 1 FROM assets WHERE pair_key=?", (group,)).fetchone():
                        group += "#" + key
                    db.execute("""INSERT INTO assets (id,source_kind,camera_model,original_name,
                        relative_source_path,file_path,file_size,media_type,pair_key,shot_at,width,height,thumb_path)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                               (key, source_kind, model or camera_model, path.name, relative.as_posix(),
                                dest.relative_to(self.root).as_posix(), size, media, group, shot, width,
                                height, preview.relative_to(self.root).as_posix()))
                    row = dict(db.execute("SELECT * FROM assets WHERE id=?", (key,)).fetchone())
            except BaseException:
                for owned in created:
                    owned.unlink(missing_ok=True)
                raise
        self.events.publish("asset_added", asset=row)
        return dict(row, added=True)

    def asset(self, key):
        with self.connection() as db:
            row = db.execute("SELECT * FROM assets WHERE id=?", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            return dict(row)

    def assets(self, date=None, favorite=None, min_rating=0, search=""):
        sql = """SELECT a.*, (SELECT json_group_array(b.id) FROM assets b
            WHERE b.pair_key=a.pair_key AND b.media_type<>a.media_type) AS paired_ids
            FROM assets a WHERE rating>=? AND instr(lower(original_name || ' ' || camera_model),lower(?))>0"""
        args = [min_rating, search]
        if date:
            sql += " AND substr(shot_at,1,10)=?"
            args.append(date)
        if favorite is not None:
            sql += " AND favorite=?"
            args.append(favorite)
        with self.connection() as db:
            return [dict(r, paired_ids=json.loads(r["paired_ids"])) for r in
                    db.execute(sql + " ORDER BY shot_at DESC, id", args)]

    def dates(self):
        with self.connection() as db:
            return [dict(r) for r in db.execute("""SELECT substr(shot_at,1,10) AS date,count(*) AS count
                FROM assets GROUP BY date ORDER BY date DESC""")]

    def recipe_tables(self, key):
        from .color import CubeLUT
        from .color_transfer import Distribution
        import numpy as np
        with self.connection() as db:
            result = {}
            for row in db.execute("SELECT id,data FROM recipe_tables WHERE asset=?", (key,)):
                with np.load(io.BytesIO(row["data"]), allow_pickle=False) as data:
                    if "table" in data:
                        obj = CubeLUT.from_table(data["table"])
                        obj.low, obj.scale = data["low"], data["scale"]
                    else:
                        obj = Distribution(data["mean"], data["covariance"])
                    result[row["id"]] = obj
            return result

    def update(self, key, rating=None, favorite=None, recipe=None, tables=None):
        encoded = RecipeV2.model_validate(recipe).model_dump_json() if recipe is not None else None
        with self.connection(write=True) as db:
            if not db.execute("""UPDATE assets SET rating=coalesce(?,rating),favorite=coalesce(?,favorite),
                recipe_json=coalesce(?,recipe_json) WHERE id=?""", (rating, favorite, encoded, key)).rowcount:
                raise KeyError(key)
            if recipe is not None:
                import numpy as np
                from .color import CubeLUT
                ids = {recipe.get(k) for k in ("lut_id","reference_id")} - {None}
                stored = {r[0] for r in db.execute("SELECT id FROM recipe_tables WHERE asset=?", (key,))}
                for table_id in ids - stored:
                    obj = (tables or {}).get(table_id)
                    if obj is None:
                        raise ValueError("保存带 LUT 或参考图的配方需要对应修图会话")
                    fields = (dict(table=obj.table,low=obj.low,scale=obj.scale) if isinstance(obj,CubeLUT)
                              else dict(mean=obj.mean,covariance=obj.covariance))
                    buffer = io.BytesIO()
                    np.savez_compressed(buffer, **fields)
                    db.execute("INSERT INTO recipe_tables VALUES (?,?,?)", (key,table_id,buffer.getvalue()))
                for unused in stored - ids:
                    db.execute("DELETE FROM recipe_tables WHERE asset=? AND id=?", (key,unused))
        return self.asset(key)

    def delete(self, key):
        with TemporaryDirectory(dir=self.staging_root) as temp:
            moved = []
            try:
                with self.connection(write=True) as db:
                    row = db.execute("SELECT * FROM assets WHERE id=?", (key,)).fetchone()
                    if not row:
                        raise KeyError(key)
                    for field in ("file_path", "thumb_path"):
                        src, dest = self.root / row[field], Path(temp) / field
                        src.rename(dest)
                        moved.append((src, dest))
                    db.execute("DELETE FROM assets WHERE id=?", (key,))
            except BaseException:
                for src, dest in moved:
                    dest.rename(src)
                raise

    def save_pc(self, data, source="imported", key=None, tags=()):
        from .nikon_np3 import parse_nikon_pc
        spec = parse_nikon_pc(data)
        key = key or str(uuid4())
        with self.connection(write=True) as db:
            db.execute("""INSERT INTO nikon_recipes
                (id,name,format,source,raw_bytes,parsed_json,tags) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(id) DO NOTHING""", (key, spec.name, spec.format, source, data,
                                                 spec.model_dump_json(), json.dumps(tags, ensure_ascii=False)))
        return key

    def recipes(self):
        with self.connection() as db:
            return [dict(r, parsed_json=json.loads(r["parsed_json"]), tags=json.loads(r["tags"])) for r in
                    db.execute("""SELECT id,name,format,source,parsed_json,tags,favorite,created_at
                        FROM nikon_recipes ORDER BY source,name""")]

    def pc_bytes(self, key):
        with self.connection() as db:
            row = db.execute("SELECT raw_bytes FROM nikon_recipes WHERE id=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            return row[0]

