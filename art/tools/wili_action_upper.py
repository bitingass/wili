"""Match legacy action poses to the fitted Wili stance, working in chest space."""
from __future__ import annotations

import math

import wili_run_front as front
from wili_side_fit import _standing_arms
from wili_stance import _fit_chest

# These transitions alternate between a whole body and a partial or alternate
# rig. Do not change chest size on the frame where the limbs disappear.
_PARTIAL = {
    "sink", "minion_spawn", "wendy_resurrect", "weremoose_revert",
    "wortox_portal_jumpin", "float_pre", "float_pst", "jump", "jumpout",
    "hotspring_pre", "hotspring_pst", "jumpportal", "heavy_jump",
    "heavy_jumpout", "grave_spawn", "wortox_portal_jumpout", "jumpportal_out",
    "reviver_teleport", "wx_chassis_poweron", "wx_chassis_poweroff",
}

# The spin changes direction mid-clip. Match the actual cape drawing, not
# the initial facing or the head, which can lead the turn.
_CAPE_FRONT = {*range(34, 37), *range(45, 63), *range(71, 79), 82, 83}
_CAPE_SIDE = {*range(11, 29), *range(32, 34), *range(37, 45), *range(63, 66),
              *range(68, 71), 80, 81, 84, 85}

# Shoulder, elbow and wrist of the old stationary arms, in torso space.
# A single pose is shared by e.g. axe, pick, attack and pickup endpoints.
_SIDE = {
    "near": ((8.8, -77.9), (9.9, -39.7), (19.4, -9.0)),
    "far": ((-14.8, -77.6), (-27.4, -42.0), (-31.1, -7.6)),
    "guard": ((-9.9, -58.8), (-31.0, -31.3), (-29.6, -4.5)),
}
_FRONT = {
    "left": ((-20.6, -66.0), (-33.2, -36.8), (-40.1, -8.3)),
    "right": ((19.4, -66.0), (32.0, -36.8), (38.9, -8.3)),
}


def _weight(joints, rest):
    # Preserve the authored sweep and reach outside the rest neighborhood.
    d = max(math.dist(p, q) / radius for p, q, radius in zip(joints, rest, (15, 23, 32)))
    return 1.0 - front._smoothstep(d)


def _chain(parts, names, upper):
    """Pair the arm by its joint positions, even when the layer is called 'leg'."""
    def channel(e):
        layer = names[e["layer"]]
        return layer if layer in ("ARM_carry", "ARM_normal") else None

    def closest(symbol, point, radius):
        eligible = (e for e in parts[symbol] if channel(e) == channel(upper))
        dist, elem = min(((math.dist(e["matrix"][4:6], point), e) for e in eligible),
                         key=lambda item: item[0], default=(math.inf, None))
        return elem if dist <= radius else None

    length = (front.ARM_FREE_UPPER_LEN, front.ARM_CARRY_UPPER_LEN, 33.1)[upper["frame"]]
    lower = closest("arm_lower", front._from_local(upper["matrix"], 0, length), 10)
    skin = closest("arm_upper_skin", upper["matrix"][4:6], 2)
    if not lower or not skin:
        return None
    if upper["frame"] == 1:
        return (upper, skin, lower)
    if lower["frame"] != 0:
        return None
    end = front._from_local(lower["matrix"], 0, 30)
    hand = closest("hand", end, 11)
    cuff = closest("arm_lower_cuff", end, 11)
    if not hand or not cuff or hand["frame"] not in (0, 2, 3):
        return None
    return upper, skin, lower, cuff, hand


def _fit_side(chain, torso, points, role, amount):
    upper, skin, lower, cuff, hand = chain
    target = _standing_arms(role == "guard", 0.0)["near" if role == "near" else "far"]
    # Fade the rest-pose correction, keeping the original motion between
    # frames. Blending toward a fixed pose would stall the start of a swing.
    corrected = []
    for (x, y), (u, v), (tx, ty) in zip(points, _SIDE[role], target[:3], strict=True):
        corrected.append(front._from_local(torso, x + amount * (tx-u), y + amount * (ty-v)))
    shoulder, elbow, wrist = corrected
    for bone, overlay, start, end, length in (
        (upper, skin, shoulder, elbow, 33.1), (lower, cuff, elbow, wrist, 30.0)
    ):
        width = front._lerp(math.hypot(*bone["matrix"][:2]), target[4], amount)
        front._place_bone_with_partner(bone, overlay, start, end, width, length, max_sy=1.5)
    m = hand["matrix"]
    roll = front._lerp_angle(math.degrees(math.atan2(-m[2], m[3])), target[3], amount)
    sx = front._lerp(math.hypot(*m[:2]), target[4] * 0.96, amount)
    sy = front._lerp(math.hypot(*m[2:4]), target[4] * 0.98, amount)
    m[:6] = front._make_trs(*wrist, sx, sy, roll, front._det2(m))
    if amount > 0.5:
        hand["frame"] = 2


