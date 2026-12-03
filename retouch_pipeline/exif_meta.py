"""Read a GPS-free subset of EXIF and Nikon MakerNote from JPEG and TIFF/NEF."""

import re
import struct

_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
_FIELDS = dict(make=0x010F, model=0x0110, orientation=0x0112, lensModel=0xA434,
               focalLength=0x920A, focalLength35mm=0xA405, fNumber=0x829D,
               exposureTime=0x829A, iso=0x8827, dateTimeOriginal=0x9003)
# Nikon lookup constants from fpexif (MIT), see server/static/mobile/NikonLensData-MIT.txt.
_LENS_KEYS = (
    bytes.fromhex(
        "c1bf6d0d59c5139d83616b4fc77f3d3d5359e3c7e92f95a7951fdf7f2b29c70d"
        "df07ef71893d133d3b13fb0d89c1651fb30d6b29e3fbefa36b477f9535a7474f"
        "c7f1599535112961f13db32b0d4389c19d9d8965f1e9dfbf3d7f5397e5e99517"
        "1d3d8bfbc7e367a707f171a753b52989e52ba71729e94fc5656d6bef0d89492f"
        "b34353651d49a3138959ef6bef651d0b5913e34f9db329432b071d95595947fb"
        "e5e961472f357f177fef7f959571d3a30b71a3ad0b3bb5fba3bf4f831dade92f"
        "7165a3e507353d0db5e9e5473b9def35a3bfb3df53d397534971073561712f43"
        "2f11df1797fb953b7f6bd325bfadc7c5c5b58bef2fd3076b25499525496d71c7"
    ),
    bytes.fromhex(
        "a7bcc9ad91df85e5d478d517467c294c4d03e925681186b3bdf76f6122a22634"
        "2abe1e4614689d4418c240f47e5f1bad0b94b667b40be1ea959c66dce75d6c05"
        "dad5df7aeff6db1f824cc06847a1bdee3950564adddfa5f8c6daca90ca01429d"
        "8b0c7343750594de24b38034e52cdc9b3fca3345d0db5ff552c321dae222726b"
        "3ed05ba8878c065d0fdd091993d0b9fc8b0f8460331c9b45f1f0a3943a127733"
        "4d4478283c9efd655716946bfb59d0c82236dbd2639843a1048786f7a626bbd6"
        "594dbf6a2eaa2befe678b64ee02fdc7cbe5719327e2ad0b8ba29003c527da849"
        "3b2deb2549faa3aa39a7c5a7501136fbc6674af5a512657eb0dfaf4eb3617f2f"
    ),
)
_LENS_NAMES = {
    1: "NIKKOR Z 24-70mm f/4 S",
    2: "NIKKOR Z 14-30mm f/4 S",
    4: "NIKKOR Z 35mm f/1.8 S",
    8: "NIKKOR Z 58mm f/0.95 S Noct",
    9: "NIKKOR Z 50mm f/1.8 S",
    11: "NIKKOR Z DX 16-50mm f/3.5-6.3 VR",
    12: "NIKKOR Z DX 50-250mm f/4.5-6.3 VR",
    13: "NIKKOR Z 24-70mm f/2.8 S",
    14: "NIKKOR Z 85mm f/1.8 S",
    15: "NIKKOR Z 24mm f/1.8 S",
    16: "NIKKOR Z 70-200mm f/2.8 VR S",
    17: "NIKKOR Z 20mm f/1.8 S",
    18: "NIKKOR Z 24-200mm f/4-6.3 VR",
    21: "NIKKOR Z 50mm f/1.2 S",
    22: "NIKKOR Z 24-50mm f/4-6.3",
    23: "NIKKOR Z 14-24mm f/2.8 S",
    24: "NIKKOR Z MC 105mm f/2.8 VR S",
    25: "NIKKOR Z 40mm f/2",
    26: "NIKKOR Z DX 18-140mm f/3.5-6.3 VR",
    27: "NIKKOR Z MC 50mm f/2.8",
    28: "NIKKOR Z 100-400mm f/4.5-5.6 VR S",
    29: "NIKKOR Z 28mm f/2.8",
    30: "NIKKOR Z 400mm f/2.8 TC VR S",
    31: "NIKKOR Z 24-120mm f/4 S",
    32: "NIKKOR Z 800mm f/6.3 VR S",
    35: "NIKKOR Z 28-75mm f/2.8",
    36: "NIKKOR Z 400mm f/4.5 VR S",
    37: "NIKKOR Z 600mm f/4 TC VR S",
    38: "NIKKOR Z 85mm f/1.2 S",
    39: "NIKKOR Z 17-28mm f/2.8",
    40: "NIKKOR Z 26mm f/2.8",
    41: "NIKKOR Z DX 12-28mm f/3.5-5.6 PZ VR",
    42: "NIKKOR Z 180-600mm f/5.6-6.3 VR",
    43: "NIKKOR Z DX 24mm f/1.7",
    44: "NIKKOR Z 70-180mm f/2.8",
    45: "NIKKOR Z 600mm f/6.3 VR S",
    46: "NIKKOR Z 135mm f/1.8 S Plena",
    47: "NIKKOR Z 35mm f/1.2 S",
    48: "NIKKOR Z 28-400mm f/4-8 VR",
    49: "NIKKOR Z 28-135mm f/4 PZ",
    50: "NIKKOR Z 24-70mm f/2.8 S II",
    51: "NIKKOR Z 35mm f/1.4",
    52: "NIKKOR Z 50mm f/1.4",
    54: "NIKKOR Z 70-200mm f/2.8 VR S II",
    57: "NIKKOR Z 24-105mm f/4-7.1",
    2305: "Laowa FFII 10mm F2.8 C&D Dreamer",
    32768: "NIKKOR Z 400mm f/2.8 TC VR S TC-1.4x",
    32769: "NIKKOR Z 600mm f/4 TC VR S TC-1.4x",
}


