"""Fit the shoulder mantle to Wili's existing BILD artwork and attack drape.

Replay with the character archive from c2c6191, before build_wili_actions.py.
Only the upper cloth mesh changes. Both KTEX pages stay untouched.
"""
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

# The animated torsos use one of the three base UV rectangles. In particular,
# spin attacks change artwork mid-clip even though their facing flag is fixed.
FRONT_FRAMES = frozenset((0, 34, 35, 36, *range(45, 63), *range(71, 79), 82, 83))
BACK_FRAMES = frozenset((6, 29, 30, 31, 66, 67, 79, *range(86, 94)))

# Register the cloth to the top half of the sleeve, in local torso units.
# The two innermost pins anchor the clasp and the rear V to the chest.
Z = (0, 0)
FRONT = (
    (-29, -20, -14, -7, 13, 21, 30),
    [
        (-71, Z, Z, Z, Z, Z, Z, Z),
        (-62, (-5, -1), (-5, -1), (-2, -1), Z, Z, (5, -1), (5, -1)),
        (-55, (-11, -2), (-11, -2), (-5, -2), Z, Z, (10, -2), (10, -2)),
        (-45, (-11, -3), (-10, -3), (-4, -1), Z, Z, (9, -3), (10, -3)),
        (-36, (-10, -4), (-7, -2), (-1, 0), Z, Z, (6, -2), (10, -4)),
        (-29, (-9, -6), (-3, -2), Z, Z, Z, (3, -2), (9, -6)),
        (-24, (-7, -7), Z, Z, Z, Z, Z, (6, -5)),
        (-19, Z, Z, Z, Z, Z, Z, Z),
    ])
BACK = (
    (-32, -23, -17, -9, 3, 11, 18, 29),
    [
        # Cover both extremes of the idle swing, including the outer sleeve
        # points. The collar rises less than the shoulders to keep its arc.
        (-73, (-7, -8), (-7, -8), (-6, -4), (-2, -4), (2, -4), (5, -4), (6, -8), (6, -8)),
        (-63, (-10, -15), (-10, -15), (-6, -12), (-2, -4), (2, -4), (6, -11), (12, -14), (12, -14)),
        (-55, (-16, -8), (-16, -8), (-4, -6), Z, Z, (6, -6), (20, -8), (20, -8)),
        (-46, (-12, -6), (-12, -6), (-3, -2), Z, Z, (4, -2), (12, -6), (14, -6)),
        (-37, (-8, -7), (-6, -5), (-1, 0), Z, Z, (1, 0), (7, -5), (10, -7)),
        (-29, (-5, -12), (-2, -8), Z, Z, Z, Z, (3, -6), (7, -12)),
        (-23, (-4, -14), (-2, -9), Z, Z, Z, Z, (1, -4), (6, -12)),
        (-19, (-3, -12), (-1, -7), Z, Z, Z, Z, Z, (3, -9)),
    ])


# On a quarter turn only the near wing is spread. Keep the foreshortened
# side, the tilted collar, the brooch and the tunic in their painted positions.
def _turn(direction, anchor, shoulder, tip_y):
    pins = [direction * v for v in (anchor, shoulder)]
    rows = [(-69, Z, Z), (-60, Z, (direction*8, -2)), (-48, Z, (direction*12, -2)),
            (-34, Z, (direction*11, -1)), (tip_y, Z, (direction*9, 0)), (tip_y+5, Z, Z)]
    if direction < 0:
        return pins[::-1], [(y, right, left) for y, left, right in rows]
    return pins, rows


TURNS = {1: _turn(1, -4, 12, -31), 2: _turn(-1, -10, 8, -29),
         7: _turn(1, -4, 16, -22), 8: _turn(-1, -4, 16, -22)}


# The were-moose transformation already requests the missing torso:99.
# Leave the game's reserved poses alone. Five heights per sleeve let the
# two shoulders move independently without an extra symbol or draw call.
REST = 1
POSES = {}
for _base in (0, 6, 1, 2, 7, 8):
    for _left in range(5) if _base not in (1, 7) else (REST,):
        for _right in range(5) if _base not in (2, 8) else (REST,):
            if (_left, _right) != (REST, REST):
                POSES[_base, _left, _right] = 100 + len(POSES)
