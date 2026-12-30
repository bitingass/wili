"""Fit Wili's side-view arms and boots through idle and locomotion."""
from __future__ import annotations

import copy
import math

from wili_run_front import (
    ARM_CARRY_UPPER_LEN, _from_local, _lerp_angle, _make_trs,
    _place_bone_with_partner, _smoothstep, _to_local,
)

# Lower silhouette vertices in symbol space, with foot:26 scaled about
# (4, 21.514). Project the soles onto world Y to retain the original foot
# clearance through heel strike, toe-off and the airborne part of the walk.
_SOLE = {
    1: ((4.20, 24.925), (13.20, 24.925), (18.20, 23.925)),
    2: ((7.03, 22.5), (21.03, 22.5), (24.03, 21.5)),
    26: ((-7.01, 20.92), (-1.65, 21.5), (7.87, 22.10),
         (18.58, 22.69), (20.96, 22.69), (23.34, 22.10)),
}
_PLANT = math.radians(-4)
# Fixed near/far sole heights of the original side-view idle at frame zero.
_FLOOR = (15.05, 6.88)


def _support(sprite, b, d):
    return max(b*x + d*y for x, y in _SOLE[sprite])


def _mix(a, b, weight):
    return a + (b - a) * weight


def _boot(foot, far, guard, stance):
    a, b, _, d, x, y, z = foot["matrix"]
    height = y + _support(foot["frame"], b, d)
    angle = _PLANT + math.atan2(b, a) * (1 - stance)
    # The ankle on the old near boot lay several units left of its origin.
    # Hold both planted feet fixed while the pelvis breathes above them.
    planted = (20.79 if far else -24.63) if guard else (7.5 if far else -10.0)
    x = _mix(x if far else x - 4.5, planted, stance)
    height = _mix(height, _FLOOR[far], stance)
    sx, sy = (1.05, 1.13) if far else (1.10, 1.17)
    co, si = math.cos(angle), math.sin(angle)
    a, b, c, d = sx*co, sx*si, -sy*si, sy*co
    foot["frame"] = 26
    foot["matrix"] = [a, b, c, d, x, height - _support(26, b, d), z]


def _straight_leg(leg, foot, far, stance, guard):
    a, b, c, d, x, y, _ = foot["matrix"]
    # Hide the shin tip inside the boot collar. The old far leg used a
    # nearly invisible placeholder so it too needs a complete shin now.
    ankle_x = x - 1.3*a + 6.5*c
    ankle_y = y - 1.3*b + 6.5*d
    hip_x, hip_y, z = leg["matrix"][4:]
    if not far:
        hip_x -= 2.5
    if stance and not guard:
        hip_x = _mix(hip_x, 4.29 if far else -6.13, stance)
    dx, dy = ankle_x - hip_x, ankle_y - hip_y
    width = (1.05 if far else 1.10) / math.hypot(dx, dy)
    leg["frame"] = 21
    leg["matrix"] = [dy*width, -dx*width, dx/40, dy/40, hip_x, hip_y, z]


def _blend_from_idle(frame, idle, names, weight):
    # The carry start inherited a crouched guard pose. Its stacking order
    # differs from idle, so match by layer and symbol, never list position.
    def key(e):
        symbol = names[e["symbol"]]
        part = e["frame"] if symbol in ("tail", "hairpigtails", "SWAP_BODY", "SWAP_BODY_TALL") else None
        return (None if symbol == "face" else e["layer"]), e["symbol"], part

    refs = {key(e): e for e in idle["elements"]}
    for e in frame["elements"]:
        symbol = names[e["symbol"]]
        if symbol == "foot":
            continue
        ref = refs[key(e)]
        m = e["matrix"]
        if symbol == "leg":
            # Follow the rising pelvis. The straight-leg solve below sets the
            # horizontal hip position and aims the shin into the new boot.
            if e["frame"] in (1, 2):
                m[5] = _mix(m[5], ref["matrix"][5], weight)
            continue
        m[:6] = [_mix(v, target, weight) for v, target in zip(m[:6], ref["matrix"])]


