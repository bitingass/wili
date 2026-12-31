"""Register Wili's illustrated faces and collar on the animated revenge heads.

Use the anim folder of 63f5df9 or the output of align_wili_revenge.py.
The input illustration is opaque. Generate premultiplied RGBA on the native
KTEX grid, preserving plume motion. Remove the lunar haze in all views.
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

from align_wili_revenge import CHIN, EXTINCTION, IGNITION, ROOT, MANIFEST, write_page
from build_wili_front_run_sprites import parse_build_bin, serialize_build_bin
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


def views(build, page):
    """Unique atlas rectangles. The fourth facing reuses the front UVs."""
    h, w = page.shape[:2]

    def vertices(frame):
        start = frame['vertex_start']
        return build['vertices'][start:start+frame['vertex_count']]

    for sym in build["symbols"]:
        if sym['name'] == 'wr_hidden':
            continue
        phase, clip, index = sym['name'].split('_')
        front, side, back, mirror = sym['frames']
        assert vertices(front) == vertices(mirror)
        for view, frame in enumerate((front, side, back)):
            v = np.asarray(vertices(frame))
            u0, u1 = np.rint([v[:, 3].min()*w, v[:, 3].max()*w]).astype(int)
            v0, v1 = np.rint([(1-v[:, 4].max())*h, (1-v[:, 4].min())*h]).astype(int)
            key = int(phase[2:]), clip, int(index), view
            yield key, v, page[v0:v1, u0:u1], (u0, v0)


def tiles(build, page):
    for key, v, tile, (u0, v0) in views(build, page):
        _, clip, i, view = key
        if view == 2 or (clip == 'out' and i > 4):
            continue
        # Only the flame part of the transition mesh has the final scale.
        # Its fixed end is the bottom during ignition, the top during decay.
        corner = v[0] if clip == 'out' else v[v[:, 1].argmax()]
        x = corner[0]*DENSITY
        y = corner[1]*DENSITY - (0 if clip == 'out' else tile.shape[0])
        assert abs(x % 1 - (.357, .131)[view]) < .003
        assert abs(y % 1 - (.768, .075)[view]) < .003
        left = round(x)
        start = TOP - round(y)
        rows = min(tile.shape[0]-start, BOTTOM-TOP)
        target = tile[start:start+rows]
        region = np.s_[:rows, HALF+left:HALF+left+tile.shape[1]]
        assert start >= 0 and -HALF <= left and left+tile.shape[1] <= HALF
        yield key, target, region, (u0, v0+start)


def ramp(v, start, end):
    return np.clip((v-start)/(end-start), 0, 1)


def blend(a, b, fraction):
    return np.rint(a*(1-fraction) + b*fraction).astype(np.uint8)


# The four UV islands below follow the ink on the original, opaque design
# sheet. Coordinates are in sheet pixels. Include the swept-back tufts but
# exclude the background, clasp and cape (they belong to the moving torso).
FRONT_SHADOW = [
    (65, 62), (101, 107), (80, 112), (101, 128), (121, 136), (143, 143),
    (154, 151), (163, 165), (167, 185), (147, 166), (155, 190), (160, 205),
    (170, 215), (186, 223), (204, 229), (212, 237), (220, 255), (197, 237),
    (210, 255), (218, 266), (231, 272), (243, 275), (251, 281), (263, 296),
    (241, 283), (251, 298), (267, 308), (286, 314), (307, 332), (328, 345),
    (351, 363), (364, 376), (380, 359), (409, 339), (425, 325), (443, 315),
    (454, 302), (468, 294), (490, 285), (500, 275), (518, 252), (496, 265),
    (502, 254), (512, 247), (524, 240), (545, 234), (558, 225), (570, 207),
    (581, 197), (569, 201), (553, 211), (564, 193), (588, 175), (609, 165),
    (590, 165), (606, 159), (627, 154), (651, 135), (661, 119), (668, 81),
    (667, 47), (640, 80), (628, 87), (644, 58), (647, 43), (78, 43),
]
FRONT_MOON = [
    (734, 38), (753, 68), (781, 96), (784, 84), (800, 105), (815, 129),
    (842, 143), (852, 155), (870, 183), (884, 205), (865, 184),
    (872, 202), (886, 218), (908, 228), (918, 240), (927, 256), (902, 244),
    (915, 259), (929, 269), (947, 273), (957, 281), (964, 292), (975, 301),
    (996, 307), (1005, 314), (1016, 326), (1039, 336), (1054, 350),
    (1076, 363), (1088, 375), (1101, 361), (1124, 343), (1144, 321),
    (1157, 310), (1182, 301), (1193, 295), (1207, 273), (1232, 261),
    (1241, 249), (1257, 241), (1268, 230), (1275, 216), (1288, 204),
    (1269, 214), (1254, 227), (1268, 201), (1288, 186), (1315, 174),
    (1344, 153), (1370, 129), (1394, 94), (1404, 61), (1407, 23),
]
PROFILE_SHADOW = [
    (97, 609), (100, 637), (110, 666), (130, 690), (151, 709), (176, 744), (192, 774),
    (204, 793), (216, 818), (221, 832), (229, 840), (239, 845), (253, 866),
    (242, 857), (252, 875), (271, 891), (278, 902), (291, 912), (310, 938),
    (336, 913), (343, 902), (360, 884), (371, 877), (390, 869), (409, 851),
    (425, 838), (397, 849), (407, 838), (426, 830), (462, 826), (483, 820),
    (507, 804), (480, 811), (502, 795), (525, 785), (544, 771), (530, 774),
    (545, 764), (575, 755), (603, 743), (618, 729), (632, 701), (639, 682),
    (678, 662), (690, 630), (702, 599), (98, 592),
]
PROFILE_MOON = [
    (804, 590), (820, 627), (830, 663), (839, 693), (851, 720), (866, 738), (894, 766),
    (912, 800), (920, 813), (930, 821), (943, 843), (920, 820), (931, 839),
    (943, 850), (955, 855), (969, 866), (978, 883), (990, 893), (1001, 907),
    (1014, 918), (1030, 939), (1049, 918), (1066, 898), (1082, 878),
    (1107, 869), (1126, 848), (1149, 837), (1180, 831), (1192, 825),
    (1210, 821), (1226, 812), (1245, 795), (1222, 805), (1232, 791),
    (1245, 780), (1267, 768), (1305, 759), (1341, 742), (1360, 723),
    (1379, 697), (1396, 688), (1394, 683), (1380, 689), (1400, 667), (1436, 632), (1445, 589),
]


def surface(u, v, outline):
    """Rasterize a hand-traced UV boundary and its anti-aliased ink."""
    inside = np.zeros(u.shape, dtype=bool)
    closest = np.inf
    for (x0, y0), (x1, y1) in zip(outline, outline[1:] + outline[:1]):
        dx, dy = x1-x0, y1-y0
        if dy:
            inside ^= ((v >= y0) != (v >= y1)) & (u < x0+dx*(v-y0)/dy)
        t = ramp(((u-x0)*dx + (v-y0)*dy)/(dx*dx + dy*dy), 0, 1)
        closest = np.minimum(closest, (u-x0-dx*t)**2 + (v-y0-dy*t)**2)
    return np.where(inside, 1, -1)*np.sqrt(closest)


def sample(pixels, u, v):
    """Bilinear sample in sheet coordinates."""
    i = np.clip(u, 0, pixels.shape[1]-2)
    j = np.clip(v, 0, pixels.shape[0]-2)
    a, b = i.astype(int), j.astype(int)
    f, g = (i-a)[..., None], (j-b)[..., None]
    return ((pixels[b, a]*(1-f) + pixels[b, a+1]*f)*(1-g)
            + (pixels[b+1, a]*(1-f) + pixels[b+1, a+1]*f)*g)


def fabric(x, y, pixels):
    """Back the jaw with the design's dark collar. Its upper edge stays
    under the flame, and the lower edge overlaps the animated cape.
    """
    d = surface(x, y, [
        (-46, -39), (-48, -14), (-51, 4), (-42, 13), (-32, 15),
        (-24, 20), (-10, 26), (1, 28), (8, 9), (8, -27),
    ])
    alpha = ramp(d, -.6, .6)
    u = np.clip(380 - x*1.82, 380, 467)
    v = 896 - .55*(u-380) + .0019*(u-406)**2
    v += np.clip(y-.54*x-18, -4, 4)
    grain = sample(pixels, u, v)
    shade = .65 + .42*ramp(y-.53*x, 10, 21)
    rgb = np.minimum(grain, 56) * (shade * (.12+.88*ramp(d, 1, 4)))[..., None]
    return np.dstack((rgb, np.full_like(d, 255))) * alpha[..., None]


@lru_cache(maxsize=4)
def portrait(lunar, side):
    """Register the artist's eyes and mouth on the head socket, at native density."""
    from PIL import Image
    sheet = ROOT/'art/source/illustrations/head/revenge-face.png'
    with Image.open(sheet) as img:
        if img.size != (1447, 1087):
            raise ValueError('Expected a 1447x1087 sheet for the four registered portraits')
        pixels = np.asarray(img.convert('RGB'))
    # The side portraits look left on paper and right in the game atlas.
    y, x = np.mgrid[TOP:BOTTOM, -HALF:HALF]
    if side:
        u = (1109 if lunar else 384.65) - 2.135*x
        v = 848.5 + 2.135*y
        outline = PROFILE_MOON if lunar else PROFILE_SHADOW
    else:
        u = (1084 if lunar else 360) + 2.135*x
        v = 291.5 + 2.135*y
        outline = FRONT_MOON if lunar else FRONT_SHADOW
    d = surface(u, v, outline)
    # Sample a 2x2 footprint in linear texture coordinates before premultiplication.
    rgb = np.zeros((*x.shape, 3), float)
    for oy in (-.5, .5):
        for ox in (-.5, .5):
            rgb += sample(pixels, u+ox, v+oy) / 4
    rgb *= (.045+.955*ramp(d, 1.6, 3.25))[..., None]
    alpha = ramp(d, -1.25, 1.25)[..., None]
    result = np.dstack((rgb, np.full_like(d, 255))) * alpha
    if side:
        result += fabric(x, y, pixels) * (1-alpha)
    return np.rint(result).astype(np.uint8)


