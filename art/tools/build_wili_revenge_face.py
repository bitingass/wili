"""Bind the lower face to clean poses from Wili's registered revenge cels.

Use the anim folder of 63f5df9 or the output of align_wili_revenge.py.
KTEX is premultiplied RGBA. Copy on the native texel grid, before filtering.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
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


# Hand-drawn outlines in registered (row, x) texels. Offset the brush
# accents on opposite cheeks. Each tip ends on the original half-alpha
# row (51 in front, 46 in profile), independent of the animation frame.
SHADOW_FRONT = (
    [(-90, -178), (-76, -110), (-64, -89), (-56, -86), (-48.08, -80), (-48.92, -83.5),
     (-42, -80), (-35, -74), (-31, -68), (-25, -64), (-20.08, -62), (-20.92, -65.5),
     (-15, -62), (-9, -54), (-4, -49), (1, -47), (-1, -56), (-4, -62), (4, -59), (10, -53),
     (14, -47), (18, -36), (23, -29), (26, -20), (31, -18), (36, -11), (41, -8), (51.9, 2.5)],
    [(-90, 183), (-76, 115), (-64, 94), (-51, 86), (-45, 80), (-42.08, 79), (-42.92, 82.5),
     (-37, 80), (-32, 75), (-26, 67), (-20, 63), (-15, 60), (-16, 67), (-19, 74), (-11, 71),
     (-4, 64), (1, 54), (5, 49), (11, 39), (15, 36), (14, 41), (21, 35), (24, 28), (29, 22),
     (37, 15), (42, 10), (51.9, 2.5)],
)
LUNAR_FRONT = (
    [(-90, -186), (-77, -128), (-59, -99), (-51, -96), (-47, -93), (-38, -89), (-31, -84),
     (-24, -77), (-17.08, -73), (-17.92, -76.5), (-13, -73), (-8, -66), (-5, -61), (-1, -55),
     (3, -51), (2, -57), (-1, -64), (6, -61), (14, -51), (18, -41), (22, -34), (25, -24),
     (31, -18), (34, -13), (41, -9), (51.8, 1)],
    [(-90, 189), (-76, 127), (-57, 98), (-46, 92), (-40, 86), (-33, 77), (-22, 67), (-23, 74),
     (-26, 80), (-18, 76), (-11, 68), (-6, 58), (-2, 53), (4, 47), (8, 41), (13, 37),
     (11, 46), (18, 41), (23, 32), (26, 23), (33, 18), (38, 12), (41, 7), (51.8, 1)],
)
SHADOW_SIDE = [
    (-60, 106), (-56, 102.6), (-45, 96), (-38, 91), (-28, 87), (-21, 84), (-13, 81), (-8, 77),
    (-1, 73), (5, 66), (10, 60), (10.5, 62), (16, 59), (21, 53), (25, 49), (30, 47), (35, 42),
    (36, 40), (46.8, 34),
]
LUNAR_SIDE = [
    (-53, 118.3), (-39, 104.7), (-34, 99), (-29, 93), (-25, 90), (-14, 85), (-7, 81),
    (-3, 76), (4, 66), (4.3, 68), (8, 65), (10, 60), (14, 57), (18, 55), (22, 51), (25, 50),
    (31, 45), (35, 44), (40, 39), (46.8, 34),
]
SHADOW_NAPE = [
    (-72, -200), (-33.2, -66), (-30, -57), (-26, -55), (-21, -51), (-16, -42), (-10, -37),
    (-5, -32), (-3, -26), (1, -24), (5, -19), (8, -13), (11, -12), (15, -8), (18, -1),
    (23, 4), (26, 10), (31, 14), (34, 20), (37, 24), (46.8, 34),
]
LUNAR_NAPE = [
    (-72, -200), (-33.2, -66), (-30, -58), (-26, -54), (-22, -48), (-19, -46), (-15, -39),
    (-11, -37), (-7, -34), (-4, -28), (-2, -23), (2, -22), (6, -17), (9, -11), (14, -8),
    (18, -3), (21, 3), (25, 6), (29, 13), (32, 15), (36, 22), (41, 27), (46.8, 34),
]


def outline_x(rows, path, sign):
    """All intersections, outermost first. A fold can cross a row three times.

    Use half-open intervals to count a vertex just once. Outside the path
    extend the endpoints vertically, as for the original chin and nape.
    """
    y, x = np.asarray(path).T
    dy = np.diff(y)
    # A horizontal segment never crosses a row.
    t = (rows[:, None] - y[:-1]) / np.where(dy == 0, 1, dy)
    hits = (rows[:, None] >= y[:-1]) != (rows[:, None] >= y[1:])
    crossings = np.where(hits, x[:-1] + t * np.diff(x), np.nan)
    crossings[rows < y[0], 0] = x[0]
    crossings[rows >= y[-1], 0] = x[-1]
    count = np.isfinite(crossings).sum(axis=1)
    if np.any(count % 2 == 0):
        raise ValueError("Unpaired outline crossing")
    return -sign * np.sort(-sign * crossings, axis=1)[:, :count.max()]


def extend_grain(cel, left, right, lunar):
    """Fill the old notches before inking. Sample opaque grain from the same
    row and moon phase, stopping short of the teeth, smile and old outline.
    """
    result = cel.copy()
    for sign, path in ((1, right), (-1, left)):
        if path is None:
            continue
        rows = np.arange(max(-58, path[0][0]), int(path[-1][0])+1)
        for y, edge in zip(rows, outline_x(rows, path, sign)[:, 0]):
            stop = sign * (int(np.floor(sign*edge)) + 2)
            xs = np.arange(stop, stop-22*sign, -sign)
            samples = cel[y-TOP, HALF+xs]
            g = samples[:, 1]
            pigment = (g > 186) if lunar else ((g > 14) & (g < 103))
            solid = xs[(samples[:, 3] >= 254) & pigment]
            if not len(solid):
                continue
            gap = np.arange(solid[0]+sign, stop, sign)
            if len(gap):
                source = np.resize(solid[:5], len(gap))
                result[y-TOP, HALF+gap] = cel[y-TOP, HALF+source]
    return result


@lru_cache(maxsize=6)
def jaw_mask(lunar, edge):
    """Compute coverage once per silhouette, including the antialiased ink."""
    x = np.arange(-HALF, HALF)[None, :]
    y = np.arange(TOP, BOTTOM)[:, None]

    def distance(points, sign):
        # Measure to the segments, not along a row. This keeps a thin stroke
        # around the cheekbones and at the tip of the chin.
        closest = np.inf
        for (y0, x0), (y1, x1) in zip(points, points[1:]):
            dx, dy = x1-x0, y1-y0
            t = np.clip(((x-x0)*dx + (y-y0)*dy) / (dx*dx + dy*dy), 0, 1)
            closest = np.minimum(closest, (x0+dx*t-x)**2 + (y0+dy*t-y)**2)
        # Crossing a second edge leaves a narrow pocket of background
        # under a tilted flame. Preserve it instead of filling to the tip.
        crossings = outline_x(y.ravel(), points, sign)
        inside = np.zeros_like(closest, dtype=bool)
        for edge in crossings.T:
            inside ^= x <= edge[:, None] if sign > 0 else x > edge[:, None]
        return np.where(inside, 1., -1.) * np.sqrt(closest)

    if edge == 'profile':
        d = distance(LUNAR_SIDE if lunar else SHADOW_SIDE, 1)
        weight = ramp(x, 29, 34)
    elif edge == 'nape':
        # The underside joins the moving plume at a shallower angle. Clip
        # this edge on the animated cel, so the flame above it stays free.
        d = distance(LUNAR_NAPE if lunar else SHADOW_NAPE, -1)
        weight = ramp(x, -174, -160) * (1-ramp(x, 32, 35))
    else:
        left, right = LUNAR_FRONT if lunar else SHADOW_FRONT
        d = np.minimum(distance(left, -1), distance(right, 1))
        weight = ramp(y, -90, -86)

    # The black line against the lunar grain is thinner than the charcoal
    # contour. Apply antialiasing coverage to all four premultiplied channels.
    stroke = .02 + .98*ramp(d, 1.44, 2.74) if lunar else .24 + .76*ramp(d, 1.85, 3.32)
    coverage = ramp(d, -.62, .62)
    gain = np.stack((coverage*stroke,)*3 + (coverage,), axis=-1)
    return (1 + (gain-1)*weight[:, :, None]).astype(np.float32)


def apply_ink(cel, gain):
    # A faint lunar glow outside the ink line should not pick up a second
    # dark outline. Retain its hue when reducing alpha on the fringe.
    result = cel * gain
    haze = (cel[:, :, 3] < 32) & (gain[:, :, 0] != gain[:, :, 3])
    result[haze] = cel[haze] * gain[:, :, 3:][haze]
    return np.rint(result).astype(np.uint8)


def carry_embers(cheeks):
    """Carry the red grain of the shadow flame down its two lower folds."""
    # Sample the existing streak on the left temple before adding pigment
    # to either side. Only transfer the red excess, preserving alpha and
    # the charcoal texture. The normal outline is inked afterwards.
    source = cheeks[:, :, 0].astype(float) - cheeks[:, :, 1]
    for spine in (
        [(-3, -60), (4, -53), (10, -45), (14, -38), (19, -31), (26, -20)],
        [(-19, 73), (-13, 66), (-8, 61), (-2, 55), (3, 48), (10, 38)],
    ):
        y = np.arange(spine[0][0], spine[-1][0]+1)[:, None]
        x = np.arange(-85, 86)[None, :]
        t = (y - y.min()) / (y.max() - y.min())
        v = np.rint(-51 + 41*t).astype(int)
        center = np.interp(v, [-51, -40, -24, -10], [78, 70, 59, 50])
        offset = (x - np.interp(y, *zip(*spine))) * np.sign(spine[0][1])
        u = np.rint(center + offset).astype(int)
        pigment = np.maximum(source[v-TOP, HALF-u] - 9, 0)
        taper = np.minimum(7*t, 1) * np.minimum(1.9*(1-t), 1)
        light = pigment * taper * ramp(9 - np.abs(offset), 0, 5)
        pixels = cheeks[y-TOP, HALF+x]
        rgb = pixels[:, :, :3] + light[:, :, None] * [1.48, .34, .03]
        cheeks[y-TOP, HALF+x, :3] = np.minimum(rgb, pixels[:, :, 3:]).round()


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
        lunar = 2 <= m <= 5
        cheeks = extend_grain(front, *(LUNAR_FRONT if lunar else SHADOW_FRONT), lunar)
        if not lunar:
            carry_embers(cheeks)
        filled = extend_grain(profile, None, LUNAR_SIDE if lunar else SHADOW_SIDE, lunar)
        inked = apply_ink(filled, jaw_mask(lunar, 'profile'))
        join = (-52, -48) if lunar else (-59, -55)
        profile = blend(profile, inked, ramp(y, *join))
        poses[m] = (front, profile, refs[m, 'out', 4, 0], refs[m, 'in', 3, 0], cheeks)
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
    front, profile, mask, ignite, cheeks = poses[m]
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
        # The old seam crossed the chin near x=34, letting a moving sliver
        # through. Move it behind the outline as the cheek narrows.
        jaw = ramp(y, 5, 28)
        joined = blend(tile, profile[region], ramp(x, 34-24*jaw, 57-42*jaw)*weight)
        if clip == 'in' and i < 4:
            return joined
        return apply_ink(joined, jaw_mask(2 <= m <= 5, 'nape')[region])
    # Transition through the ordinary mask, not a tongue of fire at the chin.
    if clip == 'in' and i < 2 or clip == 'out' and i in (2, 3):
        return blend(tile, mask[region], ramp(y, -47, -29))
    if clip == 'out' and i >= 4:
        return tile
    if clip == 'in' and i == 2:
        tile = blend(tile, ignite[region], ramp(y, -60, -43))
    # The line between eyes and mouth is at y=-26 on the source grid.
    gain = jaw_mask(2 <= m <= 5, 'front')[region]
    if clip == 'in' and i < 4:
        # Both eyes are still human. Keep the ignition rim just above the teeth.
        jaw = apply_ink(cheeks[region], gain)
        return blend(tile, jaw, ramp(y, -36, -26))
    # Clip after joining the cels so a passing flame cannot put a spike
    # back onto the edge. Keep the mouth and both cheeks on a single pose.
    joined = np.where(contour(tile, front[region], x, y, False), front[region], tile)
    # Leave the original moving eye highlights inside the upper seam.
    side = ramp(np.abs(x-2), 76, 84)
    held = blend(joined, cheeks[region], ramp(y, -58, -52) * np.maximum(side, ramp(y, -32, -26)))
    return apply_ink(held, gain)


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