BASE_FRAME = {v: k[0] for k, v in POSES.items()}


def _lift(panel, left, right):
    pins, rows = panel
    # The rear collar follows the shoulder slightly. The hanging points of
    # the cloth travel farther than its shoulder line when the elbow rises.
    def point(y, dx, dy):
        if not dx:
            return dx, dy
        level = right if dx > 0 else left
        weight = min(1., abs(dx)/6)
        if panel is FRONT and 0 < dx <= 6 and y >= -36:
            weight *= .4  # Protect the lower horn of the crescent.
        drop = min(1., max(0., (y+66)/29))
        # A foreshortened empty arm raises the cloth and draws it in.
        # A weapon holds the elbow outwards instead.
        if panel is FRONT and REST < level < 3.5:
            amount = level - REST
            return dx*(1-.265*amount*drop), dy-amount*weight*drop*4.05
        amount = level - REST
        if panel is BACK:
            return dx*(1+amount*(.065-.15*drop)), dy-amount*weight*drop*2.5
        return dx*(1+amount*.065), dy-amount*weight*drop*2.4

    return pins, [(y, *(point(y, dx, dy) for dx, dy in row))
                  for y, *row in rows]


def _sleeves(frame, names, chest, base, clip):
    from build_wili_run_perspective import _mat_inv_2d, _mat_mul_2d, _mat_det
    if abs(_mat_det(chest["matrix"])) < .1:
        return REST, REST
    inv = _mat_inv_2d(chest["matrix"])
    # The carry gaits are shared with empty hands. Follow the normal swing
    # there, the visible carry chain for dedicated weapon and guard clips.
    armed = clip.startswith(("wili_scimitar_", "wili_weapon_")) or (
        clip.startswith("wili_carry_") and not clip.startswith(("wili_carry_run_", "wili_carry_walk_")))
    hidden = "ARM_normal" if armed else "ARM_carry"
    levels = [REST, REST]
    best = [(True, float("inf"))] * 2
    rear = base in (6, 7, 8)
    for e in frame["elements"]:
        if names[e["symbol"]] != "arm_upper":
            continue
        a, b, c, d, x, y = _mat_mul_2d(inv, e["matrix"])
        side = int(x > 0)
        if (side and base in (2, 8)) or (not side and base in (1, 7)):
            continue
        distance = abs(abs(x)-17) + abs(y+(59 if rear else 53))
        # A few actions supply only one chain, or repeat the same arm on
        # two layers. Prefer the visible chain closest to the sleeve root.
        rank = (names[e["layer"]] == hidden, distance)
        if rank >= best[side] or distance > 42:
            continue
        best[side] = rank
        # Both sleeve drawings span y=-7..44. Sample the mid-sleeve,
        # partway towards its visible outer edge, including mirrored arms.
        sx = (1 if x > 0 else -1) * (1 if a > 0 else -1)
        height = y + 18.5*d + sx*6*b
        level = (-(48 if rear else 41)-height)/3.5
        if base == 0 and e["frame"] == 1:
            levels[side] = 4 if level > 1 else REST
        else:
            maximum = 3 if base == 0 else 4
            levels[side] = max(0, min(maximum, REST+round(level)))
    return tuple(levels)


def follow_sleeves(clip, names, *, verify=False):
    from build_wili_run_perspective import _split_hat_variant, BASE_IDLE_CLIPS
    resting = _split_hat_variant(clip["name"])[0] in BASE_IDLE_CLIPS
    initial = {}
    for i, frame in enumerate(clip["frames"]):
        for e in frame["elements"]:
            if names[e["symbol"]] != "torso":
                continue
            k = BASE_FRAME.get(e["frame"], e["frame"])
            if k not in (0, 6, 1, 2, 7, 8):
                continue
            pair = _sleeves(frame, names, e, k, clip["name"])
            if resting:
                # Keep breathing subpixel changes from toggling a cloth pose.
                pair = initial.setdefault(k, pair)
            target = POSES.get((k, *pair), k)
            if verify and e["frame"] != target:
                raise ValueError(f"Wrong sleeve pose in {clip['name']} ({clip['facing']}) #{i}")
            if not verify:
                e["frame"] = target



