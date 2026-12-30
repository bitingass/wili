"""Fit the stance artwork to every native and custom action, preserving its poses."""
from __future__ import annotations

from itertools import permutations
import math

from wili_stance import GROUND
from wili_run_front import LEG_CUSTOM_ANKLE_Y, _to_local

# Local pivots of the legacy shins and the custom bent-knee drawings.
_TIP = ((0, 30), (0, 30.6), (0, 30.6), (0, 30), (-18, 21),
        (-5, 39), (-9, 19), (-4, 15), (-3, 34))
_BENT = {26: (-29., 24.5), 27: (-6.6, 25.)}


# Extreme alpha edges in local coordinates at half opacity. These must
# include the old pointed toes: casts, recoils and jumps use shoe shear
# and stretch to indicate ground contact, not just an ankle translation.
_EDGE = {
    0: ((-25, 19), (-22, 20.02), (-9, 20.02), (0, 17), (3, 13)),
    1: ((-10, 19), (-7, 21), (4, 24.925), (13, 24.925), (18, 24), (20, 23)),
    2: ((-7, 16), (-2, 19), (5, 21.5), (10, 22.5), (19, 22.5), (24, 21.5)),
    3: ((-26, 5), (-21, 16), (-18, 19), (-8, 25.925), (-3, 25.925), (2, 24), (3, 12)),
    4: ((-39.77, 12.20), (-38.77, 13.20), (-36.77, 13.20), (-32.77, 12.20),
        (-27.77, 10.20), (-25.77, 9.20), (-17.77, 4.20), (-13.77, .20)),
    5: ((-12, 19), (-10, 22.35), (-3, 22.35), (9, 19), (17, 15), (21, 11)),
    6: ((-27, 10), (-23, 19), (-19, 23), (-11, 27), (-5, 27), (-1, 26), (4, 20)),
    20: ((-13, 12), (-11, 15), (7, 15), (8.6, 13)),
    22: ((-11, 13), (-9, 15), (7, 15), (9, 13)),
    26: ((-8.5, 19.7), (-7, 20.92), (-1.65, 21.5), (18.58, 22.69),
         (20.96, 22.69), (23.34, 22.1), (26, 20.3)),
}


def _sole(fid, b, d):
    return max(b*x + d*y for x, y in _EDGE[fid])


def _point(m, x, y):
    return m[4] + m[0]*x + m[2]*y, m[5] + m[1]*x + m[3]*y


def _mirror(m):
    return -1 if m[0]*m[3] < m[1]*m[2] else 1


def _convert(part, symbol):
    """Rebase native poses into the corresponding custom sprite coordinates."""
    from build_wili_front_run_sprites import _FALLBACKS

    fid, dx, dy, deg, sx, sy = _FALLBACKS[symbol][part["frame"]]
    m = part["matrix"]
    a, b, c, d = m[:4]
    co, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    m[:6] = ((a*co+c*si)*sx, (b*co+d*si)*sx,
             (c*co-a*si)*sy, (d*co-b*si)*sy, *_point(m, dx, dy))
    part["frame"] = fid


def _pair(legs, feet):
    # The array is depth-sorted. Hands, feet and legs may also borrow
    # unrelated layer names. Match each boot once using its original ankle.
    def cost(i, j):
        leg, boot = legs[i], feet[j]
        tip = _point(leg["matrix"], *_TIP[leg["frame"]])
        m = boot["matrix"]
        return math.dist(tip, _point(m, -19, -6) if boot["frame"] == 4 else m[4:6]) + 5*abs(i-j)

    k = min(len(legs), len(feet))
    pairs = (tuple(zip(a, b)) for a in permutations(range(len(legs)), k)
             for b in permutations(range(len(feet)), k))
    return dict(min(pairs, key=lambda v: sum(cost(i, j) for i, j in v)))


