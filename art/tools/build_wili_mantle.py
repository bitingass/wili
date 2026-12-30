"""Bind Wili's shoulder mesh to the native-resolution original costume.

Use c2c6191's character archive. The cloth below the belt and every other
symbol keep their existing atlas coordinates and compression blocks.
"""
from __future__ import annotations

import argparse
from math import floor
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from build_wili_front_run_sprites import parse_build_bin, serialize_build_bin
from wili_mantle import BACK_FRAMES, BASE_FRAME, FRONT_FRAMES, attack_lifts, fit_mantle
from wili_mantle_atlas import ATLAS, FRAMES, SIZE, pack_atlas

ROOT = Path(__file__).resolve().parents[2]
SHEET = ROOT / "art/source/illustrations/body/torso-v1.png"
# Matching ink bounds in sprites/torso-{key}.png and the native sheet,
# measured in pixels (left, top, right, bottom, exclusive). Register the
# material once, independently of the cloth movement during attacks.
BOUNDS = {
    0: ((10, 7, 77, 123), (55, 99, 249, 375)),
    1: ((6, 6, 85, 119), (358, 97, 557, 363)),
    2: ((7, 5, 79, 119), (636, 101, 822, 374)),
    6: ((7, 7, 74, 129), (339, 429, 532, 700)),
    7: ((10, 8, 98, 134), (658, 429, 840, 707)),
    8: ((7, 7, 89, 128), (922, 429, 1108, 699)),
}
WAIST = -14.0


def _registration(key):
    (x, y, r, b), (left, top, right, bottom) = BOUNDS[key]
    dx, dy = (right-left)/(r-x), (bottom-top)/(b-y)
    return left-x*dx, top-y*dy, dx, dy


def _tile(key):
    x, y, _, _ = _registration(key)
    left, top = floor(x)-8, floor(y)-8
    return left, top, left+272, top+192


def _bind(vertices, frame, origin, key, bounds):
    _, y0, _, u0, v0, _ = origin
    limit = v0 - (WAIST - y0) / SIZE
    sx, sy, dx, dy = _registration(key)
    left, top, _, _ = _tile(key)
    u1, v1, u2, v2 = bounds
    start = frame["vertex_start"]
    count = frame["vertex_count"]
    moved = 0
    for i in range(start, start + count, 3):
        tri = vertices[i:i+3]
        if all(p[4] <= limit + 1e-7 for p in tri):
            continue
        if any(p[4] < limit - 1e-7 for p in tri):
            raise ValueError(f"Triangle crosses waist on torso {frame['frame']}")
        for j, (x, y, z, u, v, page) in enumerate(tri):
            nu = u1 + (sx-left) / SIZE + (u-u0)*dx
            nv = v1 - (sy-top) / SIZE + (v-v0)*dy
            if page != 0 or not (u1 <= nu <= u2 and v2 <= nv <= v1):
                raise ValueError(f"Mantle UV outside tile on torso {frame['frame']}")
            vertices[i+j] = (x, y, z, nu, nv, page)
        moved += 3
    if not 0 < moved < count:
        raise ValueError(f"Missing shoulder or waist on torso {frame['frame']}")


def build_archive(source, output, bank_dir=ROOT / "anim"):
    if source.resolve() == output.resolve():
        raise ValueError("Stage the new archive separately")
    with ZipFile(source) as z:
        build = parse_build_bin(z.read("build.bin"))
        fit_mantle(build, attack_lifts(bank_dir))
        with Image.open(SHEET) as sheet:
            if sheet.mode != "RGBA" or sheet.size != (1441, 1091):
                raise ValueError("Expected the original 1441 x 1091 RGBA torso sheet")
            tiles = {key: sheet.crop(_tile(key)) for key in FRAMES}
        atlas, bounds = pack_atlas(z.read(ATLAS), tiles, build=build)
        torso = next(s for s in build["symbols"] if s["name"] == "torso")
        frames = {f["frame"]: f for f in torso["frames"]}
        for key in FRAMES:
            ids = FRONT_FRAMES if key == 0 else BACK_FRAMES if key == 6 else (key,)
            origin = build["vertices"][frames[key]["vertex_start"]]
            for fid in [*ids, *(k for k, b in BASE_FRAME.items() if b == key)]:
                _bind(build["vertices"], frames[fid], origin, key, bounds[key])
        updates = {"build.bin": serialize_build_bin(build), ATLAS: atlas}
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w") as dst:
            for entry in z.infolist():
                dst.writestr(entry, updates[entry.filename] if entry.filename in updates else z.read(entry))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bank-dir", type=Path, default=ROOT / "anim")
    args = parser.parse_args()
    build_archive(args.source, args.output, args.bank_dir)
