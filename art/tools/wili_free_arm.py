"""Use the empty-hand swing on the unoccupied arm of equipped runners."""
from __future__ import annotations

import math

PARTS = ("arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff", "hand")


def _arm(frame, names, side, source):
    # Carry clips have two complete, mutually exclusive pairs of arms.
    # In the stop tail, one sleeve moves to the shared layers. The blade
    # occupies the opposite hand from ordinary items in both views.
    arm = {}
    for e in frame["elements"]:
        symbol = names[e["symbol"]]
        if symbol not in PARTS or side * e["matrix"][4] <= 0:
            continue
        layer = names[e["layer"]]
        if layer == ("ARM_carry" if source else "ARM_normal"):
            continue
        if symbol in arm:
            raise ValueError(f"Ambiguous free {symbol} on side {side}")
        arm[symbol] = e
    if arm.keys() != set(PARTS):
        raise ValueError(f"Incomplete free arm on side {side}: {arm.keys()}")
    return arm


def _layer_arm(frame, ref, names, free, swing, facing):
    # The swing changes depth twice per stride. Put just the free chain in
    # the same slots as its reference, respecting the target's grip order.
    def before(elements, part, symbol):
        return elements.index(part) < next(i for i, e in enumerate(elements)
                                           if names[e["symbol"]] == symbol)

    elements = frame["elements"]
    front = facing == 8
    pivot = "torso" if front else "foot"
    forward = before(ref["elements"], swing["hand"], pivot)
    # In a forward-facing guard, keep the elbow under the same sleeve
    # on both swings. A hand crossing the torso must not swap the cuff.
    guard = (front and free["arm_upper"]["matrix"][4] > 0
             and names[free["arm_upper"]["layer"]] == "arm_upper")
    if (not guard and before(elements, free["hand"], pivot) == forward
            and (not front or not before(elements, free["arm_lower"], "torso"))):
        return
    depths = [e["matrix"][6] for e in elements]
    ids = {id(e) for e in free.values()}
    fixed = [e for e in elements if id(e) not in ids]

    def insert(symbol, keys):
        index = next((i for i, e in enumerate(fixed) if names[e["symbol"]] == symbol), len(fixed))
        fixed[index:index] = [free[k] for k in keys]

    upper = ("arm_upper", "arm_upper_skin")
    lower = ("arm_lower_cuff", "arm_lower")
    if front:
        chain = lower + upper if guard else upper + lower
        if forward:
            insert("torso", ("hand",))
            insert("torso_pelvis", chain)
        else:
            insert(None, ("hand",) + chain)
    else:
        insert("foot", upper)
        insert("foot" if forward else None, ("hand",) + lower)
    elements[:] = fixed
    for e, z in zip(elements, depths, strict=True):
        e["matrix"][6] = z


def _guard_orientation(m, facing):
    # The scimitar is in the opposite hand from ordinary objects. Keep
    # the unarmed swing path, but use the guard's resting sleeve and glove.
    sign = 1 if facing == 8 else -1
    if sign * (m[0] * m[3] - m[1] * m[2]) < 0:
        m[0], m[1] = -m[0], -m[1]
    return m


