"""Read and write Wili's BILD v6 files using only the Python standard library."""
import json
import struct
from pathlib import Path

SYMBOL_NAMES_JSON = Path(__file__).resolve().with_name("symbol-names.json")


def parse_build_bin(data: bytes) -> dict:
    off = 0

    def rd(fmt: str):
        nonlocal off
        vals = struct.unpack_from("<" + fmt, data, off)
        off += struct.calcsize("<" + fmt)
        return vals[0] if len(vals) == 1 else vals

    def rstr() -> str:
        return rd(f"{rd('I')}s").decode("utf-8")

    magic = rd("4s")
    if magic != b"BILD":
        raise ValueError(f"Expected BILD magic, got {magic!r}")
    version, sym_cnt, frame_cnt = rd("III")
    if version != 6:
        raise ValueError(f"Expected BILD v6, got {version}")
    name = rstr()
    atlases = [rstr() for _ in range(rd("I"))]
    symbols = []
    for _ in range(sym_cnt):
        sh, fcnt = rd("II")
        frames = []
        for _ in range(fcnt):
            vals = rd("IIffffII")
            frames.append(dict(zip(
                ("frame", "duration", "x", "y", "w", "h", "vertex_start", "vertex_count"),
                vals,
            )))
        symbols.append({"hash": sh, "frames": frames})
    vertices = [rd("ffffff") for _ in range(rd("I"))]
    stored_names = {}
    if off < len(data):
        for _ in range(rd("I")):
            k = rd("I")
            stored_names[k] = rstr()
    if off != len(data):
        raise ValueError(f"Trailing bytes in build.bin: {off} != {len(data)}")
    known = {int(k): v for k, v in json.loads(SYMBOL_NAMES_JSON.read_text(encoding="utf-8")).items()}
    names = {**known, **stored_names}
    for sym in symbols:
        sym["name"] = names.get(sym["hash"], f"hash_{sym['hash']}")
    return {
        "name": name,
        "version": version,
        "atlases": atlases,
        "symbols": symbols,
        "vertices": vertices,
        "stored_names": stored_names,
    }


def serialize_build_bin(build: dict) -> bytes:
    data = bytearray()

    def wr(fmt: str, *values):
        data.extend(struct.pack("<" + fmt, *values))

    def wstr(val: str):
        enc = val.encode("utf-8")
        wr("I", len(enc))
        data.extend(enc)

    total_frames = sum(len(s["frames"]) for s in build["symbols"])
    wr("4sIII", b"BILD", 6, len(build["symbols"]), total_frames)
    wstr(build["name"])
    wr("I", len(build["atlases"]))
    for a in build["atlases"]:
        wstr(a)
    for sym in build["symbols"]:
        wr("II", sym["hash"], len(sym["frames"]))
        for fr in sym["frames"]:
            wr(
                "IIffffII",
                fr["frame"],
                fr["duration"],
                fr["x"],
                fr["y"],
                fr["w"],
                fr["h"],
                fr["vertex_start"],
                fr["vertex_count"],
            )
    wr("I", len(build["vertices"]))
    for v in build["vertices"]:
        wr("ffffff", *v)
    wr("I", len(build["stored_names"]))
    for k, v in build["stored_names"].items():
        wr("I", k)
        wstr(v)
    return bytes(data)
