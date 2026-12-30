"""Register Wili's ordinary item grip across standing, walking and running."""
from __future__ import annotations

import math

from wili_run_front import _from_local, _make_trs, _mat_inv, _mat_mul, _smoothstep

# All three gaits use the same sleeve, forearm and glove. Each view has a
# different painted wrist / palm socket on the artwork.
UPPER = 33.0
LOWER = 27.5
WIDTH = .93
ORDER = ("arm_upper", "arm_upper_skin", "hand", "arm_lower_cuff", "arm_lower", "swap_object")


def _parts(frame, names, front):
    return [(i, e) for i, e in enumerate(frame["elements"])
            if names[e["layer"]] == "ARM_carry" and names[e["symbol"]] in ORDER
            and (e["matrix"][4] > 0) == front]


def _angles(parts):
    def angle(k):
        m = parts[k]
        return math.degrees(math.atan2(-m[2], m[3]))

    return tuple(angle(k) for k in ("arm_upper", "arm_lower", "hand", "swap_object"))


def _set_pose(frame, names, front, slots, parts, angles):
    upper, lower, glove, blade = angles
    sign = 1 if front else -1
    elbow_y, wrist_y = (36.26, 42.01) if front else (33.2, 38.18)
    socket = (.73, 13.08) if front else (.96, 12.62)
    shoulder = parts["arm_upper"][4:6]
    arm = _make_trs(*shoulder, WIDTH, UPPER / elbow_y, upper, sign)
    elbow = _from_local(arm, 0., elbow_y)
    forearm = _make_trs(*elbow, 1.04, LOWER / wrist_y, lower, sign)
    wrist = _from_local(forearm, 0., wrist_y)
    hand = _make_trs(*wrist, 1.09, 1.09, glove, sign)
    item = _make_trs(*_from_local(hand, *socket), .949, .949, blade, sign)

    def companion(parent, overlay, m):
        return _mat_mul(m, _mat_mul(_mat_inv(parts[parent]), parts[overlay]))

    matrices = {
        "arm_upper": arm, "arm_lower": forearm, "hand": hand, "swap_object": item,
        "arm_upper_skin": companion("arm_upper", "arm_upper_skin", arm),
        "arm_lower_cuff": companion("arm_lower", "arm_lower_cuff", forearm),
    }
    # Keep the elbow seam behind the sleeve. The rear idle and stop tail
    # contain duplicate upper-arm slots. Register both at the same joint.
    depths = [e["matrix"][6] for _, e in slots]
    ordered = sorted((e for _, e in slots), key=lambda e: ORDER.index(names[e["symbol"]]))
    for (i, _), e, z in zip(slots, ordered, depths, strict=True):
        e["matrix"] = [*matrices[names[e["symbol"]]], z]
        frame["elements"][i] = e
    for e in frame["elements"]:
        if names[e["symbol"]] == "LANTERN_OVERLAY":
            e["matrix"][:6] = item


def fit_grip(clip, names, base, idle=None, loop=None):
    """Pose the arm from its existing shoulder and keep the weapon in the palm."""
    frames = clip["frames"]
    front = clip["facing"] == 8
    sign = 1 if front else -1

    def matrices(slots):
        return {names[e["symbol"]]: e["matrix"] for _, e in slots}

    if loop is not None:
        start, end = (_angles(matrices(_parts(f, names, front))) for f in (idle, loop))
    shoulder_y = matrices(_parts(frames[0], names, front))["arm_upper"][5]
    for i, frame in enumerate(frames):
        slots = _parts(frame, names, front)
        parts = matrices(slots)
        if base.endswith("idle_loop"):
            # Soften the old pendulum swing. Starting a run can interrupt
            # any point of the breathing cycle, including its lowest pose.
            breath = (parts["arm_upper"][5] - shoulder_y) / 9.
            angles = tuple(sign * a for a in (-63 - 3*breath, -119 - 5*breath,
                                                -104 + 2*breath, 1.8 + 2*breath))
        elif loop is not None:
            t = i / len(frames) if base.endswith("_pre") else 1 - i / (len(frames) - 1)
            w = _smoothstep(t)
            angles = tuple(a + w * (b - a) for a, b in zip(start, end))
        elif base.endswith("walk_loop"):
            # Walking shoulders are lower than the standing grip. Lead
            # with the elbow and point long items away from the hem.
            sway = math.sin(math.tau * i / len(frames))
            angles = tuple(sign * a for a in (-79 + 2*sway, -143 - 2*sway,
                                               -114 + 2*sway, -8 + 2*sway))
        else:
            # Follow the shoulder swing, bending the elbow instead of
            # growing the forearm as the running hand comes up.
            upper, lower, glove, blade = _angles(parts)
            if front:
                angles = upper, lower + 3, glove - 12, blade - 12
            else:
                angles = upper + 6, lower, glove, blade - 14
        _set_pose(frame, names, front, slots, parts, angles)


