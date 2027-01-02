"""Register the rear belt to the front without enlarging the mantle or boots."""

from wili_mantle import BASE_FRAME


def waist_offset(x, y):
    """Horizontal correction in the rear panel's rest coordinates.

    At the knot the rear drawing and its narrower rig project to about
    35 units, versus 42 in front. Fade the extra width into the tunic and
    the pinned upper skirt, keeping the overhanging sleeves out of the fold.
    """
    if not -29 < y < 27:
        return 0.
    # The crossover of the straps sits just left of the local origin.
    dx = x + 1.1
    if y <= -14:
        weight = min(1., (y + 29) / 10.)
        expansion = .18 * weight
        radius, limit = 16., 30.
    else:
        expansion = {-9: .215, 1.5: .154, 9: .125, 18: .046}[y]
        radius, limit = 23., 39.
    offset = min(abs(dx), radius * max(0., (limit - abs(dx)) / (limit - radius)))
    return expansion * (offset if dx > 0 else -offset)


def fit_waist(build):
    """Fit all straight-on back poses after clearing generated stride frames.

    Keep the two UV islands pinned to the same seam. Idle and walking
    receive the same lower-panel registration as the run at zero lift.
    Rotating attacks have separate, already articulated waist pins.
    """
    from wili_stride_mesh import _torso_mesh

    vertices = build["vertices"]
    poses = next(s["frames"] for s in build["symbols"] if s["name"] == "torso")
    updates = {}
    for frame in poses:
        fid = frame["frame"]
        if BASE_FRAME.get(fid, fid) != 6:
            continue
        start = frame["vertex_start"]
        src = vertices[start:start + frame["vertex_count"]]
        # The unmodified panel spans the seam to the hem in a single
        # strip. The fitted panel already carries the belt control row.
        if any(p[1] == -9 for p in src):
            continue
        pins = [(x + waist_offset(x, y), y, *rest) for x, y, *rest in src]
        mesh = _torso_mesh(pins, True, 0, 0.)
        for i in range(0, len(mesh), 3):
            a, b, c = mesh[i:i+3]
            if (b[0]-a[0])*(c[1]-a[1]) <= (c[0]-a[0])*(b[1]-a[1]):
                raise ValueError(f"Folded rear belt on torso:{fid}, triangle {i//3}")
        updates[start] = mesh
    if not updates:
        return
    result = []
    frames = (fr for symbol in build["symbols"] for fr in symbol["frames"])
    for frame in sorted(frames, key=lambda fr: fr["vertex_start"]):
        start = frame["vertex_start"]
        mesh = updates.get(start, vertices[start:start + frame["vertex_count"]])
        frame.update(vertex_start=len(result), vertex_count=len(mesh))
        result.extend(mesh)
    build["vertices"] = result
