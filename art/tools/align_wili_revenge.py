"""Register Wili's revenge head at the normal chin, without re-encoding KTEX.

Use --source <anim folder from 3760c4b> to replay on the original pages.
The default writes a review copy. --install also updates the runtime and hashes.
"""
from __future__ import annotations

import argparse
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from build_wili_front_run_sprites import parse_build_bin, serialize_build_bin

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "art/source/manifest.json"

# Fingerprint only the source geometry. Do not apply a second offset to
# registered pages or reuse these measurements with different head art.
ORIGINAL = "8ae08ae9232916a055704e18587fdc523cdb3b6c6e6c8487ff4442edb5d17a36"

# Y measured at half alpha in the local headbase coordinate system. The
# rear socket uses the central nape, excluding the stray lock to its left.
CHIN = (27.553, 25.031, 27.638, 27.553)
FLAME_SCALE = .88
FIRE_X = (1.6, 18.5, -5.3, 1.6)
FIRE_CHIN = (20.215, 20.215, 19.604, 19.604, 19.604, 19.604, 20.215, 20.215)

# In mixed frames the normal hair and the fire share one texture. Keep
# the uncovered part still. Interpolate across the advancing fire edge.
# Each pair gives the upper and lower limits of that band in head space.
IGNITION = ((-34, 16), (-35, 10), (-37, -3), (-40, -12), (-86, -45),
            (-98, -58), (-112, -68), (-128, -82), (-146, -100), (-175, -130))
EXTINCTION = ((-21, 18), (-36, 9), (-52, -8), (-72, -34), (-89, -49),
              (-100, -57), (-118, -72), (-142, -94), (-162, -113), (-188, -140))


def move_frame(frame, quad, moon, clip, index):
    """Scale about the flame's chin, then register that point to the mask."""
    if clip == "out" and index > len(EXTINCTION):
        return quad
    view = frame["frame"]
    pivot_x, pivot_y = FIRE_X[view], FIRE_CHIN[moon]
    shift = CHIN[view] - pivot_y
    band = None
    strength = 1.
    if clip == "in" and index < len(IGNITION):
        band = IGNITION[index]
    elif clip == "out" and index:
        band = EXTINCTION[index - 1]
        # Leave the last wisps and the restored normal head in place.
        strength = min(1., (len(EXTINCTION) + 1 - index) / 5)

    def position(x, y):
        weight = strength
        if band:
            lo, hi = band
            t = min(1., max(0., (y - lo) / (hi - lo)))
            weight *= t if clip == "in" else 1. - t
        scale = 1. + weight * (FLAME_SCALE - 1.)
        return (pivot_x + (x - pivot_x) * scale,
                pivot_y + (y - pivot_y) * scale + weight * shift)

    if not band:
        frame["x"], frame["y"] = position(frame["x"], frame["y"])
        frame["w"] *= FLAME_SCALE
        frame["h"] *= FLAME_SCALE
        return [(*position(x, y), z, u, v, page) for x, y, z, u, v, page in quad]

    # Split only the mixed cels. Both sides use the same vertices on the
    # central seam, so the chin stays centered as the advancing edge narrows.
    left, top, z, u0, v0, page = quad[0]
    right, bottom, _, u1, v1, _ = quad[4]
    rows = []
    for y in (top, *(y for y in band if top < y < bottom), bottom):
        v = v0 + (v1 - v0) * (y - top) / (bottom - top)
        row = []
        for x in (left, pivot_x, right):
            u = u0 + (u1 - u0) * (x - left) / (right - left)
            row.append((*position(x, y), z, u, v, page))
        rows.append(row)
    vertices = []
    for upper, lower in zip(rows, rows[1:]):
        for j in (0, 1):
            a, b = upper[j:j+2]
            c, d = lower[j:j+2]
            vertices.extend((a, b, c, b, d, c))
    xs, ys = zip(*(v[:2] for v in vertices))
    frame.update(x=(max(xs) + min(xs)) / 2, y=(max(ys) + min(ys)) / 2,
                 w=max(xs) - min(xs), h=max(ys) - min(ys))
    return vertices


def register(data):
    build = parse_build_bin(data)
    vertices = []
    for symbol in build["symbols"]:
        match = re.fullmatch(r"wr([0-7])_([a-z]+)_(\d+)", symbol["name"])
        if not match and symbol["name"] != "wr_hidden":
            raise ValueError(f"Unrecognized revenge symbol {symbol['name']}")
        for frame in symbol["frames"]:
            start = frame["vertex_start"]
            quad = build["vertices"][start:start + 6]
            if match:
                moon, clip, index = match.groups()
                quad = move_frame(frame, quad, int(moon), clip, int(index))
            frame.update(vertex_start=len(vertices), vertex_count=len(quad))
            vertices.extend(quad)
    build["vertices"] = vertices
    return serialize_build_bin(build)


def write_page(source, destination, payload):
    """Copy the original atlas ZIP record, including its exact compressed bytes."""
    with ZipFile(source) as src, ZipFile(destination, "w") as dst:
        if src.namelist() != ["build.bin", "atlas-0.tex"]:
            raise ValueError(f"Unexpected archive layout in {source}")
        dst.writestr(copy(src.getinfo("build.bin")), payload)
        atlas = copy(src.getinfo("atlas-0.tex"))
        src.fp.seek(atlas.header_offset)
        length = src.start_dir - atlas.header_offset
        atlas.header_offset = dst.fp.tell()
        dst.fp.write(src.fp.read(length))
        dst.start_dir = dst.fp.tell()
        dst.filelist.append(atlas)
    with ZipFile(destination) as check:
        if check.read("build.bin") != payload or check.testzip():
            raise ValueError(f"Corrupt output {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "anim")
    parser.add_argument("--out", type=Path, default=ROOT / "art/.work/revenge")
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    if args.out.resolve() in {args.source.resolve(), (ROOT / "anim").resolve()}:
        parser.error("Choose a separate staging folder")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pages = {Path(r["archive"]).name: r for r in manifest["prebuilt_archives"]
             if r["archive"].startswith("anim/wili_revenge_m")}
    digest = sha256()
    for filename in sorted(pages):
        with ZipFile(args.source / filename) as z:
            digest.update(z.read("build.bin"))
    if digest.hexdigest() != ORIGINAL:
        parser.error("Expected original unaligned revenge geometry from 3760c4b")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, record in pages.items():
        with ZipFile(args.source / name) as z:
            data = z.read("build.bin")
        payload = register(data)
        if payload == data:
            shutil.copyfile(args.source / name, args.out / name)
        else:
            write_page(args.source / name, args.out / name, payload)
        record["runtime_sha256"] = sha256((args.out / name).read_bytes()).hexdigest()
    if args.install:
        for name, record in pages.items():
            shutil.copyfile(args.out / name, ROOT / record["archive"])
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Registered {len(pages)} revenge pages in {args.out}")


if __name__ == "__main__":
    main()
