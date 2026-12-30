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
    if (before(elements, free["hand"], pivot) == forward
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
        if forward:
            insert("torso", ("hand",))
            insert("torso_pelvis", upper + lower)
        else:
            insert(None, ("hand",) + upper + lower)
    else:
        insert("foot", upper)
        insert("foot" if forward else None, ("hand",) + lower)
    elements[:] = fixed
    for e, z in zip(elements, depths, strict=True):
        e["matrix"][6] = z


def sync_free_arm(target, empty, names, guard, phase):
    """Match every joint, including the glove and both clothing overlays.

    The two profile rigs already share the far arm. Leave the grip, object,
    lantern and the selectable empty-hand layers untouched in every view.
    """
    facing = target["facing"]
    if facing == 5:
        return
    side = 1 if (facing == 8) == guard else -1
    frames = target["frames"]
    refs = empty["frames"]
    if guard and phase != "loop":
        end = 0 if phase == "pre" else -1
        rest = _arm(frames[end], names, side, False)
        ref_rest = _arm(refs[end], names, side, True)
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
        return [(arm[key]["frame"], arm[key]["matrix"][:6],
                 [elements.index(arm[key]) < z for z in pivots]) for key in PARTS]

    # The guard stride runs 15% faster, but uses the same phase per cel.
    if abs(target["fps"] - empty["fps"] * (1.15 if guard else 1.0)) > 1e-4:
        raise ValueError(f"Run speed mismatch for {target['name']} ({facing})")
    for i, (frame, ref) in enumerate(zip(target["frames"], empty["frames"], strict=True)):
        if signature(frame, False) != signature(ref, True):
            raise ValueError(f"Free arm mismatch in {target['name']} ({facing}), frame {i}")