def _boot(boot, spread, bank_scale, parry):
    """Correct the ankle pivot without changing toe-off, roll or airborne timing."""
    m = boot["matrix"]
    a, b, c, d, x, y, _ = m
    old = boot["frame"]
    _convert(boot, "foot")
    sign = _mirror(m)
    profile = boot["frame"] == 26
    angle = math.atan2(-m[2], m[3])
    co, si = math.cos(angle), math.sin(angle)
    if profile:
        sx, sy = (1.05, 1.13) if old == 2 else (1.10, 1.17)
    else:
        sx = sy = 1.04
    sx *= sign * bank_scale
    sy *= bank_scale
    if old in (0, 1, 2, 3):
        # Pivot corrections in ankle space, including turns and spins.
        if old in (1, 2):
            tx = -4.5 - 1.87*spread if old == 1 else 3.21*spread
            dy = 4.0 if old == 1 else 2.4
        else:
            tx = -(1.5 + (6.32 if old == 3 else 5.935)*spread)
            dy = 13.22 if old == 3 else 11.0
        u = math.atan2(b*sign, a*sign)
        m[4] = x + (sign*tx*math.cos(u) - dy*si)*bank_scale
        m[5] = y + (sign*tx*math.sin(u) + dy*co)*bank_scale
    # In the diagonal block, a vertical toe is still planted even when
    # the shoe's original Y axis rolls just past the horizontal.
    planted_toe = parry and old == 6 and b < 0
    if planted_toe and c > 0:
        # Keep the folded toe visible beyond the cape as the guard turns.
        m[4] -= 10. * bank_scale * min(1., max(0., (.5 - d) * 2.5))
    if old in _EDGE and (d > 0.0 or planted_toe) and co > 0.0:
        # Preserve the previous projected sole height plus the small change
        # in standing ground plane. Fade out at horizontal/inverted poses.
        height = y + _sole(old, b, d)
        if old in (0, 3):
            rest = 10.02 if old == 0 else (14.236 if sign > 0 else 14.676)
            height += (GROUND - rest)*bank_scale*max(0., 1. - abs(b))
        weight = min(1., 3*co, 1. if planted_toe else 3*d)
        m[5] += weight * (height - _sole(boot["frame"], sx*si, sy*co) - m[5])
    # Do not inherit the large nonuniform stretch of the pointed old shoes.
    m[:4] = sx*co, sx*si, -sy*si, sy*co


def _ankle(boot):
    return _point(boot["matrix"], -1.3, 6.5) if boot["frame"] == 26 else boot["matrix"][4:6]


def check_ankles(frame, names, label):
    """Require a one-to-one match even if a pose crosses its legs in depth."""
    legs = [e for e in frame["elements"] if names[e["symbol"]] == "leg"]
    feet = [e for e in frame["elements"] if names[e["symbol"]] == "foot"]
    if len(legs) != 2 or len(feet) != 2:
        return  # Partial, transformation and smear frames.
    # The high-knee front drawing ends three units above the straight shin.
    tips = []
    for leg in legs:
        fid = leg["frame"]
        pivot = _BENT.get(fid, (0., LEG_CUSTOM_ANKLE_Y.get(fid, 39.5)))
        tips.append(_point(leg["matrix"], *pivot))
    error = min(max(math.dist(tip, _ankle(foot)) for tip, foot in zip(tips, pair))
                for pair in permutations(feet))
    if not error <= .05:
        raise ValueError(f"Detached boot in {label} (gap {error:.3f})")


def _leg(leg, boot, rear, bank_scale):
    """Fit the drawn hip-to-ankle axis, keeping the original knee bend."""
    m = leg["matrix"]
    fid = leg["frame"]
    # The straight pieces were drawn slightly left of the hip pivot.
    hip = _point(m, {0:-1.7, 1:-2.27, 3:-2.0, 5:-3.5}.get(fid, 0.), 0)
    ankle = _ankle(boot)
    dx, dy = ankle[0]-hip[0], ankle[1]-hip[1]
    length = math.hypot(dx, dy)
    if fid in (4, 6, 7) and length > 8 * bank_scale:
        new = 26 if fid == 4 else 27
    else:
        new = 24 if boot["frame"] in (22,23,24,25) or rear else 21
    if length < 1:
        _convert(leg, "leg")
        return
    width = (1.05 if fid == 2 else 1.1) * bank_scale
    bind_shin(m, hip, ankle, _BENT.get(new, (0., 39.5)), width)
    leg["frame"] = new


def bind_shin(m, hip, ankle, pivot, width):
    """Keep the transverse width of both straight and bent shin drawings."""
    ux, uy = pivot
    dx, dy = ankle[0]-hip[0], ankle[1]-hip[1]
    length = math.hypot(dx, dy)
    # Translate the hip, rotate into the new direction and only stretch
    # along the line of the shin. A crouch must not flatten the calf.
    span = math.hypot(ux, uy)
    wx, wy = dx / max(length, .01), dy / max(length, .01)
    if ux:
        width = min(width, 1.25 * length/span)
    k = _mirror(m)*width/span
    m[:6] = (dx*ux/span**2 + k*wy*uy, dy*ux/span**2 - k*wx*uy,
             dx*uy/span**2 - k*wy*ux, dy*uy/span**2 + k*wx*ux, *hip)


