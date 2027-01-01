"""Deform Wili's leg, boot and coat meshes on the existing BILD texture pages.

The screen-left foot starts at phase 0, the other ten frames later. The
shoulder mesh and belt stay pinned as the hem follows the moving legs.
"""
import math

from wili_mantle import BASE_FRAME, _strip

STRIDE_STRENGTH = .90

# Sample the twenty-frame cycle without retiming the arms or body. The knee
# travels mostly in depth. Sideways travel stays small even on compression.
_KNEE = (.05, .15, .24, .27, .17, .02, -.18, .12, .02, -.07,
         -.12, -.08, .01, .06, .09, .07, .03, -.02, -.06, -.04)
_COMPRESSION = (.25, .45, .62, .75, .55, .04, -.46, 1., .48, -.60,
                -.45, -.12, .12, .30, .35, .36, .35, .32, .32, .26)
_DEPTH = (.64, .82, .97, 1., .98, .82, .55, .29, .03, -.23,
          -.54, -.79, -.95, -1., -.97, -.76, -.48, -.20, .04, .32)
_PRESS = {6: .10, 7: 1., 8: .50}
_RELEASE = {8: .22, 9: 1., 10: .70, 11: .28}


def _leg(x, y, frame, facing, phase, strength, joints):
    """Flex the gaiter under the knee, fixing both hip and ankle."""
    knee, cuff, ankle = joints
    if y <= 0 or y >= ankle:
        return x, y
    fold = min(y / knee, (ankle-y) / (ankle-knee))
    shin = min(1., (ankle-y) / (ankle-cuff), y / knee)
    band = min(y / cuff, (ankle-y) / (ankle-cuff))
    depth = _DEPTH[phase] * (1 if facing == 8 else -1)
    flex = _KNEE[phase] * (1.07 if facing == 2 else .85 if frame == 20 else 1.)
    load = _COMPRESSION[phase] * (.46 if frame == 20 else .84 if frame == 23 else 1.)
    # Centre the pressure fold on the painted gaiter, just off the bone axis.
    offset = flex * (.80*fold + .20*shin)
    breadth = .095*depth + .090*load
    nx = x - offset*strength + (x+.55)*shin*breadth*strength + .13*band*strength
    slope = -flex * (.032 if frame == 20 else .041)
    ny = y + strength * (load*2.75*(.55*shin + .45*fold) + max(-6., min(6., x))*slope*band)
    return nx, ny


def _boot(x, y, frame, facing, phase, strength, bottom):
    """Spread the ball under load, roll onto the toe, then reveal the sole."""
    if y <= 0:
        return x, y
    front = facing == 8
    depth = _DEPTH[phase] * (1 if front else -1)
    load = _PRESS.get(phase, 0.)
    roll = _RELEASE.get(phase, 0.)
    breadth = ((.119 if front else .152)*max(0., depth) + .066*min(0., depth)
               + .090*load + (.032 if front else -.028)*roll)
    pitch = .72*load - roll
    if not front and 10 <= phase <= 16:
        pitch -= 1.48 * max(0., depth)
    elif front and phase <= 5:
        pitch += .58 * depth

    # Each sole drawing has a different centre. Leave the collar pinned and
    # taper pitch back to zero on the contact line.
    if front:
        centre, edge = 1.13 + .34*max(0., depth), 1.3
    else:
        centre, edge = {22: .55, 23: .86, 24: 1.27, 25: .10}[frame], 1.9
    ball = min(1., y/7.)
    bow = min(ball, max(0., (bottom-y)/(bottom-7.)))
    nx = x + strength*ball*((x-edge)*breadth + centre*min(1., y/bottom*1.22))
    return nx, y + strength*pitch*bow


def _limb_mesh(symbol, frame, vertices, facing, phase, strength):
    x, y, _, u, v, pages = zip(*vertices)
    if len(vertices) != 6 or len(set(pages)) != 1:
        raise ValueError(f"Expected one UV quad for {symbol}:{frame}")
    left, right = min(x), max(x)
    top, bottom = min(y), max(y)
    u0, u1 = min(u), max(u)
    v0, v1 = max(v), min(v)
    if symbol == "leg":
        joints = (23.5, 28.5, 36.5) if frame == 20 else (22., 29., 39.5)
        knee, band, ankle = joints
        xs = (left, -6, 0., 6., right)
        ys = (top, 0, 12, 17, knee, knee+2.5, band, band+3, ankle-3, ankle, bottom)
        bend, pins = _leg, joints
    else:
        sole = 15.5 if frame == 21 else 15.
        xs = (left, 0, right)
        ys = (top, -4, 0, 2.5, 5., 7., 11., 13.5, sole, bottom)
        bend, pins = _boot, sole

    def vertex(px, py):
        tx = u0 + (px-left)*(u1-u0)/(right-left)
        ty = v0 + (py-top)*(v1-v0)/(bottom-top)
        nx, ny = bend(px, py, frame, facing, phase, strength, pins)
        return nx, ny, 0., tx, ty, pages[0]

    rows = [[vertex(px, py) for px in xs] for py in ys]
    result = []
    for row, nxt in zip(rows, rows[1:]):
        for a, b, c, d in zip(row, row[1:], nxt, nxt[1:]):
            result.extend((a, b, c, c, b, d))
    return result


