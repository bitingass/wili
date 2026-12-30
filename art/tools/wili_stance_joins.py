"""Join front-facing action cels to Wili's fitted neutral and guard poses."""
from __future__ import annotations

import copy
import math

from wili_action_legs import _BENT, bind_shin
from wili_guard import PERSPECTIVE, SPREAD
from wili_run_front import _from_local, _smoothstep
from wili_stance import _pair, _shift_body, refine_stance


def _limbs(frame, names):
    """Track planted front boots across both straight and bent leg drawings.

    Hit reactions and many generic actions share a facing mask. Test the
    artwork and ankle pivots as well as the animation name.
    """
    feet = _pair(frame, names, 'foot')
    if len(feet) != 2 or any(f['frame'] != 20 for f in feet):
        return None
    legs = _pair(frame, names, 'leg')
    if len(legs) != 2 or any(lg['frame'] not in (21, 26, 27) for lg in legs):
        return None

    # In a crouch the hips can cross while both boots stay planted.
    def ankle_x(part):
        return _from_local(part["matrix"], *_BENT.get(part["frame"], (0., 39.5)))[0]

    legs.sort(key=ankle_x)
    limbs = []
    for leg, foot in zip(legs, feet):
        m, b = leg['matrix'], foot['matrix']
        pivot = _BENT.get(leg['frame'], (0., 39.5))
        if b[3] <= 0 or math.dist(_from_local(m, *pivot), b[4:6]) > .05:
            return None
        limbs.append((m, b, pivot))
    return limbs


def _boots(frame, names):
    limbs = _limbs(frame, names)
    if not limbs:
        raise ValueError("Expected a pair of planted front boots")
    return [b for _, b, _ in limbs]


def check_front_idle(clip, names):
    """Check the selected preview dimensions on every breathing and hat cel."""
    guard = clip["name"].startswith("wili_scimitar_")
    spacing = SPREAD if guard else 21.4704
    taper = PERSPECTIVE if guard else 0.
    for i, frame in enumerate(clip["frames"]):
        left, right = _boots(frame, names)
        if (abs(right[4] - left[4] - spacing) > .0001 or
                abs(math.hypot(*left[:2]) - .936 * (1 - taper)) > .0001 or
                abs(math.hypot(*right[:2]) - .936 * (1 + taper)) > .0001):
            raise ValueError(f"Incorrect front stance in {clip['name']} #{i}")


def check_joins(read, names, body):
    """Compare position, roll and scale at action boundaries to the correct idle."""
    def check(idle, actions):
        target = _boots(read(idle)["frames"][0], names)
        for name, index in actions:
            facing = 248 if name in ("hit", "lighthit") else 8
            actual = _boots(read(name, facing)["frames"][index], names)
            if any(math.dist(a[:6], b[:6]) > .002 for a, b in zip(actual, target)):
                raise ValueError(f"Boot discontinuity between {name} #{index} and {idle}")

    guard = [("wili_scimitar_guard_atk_pre", 0), ("wili_scimitar_guard_atk", -1),
             ("wili_scimitar_spin_atk", -1)]
    if body:
        check("idle_loop", [
            ("atk_pre", 0), ("atk", -1), ("wili_carry_atk", -1), ("punch", 0),
            ("punch", -1), ("hit", -1), ("lighthit", -1), ("pickup", 0),
            ("pickup_pst", -1), ("wili_scimitar_item_out", 0),
        ])
        guard.extend([("wili_scimitar_item_out", -1), ("wili_scimitar_hold_pickup", 0),
                      ("wili_scimitar_hold_pickup_pst", -1), ("wili_scimitar_pickup_pst", -1)])
    check("wili_scimitar_idle_loop", guard)


def _torso_y(frame, names):
    return next(e['matrix'][5] for e in frame['elements'] if names[e['symbol']] == 'torso')


def rest_changes(read, names, body):
    """Measure the actual action-to-idle registration separately in each bank.

    The native attack setup and guard setup start in their respective rest
    poses. Their ankles are offset slightly from the locomotion rig. The
    fallback bank has its own scale and only contains a guard idle.
    """
    changes = {}
    for guard in (False, True):
        setup = 'wili_scimitar_guard_atk_pre' if guard else 'wili_scimitar_atk_pre'
        orig = read(setup)['frames'][0]
        if body:
            target = read('wili_scimitar_idle_loop' if guard else 'idle_loop')['frames'][0]
        else:
            target = copy.deepcopy(orig)
            refine_stance({"frames": [target]}, names, "idle_loop")
        src, dst = _limbs(orig, names), _limbs(target, names)
        if src is None or dst is None:
            raise ValueError(f"Missing planted feet in {setup}")
        if abs(src[0][1][4] - dst[0][1][4]) < .01:
            continue  # Already installed.
        changes[guard] = src, dst, _torso_y(orig, names) - _torso_y(target, names)
    return changes


def _contact(limbs, change):
    # A flat pair of planted feet is a better marker than the arms or the
    # head, which can still be in motion when the feet are already at rest.
    if not limbs:
        return 0.
    distance = max(max(math.dist(b[4:6], old[4:6]), 8 * abs(b[1]), 32 * abs(b[0] - old[0]))
                   for (_, b, _), (_, old, _) in zip(limbs, change[0]))
    # A small sway is still planted. Shared actions may meet on different
    # samples of that sway, so use a continuous falloff at both boundaries.
    return _smoothstep((3.5 - distance) / 2.5)


def _clearance(limbs):
    # Project the alpha bounds of foot:20 along world X. The heel is
    # asymmetric and the toe can roll inward during a recoil or turn.
    def inner(m, sign):
        x = max(sign * m[0] * u for u in (-13.26, 8.58))
        y = max(sign * m[2] * v for v in (-5.74, 15.))
        return sign * m[4] + x + y

    return -inner(limbs[1][1], -1) - inner(limbs[0][1], 1)