def sync_free_arm(target, empty, names, guard, phase, idle_frame=None):
    """Match every joint, including the glove and both clothing overlays.

    The two profile rigs already share the far arm. For front and rear
    views, register the idle endpoint before blending the swing.
    """
    facing = target["facing"]
    if facing == 5:
        return
    side = 1 if (facing == 8) == guard else -1
    frames = target["frames"]
    refs = empty["frames"]
    if phase != "loop":
        end = 0 if phase == "pre" else -1
        rest = _arm(frames[end], names, side, False)
        ref_rest = _arm(refs[end], names, side, True)
        if idle_frame is not None:
            frame = frames[end]
            # At rest the body has a shared free sleeve. Running has
            # separate empty and equipped layers. Align both at the seam.
            def register(arm, idle):
                for key, part in arm.items():
                    part["matrix"][:6] = idle[key]["matrix"][:6]
                    part["frame"] = idle[key]["frame"]
                _layer_arm(frame, idle_frame, names, arm, idle, facing)

            register(rest, _arm(idle_frame, names, side, False))
            if guard:
                grip = {e["symbol"]: e for e in idle_frame["elements"]
                        if names[e["layer"]] == "ARM_carry"}
                for e in frame["elements"]:
                    if names[e["layer"]] == "ARM_carry":
                        e["matrix"][:6] = grip[e["symbol"]]["matrix"][:6]
            else:
                for direction in (-1, 1):
                    register(_arm(frame, names, direction, True),
                             _arm(idle_frame, names, direction, True))
    for i, (frame, ref) in enumerate(zip(frames, refs, strict=True)):
        t = 0.
        if phase == "pre":
            t = 1. - i / len(frames)
        elif phase == "pst":
            t = i / (len(frames) - 1)
        if t == 1.:
            continue  # Leave the authored stance at the join.
        weight = t * t * (3 - 2*t) if guard else 0.0
        free = _arm(frame, names, side, False)
        swing = _arm(ref, names, side, True)
        for key, part in free.items():
            src = swing[key]
            m = src["matrix"][:6]
            if guard:
                _guard_orientation(m, facing)
            if weight:
                # Ease out of the lower guard. Apply the wrist offset to
                # the moving reference, never to an already-patched joint.
                a, b = rest[key]["matrix"], ref_rest[key]["matrix"]
                for j in (4, 5):
                    m[j] += (a[j] - b[j]) * weight
                for j in (0, 2):
                    x, y = a[j:j+2]
                    u, v = m[j:j+2]
                    if x*u + y*v < 0 and j == 0:
                        x, y = -x, -y
                    turn = math.remainder(math.atan2(y, x) - math.atan2(v, u), math.tau)
                    angle = math.atan2(v, u) + weight * turn
                    length = (1-weight)*math.hypot(u, v) + weight*math.hypot(x, y)
                    m[j:j+2] = length*math.cos(angle), length*math.sin(angle)
            part["matrix"][:6] = m
            part["frame"] = src["frame"]
        _layer_arm(frame, ref, names, free, swing, facing)


def check_swing(target, empty, names, guard):
    """Fail on a stale run variant, including a glove behind the wrong layer."""
    facing = target["facing"]
    side = 1 if (facing == 8) == guard else -1

    def signature(frame, reference):
        elements = frame["elements"]
        if facing == 5:
            # Both profile rigs have one shared far arm, on the body layers.
            arm = {names[e["symbol"]]: e for e in elements
                   if names[e["symbol"]] in PARTS and names[e["layer"]] in ("torso", "leg")}
        else:
            arm = _arm(frame, names, side, reference)
        pivots = [next(i for i, e in enumerate(elements) if names[e["symbol"]] == symbol)
                  for symbol in ("headbase", "torso", "leg", "foot")]
        def matrix(key):
            m = arm[key]["matrix"][:6]
            return _guard_orientation(m, facing) if guard and reference and facing != 5 else m

        return [(arm[key]["frame"], matrix(key),
                 [elements.index(arm[key]) < z for z in pivots]) for key in PARTS]

    # The guard stride runs 15% faster, but uses the same phase per cel.
    if abs(target["fps"] - empty["fps"] * (1.15 if guard else 1.0)) > 1e-4:
        raise ValueError(f"Run speed mismatch for {target['name']} ({facing})")
    for i, (frame, ref) in enumerate(zip(target["frames"], empty["frames"], strict=True)):
        if signature(frame, False) != signature(ref, True):
            raise ValueError(f"Free arm mismatch in {target['name']} ({facing}), frame {i}")


def check_arm_joins(clip, names, idle, guard, phase):
    """Do not let a single flipped sleeve hide between idle and the stride."""
    facing = clip["facing"]
    side = 1 if (facing == 8) == guard else -1
    ref = _arm(idle, names, side, False)

    def orientation(e):
        a, b, c, d = e["matrix"][:4]
        return e["frame"], a*d > b*c

    for i, frame in enumerate(clip["frames"]):
        free = _arm(frame, names, side, False)
        seam = (phase == "pre" and i == 0) or (phase == "pst" and i == len(clip["frames"])-1)
        for key, part in free.items():
            mismatch = orientation(part) != orientation(ref[key])
            if seam:
                mismatch |= math.dist(part["matrix"][:6], ref[key]["matrix"][:6]) > .001
            if mismatch:
                raise ValueError(f"Discontinuous {key} in {clip['name']} ({facing}) #{i}")
