"""Shared front/rear standing and walking registration for Wili's fitted boots."""
from __future__ import annotations

import math

import wili_run_front as front


# Average sole plane of contact frames 6..8 of the running cycle.
GROUND = 14.6


def _fit_chest(elements: list[dict], names: dict[int, str], standing: bool) -> None:
    """Register the front mantle around the waist, leaving head and hips alone."""
    torso = next(e["matrix"] for e in elements if names[e["symbol"]] == "torso")
    width, height = front._FRONT_TORSO_WIDTH, front._FRONT_TORSO_HEIGHT
    local = [width, 0, 0, height, 0, front._FRONT_WAIST_Y * (1 - height)]
    change = front._mat_mul(front._mat_mul(torso, local), front._mat_inv(torso))
    for e in elements:
        if front._is_torso_sym(names[e["symbol"]].lower()):
            front._apply_delta(e, change)
        elif standing and names[e["layer"]] in ("arm_upper", "arm_lower", "hand", "ARM_normal"):
            # The guard and lantern grips are already lower than the free
            # sleeves. Keep their authored weapon and hand offsets together.
            e["matrix"][5] += front._FRONT_UNARMED_SHOULDER_DROP


def _step(base: str, i: int, count: int) -> tuple[float, float]:
    """Walking phase and weight. Both transitions meet walk_loop at frame 0."""
    if "_walk_" not in base:
        return 0.0, 0.0
    if base.endswith("_loop"):
        return i / count, 1.0
    if base.endswith("_pre"):
        return 0.0, front._smoothstep(i / count)
    return 0.0, front._smoothstep(1.0 - i / (count - 1))


def _join_walk(elements: list[dict], idle: dict, names: dict[int, str], rear: bool, weight: float) -> None:
    """Map the walk's duplicate free sleeves to the corresponding standing arm."""
    def key(e):
        symbol = names[e["symbol"]]
        if symbol in ("LANTERN_OVERLAY", "swap_object", "torso"):
            return symbol
        if symbol in ("arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff", "hand"):
            right = e["matrix"][4] > 0
            grip = names[e["layer"]] == "ARM_carry" and right != rear
            return symbol, right, grip
        return None

    refs = {key(e): e for e in idle["elements"]}
    for e in elements:
        part = key(e)
        if part is None:
            continue
        ref = refs[part]
        src, dst = ref["matrix"], e["matrix"]
        # Mirrored shoulder caps otherwise turn inside out on the first
        # walking frame. Keep the back of the glove visible from behind.
        if front._det2(src) * front._det2(dst) < 0:
            dst[0], dst[1] = -dst[0], -dst[1]
        e["frame"] = ref["frame"]
        if weight == 1.0:
            continue
        # Interpolate each axis as a direction and length. A linear blend
        # would collapse the forearm when it rotates past a right angle.
        for j in (0, 2):
            a, b = src[j:j+2], dst[j:j+2]
            angle = math.atan2(a[1], a[0])
            turn = math.remainder(math.atan2(b[1], b[0]) - angle, math.tau)
            length = front._lerp(math.hypot(*a), math.hypot(*b), weight)
            dst[j] = length * math.cos(angle + weight * turn)
            dst[j+1] = length * math.sin(angle + weight * turn)
        dst[4:6] = [front._lerp(src[j], dst[j], weight) for j in (4, 5)]