def stitch(moving, face, left, side):
    """Register both outlines along the cheeks before crossfading the grain.

    The frame-specific flare moves several texels across the fixed face.
    Align only the outside strip so a second, translucent tip cannot form.
    Eye and jaw coordinates are independent of the animation frame.
    """
    result = face.copy()
    rows = 60 if side else 41
    y = np.arange(rows)[:, None] + TOP
    row = np.arange(rows)[:, None]
    x = np.arange(face.shape[1])[None, :]
    local = x + left
    rear = (local < 0) & side
    f = ramp(y, TOP, np.where(rear, -40, -59))
    w = ramp(np.abs(local), 72, 120)
    t = ramp(y, TOP+w*7, TOP+9+w*23+rear*20)

    def bounds(a):
        solid = a[:rows, :, 3] >= 128
        return solid.argmax(1)[:, None], (solid.shape[1]-1-solid[:, ::-1].argmax(1))[:, None]

    l0, r0 = bounds(moving)
    l1, r1 = bounds(face)
    a = np.where(local < 0, l0, r0)
    b = np.where(local < 0, l1, r1)
    destination = a+(b-a)*f
    influence = ramp(np.abs(local), 70, np.maximum(74, np.abs(destination+left)))

    def fetch(plane, edge):
        col = np.clip(x + (edge-destination)*influence, 0, plane.shape[1]-1.001)
        i = col.astype(int)
        return blend(plane[row, i], plane[row, i+1], (col-i)[:, :, None])

    result[:rows] = blend(fetch(moving, a), fetch(face, b), t[:, :, None])
    return result