def _airborne_hips(parts, names, legs, feet, links, clip_name):
    """Some airborne cels are rigged from the ankle back toward the hip."""
    if clip_name not in {"jump", "jumpout", "jumpportal", "jumpportal_out", "atk_leap",
                         "wortox_portal_jumpin", "pouncecapture", "pouncecapture_pst",
                         "run_monkey_loop", "line_snap", "attack_book", "wili_carry_attack_book",
                         "run_loop"}:
        return
    chest = next((e for e in parts if names[e["symbol"]] == "torso"), None)
    if not chest:
        return
    t = chest["matrix"]
    if abs(t[0]*t[3] - t[1]*t[2]) < .01:
        return
    for i, j in links.items():
        m = legs[i]["matrix"]
        u, v = _to_local(t, *m[4:6])
        radius = math.hypot(u, v)
        if radius <= 16.:
            continue
        fid, toe = legs[i]["frame"], feet[j]["frame"]
        if chest["frame"] == 3 and fid == 6 and toe in (1, 2) and radius > 22.:
            # In profile both original shin pivots can sit next to the
            # boots. Recover the two hip sockets from the take-off pose.
            m[4:6] = _point(t, -10. if toe == 1 else 10., 1.)
        elif fid in (4, 6) or clip_name.startswith("pouncecapture"):
            # In other foreshortened poses, bind the new, narrower shin
            # inside the hem, retaining the direction of the old hip.
            m[4:6] = _point(t, 16.*u/radius, 16.*v/radius)


def fit_legs(frame, names, bank_scale, clip_name):
    parts = frame["elements"]
    legs = [e for e in parts if names[e["symbol"]] == "leg"]
    feet = [e for e in parts if names[e["symbol"]] == "foot"]
    rear = any(e["frame"] == 3 for e in feet)
    # During spins the actor turns through all three views within one clip.
    spread = 0.
    if len(feet) == 2:
        first, second = feet
        distance = math.dist(first["matrix"][4:6], second["matrix"][4:6]) / bank_scale
        if first["frame"] == second["frame"] and first["frame"] in (0, 3):
            spread = min(1., max(0., (41.3-distance)/27.7))
        elif {first["frame"],second["frame"]} == {1, 2}:
            spread = min(1., max(0., (40.-distance)/30.))
    # Hit and lunge clips encode an extra stationary back leg. Bind it
    # to the real limb instead of leaving a third shin hanging in midair.
    spare = legs.pop() if len(legs) == 3 and len(feet) == 2 else None
    # One cel of the broken-line recoil also keeps a stale leg and
    # boot at the position of the preceding airborne character.
    duplicate = None
    if clip_name == "line_snap" and len(legs) == len(feet) == 3:
        duplicate = (min(legs, key=lambda e: e["matrix"][5]), min(feet, key=lambda e: e["matrix"][5]))
        legs.remove(duplicate[0])
        feet.remove(duplicate[1])
    links = _pair(legs, feet)
    _airborne_hips(parts, names, legs, feet, links, clip_name)
    # Back-facing punches show one heel and a rolled-out profile boot.
    # Their old asymmetric pivots would put both ankles at the same point.
    step = None
    if (len(feet) == 2 and {e["frame"] for e in feet} == {3, 5}
            and all(e["matrix"][3] > .25 for e in feet)):
        left, right = sorted(feet, key=lambda e: e["matrix"][4])
        if right["matrix"][4] - left["matrix"][4] < 31:
            step = left["matrix"], right["matrix"]
    for j, foot in enumerate(feet):
        _boot(foot, spread, bank_scale, "parry" in clip_name)
        if clip_name == "transform_merm" and len(legs) == 1 and j not in links.values():
            # The retracting shin disappears ahead of the foot. Keep the
            # unsupported boot tucked against the hem during that turn.
            m = foot["matrix"]
            m[5] = min(m[5], legs[0]["matrix"][5] + 38. * bank_scale)
    if step:
        left, right = step
        shift = max(0., (19.*bank_scale - right[4] + left[4])/2)
        left[4] -= shift
        right[4] += shift
    for i, leg in enumerate(legs):
        if i not in links:
            _convert(leg, "leg")
        else:
            _leg(leg, feet[links[i]], rear, bank_scale)
    if spare:
        spare["frame"] = legs[0]["frame"]
        spare["matrix"][:6] = legs[0]["matrix"][:6]
    if duplicate:
        # Overlap the pair at the real ankle, retaining the original depth slots.
        for target, source in zip(duplicate, (legs[-1], feet[links[len(legs)-1]])):
            target["frame"] = source["frame"]
            target["matrix"][:6] = source["matrix"][:6]
