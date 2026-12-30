"""Bake the six inked mantle drawings onto the fitted rig from 6387b39.

Use the unpainted Wili archive as the input. Only the upper UVs change,
including the drape used in the middle of a turn or a scimitar attack.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from build_wili_front_run_sprites import parse_build_bin, serialize_build_bin
import dst_art_pipeline as rig
from wili_mantle import FRONT_FRAMES, BACK_FRAMES
from wili_mantle_atlas import ATLAS, FRAMES, SIZE, pack_atlas

ROOT = Path(__file__).resolve().parents[2]
SHEET = ROOT / "art/source/illustrations/body/mantle.png"
# Position of each finished panel in the torso's local space. Keep a strip
# of the tunic below the -14 seam for texture filtering at the waist.
LEFT, TOP, WIDTH, HEIGHT = -70, -89, 140, 80
DENSITY = 2.8
TILE = round(WIDTH * DENSITY), round(HEIGHT * DENSITY)

# Sheet bounds, local bounds (left, top, width, height), and the seam on
# the old tunic hidden underneath the new collar and overlapping cloth.
PANELS = {
    0: ((18, 108, 522, 382), (-45.5, -75.5, 93, 55),
        [(-24, -16), (-20, -29), (-10, -40), (4, -35), (20, -31), (25, -14)]),
    1: ((572, 110, 1012, 390), (-42.4, -74, 83, 54),
        [(-31, -35), (-18, -37), (-3, -33), (16, -35), (26, -15)]),
    2: ((1060, 108, 1514, 394), (-41, -74, 81, 54),
        [(-27, -15), (-15, -29), (-4, -35), (16, -34), (30, -34)]),
    6: ((22, 544, 516, 852), (-48, -80, 96, 58),
        [(-16, -15), (-15, -35), (12, -37), (14, -15)]),
    7: ((1080, 540, 1536, 832), (-53, -82, 95, 61),
        [(-31, -33), (-20, -42), (-4, -39), (8, -32), (10, -15)]),
    8: ((540, 542, 988, 838), (-48, -81, 86, 61),
        [(-17, -15), (-12, -32), (3, -37), (19, -40), (21, -15)]),
}


def _panel(key, source, atlas, sheet):
    # Supersample both materials with the native triangle renderer. The
    # exposure of the low-resolution tunic stops inside the new cape.
    scale = 4 * DENSITY
    frame = dict(x=0, y=(TOP + HEIGHT / 2) * scale, w=WIDTH * scale,
                 h=HEIGHT * scale, vertex_start=0)

    def render(texture, rows):
        mesh = []
        for upper, lower in zip(rows, rows[1:]):
            for i in range(len(upper) - 1):
                a, b = upper[i:i+2]
                c, d = lower[i:i+2]
                mesh.extend((a, b, c, b, d, c))
        frame["vertex_count"] = len(mesh)
        return rig.reconstruct_frame({"vertices": mesh}, frame, [texture])

    box, (x0, y0, w, h), seam = PANELS[key]
    sx, sy, _, u0, v0, _ = source[0]

    def vest(x, y):
        return (x * scale, y * scale, 0, u0 + (x - sx) / SIZE, v0 - (y - sy) / SIZE, 0)

    base = render(atlas, [[vest(x, y) for x, y in seam],
                          [vest(x, TOP + HEIGHT) for x, _ in seam]])
    l, t, r, b = box
    sh, sw = sheet.shape[:2]

    def cape(x, y, lift, spread):
        u = (l + (r - l) * (x - x0) / w) / sw
        v = 1 - (t + (b - t) * (y - y0) / h) / sh
        # The centre of the clasp and the back point stay fixed when
        # the two outer corners rise to cover the moving sleeve caps.
        weight = min(1., max(0., (abs(x) - 10) / 16))
        dx = spread if x > 0 else -spread
        return ((x + dx * weight) * scale, (y - lift * weight) * scale, 0, u, v, 0)

    xs, rows = [x0, x0+w], [(y0, 0, 0), (y0+h, 0, 0)]
    if key in (0, 6):
        xs = [x0, -26, -10, 10, 26, x0+w]
        # Resting shoulder slope and clearance for the high backswing.
        if key == 0:
            rows[1:1] = [(-56, 2, 3.75), (-39, 1, 1.25)]
        else:
            rows[1:1] = [(-64, 2, 3.5), (-52, 1, 4.5), (-46, 1, 3), (-36, 0, 1)]
    cloth = render(sheet, [[cape(x, *row) for x in xs] for row in rows])
    base.alpha_composite(cloth)
    return base.resize(TILE, Image.Resampling.BILINEAR)


def _bind(frames, base, ids, bounds):
    """Lock artwork to rest-space pins, never to the displaced attack pose."""
    ref = frames[base]
    u1, v1, u2, v2 = bounds
    x0, y0, _, u0, v0, _ = ref[0]
    waist = v0 - (-14 - y0) / SIZE

    def pin(u, v):
        return round((u-u0) * SIZE, 2), round((v0-v) * SIZE, 2)

    anchors = {pin(u, v): (x, y) for x, y, _, u, v, _ in ref}
    for fid in ids:
        mesh = frames[fid]
        end = 0
        for i in range(0, len(mesh), 3):
            tri = mesh[i:i+3]
            if all(v[4] <= waist + 1e-7 for v in tri):
                break
            if any(v[4] < waist - 1e-7 for v in tri):
                raise ValueError(f"Triangle crosses waist on torso {fid}")
            end += 3
        if end != (456 if fid != base else 462 if base in (0, 6) else 120):
            raise ValueError(f"Unexpected shoulder mesh on torso {fid}")
        for i, (x, y, z, u, v, page) in enumerate(mesh[:end]):
            key = pin(u, v)
            if key in anchors:
                px, py = anchors[key]
            elif abs(v-v0) < 1e-7 or abs(v-waist) < 1e-7:
                # Attack grids have three extra undistorted pins here.
                px, py = round(x0 + key[0]), y0 if abs(v-v0) < 1e-7 else -14
            else:
                raise ValueError(f"Unregistered mantle pin on torso {fid}: {key}")
            nu = u1 + (u2 - u1) * (px - LEFT) / WIDTH
            nv = v1 + (v2 - v1) * (py - TOP) / HEIGHT
            if page != 0 or not (u1 <= nu <= u2 and v2 <= nv <= v1):
                raise ValueError(f"Mantle UV outside tile on torso {fid}")
            mesh[i] = (x, y, z, nu, nv, page)


def build_archive(source, output):
    if source.resolve() == output.resolve():
        raise ValueError("Stage the new archive separately")
    with ZipFile(source) as z:
        build = parse_build_bin(z.read("build.bin"))
        original = z.read(ATLAS)
        atlas = np.asarray(rig.decode_tex(original))
        with Image.open(SHEET) as im:
            if im.mode != "RGBA" or im.size != (1567, 1004):
                raise ValueError("Expected the original 1567 x 1004 RGBA mantle sheet")
            sheet = np.asarray(im)
        torso = next(s for s in build["symbols"] if s["name"] == "torso")
        frames = {f["frame"]: build["vertices"][f["vertex_start"]:f["vertex_start"] + f["vertex_count"]]
                  for f in torso["frames"]}
        panels = {i: _panel(i, frames[i], atlas, sheet) for i in FRAMES}
        texture, positions = pack_atlas(original, panels, build=build)
        for base in FRAMES:
            ids = FRONT_FRAMES if base == 0 else BACK_FRAMES if base == 6 else (base,)
            _bind(frames, base, ids, positions[base])
        for f in torso["frames"]:
            start = f["vertex_start"]
            build["vertices"][start:start+f["vertex_count"]] = frames[f["frame"]]
        updates = {"build.bin": serialize_build_bin(build), ATLAS: texture}
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w") as dst:
            for entry in z.infolist():
                dst.writestr(entry, updates[entry.filename] if entry.filename in updates else z.read(entry))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_archive(args.source, args.output)