def _depth(elements, chest, near, far):
    # Move only the returning sleeves across the cloak. The weapon and
    # reaching hand stay in their authored order throughout the active pose.
    z = [e["matrix"][6] for e in elements]
    fg, bg, body = [], [], []
    for e in elements:
        (fg if id(e) in near else bg if id(e) in far else body).append(e)
    index = body.index(chest)
    elements[:] = body[:index] + fg + body[index:] + bg
    for e, depth in zip(elements, z, strict=True):
        e["matrix"][6] = depth


def fit_upper(frame, names, clip_name, facing):
    """Call on the source frame before converting its legacy legs and boots."""
    elements = frame["elements"]
    if clip_name in _PARTIAL or frame.get("_upper_fitted"):
        return
    if not any(names[e["symbol"]] in ("leg", "foot") and e["frame"] < 20 for e in elements):
        return
    parts = {key: [] for key in ("torso", "headbase", "arm_upper", "arm_upper_skin",
                                 "arm_lower", "arm_lower_cuff", "hand", "swap_object")}
    for e in elements:
        symbol = names[e["symbol"]]
        if symbol in parts:
            parts[symbol].append(e)
    if len(parts["torso"]) != 1 or not parts["headbase"] or not parts["arm_upper"]:
        return
    chest = parts["torso"][0]
    torso = chest["matrix"]
    if abs(front._det2(torso)) < 0.1:
        return
    profile = chest["frame"] == 3 or chest["frame"] in _CAPE_SIDE
    if not (profile or chest["frame"] == 0 or chest["frame"] in _CAPE_FRONT):
        return
    guard = clip_name.startswith("wili_scimitar_") and any(
        names[e["layer"]] == "ARM_carry" and e["frame"] == 2 for e in parts["hand"]
    )
    changed = False
    near, far = set(), set()
    for upper in parts["arm_upper"]:
        if upper["frame"] not in ((1, 2) if profile else (0,)):
            continue
        chain = _chain(parts, names, upper)
        if not chain:
            continue
        # A stowed item can still have a free fist on ARM_carry. As soon
        # as the item is drawn its entire grip chain must remain registered.
        if len(chain) == 5 and names[upper["layer"]] != "ARM_normal" and any(
            p["layer"] == upper["layer"] or math.dist(chain[-1]["matrix"][4:6], p["matrix"][4:6]) < 18
            for p in parts["swap_object"]
        ):
            continue
        points = [front._to_local(torso, *a["matrix"][4:6]) for a in chain[::2]]
        if not profile:
            if guard:
                continue
            amount = _weight(points, _FRONT["left" if points[0][0] < 0 else "right"])
            # Move a relaxed arm as a whole. Hands gripping props use a
            # different sprite and do not participate in this adjustment.
            drop = amount * front._FRONT_UNARMED_SHOULDER_DROP / math.hypot(*torso[2:4])
            for e in chain:
                e["matrix"][4] += drop * torso[2]
                e["matrix"][5] += drop * torso[3]
            continue
        if upper["frame"] == 1:
            if guard:
                continue
            amount = _weight(points, ((7.55, -65.82), (39.3, -48.4)))
            if not amount:
                continue
            start = front._from_local(torso, 1.5, -61.5)
            shoulder = tuple(front._lerp(a, b, amount) for a, b in zip(upper["matrix"][4:6], start))
            front._place_bone_with_partner(upper, chain[1], shoulder, chain[2]["matrix"][4:6],
                                           math.hypot(*upper["matrix"][:2]), front.ARM_CARRY_UPPER_LEN,
                                           max_sy=1.5)
            changed = True
            if amount > 0.5:
                near.update(id(a) for a in chain[:2])
            continue
        role = "near" if points[0][0] >= 0 else "guard" if guard else "far"
        amount = _weight(points, _SIDE[role])
        if amount:
            _fit_side(chain, torso, points, role, amount)
            changed = True
            if amount > 0.5 and role != "guard":
                (near if role == "near" else far).update(id(a) for a in chain)
    if not profile:
        _fit_chest(elements, names, standing=False)
        changed = True
    elif near or far:
        _depth(elements, chest, near, far)
    if changed:
        frame["_upper_fitted"] = True