def _hem(x, y, rear, phase, lift):
    if y <= 1.5:
        return x, y
    rel = x - (-1.6 if rear else .3)
    t = min(1., (y-1.5) / (43 if rear else 40))
    # A small lag lets the free edge follow the rising heel on push-off.
    swing = math.cos((phase-(4.65 if rear else 4.95))*math.pi/10)
    pulse = math.cos((phase-5.3)*math.pi/5)
    scale = lift / (1.04 if rear else 1.18)
    heel = swing * math.tanh(rel/9)
    window = math.exp(-((abs(rel)-9)/10.5)**2)
    side = min(1., max(0., (abs(rel)-8)/20))
    tilt = .60 + .29*window - .30*side
    height = 1 + .07*pulse + .255*heel
    fold = t*t*(3-2*t)
    rise = (.55*fold + .45*t)*height
    out = scale*t*(.47*math.tanh(rel/17)-.12*swing)
    return x+out, y-scale*tilt*rise


def _torso_mesh(vertices, rear, phase, lift):
    # The mantle and the lower panel share the y=-14 seam but use distinct
    # UV islands. Only collect seam pins from triangles below that seam.
    result = []
    panel = set()
    for i in range(0, len(vertices), 3):
        tri = vertices[i:i+3]
        if all(p[1] >= -14 for p in tri):
            panel.update(tri)
        elif all(p[1] <= -14 for p in tri):
            result.extend(tri)
        else:
            raise ValueError("Torso triangle crosses the mantle seam")
    top = sorted(p for p in panel if p[1] == -14)
    left, right = sorted(p for p in panel if p[1] > -14)
    seam = top[0]
    rows = [top]
    for y in (1.5, 9, 18, 27, 36, left[1]):
        row = []
        for x in (left[0], -32, -25, -20, -15, -10, -5, 0, 5, 10, 15, 20, 25, 32, right[0]):
            u = left[3] + (x-left[0])/(right[0]-left[0])*(right[3]-left[3])
            v = seam[4] + (y-seam[1])/(left[1]-seam[1])*(left[4]-seam[4])
            row.append((*_hem(x, y, rear, phase, lift), 0., u, v, left[5]))
        rows.append(row)
    for upper, lower in zip(rows, rows[1:]):
        for tri in _strip(upper, lower):
            result.extend(tri)
    return result


def stride_mesh(symbol: str, frame: int, vertices: list, facing: int,
                phase: int, amount: float = 1.0) -> list:
    """Return triangle vertices for one stride pose, easing from rest at 0."""
    if facing not in (8, 2) or not 0 <= phase < 20 or not 0 <= amount <= 1:
        raise ValueError(f"Invalid stride facing {facing}, phase {phase}, amount {amount}")
    if not amount:
        return list(vertices)
    if symbol == "torso":
        if BASE_FRAME.get(frame, frame) != (0 if facing == 8 else 6):
            raise ValueError(f"Unexpected torso frame {frame} for facing {facing}")
        result = _torso_mesh(vertices, facing == 2, phase, 10.*amount)
    elif symbol in ("leg", "foot"):
        allowed = (20, 21, 22) if symbol == "leg" else (20, 21)
        if facing == 2:
            allowed = (23, 24, 25) if symbol == "leg" else (22, 23, 24, 25)
        if frame not in allowed:
            raise ValueError(f"Unexpected {symbol} frame {frame} for facing {facing}")
        result = _limb_mesh(symbol, frame, vertices, facing, phase, STRIDE_STRENGTH*amount)
    else:
        raise ValueError(f"Unexpected stride symbol {symbol}")
    for i in range(0, len(result), 3):
        a, b, c = result[i:i+3]
        if (b[0]-a[0])*(c[1]-a[1]) <= (b[1]-a[1])*(c[0]-a[0]):
            raise ValueError(f"Folded {symbol}:{frame} at phase {phase}, triangle {i//3}")
    return result
