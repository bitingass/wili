"""Project the scimitar guard's staggered footing into the two end views."""
from __future__ import annotations

import math

from wili_action_legs import bind_shin
from wili_run_front import LEG_CUSTOM_ANKLE_Y, _smoothstep
from wili_stance import _pair

IDLE = "wili_scimitar_idle_loop"
# Frame at rest, then the number of intervals over which to leave/enter
# the guard. Stop before the turn, hit or bent pickup drawings.
EDGES = {
    "wili_scimitar_guard_atk_pre": (0, 3),
    "wili_scimitar_guard_atk": (-1, 6),
    "wili_scimitar_spin_atk": (-1, 6),
    "wili_scimitar_hold_pickup": (0, 3),
    "wili_scimitar_hold_pickup_pst": (-1, 5),
    "wili_scimitar_pickup_pst": (-1, 5),
}
DRAW = "wili_scimitar_item_out"
GAIT = {f"wili_scimitar_{gait}_{phase}" for gait in ("run", "walk") for phase in ("pre", "pst")}
GUARD_CLIPS = {IDLE, DRAW, *EDGES, *GAIT}

SPREAD = 34.02
DEPTH = 11.5
PERSPECTIVE = .05


def _pairs(frame, names):
    # In the rear view one shin is on the torso layer. The selected
    # transitions have uncrossed ankles regardless of their draw order.
    return list(zip(_pair(frame, names, "leg"), _pair(frame, names, "foot"), strict=True))


def guard_target(idle, names, body):
    """Anchor the two soles about the old ground line, also in the smaller attack bank."""
    pairs = _pairs(idle, names)
    scale = 1. if body else 1 / 1.1
    boots = [foot["matrix"] for _, foot in pairs]
    center = sum(b[4] for b in boots) / 2
    ground = sum(b[5] + 15 * b[3] for b in boots) / 2
    width = sum(abs(b[0]) for b in boots) / 2
    height = sum(b[3] for b in boots) / 2
    shin = sum(math.hypot(*leg["matrix"][:2]) for leg, _ in pairs) / 2
    target = []
    # The left leg leads. Turning around reverses both screen side and
    # depth, so the boot on screen right is nearer in BOTH views.
    for side, (leg, _) in zip((-1, 1), pairs, strict=True):
        size = 1 + side * PERSPECTIVE
        x = center + side * SPREAD * scale / 2
        sole = ground + side * DEPTH * scale / 2
        boot = (-side * width * size, 0., 0., height * size, x, sole - 15 * height * size)
        target.append((leg["matrix"][4:6], shin * size, boot))
    return target


def _weights(frames, names, base):
    count = len(frames)
    if base == IDLE:
        return 0, [1.] * count
    if base == DRAW:
        # Use the authored timing of the two-foot slide out of neutral.
        def spread(frame):
            left, right = _pair(frame, names, "foot")
            return right["matrix"][4] - left["matrix"][4]
        start, end = spread(frames[0]), spread(frames[-1])
        return -1, [(spread(frame) - start) / (end - start) for frame in frames]
    if base in GAIT:
        # The loop supplies the last sample for starts, the first for stops.
        if base.endswith("_pre"):
            return 0, [1 - _smoothstep(i / count) for i in range(count)]
        return -1, [_smoothstep(i / (count - 1)) for i in range(count)]
    edge, span = EDGES[base]
    rest = 0 if edge == 0 else count - 1
    return edge, [1 - _smoothstep(abs(i - rest) / span) for i in range(count)]


def fit_guard(clip, names, base, target):
    """Ease just the difference from each clip's original planted pose."""
    frames = clip["frames"]
    edge, weights = _weights(frames, names, base)
    changes = []
    for (leg, foot), (hip, width, boot) in zip(_pairs(frames[edge], names), target, strict=True):
        m = leg["matrix"]
        changes.append(([hip[j] - m[4+j] for j in range(2)], width - math.hypot(*m[:2]),
                        [v - old for v, old in zip(boot, foot["matrix"][:6], strict=True)]))
    if all(math.hypot(*dh, dw, *db) < .0001 for dh, dw, db in changes):
        return
    for frame, t in zip(frames, weights, strict=True):
        if not t:
            continue
        for (leg, foot), (dh, dw, db) in zip(_pairs(frame, names), changes, strict=True):
            m, b = leg["matrix"], foot["matrix"]
            for j, delta in enumerate(db):
                b[j] += t * delta
            hip = (m[4] + t * dh[0], m[5] + t * dh[1])
            pivot = (0., LEG_CUSTOM_ANKLE_Y.get(leg["frame"], 39.5))
            bind_shin(m, hip, b[4:6], pivot, math.hypot(*m[:2]) + t * dw)


def check_guard(read, names, body, hats):
    """Check both banks, all guard variants and the edges that actually meet rest."""
    scale = 1. if body else 1 / 1.1
    for facing in (8, 2):
        rest = read(IDLE, facing)["frames"][0]
        target = _pairs(rest, names)

        def check(frame, label, breathing=False):
            for (leg, foot), (shin, boot) in zip(_pairs(frame, names), target, strict=True):
                if (leg["frame"] != shin["frame"] or foot["frame"] != boot["frame"]
                        or math.dist(foot["matrix"][:6], boot["matrix"][:6]) > .002
                        or (not breathing and math.dist(leg["matrix"][:6], shin["matrix"][:6]) > .002)):
                    raise ValueError(f"Guard leg discontinuity in {label} ({facing})")

        left, right = [foot["matrix"] for _, foot in target]
        separation = right[5] - left[5] + 15 * (right[3] - left[3])
        if (abs(separation - DEPTH * scale) > .002
                or abs(right[4] - left[4] - SPREAD * scale) > .002
                or any(abs(b[1]) + abs(b[2]) > .002 for b in (left, right))
                or not 0 < left[3] < right[3]):
            raise ValueError(f"Incorrect scimitar guard depth ({facing})")

        for suffix in (("", *hats) if body else ("",)):
            for frame in read(IDLE + suffix, facing)["frames"]:
                check(frame, IDLE + suffix, breathing=True)
            if body:
                for base in GAIT:
                    edge = 0 if base.endswith("_pre") else -1
                    check(read(base + suffix, facing)["frames"][edge], base + suffix)
        if body:
            check(read(DRAW, facing)["frames"][-1], DRAW)
        for base, (edge, _) in EDGES.items():
            if body or "_atk" in base:
                check(read(base, facing)["frames"][edge], base)