def donors(paths):
    """Keep the existing mask while the eyes and hair start to burn."""
    refs = {}
    for path in paths:
        with ZipFile(path) as z:
            build = parse_build_bin(z.read("build.bin"))
            if not any(s['name'].endswith('_out_04') for s in build['symbols']):
                continue
            page = next(levels(z.read('atlas-0.tex')))
        for (m, clip, i, view), tile, region, _ in tiles(build, page):
            if view == 0 and clip == 'out' and i == 4:
                ref = np.zeros((BOTTOM-TOP, HALF*2, 4), np.uint8)
                ref[region] = tile
                refs[m] = ref
    return {
        m: (portrait(2 <= m <= 5, False), portrait(2 <= m <= 5, True), refs[m])
        for m in range(8)
    }


def light(tile, portrait, x, y, i, side):
    """Follow the rising fireline without clipping the uncovered hair.

    Coordinates follow the moving crest in the registered ignition cels.
    The first two cels still show the mask. The smile appears in the next
    two, then the eyes. Keep the same jaw as the fully lit face.
    """
    if i == 2:
        if side:
            wave = [(-69, 16), (-49, 7), (-38, -1), (-28, 2), (-14, -13),
                    (0, -27), (15, -29), (26, -21), (39, -17), (55, -21), (92, -10)]
        else:
            wave = [(-105, 22), (-80, 5), (-60, 1), (-48, -12), (-37, -10),
                    (-27, -27), (-17, -26), (-8, -20), (4, -21), (14, -25),
                    (29, -17), (42, -19), (57, -6), (71, 2), (93, 17)]
    elif i == 3:
        if side:
            wave = [(-114, -48), (-89, -36), (-48, -26), (-16, -27),
                    (5, -39), (26, -24), (45, -18), (71, -29), (95, -30)]
        else:
            wave = [(-123, -57), (-75, -20), (-50, -15), (-22, -28),
                    (6, -23), (33, -19), (52, -15), (82, -32), (119, -54)]
    elif side:
        wave = [(-125, -84), (-56, -47), (-30, -52), (1, -65), (17, -73),
                (48, -60), (70, -47), (98, -55), (145, -85)]
    else:
        wave = [(-132, -88), (-79, -81), (-52, -71), (-22, -51), (0, -49),
                (20, -50), (51, -71), (80, -84), (124, -87)]
    crest = np.interp(x, *zip(*wave))
    width = 3 if i < 4 else 7
    return blend(tile, portrait, ramp(y, crest-width, crest+width))