def attack_lifts(folder):
    """Read the arm pose for each existing animated scimitar cloth drawing.

    These frames already have their own twist and skirt. Several strikes
    share a drawing, so use its mean lift and retain its original number.
    """
    import build_wili_run_perspective as run
    samples = defaultdict(list)
    for name in ("wili_body_fit.zip", "wili_scimitar_attack.zip"):
        with ZipFile(folder / name) as z:
            data = z.read("anim.bin")
        spans, _, _, names = run.index_clips(data)
        for clip, _, start, _ in spans:
            if not clip.startswith("wili_scimitar_") or "atk" not in clip:
                continue
            for frame in run._decode_clip_record(data, start)["frames"]:
                for e in frame["elements"]:
                    k = e["frame"]
                    if names[e["symbol"]] != "torso" or k <= 10:
                        continue
                    if k in FRONT_FRAMES or k in BACK_FRAMES:
                        base = 0 if k in FRONT_FRAMES else 6
                        samples[k].append(_sleeves(frame, names, e, base, clip))
    return {k: tuple(sum(v)/len(v) for v in zip(*poses)) for k, poses in samples.items()}


def _strip(upper, lower):
    """Join two rows, including the transition to the original waist pins."""
    i = j = 0
    while i+1 < len(upper) or j+1 < len(lower):
        # Advance along the shorter UV interval first. Ties use the same
        # diagonal as the original mesh (upper right to lower left).
        if j+1 == len(lower) or i+1 < len(upper) and upper[i+1][3] <= lower[j+1][3]:
            yield upper[i], upper[i+1], lower[j]
            i += 1
        else:
            yield upper[i], lower[j+1], lower[j]
            j += 1


def _sample(grid, xs, ys, x, y):
    """Interpolate within the authored attack triangle, including its UVs."""
    i = min(len(xs)-2, bisect_right(xs, x)-1)
    j = min(len(ys)-2, bisect_right(ys, y)-1)
    u, v = (x-xs[i])/(xs[i+1]-xs[i]), (y-ys[j])/(ys[j+1]-ys[j])
    a, b = grid[j][i:i+2]
    c, d = grid[j+1][i:i+2]
    if u+v > 1:
        a, b, c = d, c, b
        u, v = 1-u, 1-v
    return tuple(p + u*(q-p) + v*(r-p) for p, q, r in zip(a, b, c))


def _rear_ink(triangles, pins):
    """Keep the painted stroke narrow without pulling in the sleeve cover."""
    def shift(v, dx, dy):
        return (v[0]+dx, v[1]+dy, *v[2:])

    # Locate the inside of the ink by material position, after the cloth
    # has followed the arms. The two sides cross different mesh diagonals.
    left, right = pins[-17, -55], pins[11, -55]
    inside = {left: shift(left, -2.75, -5.25), right: shift(right, 1, -5.5)}
    # Ease out the left corner. Pin the right outline where its diagonal
    # crosses the solid black rim, just inside the transparent edge.
    cuts = ((left, pins[-23, -46], .5, -3.2), (pins[18, -63], right, .43, 0))
    for tri in triangles:
        adjusted = tuple(inside.get(v, v) for v in tri)
        for a, b, t, dx in cuts:
            if a in tri and b in tri:
                # Both adjacent triangles must share the same point and UV.
                point = shift(tuple(x+t*(y-x) for x, y in zip(a, b)), dx, 0)
                for end in (a, b):
                    yield tuple(point if v == end else p for v, p in zip(tri, adjusted))
                break
        else:
            yield adjusted


