"""Fit the shoulder mantle to Wili's existing BILD artwork and attack drape.

Replay with the character archive from c2c6191, before build_wili_actions.py.
Only the upper cloth mesh changes. Both KTEX pages stay untouched.
"""
from bisect import bisect_right
from pathlib import Path
from zipfile import ZipFile

# The animated torsos use one of the three base UV rectangles. In particular,
# spin attacks change artwork mid-clip even though their facing flag is fixed.
FRONT_FRAMES = frozenset((0, 34, 35, 36, *range(45, 63), *range(71, 79), 82, 83))
BACK_FRAMES = frozenset((6, 29, 30, 31, 66, 67, 79, *range(86, 94)))

# Coordinates in the original torso, in world units. Each row gives (dx, dy)
# at successive pins, from the left to the right. The inner pair stays on
# the clasp / centre pleat. The two drawings have different centre lines.
Z = (0, 0)
FRONT = (
    (-29, -19, -13, -7, 8, 14, 20, 29),
    [
        (-71, Z, Z, Z, Z, Z, Z, Z, Z),
        (-62, (-2, -2), (-2, -2), (-1, -2), Z, Z, (1, -2), (2, -2), (2, -2)),
        (-54, (-16, -3), (-16, -3), (-9, -6), Z, Z, (7, -5), (14, -2), (14, -2)),
        (-46, (-16, -2), (-16, -2), (-6, -2), Z, Z, Z, (13, -1), (16, -2)),
        (-39, (-15, -3), (-11, -2), (-3, 0), Z, Z, Z, (10, -2), (16, -3)),
        (-34, (-14, -4), (-6, -2), (-1, 0), Z, Z, Z, (7, -1), (15, -4)),
        (-28, (-8, -4), (-2, -1), Z, Z, Z, Z, (3, -1), (12, -4)),
        (-19, Z, Z, Z, Z, Z, Z, Z, Z),
    ])
BACK = (
    (-32, -23, -17, -9, 3, 11, 18, 29),
    [
        (-74, Z, Z, Z, Z, Z, Z, Z, Z),
        (-62, (-10, -7), (-10, -7), (-3, -7), Z, Z, (6, -7), (14, -7), (14, -7)),
        (-55, (-11, -6), (-11, -6), (-3, -4), Z, Z, (5, -4), (16, -6), (17, -6)),
        (-47, (-13, -4), (-13, -4), (-3, -2), Z, Z, (4, -2), (18, -4), (18, -4)),
        (-40, (-14, -4), (-14, -4), (-1, -1), Z, Z, (2, -1), (16, -4), (18, -4)),
        (-33, (-15, -6), (-9, -4), Z, Z, Z, Z, (10, -4), (17, -6)),
        (-27, (-13, -9), (-4, -3), Z, Z, Z, Z, (5, -3), (15, -8)),
        (-22, (-11, -11), (-1, -2), Z, Z, Z, Z, (1, -2), (12, -7)),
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
    result = []
    for above, below in zip(rows, rows[1:]):
        for a, b, c in _strip(above, below):
            if (b[0]-a[0])*(c[1]-a[1]) <= (b[1]-a[1])*(c[0]-a[0]):
                raise ValueError(f"Folded mantle on torso {frame['frame']}: {a[:2]} {b[:2]} {c[:2]}")
            result.extend((a, b, c))
    result.extend(tail)
    x, y = zip(*(v[:2] for v in result))
    frame.update(x=(min(x)+max(x))/2, y=(min(y)+max(y))/2,
                 w=max(x)-min(x), h=max(y)-min(y))
    return result


def fit_mantle(build):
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
        updates[f['vertex_start']] = _fit(f, source[base], mesh, panel)

    if len(updates) != len(FRONT_FRAMES) + len(BACK_FRAMES) + len(TURNS):
        raise ValueError("Incomplete set of mantle frames")

    result = []
    all_frames = (f for s in build["symbols"] for f in s["frames"])
    for f in sorted(all_frames, key=lambda f: f["vertex_start"]):
        points = updates.get(f['vertex_start'], verts(f))
        f.update(vertex_start=len(result), vertex_count=len(points))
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
