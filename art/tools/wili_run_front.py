"""Front-view (facing=8) assassin sprint redesign for Wili (Don't Starve Together).

Pure Python 3.12 stdlib module (zero numpy/PIL dependencies).
Rebuilds perspective, foreshortening, grounded stride mechanics, forward-leaning
assassin crouch posture, contra-lateral arm/weapon kinematics, draw order, and
idle/pre/loop/pst continuity across all front-facing (facing=8) Wili run clips:
  - wili_scimitar_run_{pre,loop,pst}
  - wili_carry_run_{pre,loop,pst} (both ARM_normal unarmed and ARM_carry item-carry)
  - wili_weapon_run_{pre,loop,pst} (both ARM_carry weapon and ARM_normal fallback)

Preserves all hat-variant offsets rigidly relative to headbase and guarantees
zero determinant sign flips and properly sorted, normalized draw order.
"""
from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Clip classification & symbol groups
# ---------------------------------------------------------------------------

HAT_SUFFIXES = ("_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf")

HEAD_SYMS = {
    "headbase",
    "headbase_hat",
    "face",
    "cheeks",
    "swap_face",
    "beard",
    "beard_skin",
    "hair",
    "hair_hat",
    "hairfront",
    "hairpigtails",
    "swap_hat",
    "swap_hat_helmet",
    "swap_hat_top",
}

TORSO_SYMS = {
    "torso",
    "torso_skin",
    "torso_pelvis",
    "swap_body",
    "swap_body_tall",
    "swap_backpack",
    "swap_shoulder",
    "swap_arm",
    "skirt",
    "tail",
}

# Canonical local bone spans measured from anim/wili.zip & idle_loop
LEG_ANKLE_LOCAL_Y = 30.0
LEG_ANKLE_VIS_LOCAL = (-2.0, 38.0)   # Visual ankle center near bottom of leg:0 shin
FOOT_CUFF_LOCAL = (-1.7, 6.8)        # Visual top-cuff center of foreshortened straight-forward foot:0
ARM_FREE_UPPER_LEN = 31.88
ARM_FREE_LOWER_LEN = 29.41
ARM_CARRY_UPPER_LEN = 36.26
ARM_CARRY_LOWER_LEN = 42.01

# Canonical idle_loop[0] / wili_scimitar_idle_loop[0] fallbacks if idle_ref_frame is omitted
# Leg tuple: (hx, hy, ax, ay, lsx, fsx, fsy, pitch, fwx, fwy, f_dx, f_dy)
FALLBACK_IDLE_SCIMITAR = {
    "torso": (0.77, -39.4, 1.100, 1.093, 0.0),
    "head": (-1.30, -121.6, 1.000, 1.000, 0.0),
    "leg0": (7.4, -34.0, 21.7, -12.0, 1.099, 1.100, 1.100, 0.0, 1.0, 1.0, 0.0, 0.0),
    "leg1": (-6.1, -34.0, -20.4, -12.0, 1.099, 1.100, 1.100, 0.0, 1.0, 1.0, 0.0, 0.0),
    "free_R": (17.3, -100.7, 36.8, -72.4, 40.1, -44.7, 0.999, 0.996, 0.995, -38.8, False),
    "scim_L": (-15.7, -101.9, -49.3, -91.3, -6.0, -115.6, 1.144, 1.143, 1.093, -73.3, 32.5, 0.949),
}

FALLBACK_IDLE_CARRY = {
    "torso": (0.77, -50.4, 1.100, 1.100, 0.0),
    "head": (-1.30, -133.1, 1.000, 1.000, 0.0),
    "leg0": (7.4, -45.0, 7.4, -12.0, 1.100, 1.100, 1.100, 0.0, 1.0, 1.0, 0.0, 0.0),
    "leg1": (-6.1, -45.0, -6.1, -12.0, 1.100, 1.100, 1.100, 0.0, 1.0, 1.0, 0.0, 0.0),
    "free_L": (-21.9, -123.0, -35.8, -90.9, -43.3, -59.6, 1.098, 1.095, 1.094, -1.8, False),
    "free_R": (22.1, -123.0, 36.0, -90.9, 43.6, -59.6, 1.098, 1.095, 1.094, 1.8, False),
    "item_R": (23.9, -118.3, 59.0, -99.8, 84.3, -112.0, 1.095, 1.093, 1.093, -104.4, 1.4, 0.949),
}


# ---------------------------------------------------------------------------
# 2D affine matrix helpers (pure stdlib)
# ---------------------------------------------------------------------------

def _strip_hat_suffix(name: str) -> str:
    for suf in HAT_SUFFIXES:
        if name.endswith(suf):
            return name[: -len(suf)]
    return name


def _classify_clip(name: str) -> tuple[str, str] | None:
    base = _strip_hat_suffix(name)
    for kind in ("wili_scimitar", "wili_carry", "wili_weapon"):
        for sub in ("run_pre", "run_loop", "run_pst"):
            if base == f"{kind}_{sub}":
                return kind, sub
    return None


def _is_head_sym(sym: str) -> bool:
    return sym in HEAD_SYMS or sym.startswith(("swap_hat_", "swap_face_", "beard_", "hair_"))


def _is_torso_sym(sym: str) -> bool:
    return sym in TORSO_SYMS or sym.startswith("swap_body_")


def _det2(m: list[float]) -> float:
    return m[0] * m[3] - m[1] * m[2]


def _mat_mul(m1: list[float], m2: list[float]) -> list[float]:
    a1, b1, c1, d1, tx1, ty1 = m1[:6]
    a2, b2, c2, d2, tx2, ty2 = m2[:6]
    return [
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * tx2 + c1 * ty2 + tx1,
        b1 * tx2 + d1 * ty2 + ty1,
    ]


def _mat_inv(m: list[float]) -> list[float] | None:
    a, b, c, d, tx, ty = m[:6]
    det = a * d - b * c
    if abs(det) < 1e-10:
        return None
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    itx = -(ia * tx + ic * ty)
    ity = -(ib * tx + id_ * ty)
    return [ia, ib, ic, id_, itx, ity]


def _apply_delta(elem: dict, delta: list[float]) -> None:
    z = elem["matrix"][6]
    res = _mat_mul(delta, elem["matrix"])
    elem["matrix"] = [res[0], res[1], res[2], res[3], res[4], res[5], z]


def _make_trs(tx: float, ty: float, sx: float, sy: float, ay_deg: float, det_sign: float = 1.0) -> list[float]:
    """Build 2D affine [a, b, c, d, tx, ty] with +Y rotated by ay_deg and guaranteed det sign."""
    rad = math.radians(ay_deg)
    uy_x, uy_y = -math.sin(rad), math.cos(rad)
    if det_sign >= 0.0:
        ux_x, ux_y = uy_y, -uy_x
    else:
        ux_x, ux_y = -uy_y, uy_x
    return [sx * ux_x, sx * ux_y, sy * uy_x, sy * uy_y, tx, ty]


def _make_front_foot_matrix(
    tx: float,
    ty: float,
    sx: float,
    sy: float,
    pitch_deg: float,
    wx: float,
    wy: float,
    det_sign: float,
) -> list[float]:
    """Build world-foreshortened straight-forward boot matrix with guaranteed det sign.

    Applies local scale (sx, sy), forward-down toe rotation (-pitch_deg for left foot),
    world-space foreshortening (wx widens sole horizontally, wy compresses vertical drop
    so the boot reads sturdy & straight-forward rather than a dangling ballet pointe),
    and exact horizontal mirror across X for right foot (det_sign < 0).
    Reduces identically to _make_trs when wx == 1.0 and wy == 1.0.
    """
    rad = math.radians(-pitch_deg)
    cs, sn = math.cos(rad), math.sin(rad)
    a = wx * (sx * cs)
    b = wy * (sx * sn)
    c = wx * (-sy * sn)
    d = wy * (sy * cs)
    if det_sign < 0.0:
        a, c = -a, -c
    return [a, b, c, d, tx, ty]