def _fit(frame, src, mesh, panel):
    left, top = src[0][:2]
    right, bottom = src[4][:2]
    if len(mesh) == 6:
        xs, ys = [left, right], [top, bottom]
        grid = [src[:2], [src[2], src[4]]]
        tail = []
    else:
        # The top four rows of quads follow the swing. Retain the original
        # fifth row of pins and everything below it (belt and split skirt).
        xs, ys = [left, -16, 0, 16, right], [top, -63, -45, -28, -14]
        grid = [mesh[i:i+24:6] + [mesh[i+19]] for i in range(0, 120, 24)]
        tail = mesh[96:]
    pins, controls = panel
    rows = [grid[0]]
    rear = frame["frame"] in BACK_FRAMES or BASE_FRAME.get(frame["frame"]) == 6
    if rear:
        # Subdivide the top edge above the raised shoulders. A single fan
        # from the old corners would fold across the lower neck pins.
        rows[0] = [_sample(grid, xs, ys, x, top) for x in (left, *pins, right)]
    for y, *offsets in controls:
        row = []
        for x, (dx, dy) in zip([left, *pins, right], [offsets[0], *offsets, offsets[-1]], strict=True):
            px, py, *uv = _sample(grid, xs, ys, x, y)
            row.append((px+dx, py+dy, *uv))
        rows.append(row)
    if not tail:
        # End the deformation above the belt, even on a single static quad.
        rows.append([_sample(grid, xs, ys, x, -14) for x in (left, *pins, right)])
    rows.append(grid[-1])
    triangles = (tri for above, below in zip(rows, rows[1:]) for tri in _strip(above, below))
    if rear:
        anchors = {(x, row[0]): v for row, line in zip(controls, rows[1:])
                   for x, v in zip(pins, line[1:-1])}
        triangles = _rear_ink(triangles, anchors)
    result = []
    for a, b, c in triangles:
        if (b[0]-a[0])*(c[1]-a[1]) <= (b[1]-a[1])*(c[0]-a[0]):
            raise ValueError(f"Folded mantle on torso {frame['frame']}: {a[:2]} {b[:2]} {c[:2]}")
        result.extend((a, b, c))
    result.extend(tail)
    x, y = zip(*(v[:2] for v in result))
    frame.update(x=(min(x)+max(x))/2, y=(min(y)+max(y))/2,
                 w=max(x)-min(x), h=max(y)-min(y))
    return result


def fit_mantle(build, attacks=None):
    old = build['vertices']
    frames = next(s['frames'] for s in build['symbols'] if s['name'] == 'torso')

    def verts(f):
        return old[f['vertex_start']:f['vertex_start']+f['vertex_count']]

    source = {f['frame']: verts(f) for f in frames if f['frame'] < 11}
    if len(source) != 11 or any(len(v) != 6 for v in source.values()):
        raise ValueError("Expected the original torso quads, before fitting the mantle")
    updates = {}
    for f in frames:
        k = f['frame']
        if k in FRONT_FRAMES:
            base, panel = 0, FRONT
        elif k in BACK_FRAMES:
            base, panel = 6, BACK
        elif k in TURNS:
            base, panel = k, TURNS[k]
        else:
            continue
        mesh = verts(f)
        if len(mesh) != (6 if base == k else 216) or mesh[0][3:] != source[base][0][3:]:
            raise ValueError(f"Unexpected torso UVs on frame {k}")
        if attacks and k in attacks:
            panel = _lift(panel, *attacks[k])
        updates[f['vertex_start']] = _fit(f, source[base], mesh, panel)

    if len(updates) != len(FRONT_FRAMES) + len(BACK_FRAMES) + len(TURNS):
        raise ValueError("Incomplete set of mantle frames")

    result = []
    all_frames = (f for s in build["symbols"] for f in s["frames"])
    for f in sorted(all_frames, key=lambda f: f["vertex_start"]):
        points = updates.get(f['vertex_start'], verts(f))
        f.update(vertex_start=len(result), vertex_count=len(points))
        result.extend(points)
    panels = {0: FRONT, 6: BACK, **TURNS}
    for (base, left, right), fid in POSES.items():
        f = dict(frame=fid, duration=1, vertex_start=len(result))
        points = _fit(f, source[base], source[base], _lift(panels[base], left, right))
        f['vertex_count'] = len(points)
        frames.append(f)
        result.extend(points)
    build['vertices'] = result


def main():
    import argparse
    from build_wili_front_run_sprites import parse_build_bin, serialize_build_bin
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error('Stage into a separate archive')
    with ZipFile(args.source) as z:
        build = parse_build_bin(z.read('build.bin'))
        fit_mantle(build)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(args.output, 'w') as out:
            for i in z.infolist():
                out.writestr(i, serialize_build_bin(build) if i.filename == 'build.bin' else z.read(i))


if __name__ == '__main__':
    main()