def fit(key, tile, region, poses):
    m, clip, i, view = key
    front, profile, mask = poses[m]
    x = np.arange(-HALF, HALF)[region[1]][None, :, None]
    y = np.arange(TOP, BOTTOM)[region[0]][:, None, None]
    face = (profile if view else front)[region]
    if clip == 'in' and 2 <= i <= 6:
        if i >= 4:
            face = stitch(tile, face, int(x.min()), bool(view))
        return light(tile, face, x, y, i, view)
    if view:
        if clip == 'in' and i == 1:
            return blend(tile, face, ramp(x, 59, 70)*ramp(y, 9, 17))
        if clip == 'out' and i == 2:
            return blend(tile, face, ramp(x, 78, 88)*ramp(y, -54, -38))
        if (clip == 'in' and i == 0) or (clip == 'out' and i > 2):
            return tile
    elif (clip == 'in' and i < 2) or (clip == 'out' and i in (2, 3)):
        return blend(tile, mask[region], ramp(y, -47, -29))
    elif clip == 'out' and i >= 4:
        return tile
    return stitch(tile, face, int(x.min()), bool(view))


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


def guard_sparks(alpha, haze, igniting):
    """Keep fading flame tips separated from the slow falloff around them."""
    # Over the top of a cel, follow the local haze gradient from the
    # transparent side. A sharp rise above this envelope marks a wisp,
    # even when its interior is as transparent as the surrounding wash.
    top = alpha[:128]
    # Quarter-alpha units keep the envelope integral. During ignition
    # the emerging wisp has a softer edge than a fully burning one.
    step = 3 if igniting else 5
    envelope = top * 4
    for _ in range(16):
        vertical = envelope.copy()
        np.minimum(vertical[1:], envelope[:-1], out=vertical[1:])
        np.minimum(vertical[:-1], envelope[1:], out=vertical[:-1])
        low = vertical.copy()
        np.minimum(low[:, 1:], vertical[:, :-1], out=low[:, 1:])
        np.minimum(low[:, :-1], vertical[:, 1:], out=low[:, :-1])
        envelope = np.minimum(envelope, low + step)
    haze[:len(top)] &= top*4 <= envelope + 20