# The initial wind-up and the end of the recovery share the standing grip.
# Only touch these boundary frames. Hit frames and the swing keep their reach.
ATTACK_EDGES = ("atk_pre", "atk", "atk_recoil", "wili_carry_atk", "wili_carry_atk_recoil")


def join_attack(clip, names, idle):
    front = clip["facing"] == 8
    start = clip["name"] == "atk_pre"
    frames = clip["frames"] if start else clip["frames"][::-1]
    target = {names[e["symbol"]]: e["matrix"] for _, e in _parts(idle, names, front)}
    current = {names[e["symbol"]]: e["matrix"] for _, e in _parts(frames[0], names, front)}
    if math.dist(current["hand"][4:6], target["hand"][4:6]) < .001:
        return

    span = 3 if start else 6
    for i, frame in enumerate(frames[:span]):
        slots = _parts(frame, names, front)
        parts = {names[e["symbol"]]: e["matrix"] for _, e in slots}
        weight = 1 - _smoothstep(i / span)
        aligned = {}
        for key, m in parts.items():
            ref = target[key]
            aligned[key] = [a + weight * (b - a) for a, b in zip(m[:6], ref)]
        # Keep the swap anchored in the glove as the wrist turns. Preserve
        # the authored socket on the action side of the interpolation.
        hand, swap = parts["hand"], parts["swap_object"]
        for key, parent in (("arm_upper_skin", "arm_upper"), ("arm_lower_cuff", "arm_lower")):
            rel = _mat_mul(_mat_inv(target[parent]), target[key])
            aligned[key] = _mat_mul(aligned[parent], rel)
        a = _from_local(_mat_inv(hand), *swap[4:6])
        b = _from_local(_mat_inv(target["hand"]), *target["swap_object"][4:6])
        socket = [x + weight * (y - x) for x, y in zip(a, b)]
        aligned["swap_object"][4:6] = _from_local(aligned["hand"], *socket)
        for _, e in slots:
            e["matrix"][:6] = aligned[names[e["symbol"]]]
        for e in frame["elements"]:
            if names[e["symbol"]] == "LANTERN_OVERLAY":
                e["matrix"][:6] = aligned["swap_object"]


def check_grip(clip, names):
    """Check the fitted sleeve width, chain lengths and palm anchor on disk."""
    front = clip["facing"] == 8
    socket = (.73, 13.08) if front else (.96, 12.62)
    for i, frame in enumerate(clip["frames"]):
        slots = _parts(frame, names, front)
        parts = {names[e["symbol"]]: e["matrix"] for _, e in slots}
        arm, lower, hand, item = (parts[k] for k in ("arm_upper", "arm_lower", "hand", "swap_object"))
        errors = (abs(math.hypot(*arm[:2]) - WIDTH),
                  abs(math.dist(arm[4:6], lower[4:6]) - UPPER),
                  abs(math.dist(lower[4:6], hand[4:6]) - LOWER),
                  math.dist(_from_local(hand, *socket), item[4:6]))
        order = [ORDER.index(names[e["symbol"]]) for _, e in slots]
        if max(errors) > .001 or order != sorted(order):
            raise ValueError(f"Grip mismatch in {clip['name']} ({clip['facing']}) #{i}")
