"""Bake the trailing shin and rotating instep on Wili's front run.

Both feet share eight poses, ten frames apart. The boot rolls away from the
camera on the existing foot:21 atlas tile while the knee stays in view.
"""
from bisect import bisect_right
from struct import Struct

_VERTEX = Struct("<6f")
# Phase 10 joins the stop clip. Keep that pose and the leading foot unchanged.
# Per phase: knee lag, heel lift, toe roll, visible instep, lower edge.
_RECOVERY = {
    11: (.45, .31, .08, .19, 12.55),
    12: (.95, .72, .42, .61, 8.15),
    13: (1., .97, .80, 1., 4.22),
    14: (.80, 1., 1., 1., 3.76),
    15: (.48, .85, .97, .79, 5.32),
    16: (.17, .64, .73, .48, 8.1),
    17: (.01, .34, .42, .19, 11.7),
    18: (.00, .10, .15, .065, 14.20),
}
_CUFF = {12: .90, 13: 1., 14: 1., 15: 1., 16: .86}
# Pixel coordinates along the seam between the diagonal strap and the toe cap.
_U = (6, 12, 15, 17.5, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 44, 50)
_RIDGE = (28.8, 28.8, 28.8, 28.8, 29.05, 29.55, 30.35, 31.3, 31.9, 32.6,
          33., 33.4, 33.8, 33.8, 33.8, 33.8, 33.8)


def _float32(points):
    # Intermediate BILD meshes use single precision, including the UV grid.
    return [_VERTEX.unpack(_VERTEX.pack(*p)) for p in points]


def _remap(y, a, b, c):
    """Interpolate the joint offsets and translate the two free ends."""
    if y <= a[0]:
        return y + a[1] - a[0]
    if y >= c[0]:
        return y + c[1] - c[0]
    left, right = (a, b) if y <= b[0] else (b, c)
    return left[1] + (y-left[0]) * (right[1]-left[1]) / (right[0]-left[0])


def _shin(points, scale, stay, heel, toe, phase):
    rows = sorted({p[1] for p in points})
    if len(rows) != 11:
        raise ValueError("Expected eleven leg rows for the front stride")
    knee, band, ankle = rows[4], rows[7], rows[9]
    joint = knee + 2.85*stay/scale
    cuff = ankle - 7.65*heel/scale
    if cuff <= joint + 1.:
        raise ValueError("The recovering shin has folded past the knee")
    mid = (band-knee)/(ankle-knee)
    end = cuff + (2.1*heel - .95*abs(heel-toe))/scale
    edge = joint + (end-joint)*(mid + .143*heel)

    def bend(x, y, *rest):
        if y > knee:
            ny = _remap(y, (knee, joint), (band, edge), (ankle, end))
        else:
            ny = _remap(y, (0, 0), (knee, joint), (ankle, cuff))
        fade = max(0., min(1., (y-knee)/(ankle-knee)))
        swell = max(0., 1-abs(y-knee)/8.)
        return x*(1. + .128*stay*swell + .08*heel*fade), ny, *rest

    bent = _float32(bend(*p) for p in points)
    if phase not in _CUFF:
        return bent
    # Reveal the boot tongue below the cuff as the heel rises.
    rows = sorted({p[1] for p in bent})
    start, span = rows[7], rows[9]-rows[7]+3.25
    trim = 3.35 * _CUFF[phase]
    return [(x, y-trim*min(1., max(0., (y-start)/span)), *rest)
            for x, y, *rest in bent]


def _shoe(x, y, z, u, v, page, scale, heel, toe):
    if y <= 7.:
        ty = _remap(y, (-6., -6.+2.7*heel), (0, 0), (7., 7.+.55*toe))
    else:
        ty = _remap(y, (7., 7.+.55*toe), (11., 11.-.72*toe), (15.5, 15.5-3.33*toe))
    sole = max(0., min(1., y/12.))
    tx = x*(1-heel*(.12-.035*sole+.17*max(0., min(1., -y/6.))))
    return tx, ty-7.65*heel/scale, z, u, v, page


def _surface(points):
    """Sample the projected foot at a pixel within its 56 x 56 tile."""
    grid = {(p[3]*2048-1744, 176-p[4]*512): p for p in points}
    xs, ys = (sorted({p[i] for p in grid}) for i in (0, 1))
    if (xs[0], ys[0], xs[-1], ys[-1]) != (0, 0, 56, 56) or len(grid) != len(xs)*len(ys):
        raise ValueError("Expected the original front boot UV grid")

    def sample(x, y):
        i, j = bisect_right(xs, x), bisect_right(ys, y)
        x0, x1 = xs[i-1:i+1]
        y0, y1 = ys[j-1:j+1]
        tx, ty = (x-x0)/(x1-x0), (y-y0)/(y1-y0)
        # Follow the actual diagonal in each pair of BILD triangles.
        if tx + ty > 1:
            x0, x1, y0, y1 = x1, x0, y1, y0
            tx, ty = 1-tx, 1-ty
        a, b, c = grid[x0, y0], grid[x1, y0], grid[x0, y1]
        return tuple(a[k]*(1-tx-ty) + tx*b[k] + ty*c[k] for k in (0, 1))

    return sample