def lunar_haze(tile, igniting):
    """Identify the diffuse lunar wash by its low opacity and gradual falloff.

    The wash peaks near 60/255. It is cool white at full moon, but is
    darkened on parts of the waxing half moon. Use local alpha similarity
    in addition to colour, and only accept regions wide enough to contain
    a 3x3 core. The opaque flame, outline and isolated details are retained.
    """
    from PIL import Image, ImageFilter

    alpha = tile[..., 3].astype(np.int16)
    faint = (alpha > 0) & (alpha < 64)
    padded = np.pad(alpha, 1)
    h, w = alpha.shape
    spread = 1 + alpha//9
    matches = np.zeros_like(alpha, np.uint8)
    for i in range(3):
        for j in range(3):
            if i == j == 1:
                continue
            other = padded[i:i+h, j:j+w]
            matches += (other > 0) & (np.abs(alpha - other) <= spread)
    core = faint & (matches >= 5)
    area = Image.fromarray(core.astype(np.uint8)).filter(ImageFilter.MinFilter(3))
    near = np.asarray(area.filter(ImageFilter.MaxFilter(7))) != 0
    # At the outermost edge the light can have only two neighbours. Keep
    # dark, high-contrast texels on the ink side of the transition.
    pale = tile[..., 2].astype(np.int16)*4 + 7 >= alpha*3
    haze = near & faint & ((matches >= 4) | (pale & (matches >= 2)))
    guard_sparks(alpha, haze, igniting)
    return haze


def clear_moonlight(build, chain):
    """Remove the wash after registration, including rear and mixed cels."""
    page = chain[0]
    erased = np.zeros(page.shape[:2], bool)
    count = 0
    for (m, clip, i, view), vertices, tile, (u, v) in views(build, page):
        if not 2 <= m <= 5 or (clip == 'out' and i >= 12):
            continue
        # The new face and collar have no halo. Keep their texels identical
        # in every fully lit frame, even at the anti-aliased contour.
        mixed = (clip == 'in' and i < 4) or (clip == 'out' and i > 1)
        if view < 2 and not mixed:
            top = vertices[0, 1]*DENSITY if clip == 'out' else vertices[:, 1].max()*DENSITY - len(tile)
            tile = tile[:max(0, -40 - round(top))]
        haze = lunar_haze(tile, clip == 'in')
        if haze.any():
            erased[v:v+len(tile), u:u+tile.shape[1]] |= haze
            count += 1
    if not count:
        return 0
    page[erased] = 0
    # Refilter only mip texels covering the removed wash. Use the actual
    # premultiplied children so the old rounding cannot leave a faint rim.
    for parent in chain[1:]:
        h, w = parent.shape[:2]
        erased = erased.reshape(h, 2, w, 2).any(axis=(1, 3))
        y, x = np.nonzero(erased)
        y, x = y*2, x*2
        total = page[y, x].astype(np.uint16) + page[y, x+1] + page[y+1, x] + page[y+1, x+1]
        parent[erased] = (total + 2)//4
        page = parent
    return count


# Local Y of the lowest texel centre at half alpha after fitting the new
# portraits. Each pair gives the front and profile for one flame colour.
PORTRAIT_CHIN = ((21.1035, 22.3435), (20.5664, 22.8812))
# The first two front ignition frames still have the old mask on the
# stretched ignition mesh. Its tip needs a separate correction.
IGNITION_MASK_CHIN = ((31.8521, 28.6275), (34.0021, 34.0021))