def apply_side_fit(clip: dict, names: dict[int, str], base: str, idle_ref_frame: dict | None = None) -> None:
    """Fit one regular side clip. Pass the matching fitted idle pose for transitions."""
    frames = clip["frames"]
    guard = base.startswith("wili_scimitar_")
    idle = base.endswith("idle_loop")
    run = "_run_" in base
    # A completed stance has no legacy feet. This also leaves the original
    # 20-frame run completely untouched on subsequent builds.
    if all(e["frame"] in (21, 26, 27) for f in frames for e in f["elements"]
           if names[e["symbol"]] in ("leg", "foot")):
        return

    for i, frame in enumerate(frames):
        stance = 1.0 if idle else 0.0
        blend = 0.0
        if base.endswith("run_pre"):
            stance = (1.0, 0.35, 0.0, 0.0)[i]
            blend = (1.0, 0.52, 0.12, 0.0)[i]
        elif base.endswith("run_pst"):
            stance = (0.0, 0.0, 0.0, 0.0, 0.0, 0.45, 0.86, 1.0)[i]
        elif base.endswith(("walk_pre", "walk_pst")):
            step = i if base.endswith("pre") else len(frames) - 1 - i
            stance = blend = (1.0, 0.80, 0.54, 0.28, 0.08, 0.0)[step]
        if guard:
            blend = 0.0
            if not idle:
                stance = float(stance == 1.0)
        if blend and idle_ref_frame is not None:
            if blend == 1.0:
                if len(idle_ref_frame["elements"]) != len(frame["elements"]):
                    raise ValueError(f"Side idle element count mismatch for {base}")
                frame["elements"] = copy.deepcopy(idle_ref_frame["elements"])
                continue
            _blend_from_idle(frame, idle_ref_frame, names, blend)

        legs = [e for e in frame["elements"] if names[e["symbol"]] == "leg"]
        feet = [e for e in frame["elements"] if names[e["symbol"]] == "foot"]
        for far, (leg, foot) in enumerate(zip(legs, feet, strict=True)):
            if run and leg["frame"] in (4, 6, 26, 27):
                leg["frame"] = {4: 26, 6: 27}.get(leg["frame"], leg["frame"])
                if foot["frame"] == 1:  # Release the near foot on run_pst[4].
                    _boot(foot, far, guard, 0)
                foot["frame"] = 26
            else:
                _boot(foot, far, guard, stance)
                _straight_leg(leg, foot, far, stance, guard)


def _side_arms(frame, names):
    """The shared sleeve and glove are on the leg and torso layers in profile."""
    parts = {"near": {}, "far": {}, "grip": {}}
    for e in frame["elements"]:
        symbol = names[e["symbol"]]
        if symbol in ("arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff", "hand", "swap_object"):
            role = {"ARM_normal": "near", "ARM_carry": "grip"}.get(names[e["layer"]], "far")
            parts[role][symbol] = e
    return parts


def _torso(frame, names):
    return next(e["matrix"] for e in frame["elements"] if names[e["symbol"]] == "torso")


def _match_arm_order(frame, names, arms):
    # Idle reverses the two arms relative to the gait. Keep the selectable
    # sleeve over the ribs and the shared arm behind, even in the stop tail.
    elements = frame["elements"]
    chest = next(i for i, e in enumerate(elements) if names[e["symbol"]] == "torso")
    if elements.index(arms["near"]["arm_upper"]) < chest:
        return
    depths = [e["matrix"][6] for e in elements]
    near = list(arms["near"].values()) + list(arms["grip"].values())
    far = list(arms["far"].values())
    arm_ids = {id(e) for e in near + far}
    body = [e for e in elements if id(e) not in arm_ids]
    i = next(i for i, e in enumerate(body) if names[e["symbol"]] == "headbase") + 1
    elements[:] = body[:i] + near + body[i:] + far
    for e, z in zip(elements, depths, strict=True):
        e["matrix"][6] = z