def _text(raw):
    return bytes(raw).split(b"\0", 1)[0].decode("utf-8", errors="replace").strip()


def _tiff_payload(data):
    if bytes(data[:2]) != b"\xff\xd8":
        return data
    cursor = 2
    while cursor + 4 <= len(data) and data[cursor] == 0xFF:
        cursor += 1
        marker = data[cursor]
        if marker == 0xFF:
            continue
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(data[cursor + 1:cursor + 3], "big")
        start, end = cursor + 3, cursor + 1 + length
        if length < 2 or end > len(data):
            break
        if marker == 0xE1 and length >= 8 and bytes(data[start:start + 6]) == b"Exif\0\0":
            return data[start + 6:end]
        cursor = end
    return data[:0]


class _Tiff:
    def __init__(self, data):
        self.data = data
        order = bytes(data[:2])
        if len(data) < 8 or order not in (b"II", b"MM"):
            raise ValueError("Invalid TIFF header")
        self.order = "<" if order == b"II" else ">"
        magic, first = struct.unpack_from(self.order + "HI", data, 2)
        if magic != 42:
            raise ValueError("Invalid TIFF magic")
        self.root = self.ifd(first)

    def ifd(self, offset):
        tags = {}
        if not isinstance(offset, int) or not 0 < offset <= len(self.data) - 2:
            return tags
        count = struct.unpack_from(self.order + "H", self.data, offset)[0]
        if offset + 2 + count * 12 > len(self.data):
            return tags
        for start in range(offset + 2, offset + 2 + count * 12, 12):
            tag, kind, n, value = struct.unpack_from(self.order + "HHII", self.data, start)
            length = n * _SIZES.get(kind, 0)
            if not length:
                continue
            begin = start + 8 if length <= 4 else value
            if begin + length <= len(self.data):
                tags[tag] = (kind, n, self.data[begin:begin + length])
        return tags

    def value(self, entry):
        if not entry:
            return None
        kind, _, data = entry
        if kind == 2:
            return _text(data)
        if kind in (3, 4, 9):
            return struct.unpack_from(self.order + {3: "H", 4: "I", 9: "i"}[kind], data)[0]
        if kind in (5, 10):
            a, b = struct.unpack_from(self.order + ("II" if kind == 5 else "ii"), data)
            return a / b if b else None
        return data[0]


def _lens_name(data, nikon, count):
    serial = nikon.value(nikon.root.get(0x001D))
    if (len(data) < 50 or count is None or not isinstance(serial, str)
            or not re.fullmatch(r"[0-9]{1,12}", serial) or bytes(data[:4]) not in (b"0800", b"0801", b"0802")):
        return None
    key = (count ^ (count >> 8) ^ (count >> 16) ^ (count >> 24)) & 255
    step, stream = _LENS_KEYS[0][int(serial) & 255], _LENS_KEYS[1][key]
    lens_id = 0
    for at in range(4, 50):
        stream = (stream + step * (0x60 + at - 4)) & 255
        if at >= 48:
            lens_id |= (data[at] ^ stream) << (8 * (at - 48))
    return _LENS_NAMES.get(lens_id)


def parse_exif(data):
    """Read camera and exposure fields from bytes, returning present fields only."""
    try:
        tiff = _Tiff(_tiff_payload(memoryview(data)))
    except ValueError:
        return {}
    exif = tiff.ifd(tiff.value(tiff.root.get(0x8769)))
    meta = {}
    for field, tag in _FIELDS.items():
        value = tiff.value(exif.get(tag) or tiff.root.get(tag))
        if value is not None and value != "":
            meta[field] = value
    note_entry = exif.get(0x927C)
    if not note_entry:
        return meta
    note = note_entry[2]
    if bytes(note[:7]) != b"Nikon\0\x02":
        return meta
    try:
        nikon = _Tiff(note[10:])
    except ValueError:
        return meta
    for field, tag in (("totalShutterCount", 0x00A7), ("mechanicalShutterCount", 0x0037)):
        entry = nikon.root.get(tag)
        if entry and entry[:2] == (4, 1):
            meta[field] = nikon.value(entry)
    pc = nikon.root.get(0x0023, (None, None, b""))[2]
    version = _text(pc[:4])
    if re.fullmatch(r"[0-9]{4}", version):
        meta["pictureControlVersion"] = version
        offset = 8 if version in ("0300", "0301") else 4
        if name := _text(pc[offset:offset + 20]):
            meta["pictureControl"] = name
    lens = nikon.root.get(0x0098, (None, None, b""))[2]
    version = _text(lens[:4])
    if re.fullmatch(r"[0-9]{4}", version):
        meta["lensDataVersion"] = version
        if not meta.get("lensModel"):
            if name := _lens_name(lens, nikon, meta.get("totalShutterCount")):
                meta["lensModel"] = name
    return meta


def read_exif(path):
    """Read only the leading metadata region of a JPEG or NEF on disk."""
    with open(path, "rb") as stream:
        return parse_exif(stream.read(1024 * 1024))
