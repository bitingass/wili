"""Deform Wili's leg, boot and coat meshes on the existing BILD texture pages.

The screen-left foot starts at phase 0, the other ten frames later. The
shoulder mesh and belt stay pinned as the hem follows the moving legs.
"""
import math

from wili_rear_waist import waist_offset
from wili_mantle import BASE_FRAME, _strip

STRIDE_STRENGTH = .90

# Sample the twenty-frame cycle without retiming the arms or body. The knee
# travels mostly in depth. Sideways travel stays small even on compression.
_COMPRESSION = (.25, .45, .62, .75, .55, .04, -.62, 1., .32, -.70,
                -.45, .12, .48, .60, .42, .24, .07, -.08, .06, .20)
_DEPTH = (.64, .82, .97, 1., .98, .82, .55, .29, .03, -.23,
          -.54, -.79, -.95, -1., -.97, -.76, -.48, -.20, .04, .32)
_PRESS = {6: .10, 7: 1., 8: .50}
_RELEASE = {8: .48, 9: 1., 10: .80, 11: .42, 12: .12}
# Fold the cuff down on impact, then draw it up as the heel comes off.
# Apply this along the leg axis, tapering to zero at both joints.
_CUFF_TRAVEL = {6: -.55, 7: 1.05, 8: .35, 9: -1.1, 10: -.95, 11: -.35}


def _leg(x, y, frame, facing, phase, strength, joints):
    """Flex the gaiter under the knee, fixing both hip and ankle."""
    knee, cuff, ankle = joints
    if y <= 0 or y >= ankle:
        return x, y
    fold = min(y / knee, (ankle-y) / (ankle-knee))
    shin = min(1., (ankle-y) / (ankle-cuff), y / knee)
    depth = _DEPTH[phase] * (1 if facing == 8 else -1)
    load = _COMPRESSION[phase] * (.46 if frame == 20 else .84 if frame == 23 else 1.)
    # The outside fold of the raised knee and the two loose gaiter
    # corners sit left of the shin axis in the shared artwork. Register
    # each row about its actual silhouette before expanding in depth.
    bias = {12: .62, 17: .5, knee: 1.03 if frame == 20 else .5,
            knee+2.5: .96, cuff: .54, cuff+3: 1.1, ankle-3: .3}.get(y, 0.)
    breadth = .095*depth + .090*load
    nx = (x + bias*strength/STRIDE_STRENGTH) * (1 + shin*breadth*strength)
    ny = y + strength * (load * 2.75 * (.55*shin + .45*fold)
                         + _CUFF_TRAVEL.get(phase, 0.) * shin)
    return nx, ny


# Centre offsets at the throat, vamp and toe of each drawing. The
# front toe projects over two units outside its collar in the raw UVs.
_BOOT_INSET = {
    20: (.32, .76, 1.20, 1.72, 2.34, 2.26, 2.05),
    21: (.32, .76, 1.20, 1.72, 2.49, 2.77, 3.14),
    22: (.31, .35, .27, .86, 1.17, .91, .73),
    23: (.67, .85, 1.0, .98, 1.43, 1.40, 1.53),
    24: (.74, 1.35, 1.49, 1.35, 1.50, 1.63, 1.67),
    25: (.3, .2, .05, .40, .84, .93, .84),
}


def _boot(x, y, frame, facing, phase, strength, bottom):
    """Spread the ball under load, roll onto the toe, then reveal the sole."""
    if y < 0:
        return x, y
    front = facing == 8
    depth = _DEPTH[phase] * (1 if front else -1)
    load = _PRESS.get(phase, 0.)
    roll = _RELEASE.get(phase, 0.)
    breadth = ((.119 if front else .152)*max(0., depth) + .066*min(0., depth)
               + .090*load + (.032 if front else -.028)*roll)
    pitch = .85*load - (1.60 if front else 1.85)*roll
    if not front and 10 <= phase <= 16:
        pitch -= 1.48 * max(0., depth)
    elif front and phase <= 5:
        pitch += .58 * depth

    # Keep the flat of the sole and the boot opening on the same axis.
    inset = dict(zip((0., 2.5, 5., 7., 11., 13.5, bottom), _BOOT_INSET[frame]))
    ball = min(1., y/7.)
    bow = min(ball, max(0., (bottom-y)/(bottom-7.)))
    nx = (x + inset.get(y, 0.) * strength/STRIDE_STRENGTH) * (1 + ball*breadth*strength)
    # Level the slanted front binding a little as well. Preserve the
    # underside of a planted sole and the angle of the ankle joint.
    slope = {2.5: -.08, 5.: -.15, 7.: -.14, 11.: -.07}.get(y, 0.) if front else 0.
    # Only the middle of the toe carries weight on the last grounded
    # frame. Curl the edges of the sole up evenly about the shin axis.
    edge = min(1., (max(0., abs(nx)-3.)/6.)**2)
    curl = roll * edge * min(1., y/bottom)**2
    return nx, y + strength*(pitch*bow + slope*max(-6., min(6., nx)) - 1.25*curl)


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
        xs = (left, -7, 0., 7, right) if facing == 8 else (left, 0., right)
        if phase in _RELEASE:
            # Extra columns around the centre of the painted toe carry
            # the curved contact edge without distorting the boot upper.
            toe = -_BOOT_INSET[frame][-1]
            xs = (left, toe-8, toe-2.5, toe+2.5, toe+8, right)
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
    end = max(p[1] for p in panel)
    bottom = sorted(p for p in panel if p[1] == end)
    left, right = bottom[0], bottom[-1]
    seam = top[0]
    rows = [top]
    heights = (1.5, 9, 18, 27, 36, end)
    for y in ((-9,) + heights if rear else heights):
        row = []
        for x in (left[0], -32, -25, -20, -15, -10, -5, 0, 5, 10, 15, 20, 25, 32, right[0]):
            u = left[3] + (x-left[0])/(right[0]-left[0])*(right[3]-left[3])
            v = seam[4] + (y-seam[1])/(left[1]-seam[1])*(left[4]-seam[4])
            px, py = _hem(x, y, rear, phase, lift)
            if rear:
                px += waist_offset(x, y)
            row.append((px, py, 0., u, v, left[5]))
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