def seat_chins(build, atlas_height):
    """Move the finished heads in local space, leaving the UVs untouched."""
    vertices = build['vertices']
    for symbol in build['symbols']:
        if symbol['name'] == 'wr_hidden':
            continue
        phase, clip, index = symbol['name'].split('_')
        lunar = 2 <= int(phase[2:]) <= 5
        i = int(index)
        if clip == 'out' and i > len(EXTINCTION):
            continue
        for frame in symbol['frames']:
            view = frame['frame']
            if view == 2:  # The nape is already aligned.
                continue
            side = view == 1
            chin = PORTRAIT_CHIN[lunar][side]
            if clip == 'in' and i < 2:
                if side:
                    continue
                chin = IGNITION_MASK_CHIN[lunar][i]
            dy = CHIN[view] - chin
            start = frame['vertex_start']
            end = start + frame['vertex_count']
            mesh = vertices[start:end]
            if len(mesh) == 6:
                frame['y'] += dy
                vertices[start:end] = [(x, y+dy, z, u, v, p) for x, y, z, u, v, p in mesh]
                continue

            # Only the burning side of a mixed frame follows the offset.
            # The existing triangles interpolate across the flame boundary.
            if clip == 'in':
                fixed = IGNITION[i][0]
                moved = sorted({v[1] for v in mesh})[-2]
                rows = [y + dy * min(1., max(0., (y-fixed)/(moved-fixed)))
                        for _, y, *_ in mesh]
            elif i == 1:
                # The last intact jaw spans the original extinction seam.
                # Keep the same density as out_00 until the mask returns.
                top, v0 = mesh[0][1], mesh[0][4]
                rows = [top + dy + (v0-v[4])*atlas_height/DENSITY for v in mesh]
            else:
                fixed = EXTINCTION[i-1][1]
                fade = min(1., (len(EXTINCTION)+1-i)/5)
                rows = [y + dy*fade if y < fixed else y for _, y, *_ in mesh]
            vertices[start:end] = [(v[0], y, *v[2:]) for v, y in zip(mesh, rows)]
            frame['y'] = (min(rows) + max(rows))/2
            frame['h'] = max(rows) - min(rows)


def check_chins(build, page):
    """Catch changes to the visible jawline, including the mixed meshes."""
    for key, vertices, tile, _ in views(build, page):
        _, clip, i, view = key
        if view == 2 or (clip == 'out' and i >= 2) or (clip == 'in' and i < 2 and view == 1):
            continue
        # The lowest opaque row may lie inside a strip with a different
        # scale. Evaluate its original UV against the final mesh.
        row = np.flatnonzero((tile[..., 3] >= 128).any(axis=1))[-1]
        v = vertices[:, 4]
        tip = v.max() - (row + .5)/page.shape[0]
        order = v.argsort()
        y = np.interp(tip, v[order], vertices[order, 1])
        if abs(y - CHIN[view]) > .001:
            raise ValueError(f'Jaw at {y:.4f}, expected {CHIN[view]} in {key}')


def compile_page(args):
    path, out, poses = args
    with ZipFile(path) as z:
        raw = z.read('build.bin')
        data = bytearray(z.read('atlas-0.tex'))
        headers = z.infolist()
    chain = list(levels(data))
    build = parse_build_bin(raw)
    count = 0
    for key, tile, region, origin in tiles(build, chain[0]):
        new = fit(key, tile, region, poses)
        if np.array_equal(new, tile):
            continue
        update_mips(chain, tile, new, *origin)
        tile[:] = new
        count += 1
    cleaned = clear_moonlight(build, chain) if any(2 <= m <= 5 for m in poses) else 0
    seat_chins(build, chain[0].shape[0])
    check_chins(build, chain[0])
    positioned = serialize_build_bin(build)
    if count or cleaned:
        with ZipFile(out/path.name, 'w') as z:
            z.writestr(headers[0], positioned)
            z.writestr(headers[1], data, compresslevel=6)
    elif positioned != raw:
        write_page(path, out/path.name, positioned)
    else:
        shutil.copyfile(path, out/path.name)
    return count, cleaned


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
        registered, cleaned = zip(*pool.map(compile_page, work))
    if args.install:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        for record in manifest['prebuilt_archives']:
            if record['archive'].startswith('anim/wili_revenge_m'):
                path = ROOT/record['archive']
                shutil.copyfile(args.out/path.name, path)
                record['runtime_sha256'] = sha256(path.read_bytes()).hexdigest()
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    print(f"Updated {sum(registered)} faces and cleared haze in {sum(cleaned)} views across {len(paths)} pages in {args.out}")


if __name__ == '__main__':
    main()