def _strip(upper, lower):
    for a, b, c, d in zip(upper, upper[1:], lower, lower[1:]):
        yield from (a, b, c, c, b, d)


def _turn(points, weight, tip):
    pos = _surface(points)

    def vertex(u, v, x, y):
        ox, oy = pos(u, v)
        return ox+weight*(x-ox), oy+weight*(y-oy), 0., (1744+u)/2048, (176-v)/512, 1.

    def instep(u, ridge, t):
        v = 10 + (ridge-10)*t
        q = min(1., max(0., (v-15)/14))
        x = (u-(28.05-q*1.85))*(.80-.108*q)
        corner = max(0., (t-.8)/.2)
        x = (1.-.055*corner)*x + .26*corner
        edge = min(1., abs(x)/8.3)
        y = tip-1.08-12.65*(1-t)-1.63*edge**2*t+.072*x*(1-t)
        return vertex(u, v, x, y)

    def cap(u, v, t):
        roll = min(1., t*2)
        x = (u-26.20+1.48*roll)*(.654-.083*roll)+.26*(1.-roll)
        y = tip-1.08-1.63*min(1., abs(x)/8.3)**2 + max(0., v-41.6)*.58
        return vertex(u, v, x, y)

    rows = [[instep(u, r, t) for u, r in zip(_U, _RIDGE)]
            for t in (-.28, 0, .14, .28, .42, .52, .62, .70, .8, .9, 1.)]
    if weight < 1:
        for t in (.18, .38, .63, .85, 1.):
            rows.append([cap(u, r+(41.6-r)*t, t) for u, r in zip(_U, _RIDGE)])
        for v in (43., 45., 49.):
            rows.append([cap(u, v, 1.) for u in _U])
    mesh = [p for a, b in zip(rows, rows[1:]) for p in _strip(a, b)]
    if weight == 1:
        # At full pitch, sample only the dark rolled edge. Interpolating from
        # the binding to the sole would leave a bright sliver of the toe.
        top, bottom = [], []
        for p, u in zip(rows[-1], _U):
            uv = (1744+u-1.25)/2048
            x = (u-26.20)*.615
            y = tip+.48-1.50*min(1., abs(x)/8.3)**2
            top.append((p[0], p[1], 0., uv, (176-41.85)/512, 1.))
            bottom.append((x, y, 0., uv, (176-45.5)/512, 1.))
        mesh.extend(_strip(top, bottom))
    return mesh


def _recover_mesh(name, vertices, phase, scale):
    """Apply the two successive BILD bakes to one front stride mesh."""
    stay, heel, toe, weight, tip = _RECOVERY[phase]
    stay, heel, toe = stay*1.035, heel*1.035, toe*1.035
    points = _float32(vertices)
    if name == "leg":
        result = _shin(points, scale, stay, heel, toe, phase)
    elif name == "foot":
        shoe = _float32(_shoe(*p, scale, heel, toe) for p in points)
        result = _turn(shoe, weight, tip)
    else:
        raise ValueError(f"Unexpected recovery symbol {name}")
    result = _float32(result)
    for j in range(0, len(result), 3):
        a, b, c = result[j:j+3]
        if (b[0]-a[0])*(c[1]-a[1]) <= (b[1]-a[1])*(c[0]-a[0]):
            raise ValueError(f"Folded {name} at phase {phase}, triangle {j//3}")
    return result


def apply_recovery(build, clip, names):
    """Update a parsed BILD in place using the decoded front carry run loop."""
    if (clip["name"], clip["facing"], len(clip["frames"])) != ("wili_carry_run_loop", 8, 20):
        raise ValueError("Expected the twenty-frame front carry run loop")
    targets = {}
    for phase in _RECOVERY:
        elements = clip["frames"][phase]["elements"]
        for name in ("leg", "foot"):
            part = min((e for e in elements if names[e["symbol"]] == name),
                       key=lambda e: e["matrix"][4])
            if part["frame"] != 33+2*(phase-10):
                raise ValueError(f"Unexpected {name} at phase {phase}")
            targets[name, part["frame"]] = phase, part["matrix"][3]

    frames = sorted((f["vertex_start"], s["name"], f["frame"], f)
                    for s in build["symbols"] for f in s["frames"])
    vertices = []
    for start, name, frame, record in frames:
        points = build["vertices"][start:start+record["vertex_count"]]
        if (name, frame) in targets:
            points = _recover_mesh(name, points, *targets.pop((name, frame)))
        record["vertex_start"] = len(vertices)
        record["vertex_count"] = len(points)
        vertices.extend(points)
    if targets:
        raise ValueError(f"Missing front stride poses: {list(targets)}")
    build["vertices"] = vertices