def _make_bone_matrix(
    start: tuple[float, float],
    end: tuple[float, float],
    sx: float,
    ref_len: float,
    det_sign: float,
    min_sy: float = 0.42,
    max_sy: float = 1.25,
) -> list[float]:
    """Align bone +Y axis from start to end with exact length ratio and preserved det sign."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-5:
        uy_x, uy_y = 0.0, 1.0
        sy = min_sy
    else:
        uy_x, uy_y = dx / dist, dy / dist
        sy = max(min_sy, min(max_sy, dist / ref_len))
    if det_sign >= 0.0:
        ux_x, ux_y = uy_y, -uy_x
    else:
        ux_x, ux_y = -uy_y, uy_x
    return [sx * ux_x, sx * ux_y, sy * uy_x, sy * uy_y, start[0], start[1]]


def _from_local(m: list[float], lx: float, ly: float) -> tuple[float, float]:
    return m[4] + m[0] * lx + m[2] * ly, m[5] + m[1] * lx + m[3] * ly


def _to_local(m: list[float], wx: float, wy: float) -> tuple[float, float]:
    inv = _mat_inv(m)
    if inv is None:
        return 0.0, 0.0
    return inv[4] + inv[0] * wx + inv[2] * wy, inv[5] + inv[1] * wx + inv[3] * wy


def _rot_pt(deg: float, x: float, y: float) -> tuple[float, float]:
    r = math.radians(deg)
    cs, sn = math.cos(r), math.sin(r)
    return cs * x - sn * y, sn * x + cs * y


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_angle(a: float, b: float, t: float) -> float:
    diff = (b - a + 180.0) % 360.0 - 180.0
    return a + diff * t


def _smoothstep(t: float) -> float:
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * (3.0 - 2.0 * t)


def _catmull_periodic(samples: list[tuple[float, float]], x: float, period: float) -> float:
    """Smooth C1 periodic Catmull-Rom interpolation over sorted (t, val) control points."""
    x = x % period
    n = len(samples)
    # Find segment i such that samples[i][0] <= x < samples[i+1][0]
    idx = n - 1
    for i in range(n):
        t0 = samples[i][0]
        t1 = samples[(i + 1) % n][0]
        if i < n - 1:
            if t0 <= x < t1:
                idx = i
                break
        else:
            if x >= t0 or x < samples[0][0]:
                idx = i
                break

    def _pt(k: int) -> tuple[float, float]:
        wrap = k // n
        t, v = samples[k % n]
        return t + wrap * period, v

    t_m1, v_m1 = _pt(idx - 1)
    t_0, v_0 = _pt(idx)
    t_1, v_1 = _pt(idx + 1)
    t_2, v_2 = _pt(idx + 2)
    xx = x + period if x < t_0 else x
    dt = max(1e-6, t_1 - t_0)
    u = (xx - t_0) / dt

    # Non-uniform finite-difference tangents (C1 continuous)
    m0 = (v_1 - v_m1) / max(1e-6, t_1 - t_m1) * dt
    m1 = (v_2 - v_0) / max(1e-6, t_2 - t_0) * dt
    u2 = u * u
    u3 = u2 * u
    return (
        (2.0 * u3 - 3.0 * u2 + 1.0) * v_0
        + (u3 - 2.0 * u2 + u) * m0
        + (-2.0 * u3 + 3.0 * u2) * v_1
        + (u3 - u2) * m1
    )


# ---------------------------------------------------------------------------
# Parametric 2.5D Front-View (facing=8) Assassin Sprint Curves
# ---------------------------------------------------------------------------
# Stride cadence (20 frames, synced with side view f=5 & footstep timing):
#   f00: L0 push-off launch / L1 knee driving forward
#   f03: FLIGHT APEX #1 (L1 high knee drive forward, L0 tucked behind cloak)
#   f06: FOOT STRIKE #1 (L1 plants firmly on ground plane in front)
#   f07-f08: ABSORPTION LOW #1 (L1 bears weight grounded; L0 swings under)
#   f09: TOE-OFF #1 (L1 pushes off behind body)
#   f10..f19: Exact left-right mirror of f00..f09!

# Single-leg periodic curve over u in [0, 20), defined for viewer-LEFT leg (side = -1).
# Viewer-RIGHT leg (side = +1) mirrors X and shifts phase by +10 frames.
# Sleek, parallel vertical sprint rails (| |, ankle_x <= hip_x, ZERO A-frame leg splay!) paired with
# world-foreshortened straight-forward assassin boots (pitch ~49-52 deg, wy ~0.64-0.71, wx ~1.04-1.20)
# anchored directly at the shin cuff so toes point dead straight toward the camera with sturdy grounded
# soles on +14.1 (ZERO duck-footed outward splay, ZERO dangling ballet pointe!).
# Columns: (u, hip_x_mag, ankle_x_mag, ankle_y, leg_sx, foot_sx, foot_sy, foot_pitch_deg, foot_wx, foot_wy, depth_z)
_LEG_KEYS = [
    # u,   hip_x, ank_x,  ank_y, leg_sx, ft_sx, ft_sy, pitch, ft_wx, ft_wy, depth_z
    (0.0,   7.8,   7.5,  -17.6,  1.10,   0.74,  0.88,  52.0,  1.12,  0.69,  +0.78),  # launch / knee punching forward
    (1.5,   7.9,   7.6,  -18.8,  1.14,   0.76,  0.90,  52.0,  1.13,  0.70,  +0.94),  # climbing to flight apex
    (3.0,   8.0,   7.7,  -19.4,  1.16,   0.78,  0.92,  52.0,  1.14,  0.70,  +1.00),  # FLIGHT APEX high knee (~11px airborne!)
    (4.5,   8.0,   7.7,  -13.6,  1.14,   0.78,  0.91,  51.5,  1.16,  0.68,  +1.00),  # reaching straight down-forward
    (6.0,   7.9,   7.6,   -7.0,  1.11,   0.78,  0.90,  51.5,  1.19,  0.65,  +0.95),  # FOOT STRIKE straight & dead-on +14.1!
    (7.3,   7.8,   7.5,   -6.9,  1.08,   0.79,  0.90,  51.5,  1.20,  0.65,  +0.60),  # MID-STANCE absorption low (flat planted!)
    (8.4,   7.7,   7.4,   -9.3,  1.03,   0.76,  0.88,  52.0,  1.16,  0.67,  +0.15),  # late stance rolling under
    (9.5,   7.5,   7.2,  -12.3,  0.96,   0.72,  0.84,  52.5,  1.11,  0.68,  -0.38),  # TOE-OFF smooth lift (keeps f19->f00 <=3.0px!)
    (10.8,  7.4,   7.1,  -15.8,  0.89,   0.67,  0.79,  52.5,  1.06,  0.70,  -0.80),  # trailing kick lifting straight behind
    (12.8,  7.3,   7.0,  -21.8,  0.81,   0.62,  0.74,  53.0,  1.02,  0.71,  -1.00),  # FLIGHT APEX back-kick tucked behind cloak!
    (14.8,  7.4,   7.1,  -21.0,  0.85,   0.64,  0.77,  52.5,  1.04,  0.71,  -0.70),  # swinging back forward under
    (16.2,  7.5,   7.2,  -19.2,  0.91,   0.68,  0.80,  52.5,  1.07,  0.70,  -0.28),  # passing cleanly behind planted leg
    (17.6,  7.6,   7.3,  -18.0,  0.98,   0.71,  0.84,  52.0,  1.09,  0.70,  +0.18),  # transitioning forward
    (18.9,  7.7,   7.4,  -17.5,  1.05,   0.73,  0.87,  52.0,  1.11,  0.69,  +0.54),  # driving forward into launch
]

# Half-period (10 frames) vertical torso & head crouch bounce curves:
# Agile 11.4px athletic spring (T.ty -42.0..-53.4) with smooth launch slope (max 1-frame step <= 2.9px!)
# so f19->f00 wrap stays <= 3.3px across ALL bones while keeping dynamic crouch-to-flight rhythm.
_BOUNCE_TORSO_TY = [
    (0.0, -47.6),
    (1.3, -50.8),
    (2.9, -53.4),  # flight apex (crisp airborne spring!)
    (4.6, -49.2),
    (6.0, -44.2),  # foot strike
    (7.3, -42.0),  # absorption low
    (8.7, -44.2),  # coiled toe-off launch (smooth slope into f00!)
]

_BOUNCE_TORSO_SY = [
    (0.0, 0.878),
    (1.5, 0.895),
    (2.9, 0.906),  # slight extension at apex
    (4.6, 0.888),
    (6.0, 0.862),
    (7.3, 0.842),  # deepest forward crouch compression on landing
    (8.7, 0.858),
]

_BOUNCE_TORSO_SX = [
    (0.0, 1.148),
    (2.9, 1.132),  # sleek in flight
    (6.0, 1.164),
    (7.3, 1.182),  # athletic shoulder/cloak flare on impact
    (8.7, 1.164),
]

# Head follows torso with ~0.4-frame inertia lag & stays tucked low into collar (max step <= 3.0px!)
_BOUNCE_HEAD_TY = [
    (0.0, -111.6),
    (1.5, -115.4),
    (3.2, -118.2),  # flight apex (well below upright idle -133.1)
    (4.9, -113.8),
    (6.3, -108.4),
    (7.7, -105.6),  # predatory chin-tuck low on absorption
    (9.0, -108.6),  # smooth climb into f00 (-3.0px exact wrap step!)
]

_BOUNCE_HEAD_SCALE = [
    (0.0, 1.036),
    (2.9, 1.028),
    (6.2, 1.042),
    (7.6, 1.048),  # subtly closer to camera as head dips forward on impact
    (9.0, 1.041),
]

# Full-cycle (20 frames) lateral weight shift & torso banking (into planted foot):
# L1 (viewer-LEFT, x<0) plants at f06-f08 -> shift left (-), bank left (-)
# L0 (viewer-RIGHT, x>0) plants at f16-f18 -> shift right (+), bank right (+)
_LATERAL_SHIFT_TX = [
    (0.0, +0.8),
    (2.5, -0.5),
    (5.5, -2.0),
    (7.3, -2.5),  # weight over planted left leg
    (9.2, -1.5),
    (10.0, -0.8),
    (12.5, +0.5),
    (15.5, +2.0),
    (17.3, +2.5),  # weight over planted right leg
    (19.2, +1.5),
]

_TORSO_BANK_AY = [
    (0.0, +1.0),
    (2.8, -0.9),
    (5.8, -2.4),
    (7.5, -2.9),  # subtle predatory lean over planted left leg
    (9.2, -1.7),
    (10.0, -1.0),
    (12.8, +0.9),
    (15.8, +2.4),
    (17.5, +2.9),  # mirror over planted right leg
    (19.2, +1.7),
]

# Free arm swing curve (for viewer-RIGHT arm, side=+1; viewer-LEFT mirrors X and shifts +10f).
# Contra-lateral: when L1 (viewer-LEFT leg) drives forward (f01-f07), viewer-RIGHT arm drives FORWARD!
# Forward drive: elbow tucked tightly beside ribs (el_x ~ 25.5, NO lateral elbow poke!), forearm sweeps
# forward-outward framing the dark cloak (fist center x ~ +-33..36, y ~ -58..-64, 100% separated from
# scimitar fist & zero dark-on-dark chest lump!).
# Backswing: foreshortened HIGHER & receding behind hip/cloak (wr_y ~ -14, scale 0.76x, NOT hanging by thigh!).
# Columns: (u, sh_dx, sh_dy, el_dx, el_dy, wr_dx, wr_dy, u_sx, l_sx, h_scale, h_ang_offset, z_front_score)
_FREE_ARM_KEYS = [
    # u,   sh_x, sh_y,  el_x,  el_y,  wr_x,  wr_y,  u_sx, l_sx, h_sc, h_off, z_front
    (0.0,  18.0, -45.5, 27.0, -18.5, 31.5,  -5.0,  0.96, 0.96, 0.95,  -10.0, +0.10),  # passing hip forward
    (1.3,  17.8, -45.0, 25.8, -15.0, 34.5,  -7.8,  1.02, 1.03, 1.03,  -14.0, +0.55),  # sweeping forward-outward along arc
    (2.6,  17.6, -44.5, 24.8, -12.5, 34.0, -15.0,  1.08, 1.09, 1.10,  -16.0, +0.88),  # driving forward framing cloak
    (4.2,  17.4, -44.2, 24.5, -11.5, 32.8, -20.5,  1.12, 1.14, 1.16,  -18.0, +1.00),  # PEAK FORWARD DRIVE (crisp outside cloak!)
    (6.0,  17.6, -44.5, 24.8, -12.2, 33.2, -18.8,  1.11, 1.12, 1.14,  -16.0, +0.95),  # holding drive at strike
    (7.6,  18.0, -45.0, 25.8, -14.8, 34.5, -10.0,  1.04, 1.04, 1.05,  -12.0, +0.52),  # releasing back along outward arc
    (8.9,  18.2, -45.5, 27.0, -18.0, 32.2,  -5.4,  0.97, 0.96, 0.96,  -10.0, +0.10),  # passing hip cleanly
    (10.0, 18.4, -46.0, 27.5, -20.5, 32.5,  -5.6,  0.91, 0.89, 0.89,   -8.0, -0.35),  # crossing behind torso (smooth wrap!)
    (11.6, 18.6, -46.5, 27.0, -24.2, 33.0, -10.2,  0.84, 0.81, 0.81,   -6.0, -0.82),  # driving back-up behind cloak
    (14.0, 18.8, -46.8, 26.2, -26.5, 32.8, -13.5,  0.79, 0.76, 0.75,   -5.0, -1.00),  # PEAK BACKSWING (high, small, foreshortened!)
    (16.5, 18.6, -46.5, 26.8, -24.8, 32.8, -11.0,  0.83, 0.80, 0.79,   -6.0, -0.85),  # trailing behind hip
    (18.5, 18.3, -46.0, 27.2, -21.5, 32.0,  -7.2,  0.89, 0.87, 0.87,   -8.0, -0.35),  # swinging back forward
]


def _eval_leg_curve(u: float) -> tuple[float, float, float, float, float, float, float, float, float, float]:
    def col(idx: int) -> list[tuple[float, float]]:
        return [(row[0], row[idx]) for row in _LEG_KEYS]

    return (
        _catmull_periodic(col(1), u, 20.0),
        _catmull_periodic(col(2), u, 20.0),
        _catmull_periodic(col(3), u, 20.0),
        _catmull_periodic(col(4), u, 20.0),
        _catmull_periodic(col(5), u, 20.0),
        _catmull_periodic(col(6), u, 20.0),
        _catmull_periodic(col(7), u, 20.0),
        _catmull_periodic(col(8), u, 20.0),
        _catmull_periodic(col(9), u, 20.0),
        _catmull_periodic(col(10), u, 20.0),
    )


def _eval_free_arm_curve(u: float) -> tuple[float, ...]:
    def col(idx: int) -> list[tuple[float, float]]:
        return [(row[0], row[idx]) for row in _FREE_ARM_KEYS]

    return tuple(_catmull_periodic(col(i), u, 20.0) for i in range(1, 12))


def _eval_loop_pose(fi: float, kind: str) -> dict:
    """Evaluate complete target front-view assassin sprint pose at continuous loop frame fi in [0, 20)."""
    p20 = fi % 20.0
    p10 = fi % 10.0

    # Torso & head
    t_tx = 0.77 + _catmull_periodic(_LATERAL_SHIFT_TX, p20, 20.0)
    t_ty = _catmull_periodic(_BOUNCE_TORSO_TY, p10, 10.0)
    t_sx = _catmull_periodic(_BOUNCE_TORSO_SX, p10, 10.0)
    t_sy = _catmull_periodic(_BOUNCE_TORSO_SY, p10, 10.0)
    t_ay = _catmull_periodic(_TORSO_BANK_AY, p20, 20.0)

    # Head counter-stabilized (razor-focused eyes, minimal lateral/roll sway, near-camera boost)
    h_tx = -1.30 + 0.45 * _catmull_periodic(_LATERAL_SHIFT_TX, p20, 20.0)
    h_ty = _catmull_periodic(_BOUNCE_HEAD_TY, p10, 10.0)
    h_sc = _catmull_periodic(_BOUNCE_HEAD_SCALE, p10, 10.0)
    h_sx = h_sc * 1.006
    h_sy = h_sc * 0.988
    h_ay = -0.32 * t_ay  # subtle predator counter-stabilization

    # Legs: L1 = viewer-LEFT (side=-1) at u=p20; L0 = viewer-RIGHT (side=+1) at u=p20+10
    hip_y_base = t_ty + 6.5  # hip pivot sits 6.5px below torso origin in crouch
    l1_hx, l1_ax, l1_ay, l1_lsx, l1_fsx, l1_fsy, l1_pitch, l1_fwx, l1_fwy, l1_z = _eval_leg_curve(p20)
    l0_hx, l0_ax, l0_ay, l0_lsx, l0_fsx, l0_fsy, l0_pitch, l0_fwx, l0_fwy, l0_z = _eval_leg_curve((p20 + 10.0) % 20.0)

    # Keep hip & ankle tracking on strictly parallel vertical sprint rails (| |, zero A-frame flare!)
    hip_shift = 0.50 * (t_tx - 0.77)
    ank_shift = 0.48 * (t_tx - 0.77)
    leg1 = (
        0.77 + hip_shift - l1_hx,
        hip_y_base + (0.6 if l1_z > 0 else -0.8),
        0.77 + ank_shift - l1_ax,
        l1_ay,
        l1_lsx,
        l1_fsx,
        l1_fsy,
        l1_pitch,
        l1_fwx,
        l1_fwy,
        0.0,
        0.0,
        l1_z,
    )
    leg0 = (
        0.77 + hip_shift + l0_hx,
        hip_y_base + (0.6 if l0_z > 0 else -0.8),
        0.77 + ank_shift + l0_ax,
        l0_ay,
        l0_lsx,
        l0_fsx,
        l0_fsy,
        l0_pitch,
        l0_fwx,
        l0_fwy,
        0.0,
        0.0,
        l0_z,
    )

    # Free swinging arms:
    # Viewer-RIGHT arm (side=+1) drives forward at f04 (u=p20)
    # Viewer-LEFT arm (side=-1) drives forward at f14 (u=(p20+10)%20)
    def build_free_arm(u: float, side: float) -> tuple:
        sh_x, sh_y, el_x, el_y, wr_x, wr_y, u_sx, l_sx, h_scale, h_off_r, z_fr = _eval_free_arm_curve(u)
        sh_rx, sh_ry = _rot_pt(t_ay * 0.65, side * sh_x, sh_y)
        el_rx, el_ry = _rot_pt(t_ay * 0.50, side * el_x, el_y)
        wr_rx, wr_ry = _rot_pt(t_ay * 0.35, side * wr_x, wr_y)
        sh = (t_tx + sh_rx, t_ty + sh_ry)
        el = (t_tx + el_rx, t_ty + el_ry)
        wr = (t_tx + wr_rx, t_ty + wr_ry)
        # Align gloved fist wrist-cuff strictly along forearm direction (el -> wr)!
        forearm_ay = math.degrees(math.atan2(-(wr[0] - el[0]), wr[1] - el[1]))
        h_ang = forearm_ay + (h_off_r if side > 0 else -h_off_r)
        return (sh[0], sh[1], el[0], el[1], wr[0], wr[1], u_sx, l_sx, h_scale, h_ang, z_fr > 0.05)

    free_R = build_free_arm(p20, +1.0)
    free_L = build_free_arm((p20 + 10.0) % 20.0, -1.0)

    # Scimitar reverse-guard carry arm (wili_scimitar_run_*, viewer-LEFT, side=-1):
    # Compact, low-slung predator guard clear of mask/eyes, subtle counter-pump inertia.
    phi = 2.0 * math.pi * ((p20 - 14.0) / 20.0)
    drive_L = math.cos(phi)  # +1 when screen-left drives forward (f14), -1 at f04
    lag_y = _catmull_periodic(_BOUNCE_TORSO_TY, (p10 - 0.6) % 10.0, 10.0) - t_ty
    sc_sh_x, sc_sh_y = _rot_pt(t_ay * 0.7, -16.8, -42.5)
    sc_sh = (t_tx + sc_sh_x, t_ty + sc_sh_y)
    sc_el = (
        t_tx - 46.0 - 2.4 * drive_L,
        t_ty - 24.0 + 2.0 * drive_L + 0.30 * lag_y,
    )
    # Gloved fist sits cleanly at collar/crescent height (lower mask V-point clear above fist!)
    sc_wr = (
        t_tx - 12.6 - 2.6 * drive_L,
        t_ty - 41.0 + 1.6 * drive_L + 0.35 * lag_y,
    )
    sc_scale_boost = 1.0 + 0.032 * drive_L
    sc_u_sx = 1.12 * sc_scale_boost
    sc_l_sx = 1.10 * sc_scale_boost
    sc_h_sc = 1.06 * sc_scale_boost
    sc_h_ang = -65.0 + 3.8 * drive_L
    # Diagonal sweep clear of ground (tip stays >18px above +14.1) & clear of legs
    sc_obj_ang = 46.5 + 3.8 * drive_L
    sc_obj_sc = 0.949 * sc_scale_boost
    scim_L = (
        sc_sh[0], sc_sh[1], sc_el[0], sc_el[1], sc_wr[0], sc_wr[1],
        sc_u_sx, sc_l_sx, sc_h_sc, sc_h_ang, sc_obj_ang, sc_obj_sc,
    )

    # Item / Weapon carry arm (wili_carry_run_* & wili_weapon_run_* ARM_carry, viewer-RIGHT, side=+1):
    # Natural downward-outward arm_upper slope (+27..+30 deg below horizontal, matching idle:0!),
    # clean mid-rib elbow V-bend (ZERO 90-deg shelf!), wrist well below ear/temple (world y ~ -108..-121,
    # smooth from idle:0 -112 with ZERO upward hoist!), blade/item cleanly inside cell (x <= +119),
    # clear of right leg & hair locks, and >= +6.5px above +14.1 ground plane even for 138px long weapons!
    drive_R = -drive_L  # +1 at f04, -1 at f14
    it_sh_x, it_sh_y = _rot_pt(t_ay * 0.7, +18.0, -50.0)
    it_sh = (t_tx + it_sh_x, t_ty + it_sh_y)
    if kind == "wili_weapon":
        it_el = (
            t_tx + 51.8 + 1.8 * drive_R,
            t_ty - 33.2 - 1.2 * drive_R + 0.22 * lag_y,
        )
        it_wr = (
            t_tx + 83.2 + 2.2 * drive_R,
            t_ty - 67.2 - 1.6 * drive_R + 0.25 * lag_y,
        )
        it_obj_ang = 17.5 + 2.0 * drive_R
    else:
        # wili_carry ARM_carry (lantern, torch, cane, umbrella, tools):
        # Upright-friendly natural sprint carry (~14-18 deg tilt) matching idle V-bend!
        it_el = (
            t_tx + 52.0 + 1.6 * drive_R,
            t_ty - 33.8 - 1.1 * drive_R + 0.22 * lag_y,
        )
        it_wr = (
            t_tx + 83.5 + 2.0 * drive_R,
            t_ty - 68.0 - 1.4 * drive_R + 0.25 * lag_y,
        )
        it_obj_ang = 15.8 + 1.8 * drive_R

    it_h_ang = -105.8 + it_obj_ang  # natural DST grip alignment matching idle_loop (-104.4 at oa=+1.4)
    it_boost = 1.0 + 0.028 * drive_R
    item_R = (
        it_sh[0], it_sh[1], it_el[0], it_el[1], it_wr[0], it_wr[1],
        1.08 * it_boost, 1.06 * it_boost, 1.08 * it_boost,
        it_h_ang, it_obj_ang, 0.949 * it_boost,
    )

    return {
        "torso": (t_tx, t_ty, t_sx, t_sy, t_ay),
        "head": (h_tx, h_ty, h_sx, h_sy, h_ay),
        "leg0": leg0,
        "leg1": leg1,
        "free_L": free_L,
        "free_R": free_R,
        "scim_L": scim_L,
        "item_R": item_R,
    }


def _extract_idle_pose(idle_frame: dict | None, names: dict[int, str], kind: str) -> dict:
    """Extract canonical pose parameters from idle_ref_frame for exact 0.00px boundary blending."""
    fb = FALLBACK_IDLE_SCIMITAR if kind == "wili_scimitar" else FALLBACK_IDLE_CARRY
    pose = {
        "torso": fb["torso"],
        "head": fb["head"],
        "leg0": (*fb["leg0"], 0.0),
        "leg1": (*fb["leg1"], 0.0),
    }
    for k in ("free_L", "free_R", "scim_L", "item_R"):
        if k in fb:
            pose[k] = fb[k]
    if idle_frame is None:
        return pose

    elems = idle_frame["elements"]

    def sym(e: dict) -> str:
        return names.get(e["symbol"], "").lower()

    def lay(e: dict) -> str:
        return names.get(e["layer"], "").lower()

    def decomp(m: list[float]) -> tuple[float, float, float, float, float]:
        return m[4], m[5], math.hypot(m[0], m[1]), math.hypot(m[2], m[3]), math.degrees(math.atan2(-m[2], m[3]))

    torso = next((e for e in elems if sym(e) == "torso"), None)
    hb = next((e for e in elems if sym(e) == "headbase"), None)
    if torso is not None:
        pose["torso"] = decomp(torso["matrix"])
    if hb is not None:
        pose["head"] = decomp(hb["matrix"])

    legs = [e for e in elems if sym(e) == "leg"]
    feet = [e for e in elems if sym(e) == "foot"]
    # Match leg0 (right, det<0) and leg1 (left, det>0)
    for lg in legs:
        is_right = _det2(lg["matrix"]) < 0.0
        ft = next((f for f in feet if (_det2(f["matrix"]) < 0.0) == is_right), None)
        if ft is None:
            continue
        ltx, lty, lsx, _, _ = decomp(lg["matrix"])
        ax, ay = _from_local(lg["matrix"], 0.0, LEG_ANKLE_LOCAL_Y)
        ftx, fty, fsx, fsy, fay = decomp(ft["matrix"])
        # Pitch sign: for right foot (det<0), pitch = +fay; for left foot (det>0), pitch = -fay
        pitch = fay if is_right else -fay
        det_s = -1.0 if is_right else 1.0
        # Compute residual cuff-anchor offset so t=0 reproduces idle foot matrix to 0.000px
        # while t in (0, 1) keeps foot cuff smoothly glued to shin ankle!
        ank_vis = _from_local(lg["matrix"], LEG_ANKLE_VIS_LOCAL[0], LEG_ANKLE_VIS_LOCAL[1])
        m_zero = _make_front_foot_matrix(0.0, 0.0, fsx, fsy, pitch, 1.0, 1.0, det_s)
        cuff_w = _from_local(m_zero, FOOT_CUFF_LOCAL[0], FOOT_CUFF_LOCAL[1])
        ftx_cuff = ank_vis[0] - cuff_w[0]
        fty_cuff = ank_vis[1] - cuff_w[1]
        key = "leg0" if is_right else "leg1"
        pose[key] = (
            ltx, lty, ax, ay, lsx, fsx, fsy, pitch, 1.0, 1.0,
            ftx - ftx_cuff, fty - fty_cuff, 0.0,
        )

    # Extract arm chains from idle_ref_frame
    if kind == "wili_scimitar":
        au = next((e for e in elems if lay(e) == "arm_upper" and sym(e) == "arm_upper"), None)
        al = next((e for e in elems if lay(e) == "arm_lower" and sym(e) == "arm_lower"), None)
        ha = next((e for e in elems if lay(e) == "hand" and sym(e) == "hand"), None)
        if au and al and ha:
            sx, sy, usx, _, _ = decomp(au["matrix"])
            ex, ey, lsx, _, _ = decomp(al["matrix"])
            wx, wy, hsc, _, hang = decomp(ha["matrix"])
            pose["free_R"] = (sx, sy, ex, ey, wx, wy, usx, lsx, hsc, hang, False)
        cu = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "arm_upper"), None)
        cl = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "arm_lower"), None)
        ch = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "hand"), None)
        sw = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "swap_object"), None)
        if cu and cl and ch and sw:
            sx, sy, usx, _, _ = decomp(cu["matrix"])
            ex, ey, lsx, _, _ = decomp(cl["matrix"])
            wx, wy, hsc, _, hang = decomp(ch["matrix"])
            _, _, osc, _, oang = decomp(sw["matrix"])
            pose["scim_L"] = (sx, sy, ex, ey, wx, wy, usx, lsx, hsc, hang, oang, osc)
    else:
        # wili_carry_idle_loop / idle_loop:
        # left arm on arm_upper/arm_lower/hand, right unarmed on ARM_normal, right carry on ARM_carry
        lu = next((e for e in elems if lay(e) == "arm_upper" and sym(e) == "arm_upper"), None)
        ll = next((e for e in elems if lay(e) == "arm_lower" and sym(e) == "arm_lower"), None)
        lh = next((e for e in elems if lay(e) == "hand" and sym(e) == "hand"), None)
        if lu and ll and lh:
            sx, sy, usx, _, _ = decomp(lu["matrix"])
            ex, ey, lsx, _, _ = decomp(ll["matrix"])
            wx, wy, hsc, _, hang = decomp(lh["matrix"])
            pose["free_L"] = (sx, sy, ex, ey, wx, wy, usx, lsx, hsc, hang, False)
        ru = next((e for e in elems if lay(e) == "arm_normal" and sym(e) == "arm_upper"), None)
        rl = next((e for e in elems if lay(e) == "arm_normal" and sym(e) == "arm_lower"), None)
        rh = next((e for e in elems if lay(e) == "arm_normal" and sym(e) == "hand"), None)
        if ru and rl and rh:
            sx, sy, usx, _, _ = decomp(ru["matrix"])
            ex, ey, lsx, _, _ = decomp(rl["matrix"])
            wx, wy, hsc, _, hang = decomp(rh["matrix"])
            pose["free_R"] = (sx, sy, ex, ey, wx, wy, usx, lsx, hsc, hang, False)
        cu = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "arm_upper"), None)
        cl = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "arm_lower"), None)
        ch = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "hand"), None)
        sw = next((e for e in elems if lay(e) == "arm_carry" and sym(e) == "swap_object"), None)
        if cu and cl and ch and sw:
            sx, sy, usx, _, _ = decomp(cu["matrix"])
            ex, ey, lsx, _, _ = decomp(cl["matrix"])
            wx, wy, hsc, _, hang = decomp(ch["matrix"])
            _, _, osc, _, oang = decomp(sw["matrix"])
            pose["item_R"] = (sx, sy, ex, ey, wx, wy, usx, lsx, hsc, hang, oang, osc)
    return pose


def _blend_poses(pose_a: dict, pose_b: dict, t: float) -> dict:
    """Smoothly blend two canonical poses (t=0 -> pose_a, t=1 -> pose_b)."""
    out = {}
    for k in ("torso", "head"):
        a, b = pose_a[k], pose_b[k]
        out[k] = (
            _lerp(a[0], b[0], t),
            _lerp(a[1], b[1], t),
            _lerp(a[2], b[2], t),
            _lerp(a[3], b[3], t),
            _lerp_angle(a[4], b[4], t),
        )
    for k in ("leg0", "leg1"):
        a, b = pose_a[k], pose_b[k]
        out[k] = tuple(_lerp(va, vb, t) for va, vb in zip(a, b))
    for k in ("free_L", "free_R"):
        if k in pose_a and k in pose_b:
            a, b = pose_a[k], pose_b[k]
            out[k] = (
                _lerp(a[0], b[0], t),
                _lerp(a[1], b[1], t),
                _lerp(a[2], b[2], t),
                _lerp(a[3], b[3], t),
                _lerp(a[4], b[4], t),
                _lerp(a[5], b[5], t),
                _lerp(a[6], b[6], t),
                _lerp(a[7], b[7], t),
                _lerp(a[8], b[8], t),
                _lerp_angle(a[9], b[9], t),
                b[10] if t > 0.5 else a[10],
            )
    for k in ("scim_L", "item_R"):
        if k in pose_a and k in pose_b:
            a, b = pose_a[k], pose_b[k]
            out[k] = (
                _lerp(a[0], b[0], t),
                _lerp(a[1], b[1], t),
                _lerp(a[2], b[2], t),
                _lerp(a[3], b[3], t),
                _lerp(a[4], b[4], t),
                _lerp(a[5], b[5], t),
                _lerp(a[6], b[6], t),
                _lerp(a[7], b[7], t),
                _lerp(a[8], b[8], t),
                _lerp_angle(a[9], b[9], t),
                _lerp_angle(a[10], b[10], t),
                _lerp(a[11], b[11], t),
            )
    return out


# ---------------------------------------------------------------------------
# Arm & body element appliers (strictly preserving det signs & hat offsets)
# ---------------------------------------------------------------------------

def _place_bone_with_partner(
    main_el: dict,
    partner_el: dict | None,
    start: tuple[float, float],
    end: tuple[float, float],
    sx: float,
    ref_len: float,
    min_sy: float = 0.42,
    max_sy: float = 1.25,
) -> None:
    """Place main bone from start->end and rigidly lock its skin/cuff partner via local relative basis."""
    old_m = list(main_el["matrix"])
    det_sign = 1.0 if _det2(old_m) >= 0.0 else -1.0
    new_m6 = _make_bone_matrix(start, end, sx, ref_len, det_sign, min_sy=min_sy, max_sy=max_sy)
    if partner_el is not None:
        inv_old = _mat_inv(old_m)
        if inv_old is not None:
            rel = _mat_mul(inv_old, partner_el["matrix"])
            pm = _mat_mul(new_m6, rel)
            # Ensure partner never flips det sign
            if (_det2(pm) >= 0.0) == (_det2(partner_el["matrix"]) >= 0.0):
                partner_el["matrix"] = [pm[0], pm[1], pm[2], pm[3], pm[4], pm[5], partner_el["matrix"][6]]
    main_el["matrix"] = [new_m6[0], new_m6[1], new_m6[2], new_m6[3], new_m6[4], new_m6[5], main_el["matrix"][6]]


def _apply_free_arm_chain(
    au: dict | None,
    aus: dict | None,
    al: dict | None,
    cuff: dict | None,
    ha: dict | None,
    spec: tuple,
) -> None:
    if au is None or al is None or ha is None:
        return
    sh_x, sh_y, el_x, el_y, wr_x, wr_y, u_sx, l_sx, h_sc, h_ang, _z_fr = spec
    _place_bone_with_partner(au, aus, (sh_x, sh_y), (el_x, el_y), u_sx, ARM_FREE_UPPER_LEN, min_sy=0.52, max_sy=1.18)
    _place_bone_with_partner(al, cuff, (el_x, el_y), (wr_x, wr_y), l_sx, ARM_FREE_LOWER_LEN, min_sy=0.45, max_sy=1.18)
    h_det = 1.0 if _det2(ha["matrix"]) >= 0.0 else -1.0
    hm6 = _make_trs(wr_x, wr_y, h_sc, h_sc, h_ang, h_det)
    ha["matrix"] = [hm6[0], hm6[1], hm6[2], hm6[3], hm6[4], hm6[5], ha["matrix"][6]]


def _apply_carry_arm_chain(
    au: dict | None,
    aus: dict | None,
    al: dict | None,
    cuff: dict | None,
    ha: dict | None,
    sw: dict | None,
    lantern: dict | None,
    spec: tuple,
    is_scimitar: bool,
) -> None:
    if au is None or al is None or ha is None:
        return
    sh_x, sh_y, el_x, el_y, wr_x, wr_y, u_sx, l_sx, h_sc, h_ang, obj_ang, obj_sc = spec

    # Preserve swap_object grip attachment in hand-local coordinates BEFORE moving hand
    old_h = list(ha["matrix"])
    sw_grip_loc = _to_local(old_h, sw["matrix"][4], sw["matrix"][5]) if sw is not None else (0.73, 13.08)

    _place_bone_with_partner(au, aus, (sh_x, sh_y), (el_x, el_y), u_sx, ARM_CARRY_UPPER_LEN, min_sy=0.65, max_sy=1.24)
    _place_bone_with_partner(al, cuff, (el_x, el_y), (wr_x, wr_y), l_sx, ARM_CARRY_LOWER_LEN, min_sy=0.55, max_sy=1.22)

    h_det = 1.0 if _det2(ha["matrix"]) >= 0.0 else -1.0
    hm6 = _make_trs(wr_x, wr_y, h_sc, h_sc, h_ang, h_det)
    ha["matrix"] = [hm6[0], hm6[1], hm6[2], hm6[3], hm6[4], hm6[5], ha["matrix"][6]]

    if sw is not None:
        # Place swap_object pivot at exact transformed grip socket inside hand
        gx, gy = _from_local(hm6, sw_grip_loc[0], sw_grip_loc[1])
        sw_det = 1.0 if _det2(sw["matrix"]) >= 0.0 else -1.0
        sw_m6 = _make_trs(gx, gy, obj_sc, obj_sc, obj_ang, sw_det)
        sw["matrix"] = [sw_m6[0], sw_m6[1], sw_m6[2], sw_m6[3], sw_m6[4], sw_m6[5], sw["matrix"][6]]

        if lantern is not None:
            # Lock LANTERN_OVERLAY 0.000px identically to swap_object across all sets
            # (fixes unbound/orbiting lantern_overlay bug in baseline wili_scimitar_run_*)
            lantern["matrix"] = [sw_m6[0], sw_m6[1], sw_m6[2], sw_m6[3], sw_m6[4], sw_m6[5], lantern["matrix"][6]]


def _pair_arm_group(elems: list[dict], names: dict[int, str], layer_set: set[str], side_filter=None) -> dict[str, dict]:
    """Extract arm_upper, arm_upper_skin, arm_lower, arm_lower_cuff, hand, swap_object for a chain."""
    out: dict[str, dict] = {}
    for e in elems:
        ln = names.get(e["layer"], "").lower()
        if ln not in layer_set:
            continue
        sn = names.get(e["symbol"], "").lower()
        if sn not in ("arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff", "hand", "swap_object"):
            continue
        if side_filter is not None and not side_filter(e, sn):
            continue
        out[sn] = e
    return out


def _apply_pose_to_frame(frame: dict, names: dict[int, str], pose: dict, kind: str, is_run_frame: bool) -> None:
    """Apply canonical front pose to a single ANIM v4 frame, fixing joints and draw order."""
    elems = frame["elements"]
    if not elems:
        return

    def sym(e: dict) -> str:
        return names.get(e["symbol"], "").lower()

    def lay(e: dict) -> str:
        return names.get(e["layer"], "").lower()

    # 1. Transform TORSO group rigidly via M_torso_delta
    torso = next((e for e in elems if sym(e) == "torso"), None)
    if torso is not None:
        t_tx, t_ty, t_sx, t_sy, t_ay = pose["torso"]
        old_t = list(torso["matrix"])
        t_det = 1.0 if _det2(old_t) >= 0.0 else -1.0
        new_t6 = _make_trs(t_tx, t_ty, t_sx, t_sy, t_ay, t_det)
        inv_old_t = _mat_inv(old_t)
        if inv_old_t is not None:
            t_delta = _mat_mul(new_t6, inv_old_t)
            for e in elems:
                if _is_torso_sym(sym(e)):
                    _apply_delta(e, t_delta)

    # 2. Transform HEAD group rigidly via M_head_delta (preserves ALL hat offsets & face lock!)
    hb = next((e for e in elems if sym(e) == "headbase"), None)
    if hb is None:
        hb = next((e for e in elems if sym(e) == "headbase_hat"), None)
    if hb is not None:
        h_tx, h_ty, h_sx, h_sy, h_ay = pose["head"]
        old_h = list(hb["matrix"])
        h_det = 1.0 if _det2(old_h) >= 0.0 else -1.0
        new_h6 = _make_trs(h_tx, h_ty, h_sx, h_sy, h_ay, h_det)
        inv_old_h = _mat_inv(old_h)
        if inv_old_h is not None:
            h_delta = _mat_mul(new_h6, inv_old_h)
            for e in elems:
                if _is_head_sym(sym(e)):
                    _apply_delta(e, h_delta)

    # 3. Legs & Feet (match right leg det<0 -> leg0, left leg det>0 -> leg1)
    legs = [e for e in elems if sym(e) == "leg"]
    lskins = [e for e in elems if sym(e) == "leg_skin"]
    feet = [e for e in elems if sym(e) == "foot"]
    fskins = [e for e in elems if sym(e) == "foot_skin"]

    leg_right = next((e for e in legs if _det2(e["matrix"]) < 0.0), legs[0] if legs else None)
    leg_left = next((e for e in legs if e is not leg_right), legs[1] if len(legs) > 1 else None)
    foot_right = next((e for e in feet if _det2(e["matrix"]) < 0.0), feet[0] if feet else None)
    foot_left = next((e for e in feet if e is not foot_right), feet[1] if len(feet) > 1 else None)

    def place_leg_pair(leg_e, foot_e, leg_spec, is_right: bool):
        if leg_e is None or foot_e is None:
            return
        hx, hy, ax, ay, lsx, fsx, fsy, pitch, fwx, fwy, f_dx, f_dy, _dz = leg_spec
        # Lock optional leg_skin / foot_skin if ever present
        li = legs.index(leg_e)
        fi_idx = feet.index(foot_e)
        lskin = lskins[li] if li < len(lskins) else None
        fskin = fskins[fi_idx] if fi_idx < len(fskins) else None

        _place_bone_with_partner(
            leg_e, lskin, (hx, hy), (ax, ay), lsx, LEG_ANKLE_LOCAL_Y, min_sy=0.50, max_sy=1.14
        )
        # Keep foot on clean frame 0 (assassin boot), world-foreshortened straight forward & cuff-locked to shin
        foot_e["frame"] = 0
        f_det = 1.0 if _det2(foot_e["matrix"]) >= 0.0 else -1.0
        old_f = list(foot_e["matrix"])
        ank_vis = _from_local(leg_e["matrix"], LEG_ANKLE_VIS_LOCAL[0], LEG_ANKLE_VIS_LOCAL[1])
        m_zero = _make_front_foot_matrix(0.0, 0.0, fsx, fsy, pitch, fwx, fwy, f_det)
        cuff_w = _from_local(m_zero, FOOT_CUFF_LOCAL[0], FOOT_CUFF_LOCAL[1])
        ftx = ank_vis[0] - cuff_w[0] + f_dx
        fty = ank_vis[1] - cuff_w[1] + f_dy
        new_f6 = [m_zero[0], m_zero[1], m_zero[2], m_zero[3], ftx, fty]
        if fskin is not None:
            inv_f = _mat_inv(old_f)
            if inv_f is not None:
                fm = _mat_mul(new_f6, _mat_mul(inv_f, fskin["matrix"]))
                fskin["matrix"] = [fm[0], fm[1], fm[2], fm[3], fm[4], fm[5], fskin["matrix"][6]]
        foot_e["matrix"] = [new_f6[0], new_f6[1], new_f6[2], new_f6[3], new_f6[4], new_f6[5], foot_e["matrix"][6]]

    place_leg_pair(leg_right, foot_right, pose["leg0"], is_right=True)
    place_leg_pair(leg_left, foot_left, pose["leg1"], is_right=False)

    # 4. Arms & Weapons (handles ALL 3 clip sets + BOTH 50-elem run schema and 45-elem pst[5..7] idle schema!)
    lantern = next((e for e in elems if lay(e) == "lantern_overlay"), None)

    free_arm_front_elems: list[dict] = []
    free_arm_back_elems: list[dict] = []
    free_arm_upper_under_cape: list[dict] = []

    def classify_arm_z(chain: dict[str, dict], z_front: bool) -> None:
        parts_upper = [chain[k] for k in ("arm_upper", "arm_upper_skin") if k in chain]
        parts_lower = [chain[k] for k in ("hand", "arm_lower_cuff", "arm_lower") if k in chain]
        if z_front:
            # Forearm + hand swing IN FRONT of torso; upper arm emerges cleanly from under shoulder mantle
            free_arm_front_elems.extend(parts_lower)
            free_arm_upper_under_cape.extend(parts_upper)
        else:
            free_arm_back_elems.extend(parts_lower + parts_upper)

    if kind == "wili_scimitar":
        # Scimitar carry arm (viewer-LEFT, ARM_carry)
        c_chain = _pair_arm_group(elems, names, {"arm_carry"})
        _apply_carry_arm_chain(
            c_chain.get("arm_upper"), c_chain.get("arm_upper_skin"),
            c_chain.get("arm_lower"), c_chain.get("arm_lower_cuff"),
            c_chain.get("hand"), c_chain.get("swap_object"), lantern,
            pose["scim_L"], is_scimitar=True,
        )
        # Free arm (viewer-RIGHT, arm_upper/arm_lower/hand)
        f_chain = _pair_arm_group(elems, names, {"arm_upper", "arm_lower", "hand"})
        _apply_free_arm_chain(
            f_chain.get("arm_upper"), f_chain.get("arm_upper_skin"),
            f_chain.get("arm_lower"), f_chain.get("arm_lower_cuff"),
            f_chain.get("hand"), pose["free_R"],
        )
        classify_arm_z(f_chain, pose["free_R"][10])
    else:
        # wili_carry & wili_weapon: detect whether frame uses 50-elem run schema or 45-elem idle schema (pst[5..7])
        has_plain_left = any(lay(e) in ("arm_upper", "arm_lower", "hand") for e in elems)
        if has_plain_left:
            # 45-elem idle schema (pst[5..7]):
            # - left free arm on arm_upper/arm_lower/hand (det > 0)
            # - right unarmed arm on ARM_normal (det < 0)
            # - right carry arm on ARM_carry (det > 0)
            l_chain = _pair_arm_group(elems, names, {"arm_upper", "arm_lower", "hand"})
            r_norm = _pair_arm_group(elems, names, {"arm_normal"})
            r_carry = _pair_arm_group(elems, names, {"arm_carry"})

            _apply_free_arm_chain(
                l_chain.get("arm_upper"), l_chain.get("arm_upper_skin"),
                l_chain.get("arm_lower"), l_chain.get("arm_lower_cuff"),
                l_chain.get("hand"), pose["free_L"],
            )
            _apply_free_arm_chain(
                r_norm.get("arm_upper"), r_norm.get("arm_upper_skin"),
                r_norm.get("arm_lower"), r_norm.get("arm_lower_cuff"),
                r_norm.get("hand"), pose["free_R"],
            )
            _apply_carry_arm_chain(
                r_carry.get("arm_upper"), r_carry.get("arm_upper_skin"),
                r_carry.get("arm_lower"), r_carry.get("arm_lower_cuff"),
                r_carry.get("hand"), r_carry.get("swap_object"), lantern,
                pose["item_R"], is_scimitar=False,
            )
        else:
            # 50-elem run schema (pre[0..3], loop[0..19], pst[0..4]):
            # - ARM_normal has TWO unarmed arms: viewer-LEFT (det < 0) & viewer-RIGHT (det > 0)
            # - ARM_carry has TWO arms: viewer-LEFT free arm (det < 0) & viewer-RIGHT held arm (det > 0)
            l_norm = _pair_arm_group(elems, names, {"arm_normal"}, side_filter=lambda e, _s: _det2(e["matrix"]) < 0.0)
            r_norm = _pair_arm_group(elems, names, {"arm_normal"}, side_filter=lambda e, _s: _det2(e["matrix"]) >= 0.0)
            l_carry = _pair_arm_group(elems, names, {"arm_carry"}, side_filter=lambda e, _s: _det2(e["matrix"]) < 0.0)
            r_carry = _pair_arm_group(elems, names, {"arm_carry"}, side_filter=lambda e, _s: _det2(e["matrix"]) >= 0.0)

            _apply_free_arm_chain(
                l_norm.get("arm_upper"), l_norm.get("arm_upper_skin"),
                l_norm.get("arm_lower"), l_norm.get("arm_lower_cuff"),
                l_norm.get("hand"), pose["free_L"],
            )
            _apply_free_arm_chain(
                r_norm.get("arm_upper"), r_norm.get("arm_upper_skin"),
                r_norm.get("arm_lower"), r_norm.get("arm_lower_cuff"),
                r_norm.get("hand"), pose["free_R"],
            )
            _apply_free_arm_chain(
                l_carry.get("arm_upper"), l_carry.get("arm_upper_skin"),
                l_carry.get("arm_lower"), l_carry.get("arm_lower_cuff"),
                l_carry.get("hand"), pose["free_L"],
            )
            _apply_carry_arm_chain(
                r_carry.get("arm_upper"), r_carry.get("arm_upper_skin"),
                r_carry.get("arm_lower"), r_carry.get("arm_lower_cuff"),
                r_carry.get("hand"), r_carry.get("swap_object"), lantern,
                pose["item_R"], is_scimitar=False,
            )
            classify_arm_z(l_norm, pose["free_L"][10])
            classify_arm_z(l_carry, pose["free_L"][10])
            classify_arm_z(r_norm, pose["free_R"][10])

    # 5. Dynamic 2.5D Draw Order (sort `elements` + normalize matrix[6])
    # Only reorder dynamic limbs during running frames (keep pst[5..7] idle draw order untouched).
    if is_run_frame:
        _update_front_draw_order(
            elems, names, kind,
            leg_right, foot_right, leg_left, foot_left,
            pose["leg0"][-1], pose["leg1"][-1],
            free_arm_front_elems, free_arm_upper_under_cape, free_arm_back_elems,
        )


def _update_front_draw_order(
    elems: list[dict],
    names: dict[int, str],
    kind: str,
    leg_right: dict | None,
    foot_right: dict | None,
    leg_left: dict | None,
    foot_left: dict | None,
    z_right: float,
    z_left: float,
    free_front: list[dict],
    free_upper_under_cape: list[dict],
    free_back: list[dict],
) -> None:
    """Sort legs (near leg in front of far leg) and swinging arms (forward in front of torso, back behind)."""
    torso = next((e for e in elems if names.get(e["symbol"], "").lower() == "torso"), None)
    pelvis = next((e for e in elems if names.get(e["symbol"], "").lower() == "torso_pelvis"), None)
    hair = next((e for e in elems if names.get(e["symbol"], "").lower() == "hair"), None)
    if torso is None:
        return

    torso_z = torso["matrix"][6]
    pelvis_z = pelvis["matrix"][6] if pelvis is not None else torso_z + 0.1
    # Anchor right behind pelvis (for legs) and right after hair/back layers (for receding arms)
    # First assign existing index-based keys so untouched elements keep exact relative order!
    n = len(elems)
    order_key: dict[int, float] = {id(e): float(idx) for idx, e in enumerate(elems)}

    t_idx = next(idx for idx, e in enumerate(elems) if e is torso)
    p_idx = next((idx for idx, e in enumerate(elems) if e is pelvis), t_idx + 1)
    h_idx = next((idx for idx, e in enumerate(elems) if e is hair), p_idx + 6)
    max_idx = float(n)

    # Legs & feet: both behind torso/pelvis (cloak hem overlaps upper thigh),
    # with NEAR (larger depth_z) foot+leg drawn IN FRONT OF FAR foot+leg!
    # Also draw foot in front of its own leg so boot cuff sits cleanly over shin.
    if leg_right is not None and foot_right is not None and leg_left is not None and foot_left is not None:
        base_leg = float(p_idx) + 0.20
        if z_left >= z_right:
            # Left leg is closer to camera -> frontmost among legs
            order_key[id(foot_left)] = base_leg + 0.05
            order_key[id(leg_left)] = base_leg + 0.10
            order_key[id(foot_right)] = base_leg + 0.25
            order_key[id(leg_right)] = base_leg + 0.30
        else:
            order_key[id(foot_right)] = base_leg + 0.05
            order_key[id(leg_right)] = base_leg + 0.10
            order_key[id(foot_left)] = base_leg + 0.25
            order_key[id(leg_left)] = base_leg + 0.30

    # Swinging free arms:
    # Forward forearm + hand sit just IN FRONT OF torso (behind head/face/scimitar),
    # upper arm sits right BEHIND torso mantle (in front of pelvis/legs),
    # Backswing full arm sits BEHIND hair/back layers!
    sym_rank_front = {"hand": 0.0, "arm_lower_cuff": 0.04, "arm_lower": 0.08}
    sym_rank_upper = {"arm_upper": 0.0, "arm_upper_skin": 0.04}
    sym_rank_back = {"hand": 0.0, "arm_lower_cuff": 0.04, "arm_lower": 0.08, "arm_upper": 0.12, "arm_upper_skin": 0.16}

    # Find skirt / SWAP_BODY right above torso so forward arm sits clearly in front of torso & cloak
    front_anchor = float(t_idx) - 0.60
    for e in elems:
        sn = names.get(e["symbol"], "").lower()
        if sn in ("swap_body", "swap_body_tall", "skirt") and e["frame"] == 0:
            front_anchor = min(front_anchor, order_key[id(e)] - 0.30)

    for i, e in enumerate(free_front):
        sn = names.get(e["symbol"], "").lower()
        order_key[id(e)] = front_anchor + sym_rank_front.get(sn, 0.10) + 0.001 * i

    for i, e in enumerate(free_upper_under_cape):
        sn = names.get(e["symbol"], "").lower()
        order_key[id(e)] = float(t_idx) + 0.12 + sym_rank_upper.get(sn, 0.06) + 0.001 * i

    back_anchor = max(float(h_idx) + 1.0, max_idx - 2.0)
    for i, e in enumerate(free_back):
        sn = names.get(e["symbol"], "").lower()
        order_key[id(e)] = back_anchor + sym_rank_back.get(sn, 0.18) + 0.001 * i

    # For wili_carry & wili_weapon: ensure item-carrying arm (ARM_carry right side) sits cleanly
    # in front of backswing arm & hair, with hand > cuff > arm_lower > swap_object > arm_upper
    if kind in ("wili_carry", "wili_weapon"):
        # Keep right carry arm's hand/lower/object in front of hair (around pelvis+0.6) so it never hides behind hair,
        # while arm_upper emerges cleanly behind torso shoulder.
        carry_ranks = {
            "hand": float(p_idx) + 0.55,
            "arm_lower_cuff": float(p_idx) + 0.58,
            "arm_lower": float(p_idx) + 0.61,
            "swap_object": float(p_idx) + 0.64,
            "arm_upper": float(p_idx) + 0.67,
            "arm_upper_skin": float(p_idx) + 0.69,
        }
        for e in elems:
            if names.get(e["layer"], "").lower() == "arm_carry" and _det2(e["matrix"]) >= 0.0:
                sn = names.get(e["symbol"], "").lower()
                if sn in carry_ranks:
                    order_key[id(e)] = carry_ranks[sn]

    elems.sort(key=lambda item: order_key[id(item)])
    for idx, item in enumerate(elems):
        item["matrix"][6] = 10.0 * idx / n - 5.0


# ---------------------------------------------------------------------------
# Public Contract API
# ---------------------------------------------------------------------------

def apply_front_run_clip(
    clip: dict,
    names: dict[int, str],
    idle_ref_frame: dict | None = None,
) -> dict:
    """Transform a front-facing (facing=8) Wili running clip in-place and return it.

    Supports base clips and all 7 hat variants (`_ct`, `_sp`, `_fa`, `_ba`, `_fb`, `_bb`, `_gf`)
    across `wili_scimitar_run_{pre,loop,pst}`, `wili_carry_run_{pre,loop,pst}`, and
    `wili_weapon_run_{pre,loop,pst}`.
    """
    if clip.get("facing") != 8:
        return clip
    classified = _classify_clip(clip.get("name", ""))
    if classified is None:
        return clip

    kind, sub = classified
    frames = clip["frames"]
    nframes = len(frames)
    if nframes == 0:
        return clip

    if sub == "run_loop":
        for fi, fr in enumerate(frames):
            # Scale frame index proportionally if ever non-20f, exact 0..19 for 20f
            phase = (20.0 * fi) / float(nframes)
            pose = _eval_loop_pose(phase, kind)
            _apply_pose_to_frame(fr, names, pose, kind, is_run_frame=True)
    elif sub == "run_pre":
        idle_pose = _extract_idle_pose(idle_ref_frame, names, kind)
        loop0_pose = _eval_loop_pose(0.0, kind)
        # 4 frames: f0=exact idle (t=0.0), smoothly accelerating into run_loop[0] (t=1.0)
        weights = [0.0, 0.28, 0.62, 0.88] if nframes == 4 else [
            _smoothstep(fi / float(max(1, nframes))) for fi in range(nframes)
        ]
        for fi, fr in enumerate(frames):
            w = weights[fi]
            pose = _blend_poses(idle_pose, loop0_pose, w)
            _apply_pose_to_frame(fr, names, pose, kind, is_run_frame=(w > 0.35))
    elif sub == "run_pst":
        idle_pose = _extract_idle_pose(idle_ref_frame, names, kind)
        loop0_pose = _eval_loop_pose(0.0, kind)
        # 8 frames: f0=exact run_loop[0] (t=1.0), smoothly decelerating into exact idle_ref_frame (t=0.0)
        weights = [1.0, 0.86, 0.66, 0.44, 0.24, 0.10, 0.02, 0.0] if nframes == 8 else [
            1.0 - _smoothstep(fi / float(max(1, nframes - 1))) for fi in range(nframes)
        ]
        for fi, fr in enumerate(frames):
            w = weights[fi]
            pose = _blend_poses(idle_pose, loop0_pose, w)
            # Only apply dynamic run draw order on frames in the run schema (w > 0.20)
            _apply_pose_to_frame(fr, names, pose, kind, is_run_frame=(w > 0.20))

    return clip
