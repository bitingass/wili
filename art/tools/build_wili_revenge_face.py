"""Bind the lower face to clean poses from Wili's registered revenge cels.

Use the anim folder of 63f5df9 or the output of align_wili_revenge.py.
KTEX is premultiplied RGBA. Copy on the native texel grid, before filtering.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import shutil
from zipfile import ZipFile

import numpy as np

from align_wili_revenge import ROOT, MANIFEST
from build_wili_front_run_sprites import parse_build_bin
from dst_art_pipeline import tex_info

REGISTERED = "960964a3eb78b9c34fe6159c2265577c465f9f533c0f5e750669f0f57062f17e"
ORIGINAL_TEX = "f85b2501ed7f9af11f46e41e1b49ae92bc6a99732121168b2b628bcd5219b053"
DENSITY = 1.86071
# In registered head space, zero is the head socket. Y increases towards the chin.
TOP = -100
BOTTOM = 94
HALF = 384


def levels(data):
    info = tex_info(data)
    if info['compression'] != 4:
        raise ValueError("Expected native RGBA pages")
    offset = 8 + 10 * len(info['mips'])
    for w, h, pitch, size in info['mips']:
        assert pitch == 4*w and size == pitch*h
        yield np.ndarray((h, w, 4), np.uint8, data, offset)[::-1]
        offset += size


def tiles(build, page):
    h, w = page.shape[:2]
    for sym in build["symbols"]:
        if sym['name'] == 'wr_hidden':
            continue
        phase, clip, index = sym['name'].split('_')
        if clip == 'out' and int(index) > 4:
            continue
        def vertices(frame):
            start = frame['vertex_start']
            return build['vertices'][start:start+frame['vertex_count']]
        front, side, _, mirror = sym['frames']
        assert vertices(front) == vertices(mirror)
        for view, frame in enumerate((front, side)):
            v = np.asarray(vertices(frame))
            u0, u1 = np.rint([v[:, 3].min()*w, v[:, 3].max()*w]).astype(int)
            v0, v1 = np.rint([(1-v[:, 4].max())*h, (1-v[:, 4].min())*h]).astype(int)
            # Only the flame part of the transition mesh has the final scale.
            # Its fixed end is the bottom during ignition, the top during decay.
            corner = v[0] if clip == 'out' else v[v[:, 1].argmax()]
            x = corner[0]*DENSITY
            y = corner[1]*DENSITY - (0 if clip == 'out' else v1-v0)
            assert abs(x % 1 - (.357, .131)[view]) < .003
            assert abs(y % 1 - (.768, .075)[view]) < .003
            left = round(x)
            start = TOP - round(y)
            rows = min(v1-v0-start, BOTTOM-TOP)
            target = page[v0+start:v0+start+rows, u0:u1]
            region = np.s_[:rows, HALF+left:HALF+left+u1-u0]
            assert start >= 0 and -HALF <= left and left+u1-u0 <= HALF
            yield (int(phase[2:]), clip, int(index), view), target, region, (u0, v0+start)


def ramp(v, start, end):
    return np.clip((v-start)/(end-start), 0, 1)


def blend(a, b, fraction):
    return np.rint(a*(1-fraction) + b*fraction).astype(np.uint8)


# Jaw paths on the registered texel grid, (row, x). The cheeks break at
# slightly different heights. The tips land on the original half-alpha rows
# (51 in front and 46 in profile). Only the shadow profile needs trimming.
SHADOW_FRONT = (
    [(-27, -86.5), (-13, -69), (-10, -61), (4, -53), (6, -46), (20, -33), (26, -23),
     (30, -24), (33, -18), (45, -7), (51.9, 2.5)],
    [(-27, 91.5), (-20, 83.5), (-15, 73.5), (-5, 66.5), (1, 52), (10, 45), (14, 37),
     (16, 39), (19, 38), (29, 26), (37, 20), (38, 15), (51.9, 2.5)],
)
SHADOW_SIDE = [(-7, 79), (0, 70), (8, 64), (12, 59), (22, 55), (46.8, 34)]
LUNAR_FRONT = (
    [(8, -51), (14, -41), (18, -35), (22, -27), (26, -29), (29, -23), (33, -20),
     (41, -10), (51.8, 1)],
    [(8, 42), (14, 35), (19, 30), (25, 26), (30, 20), (33, 22), (39, 13), (43, 11),
     (51.8, 1)],
)


def cut_jaw(cel, left, right, join, *, lunar=False):
    """Trim a shared pose once, preserving the original smile and interior grain."""
    x = np.arange(-HALF, HALF)[None, :]
    y = np.arange(TOP, BOTTOM)[:, None]

    def distance(points, sign):
        # Measure to the segments, not along a row. This keeps a thin stroke
        # through the short return cuts on either side of the chin.
        closest = np.inf
        for (y0, x0), (y1, x1) in zip(points, points[1:]):
            dx, dy = x1-x0, y1-y0
            t = np.clip(((x-x0)*dx + (y-y0)*dy) / (dx*dx + dy*dy), 0, 1)
            closest = np.minimum(closest, (x0+dx*t-x)**2 + (y0+dy*t-y)**2)
        edge = np.interp(y, *zip(*points))
        return np.copysign(np.sqrt(closest), sign*(edge-x))

    d = distance(right, 1)
    if left is not None:
        d = np.minimum(d, distance(left, -1))

    # The black line against the lunar grain is thinner than the charcoal
    # contour. Apply antialiasing coverage to all four premultiplied channels.
    ink = cel.astype(float)
    stroke = .02 + .98*ramp(d, 1.44, 2.74) if lunar else .24 + .76*ramp(d, 1.85, 3.32)
    ink[:, :, :3] *= stroke[:, :, None]
    ink *= ramp(d, -.62, .62)[:, :, None]
    return blend(cel, ink, ramp(y, *join)[:, :, None])


def donors(paths):
    refs = {}
    for path in paths:
        with ZipFile(path) as z:
            build = parse_build_bin(z.read("build.bin"))
            if not any(s['name'].endswith(('_run_17', '_run_03', '_run_09', '_run_06',
                                            '_in_03', '_out_04')) for s in build['symbols']):
                continue
            page = next(levels(z.read('atlas-0.tex')))
        for (m, clip, i, view), tile, region, _ in tiles(build, page):
            if (clip, i) in {('run', 17), ('run', 3), ('run', 9), ('run', 6),
                              ('in', 3), ('out', 4)}:
                ref = np.zeros((BOTTOM-TOP, HALF*2, 4), np.uint8)
                ref[region] = tile
                refs[m, clip, i, view] = ref
    x = np.arange(-HALF, HALF)[None, :, None]
    y = np.arange(TOP, BOTTOM)[:, None, None]
    poses = {}
    for m in range(8):
        # Each cheek has a different instant at which the passing wisp has
        # cleared the jaw. The two source cels share exactly the same smile.
        left = refs[m, 'run', 3 if 2 <= m <= 5 else 17, 0]
        right = refs[m, 'run', 9, 0]
        front = blend(left, right, ramp(x, -8, 14))
        profile = refs[m, 'run', 6, 1]
        if m in (0, 1, 6, 7):
            # The shadow cel has a lateral spur just beyond the right eye.
            reflected = left[:, np.clip(2*HALF+5-np.arange(HALF*2), 0, 2*HALF-1)]
            # Mirror only the outer contour, leaving the asymmetric teeth intact.
            margin = np.clip(42 - y, 5, 52)
            front = blend(front, reflected, ramp(x, margin, margin + 10))
            front = cut_jaw(front, *SHADOW_FRONT, (-26, -19))
            profile = cut_jaw(profile, None, SHADOW_SIDE, (-6, -1))
        else:
            front = cut_jaw(front, *LUNAR_FRONT, (7, 18), lunar=True)
        poses[m] = (front, profile, refs[m, 'out', 4, 0], refs[m, 'in', 3, 0])
    return poses


def contour(a, b, x, y, profile):
    """Join two cels through similar pixels without double ink or ghost tips.

    Find a minimum-cost path across the cheek above the mouth. Consecutive
    columns can move the join up or down by one texel. Penalize alpha changes
    at the outline and favour a short join even in fully transparent areas.
    """
    top, bottom, prefer = (-92, -55, -66) if profile else (-91, -30, -55)
    lo, hi = top - TOP, bottom - TOP
    left, right = np.searchsorted(x.ravel(), [33 if profile else -177, 177])
    u, v = a[lo:hi, left:right], b[lo:hi, left:right]
    diff = np.abs(u.astype(np.int16) - v)
    cost = diff.sum(2) + diff[:, :, 3]*3 + np.abs(np.arange(top, bottom) - prefer)[:, None]
    height, width = cost.shape
    steps = np.empty((height, width), dtype=np.int8)
    prev = np.full(height+2, 10**9)
    prev[1:-1] = cost[:, 0]
    for i in range(1, width):
        options = np.array([prev[1:-1], prev[:-2]+1, prev[2:]+1])
        steps[:, i] = options.argmin(0)
        prev[1:-1] = options.min(0) + cost[:, i]
    row = prev.argmin() - 1
    line = np.full(x.size, prefer)
    for i in range(width-1, -1, -1):
        line[i+left] = row + top
        if i:
            row += (0, -1, 1)[steps[row, i]]
    return y >= line[None, :, None]


def fit(key, tile, region, poses):
    m, clip, i, view = key
    front, profile, mask, ignite = poses[m]
    x = np.arange(-HALF, HALF)[region[1]][None, :, None]
    y = np.arange(TOP, BOTTOM)[region[0]][:, None, None]
    if view:
        # Keep the back of the profile moving. Remove the dangling point
        # beneath the mouth and the second barb beside the eye.
        if clip == 'in' and i == 1:
            # The tip begins as a detached speck before growing into the barb.
            return blend(tile, profile[region], ramp(x, 59, 70)*ramp(y, 9, 17))
        if clip == 'out' and i == 2:
            return blend(tile, profile[region], ramp(x, 78, 88)*ramp(y, -54, -38))
        if clip == 'in' and i == 0 or clip == 'out' and i > 2:
            return tile
        if clip == 'in' and i < 4:
            weight = ramp(y, -35, -19)
        else:
            weight = contour(tile, profile[region], x, y, True)
        return blend(tile, profile[region], ramp(x, 34, 57)*weight)
    # Transition through the ordinary mask, not a tongue of fire at the chin.
    if clip == 'in' and i < 2 or clip == 'out' and i in (2, 3):
        return blend(tile, mask[region], ramp(y, -47, -29))
    if clip == 'out' and i >= 4:
        return tile
    if clip == 'in' and i == 2:
        tile = blend(tile, ignite[region], ramp(y, -60, -43))
    # The line between eyes and mouth is at y=-26 on the source grid.
    if clip == 'in' and i < 4:
        # Both eyes are still human. Keep the ignition rim just above the teeth.
        return blend(tile, front[region], ramp(y, -36, -26))
    return np.where(contour(tile, front[region], x, y, False), front[region], tile)


def update_mips(chain, old, new, x, y):
    # Only touch the descendants of modified samples, preserving the original
    # filtering of the rest of the atlas, including the rear view.
    for level in chain[1:]:
        height, width = old.shape[:2]
        pad = ((y%2, (y+height)%2), (x%2, (x+width)%2), (0, 0))
        delta = np.pad(new.astype(np.int16)-old, pad)
        total = delta.reshape(delta.shape[0]//2, 2, delta.shape[1]//2, 2, 4).sum((1, 3))
        x, y = x//2, y//2
        target = level[y:y+total.shape[0], x:x+total.shape[1]]
        old = target.copy()
        new = np.clip(old + np.rint(total/4), 0, 255).astype(np.uint8)
        changed = (total != 0).any(axis=2)
        rgb = new[:, :, :3]
        rgb[changed] = np.minimum(rgb[changed], new[:, :, 3:][changed])
        target[:] = new


def compile_page(args):
    path, out, poses = args
    with ZipFile(path) as z:
        raw = z.read('build.bin')
        data = bytearray(z.read('atlas-0.tex'))
        headers = z.infolist()
    chain = list(levels(data))
    count = 0
    for key, tile, region, origin in tiles(parse_build_bin(raw), chain[0]):
        new = fit(key, tile, region, poses)
        if np.array_equal(new, tile):
            continue
        update_mips(chain, tile, new, *origin)
        tile[:] = new
        count += 1
    if count:
        with ZipFile(out/path.name, 'w') as z:
            z.writestr(headers[0], raw)
            z.writestr(headers[1], data, compresslevel=6)
    else:
        shutil.copyfile(path, out/path.name)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'anim')
    parser.add_argument('--out', type=Path, default=ROOT/'art/.work/revenge_face')
    parser.add_argument('--install', action='store_true')
    args = parser.parse_args()
    if args.out.resolve() in {args.source.resolve(), (ROOT/'anim').resolve()}:
        parser.error('Choose a separate staging folder')
    paths = sorted(args.source.glob('wili_revenge_m*.zip'))
    digest, texture_ids = sha256(), sha256()
    for path in paths:
        with ZipFile(path) as z:
            digest.update(z.read('build.bin'))
            texture_ids.update(z.getinfo('atlas-0.tex').CRC.to_bytes(4, 'little'))
    if digest.hexdigest() != REGISTERED or texture_ids.hexdigest() != ORIGINAL_TEX:
        parser.error("Expected original registered Wili revenge pages from 63f5df9")
    args.out.mkdir(parents=True, exist_ok=True)
    poses = donors(paths)
    with ProcessPoolExecutor(max_workers=4) as pool:
        work = []
        for path in paths:
            phase = int(path.stem.split('_')[2][1:])
            work.append((path, args.out, {phase: poses[phase]}))
        total = sum(pool.map(compile_page, work))
    if args.install:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        for record in manifest['prebuilt_archives']:
            if record['archive'].startswith('anim/wili_revenge_m'):
                path = ROOT/record['archive']
                shutil.copyfile(args.out/path.name, path)
                record['runtime_sha256'] = sha256(path.read_bytes()).hexdigest()
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    print(f"Updated {total} views across {len(paths)} pages in {args.out}")


if __name__ == '__main__':
    main()
