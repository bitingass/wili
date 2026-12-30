"""Join Wili's side-view stance and walk to the running boots."""
from __future__ import annotations

import copy
import math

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