def _influence(poses, change):
    """Ease off before crossed feet, airborne cels or a change of facing."""
    src, dst, _ = change
    inset = sum(abs(a[1][4] - b[1][4]) for a, b in zip(src, dst))
    contact = [_contact(limbs, change) for limbs in poses]
    # Only adjust the entry and recovery. A mid-action pose can briefly
    # resemble an idle during a jump or spin without being a transition.
    weights = [0.] * len(poses)
    for edge, direction in ((0, 1), (len(poses) - 1, -1)):
        if not contact[edge]:
            continue
        value, step = 0., 0
        for i in range(edge, len(poses) if direction == 1 else -1, direction):
            if not poses[i]:
                break
            a = contact[i]
            if a >= value * _smoothstep(1 - step / 5):
                value, step = a, 0
            weight = value * _smoothstep(1 - step / 5)
            if not weight:
                break
            weights[i] = max(weights[i], weight)
            step += 1
    weights[0], weights[-1] = contact[0], contact[-1]
    # A neighboring gesture may already bring the boots together. Limit
    # both the amount of extra travel and its change between consecutive cels.
    for i, limbs in enumerate(poses):
        if weights[i]:
            room = max(0., _clearance(limbs) - 1.5) if limbs else 0.
            # Avoid moving the toe of a rolled or airborne boot during
            # anticipation. Its original contact is part of the gesture.
            roll = max(abs(b[1]) for _, b, _ in limbs)
            travel = max(math.dist(b[4:6], ref[4:6])
                         for (_, b, _), (_, ref, _) in zip(limbs, src))
            weights[i] = min(weights[i], room / inset, _smoothstep((.5 - roll) / .35),
                             _smoothstep((15 - travel) / 10))
    # Lock the endpoint and its neighbor if both are planted.
    locked = {0, len(poses) - 1}
    if len(poses) > 1:
        if contact[0] == contact[1] == 1.:
            locked.add(1)
        if contact[-1] == contact[-2] == 1.:
            locked.add(len(poses) - 2)
    for order in (range(len(poses)), reversed(range(len(poses)))):
        limit = 1.
        for i in order:
            if i not in locked:
                weights[i] = min(weights[i], limit)
            limit = weights[i] + 1 / 3
    return weights


def _hip_weights(poses, weights):
    """A rolling toe can stop sliding immediately. Ease the torso separately.

    Spread a change in height over up to three intervals at either end,
    stopping at the first pose that uses a different set of leg pivots.
    """
    heights = weights.copy()
    for edge, step in ((0, 1), (len(poses) - 1, -1)):
        span = min(3, len(poses) - 1)
        for k in range(1, span):
            if not poses[edge + step * k]:
                span = k
                break
        for k in range(1, span):
            i = edge + step * k
            heights[i] = max(heights[i], weights[edge] * (1 - k / span))
    return heights


def join_actions(clip, names, changes):
    if not changes or not clip['facing'] & 8:
        return
    frames = clip['frames']
    poses = [_limbs(f, names) for f in frames]
    name = clip['name']
    if name == 'wili_scimitar_item_out' and len(changes) == 2:
        # Drawing the weapon is one continuous slide from neutral to guard.
        # Blend by foot spread so this move never reverts to the wider rig.
        def spread(limbs):
            return limbs[1][1][4] - limbs[0][1][4]

        narrow, wide = (spread(changes[g][0]) for g in (False, True))
        guard = [min(1., max(0., (spread(pair) - narrow) / (wide - narrow))) for pair in poses]
        weights = {False: [1 - t for t in guard], True: guard}
        heights = weights
    else:
        # The original attack and the reach to pick up a blade start in
        # neutral. Held pickups and the combo recover to the lower guard.
        guard = name in {'wili_scimitar_guard_atk_pre', 'wili_scimitar_guard_atk',
                         'wili_scimitar_spin_atk', 'wili_scimitar_hold_pickup',
                         'wili_scimitar_hold_pickup_pst', 'wili_scimitar_pickup_pst'}
        if guard not in changes:
            return
        weights = {guard: _influence(poses, changes[guard])}
        heights = {guard: _hip_weights(poses, weights[guard])}

    for i, (frame, limbs) in enumerate(zip(frames, poses)):
        if not limbs:
            continue
        for guard, influence in weights.items():
            src, dst, lift = changes[guard]
            t = influence[i]
            height = heights[guard][i]
            if height == 0:
                continue
            # A bent pose may already have both hips hidden at the same
            # point. Only narrow the available span, never cross the hips.
            hips = limbs[1][0][4] - limbs[0][0][4]
            original = src[1][0][4] - src[0][0][4]
            hip_weight = min(1., max(0., hips / original))
            for (m, b, pivot), (m0, b0, _), (m1, b1, _) in zip(limbs, src, dst):
                # Apply the difference to the authored pose. Keep its roll,
                # contact height, depth and residual movement under the hem.
                for j in (4, 5):
                    b[j] += t * (b1[j] - b0[j])
                m[4] += t * (m1[4] - m0[4]) * hip_weight
                m[5] += height * (m1[5] - m0[5])
                k = 1 + t * (math.hypot(*b1[:2]) / math.hypot(*b0[:2]) - 1)
                b[0] *= k
                b[1] *= k
                ux, uy = pivot
                width = math.hypot(m[0]*uy - m[2]*ux, m[1]*uy - m[3]*ux) / math.hypot(ux, uy)
                width += t * (math.hypot(*m1[:2]) - math.hypot(*m0[:2]))
                bind_shin(m, m[4:6], b[4:6], pivot, width)
            _shift_body(frame, names, lift * height)