def apply_stance(clip: dict, names: dict[int, str], base: str, idle_ref_frame: dict | None = None) -> None:
    """Fit both legs to the breathing hips and plant the soles independently."""
    facing = clip["facing"]
    rear = facing == 2
    center = -0.84 if rear else 0.77
    guard = base.startswith("wili_scimitar_")
    walking = "_walk_" in base
    # The scimitar guard crouches and braces over a wider stance.
    stance = 22.5 if guard else 14.2
    frames = clip["frames"]
    walk_shift = 0.0
    if walking and not guard and not base.endswith("_loop"):
        # The source carry walk starts in the lower guard stance. Ease out
        # of the ordinary upright idle instead of popping down.
        def head_y(frame):
            return next(e["matrix"][5] for e in frame["elements"] if names[e["symbol"]] == "headbase")

        end = frames[0] if base.endswith("_pre") else frames[-1]
        walk_shift = head_y(idle_ref_frame) - head_y(end)

    for i, frame in enumerate(frames):
        elements = frame["elements"]
        legs = [e for e in elements if names[e["symbol"]] == "leg"]
        feet = [e for e in elements if names[e["symbol"]] == "foot"]
        if len(legs) != 2 or len(feet) != 2:
            raise ValueError(f"Missing legs or feet in {clip['name']} f={facing} frame={i}")
        if all(e["frame"] >= 20 for e in legs + feet):
            # Already fitted. Never accumulate the mantle or sleeve adjustment.
            continue
        phase, weight = _step(base, i, len(frames))
        if walk_shift:
            dy = walk_shift * (1 - weight)
            for e in elements:
                e["matrix"][5] += dy
        if not rear:
            _fit_chest(elements, names, standing=not walking and not guard)

        if walking and not guard:
            _join_walk(elements, idle_ref_frame, names, rear, weight)

        for leg in legs:
            side = 1 if front._det2(leg["matrix"]) < 0 else -1
            boot = next(e for e in feet if side * front._det2(e["matrix"]) < 0)
            # The two views see opposite leading hands. Keep a supporting
            # sole on the floor through each half-cycle, lifting only its mate.
            u = (phase + (0.5 if (side < 0) != rear else 0.0)) % 1.0
            lift = weight * math.sin(math.pi * (u - 0.5) * 2) ** 2 if u > 0.5 else 0.0
            scale = 1.04 + 0.055 * weight * math.cos(math.tau * (u - 0.05)) * (-1 if rear else 1)
            track = front._lerp(stance, 10.6 + 0.8 * lift, weight)
            hip_x = center + side * front._lerp(8.6, 9.4, weight)
            hip_y = leg["matrix"][5]
            leg["frame"] = (25 if rear else 20) if lift > 0.40 else (24 if rear else 21)
            boot["frame"] = (23 if rear else 21) if lift > 0.25 else (22 if rear else 20)
            sole = 15.5 if boot["frame"] == 21 else 15.0
            ankle = center + side * track, GROUND - lift * 13.0 - sole * scale
            length = 36.5 if leg["frame"] == 20 else 39.5
            leg["matrix"][:6] = front._make_bone_matrix((hip_x, hip_y), ankle, scale + 0.05, length, -side)
            boot["matrix"][:6] = front._make_trs(*ankle, scale, scale, 0.0, -side)
            # The strap must cover the end of the shin on both sides.
            li, bi = elements.index(leg), elements.index(boot)
            if li < bi:
                elements[li], elements[bi] = boot, leg
                leg["matrix"][6], boot["matrix"][6] = boot["matrix"][6], leg["matrix"][6]


# Front idle was fitted in two stages. First narrow the skeleton, then
# translate the finished leg/boot pairs inward without changing their angles.
STANCE_SCALE = .84
PAIR_SCALE = .90
BOOT_WIDTH = .90
LEG_LENGTH = 1.10


def _pair(frame, names, part):
    return sorted((e for e in frame["elements"] if names[e["symbol"]] == part),
                  key=lambda e: e["matrix"][4])


def _shift_body(frame, names, lift):
    for e in frame["elements"]:
        if names[e["symbol"]] not in ("leg", "foot"):
            e["matrix"][5] -= lift


def refine_stance(clip, names, base, walk_lift=None):
    """Lengthen the fitted shins about their planted ankles. Return the lift at rest.

    The carry walk has a different pelvis height from the standing pose. Ease
    its entire upper body out of the same idle lift to keep the head registered.
    Front running transitions read these updated idle matrices directly.
    """
    frames = clip["frames"]
    rest = frames[-1] if base.endswith("_pst") else frames[0]
    feet = _pair(rest, names, "foot")
    left, right = (e["matrix"] for e in feet)
    if math.isclose(math.hypot(*left[:2]) / math.hypot(*left[2:4]), BOOT_WIDTH, abs_tol=1e-5):
        return 0.0  # Already fitted, including the smaller fallback animation bank.
    ankle = (right[4] - left[4]) / 2
    a, b = _pair(rest, names, "leg")
    hip = (b["matrix"][4] - a["matrix"][4]) / 2
    slide = ankle * STANCE_SCALE * (1 - PAIR_SCALE)
    first_lift = 0.
    for i, frame in enumerate(frames):
        weight = 1 - _step(base, i, len(frames))[1]
        if not weight:
            continue
        rises = []
        for side, leg, boot in zip((-1, 1), _pair(frame, names, "leg"),
                                   _pair(frame, names, "foot"), strict=True):
            m, f = leg["matrix"], boot["matrix"]
            hx = m[4] - side * weight * (hip * (1 - STANCE_SCALE) + slide)
            f[4] -= side * weight * (ankle * (1 - STANCE_SCALE) + slide)
            width = 1 - weight * (1 - BOOT_WIDTH)
            f[0] *= width
            f[1] *= width
            dx, dy = f[4] - hx, f[5] - m[5]
            if walk_lift is None:
                distance = math.hypot(dx, dy) * (1 + weight * (LEG_LENGTH - 1))
                rise = math.sqrt(distance**2 - dx**2) - dy
            else:
                rise = walk_lift * weight
            rises.append(rise)
            m[:6] = front._make_bone_matrix((hx, m[5] - rise), f[4:6], math.hypot(*m[:2]),
                                             front.LEG_CUSTOM_ANKLE_Y[leg["frame"]], front._det2(m))
        lift = sum(rises) / 2
        if frame is rest:
            first_lift = lift
        _shift_body(frame, names, lift)
    return first_lift