def _swing(a, b, start, end, weight):
    """Interpolate the segment's direction and length to avoid a collapsing elbow."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    tx, ty = end[4] - start[4], end[5] - start[5]
    angle = math.atan2(dy, dx)
    angle += weight * math.remainder(math.atan2(ty, tx) - angle, math.tau)
    length = _mix(math.hypot(dx, dy), math.hypot(tx, ty), weight)
    return length * math.cos(angle), length * math.sin(angle)


def _standing_arms(guard, breath):
    # Shoulder, elbow, wrist in torso space, then glove angle and arm width.
    # Leave the blade hand in its authored guard. The free fist sits just
    # outside the rear hip in the more open, crouched stance.
    if guard:
        return {"far": ((-9.9, -59), (-25, -30), (-19, -5), 12, 1.02)}
    return {
        "near": ((1.5, -61.5), (-6 - breath, -31), (5 - 2 * breath, -3.5), -12 + 2 * breath, 1.1),
        "far": ((-9, -61), (-20, -31), (-17 + breath, -4), -5, 1.04),
    }


def fit_side_arms(clip: dict, names: dict[int, str], base: str, loop: dict | None) -> None:
    """Fit idle and its transitions against the unchanged walk/run loop entry pose."""
    guard = base.startswith("wili_scimitar_")
    frames = clip["frames"]
    if loop is not None:
        moving = _side_arms(loop, names)
        torso0 = _torso(loop, names)
    for i, frame in enumerate(frames):
        weight = 0.0
        if loop is not None:
            t = i / len(frames) if base.endswith("_pre") else 1.0 - i / (len(frames) - 1)
            weight = _smoothstep(t)
            if weight == 1.0:
                continue  # First braking frame is already the loop entry pose.

        arms = _side_arms(frame, names)
        torso = _torso(frame, names)
        if not guard:
            _match_arm_order(frame, names, arms)
        # Ease the wrist back slightly over the 7.2-unit idle breathing range.
        breath = (torso[5] - _torso(frames[0], names)[5]) / 7.2 if loop is None else 0.0
        for role, (s, e, h, roll, width) in _standing_arms(guard, breath).items():
            shoulder, elbow, wrist = (_from_local(torso, *p) for p in (s, e, h))
            if weight:
                upper, lower, hand = (moving[role][k]["matrix"] for k in ("arm_upper", "arm_lower", "hand"))
                joint = _to_local(torso0, *upper[4:6])
                da = _swing(shoulder, elbow, upper, lower, weight)
                db = _swing(elbow, wrist, lower, hand, weight)
                shoulder = _from_local(torso, _mix(s[0], joint[0], weight), _mix(s[1], joint[1], weight))
                elbow = shoulder[0] + da[0], shoulder[1] + da[1]
                wrist = elbow[0] + db[0], elbow[1] + db[1]
                roll = _lerp_angle(roll, math.degrees(math.atan2(-hand[2], hand[3])), weight)
                width = _mix(width, math.hypot(*upper[:2]), weight)

            arm = arms[role]
            _place_bone_with_partner(arm["arm_upper"], arm["arm_upper_skin"], shoulder, elbow, width, 33.1, max_sy=1.4)
            _place_bone_with_partner(arm["arm_lower"], arm["arm_lower_cuff"], elbow, wrist, width, 30.0)
            arm["hand"]["frame"] = 2
            arm["hand"]["matrix"][:6] = _make_trs(*wrist, width * 0.96, width * 0.98, roll)
            if role == "near":
                # Seat the held sleeve on the same shoulder without moving
                # the forearm, grip, held object or lantern overlay.
                grip = arms["grip"]
                pivot = grip["arm_lower"]["matrix"][4:6]
                _place_bone_with_partner(grip["arm_upper"], grip["arm_upper_skin"], shoulder, pivot,
                                         1.1, ARM_CARRY_UPPER_LEN, max_sy=1.5)


def clear_guard_boot(clip: dict, names: dict[int, str], base: str) -> None:
    """Turn the tip away from the leading boot about the existing grip pivot."""
    frames = clip["frames"]
    for i, frame in enumerate(frames):
        clearance = 11.5
        if base.endswith("run_loop"):
            # At speed the heel passes the tip on frames 14..16. Return to
            # the original angle at full extension to preserve ground clearance.
            phase = (i / len(frames) - 0.55) / 0.40
            if not 0.0 < phase < 1.0:
                continue
            clearance = 7.5 * math.sin(math.pi * phase) ** 2
        elif base.endswith("run_pre"):
            clearance *= 1.0 - _smoothstep(i / len(frames))
        elif base.endswith("run_pst"):
            clearance *= _smoothstep(i / (len(frames) - 1))
            if i == 0:
                continue

        grip = _side_arms(frame, names)["grip"]
        hand = grip["hand"]["matrix"]
        blade = grip["swap_object"]["matrix"]
        # The native side guard registers the hilt 105.809 degrees from
        # the glove. Use the glove as reference so rebuilds never add turns.
        angle = math.degrees(math.atan2(hand[1], hand[0])) + 105.809 - clearance
        sx, sy = math.hypot(*blade[:2]), math.hypot(*blade[2:4])
        blade[:4] = _make_trs(0, 0, sx, sy, angle)[:4]
