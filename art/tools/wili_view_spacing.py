"""Match the hip, ankle and visible toe spacing in both end views."""
import math

import build_wili_run_perspective as run
import wili_guard
from wili_action_legs import bind_shin
from wili_run_front import _from_local
from wili_stance import _pair, _step
from wili_stance_joins import _clearance, _contact, _influence, _limbs


def _planted(frame, names):
    """Only the straight rear shins and planted heel drawings can join rest."""
    legs, boots = (_pair(frame, names, part) for part in ("leg", "foot"))
    if (len(legs) != 2 or len(boots) != 2 or any(e["frame"] != 24 for e in legs)
            or any(e["frame"] != 22 for e in boots)):
        return None
    pivot = (0., 39.5)
    legs.sort(key=lambda e: _from_local(e["matrix"], *pivot)[0])
    result = []
    for leg, boot in zip(legs, boots):
        m, b = leg["matrix"], boot["matrix"]
        if b[3] <= 0 or math.dist(_from_local(m, *pivot), b[4:6]) > .05:
            return None
        result.append((m, b, pivot))
    return result


def _heel_room(limbs):
    """Rear heel bounds differ from the toe bounds in the front join pass."""
    def inner(m, sign):
        dx = max(sign * m[0] * x for x in (-11.48, 9.02))
        dy = max(sign * m[2] * y for y in (-5.74, 15.))
        return sign * m[4] + dx + dy

    return -inner(limbs[0][1], 1) - inner(limbs[1][1], -1) - 1.5


def _fit_pair(limbs, offsets, weight):
    inset = offsets[0][1] - offsets[1][1]
    if inset > 0:
        weight = min(weight, _heel_room(limbs) / inset)
    if weight <= 0:
        return
    for (m, b, pivot), (dx, db) in zip(limbs, offsets):
        b[4] += db * weight
        hip = (m[4] + dx * weight, m[5])
        bind_shin(m, hip, b[4:6], pivot, math.hypot(*m[:2]))


def fit_rear_spacing(bank, lookup, names):
    """Fit the rear rest poses and their joins before applying the run stride.

    The two walk cycles already use the same track. Keep their timing and
    opposite leading legs. The scimitar guard has its own staggered stance.
    """
    def read(name, facing=2):
        return run._decode_clip_record(bank, lookup[name, facing][0])

    def store(clip):
        start, stop = lookup[clip["name"], 2]
        payload = run._encode_clip_record(clip)
        if len(payload) != stop - start:
            raise ValueError("Rear stance changed clip structure")
        bank[start:stop] = payload

    rear = read("idle_loop")["frames"][0]
    front = read("idle_loop", 8)["frames"][0]
    if abs(_span(rear, names, "foot") - _span(front, names, "foot")) < .0001:
        return

    neutral = ("idle_loop", "wili_carry_idle_loop", "wili_carry_walk_pre", "wili_carry_walk_pst")
    for base in neutral:
        for suffix in ("", *run.HAT_SUFFIXES):
            clip = read(base + suffix)
            ref = read(base + suffix, 8)
            for fr, target in zip(clip["frames"], ref["frames"], strict=True):
                dx, db = ((_span(target, names, s) - _span(fr, names, s)) / 2 for s in ("leg", "foot"))
                if max(abs(dx), abs(db)) < .0001:
                    continue
                _fit_pair(_planted(fr, names), [(-dx, -db), (dx, db)], 1.)
            store(clip)

    # Native actions start a fraction to the left of the locomotion rig.
    # Match that planted pose separately, then ease out as the soles roll.
    src = _planted(read("atk_pre")["frames"][0], names)
    dst = _planted(read("idle_loop")["frames"][0], names)
    offsets = [(h[4] - m[4], a[4] - b[4]) for (m, b, _), (h, a, _) in zip(src, dst)]
    exclude = set(run.BASE_IDLE_CLIPS + run.BASE_WALK_CLIPS + run.BASE_RUN_CLIPS) | wili_guard.EDGES.keys()
    for name, facing in lookup:
        if facing != 2 or run._split_hat_variant(name)[0] in exclude:
            continue
        clip = read(name)
        frames = clip["frames"]
        poses = [_planted(fr, names) for fr in frames]
        if name == wili_guard.DRAW:
            # Retain the full guard at the other end of the blade draw.
            _, guard = wili_guard._weights(frames, names, name)
            weights = [1. - t for t in guard]
        else:
            weights = _influence(poses, (src, dst, 0.))
        if not any(weights):
            continue
        for limbs, t in zip(poses, weights):
            if t:
                _fit_pair(limbs, offsets, t)
        store(clip)


