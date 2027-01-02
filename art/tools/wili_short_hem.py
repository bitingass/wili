"""Shorten the lower panel of the existing coat, preserving the belt and atlas."""

from math import copysign

WAIST = 1.5
TAPER = .30
EPS = 1e-5


def _cut(triangle, distance):
    """Split at a fold, interpolating the UVs at both new edge points."""
    distances = [distance(p[0], p[1]) for p in triangle]
    if min(distances) >= -EPS or max(distances) <= EPS:
        yield triangle
        return
    sides = ([], [])
    for j, vertex in enumerate(triangle):
        i = j - 1
        if (distances[i] > EPS and distances[j] < -EPS or
                distances[i] < -EPS and distances[j] > EPS):
            a, b = (i, j) if distances[i] < 0 else (j, i)
            t = distances[a] / (distances[a] - distances[b])
            point = tuple(p + (q-p)*t for p, q in zip(triangle[a], triangle[b]))
            for poly in sides:
                poly.append(point)
        if distances[j] <= EPS:
            sides[0].append(vertex)
        if distances[j] >= -EPS:
            sides[1].append(vertex)
    for poly in sides:
        for j in range(2, len(poly)):
            yield poly[0], poly[j-1], poly[j]


def transform(verts, length, taper, front):
    """Fit the hem as piecewise affine panels, leaving the front flap asymmetric."""
    def move(x, y, *rest):
        if y <= WAIST:
            return x, y, *rest
        drop = y - WAIST
        trim = min(max(0, abs(x)-7), drop*.52)
        overlap = .16 * max(0, min(-x, drop*.48)) if front else 0.
        return x - copysign(taper*trim, x), WAIST + drop*length + overlap, *rest

    for i in range(0, len(verts), 3):
        for triangle in _cut(verts[i:i+3], lambda x, y: y-WAIST):
            if max(v[1] for v in triangle) <= WAIST + EPS:
                yield from triangle
                continue
            cuts = []
            if front:
                cuts.extend((lambda x, y: x, lambda x, y: -x-.48*(y-WAIST)))
            for side in (1, -1):
                if max(v[0]*side for v in triangle) > 7:
                    cuts.extend((lambda x, y, s=side: s*x-7,
                                 lambda x, y, s=side: s*x-7-(y-WAIST)*.52))
            pieces = [triangle]
            for line in cuts:
                pieces = [part for old in pieces for part in _cut(old, line)]
            for piece in pieces:
                for vertex in piece:
                    yield move(*vertex)


def shorten(verts):
    """Recognize the view from the UV island shared by all its torso poses."""
    base = min(p[4] for p in verts)
    if .14 < base < .17:
        return list(transform(verts, .59, TAPER, True))
    if .02 < base < .04:
        return list(transform(verts, .63, TAPER, False))
    if .32 < base < .43:
        return list(transform(verts, .55, TAPER, False))
    raise ValueError(f"Unknown torso UV island {base}")


def fit_hem(build):
    frames = sorted((f["vertex_start"], s["name"], f) for s in build["symbols"]
                    for f in s["frames"])
    old = build["vertices"]
    vertices = []
    for start, name, frame in frames:
        points = old[start:start + frame["vertex_count"]]
        if name == "torso" and frame["frame"] not in (9, 10):
            points = shorten(points)
        frame.update(vertex_start=len(vertices), vertex_count=len(points))
        vertices.extend(points)
    build["vertices"] = vertices