def fit_front_toes(bank, lookup, names):
    """Straighten the front toe at rest without touching the shared side art.

    The planted drawing flares towards the outside below the ankle.
    Shear only the toe axis, keeping the ankle, sole height and width.
    Fade on departure from rest, before a roll or turn.
    """
    idle = run._decode_clip_record(bank, lookup["idle_loop", 8][0])
    rest = _limbs(idle["frames"][0], names)
    if abs(rest[0][1][2]) > .001:
        return
    for (name, facing), (start, stop) in lookup.items():
        # Hit reactions also use the planted frontal artwork.
        if facing != 8 and not (facing == 248 and name in ("hit", "lighthit")):
            continue
        base = run._split_hat_variant(name)[0]
        if base in run.BASE_RUN_CLIPS or base in wili_guard.EDGES:
            continue
        clip = run._decode_clip_record(bank, start)
        changed = False
        for i, fr in enumerate(clip["frames"]):
            limbs = _limbs(fr, names)
            if not limbs:
                continue
            if base in ("wili_carry_walk_pre", "wili_carry_walk_pst"):
                weight = 1. - _step(base, i, len(clip["frames"]))[1]
            else:
                weight = _contact(limbs, (rest, rest, 0.))
            if not weight:
                continue
            # The inside edge still needs daylight between the soles.
            span = 15 * sum(abs(b[0]) for _, b, _ in limbs)
            shear = min(.135 * weight, max(0., _clearance(limbs) - 1.5) / span)
            for _, b, _ in limbs:
                b[2] += b[0] * shear
            changed |= shear > 0.
        if changed:
            payload = run._encode_clip_record(clip)
            if len(payload) != stop - start:
                raise ValueError("Front stance changed clip structure")
            bank[start:stop] = payload


def _span(frame, names, symbol):
    a, b = _pair(frame, names, symbol)
    return b["matrix"][4] - a["matrix"][4]


def fit_guard_spacing(bank, lookup, names, body):
    """Match the wider rear hip span without moving either braced boot."""
    def rest(facing):
        start = lookup[wili_guard.IDLE, facing][0]
        return run._decode_clip_record(bank, start)["frames"][0]

    front = rest(8)
    inset = (_span(rest(2), names, "leg") - _span(front, names, "leg")) / 2
    if abs(inset) < .0001:
        return
    target = wili_guard.guard_target(front, names, body)
    for side, (hip, _, _) in zip((-1, 1), target, strict=True):
        hip[0] += side * inset
    for (name, facing), (start, stop) in lookup.items():
        base = run._split_hat_variant(name)[0]
        if facing != 8 or base not in wili_guard.GUARD_CLIPS or base in run.BASE_RUN_CLIPS:
            continue
        clip = run._decode_clip_record(bank, start)
        wili_guard.fit_guard(clip, names, base, target)
        if base == wili_guard.IDLE and not body:
            # The smaller rig also breathes across the hips. Follow its
            # rear breathing curve while keeping the front boots fixed.
            rear = run._decode_clip_record(bank, lookup[name, 2][0])
            for a, b in zip(clip["frames"], rear["frames"], strict=True):
                dx = (_span(b, names, "leg") - _span(a, names, "leg")) / 2
                if abs(dx) > .0001:
                    _fit_pair(_limbs(a, names), [(-dx, 0.), (dx, 0.)], 1.)
        payload = run._encode_clip_record(clip)
        if len(payload) != stop - start:
            raise ValueError("Guard changed clip structure")
        bank[start:stop] = payload


def check_view_spacing(read, names, body):
    """Check spacing in the serialized poses, including every hat variant."""
    clips = (wili_guard.IDLE,)
    if body:
        clips = run.BASE_IDLE_CLIPS + run.BASE_WALK_CLIPS + run.BASE_RUN_CLIPS
    for base in clips:
        for suffix in (("", *run.HAT_SUFFIXES) if body else ("",)):
            name = base + suffix
            front, rear = (read(name, f)["frames"] for f in (8, 2))
            for i, (a, b) in enumerate(zip(front, rear, strict=True)):
                for symbol in ("leg", "foot"):
                    if abs(_span(a, names, symbol) - _span(b, names, symbol)) > .001:
                        raise ValueError(f"Inconsistent {symbol} spacing at {name} #{i}")
                if base.endswith("_run_loop"):
                    for frame in (a, b):
                        for shin, boot in zip(_pair(frame, names, "leg"), _pair(frame, names, "foot")):
                            m, f = shin["matrix"], boot["matrix"]
                            if abs(m[4]-f[4]) > .001 or abs(f[1]) + abs(f[2]) > .001:
                                raise ValueError(f"Splayed leg at {name} #{i}")
