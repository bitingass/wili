r"""Back-view (facing=2) Moon Shadow Assassin sprint redesign for Wili (DST mod).

Pure Python 3.12 stdlib module (zero numpy/PIL dependencies).
Exposes:
    apply_back_run_clip(clip: dict, names: dict[int, str], idle_ref_frame: dict | None = None) -> dict

Transforms all three active back-facing (facing=2) running clip families:
  - wili_scimitar_run_{pre,loop,pst}
  - wili_carry_run_{pre,loop,pst}   (BOTH ARM_normal unarmed AND ARM_carry item-carry!)
  - wili_weapon_run_{pre,loop,pst}  (ARM_carry non-scimitar weapon + ARM_normal fallback)

Key perspective & biomechanical fixes (running AWAY from camera):
  1. Rear stride
     - Use the front view's hip spacing, weight shift, strike and heel lift.
     - Reverse depth and show the heel rolling onto the sole on the return swing.
     - Keep the original back idle pose at both ends of the run.
  2. Open, Relaxed Athletic Back Sprint Posture (ZERO shrunk/hunched shoulders):
     - Preserves Wili's sleek upright back silhouette while running away: natural torso
       height (sy ~ 1.02-1.05 vs idle 1.10, sx ~ 1.105-1.125, NO vertical crush or wide
       barrel squash), open neckband & collar (H_y - T_y ~ -80.1..-81.5 vs idle -84.9,
       ZERO turtle-neck head drop), full idle-matched shoulder breadth, crisp athletic
       vertical spring, subtle stride weight shift, and micro-banking (+/-2.0 deg).
     - Preserves all head/hat local offsets rigidly (M_head_new @ inv(M_head_old) @ M_elem).
  3. 3D Back-View Arm & Weapon Mechanics:
     - Free arm(s): contralateral sprint pump from full open shoulder sockets with idle-matched
       sleeve orientation (zero inside-out shoulder humps on pre/loop/pst, zero inward shoulder
       collapse!). Backswing lifts bent elbow & gloved fist beside waist; forward swing tucks
       forearm/hand cleanly BEHIND torso in z-order while keeping outer shoulder line crisp.
     - Scimitar guard arm (screen-right, wili_scimitar_run_*): open proud shoulder & sleek
       tucked reverse-grip silhouette (zero elbow wing fin, zero left-shoulder pommel poke)
       with wind-swept crescent blade keeping >= +18px clearance above +14.1 across all 20f.
     - Carry / weapon arm (screen-left, wili_carry_run_* & wili_weapon_run_*): organic
       downward-outward shoulder slope matching idle:0's breadth, athletic rib-height elbow
       bend clear of hair/ear/leg, clean elbow sleeve seam, >= +8.5px ground clearance even
       with 140px downward blade proxy, and LANTERN_OVERLAY strictly locked to 0.00px.
  4. Seamless Continuity & Schema Fidelity:
     - Periodic 20f loop with opposite arms and legs offset by half a cycle.
     - Exact 0.00px articulated boundary locks: idle[0] == pre[0], loop[0] == pst[0],
       pst[-1] == idle[0], smooth pre[-1] -> loop[0] and pst[4] -> pst[5] schema switch.
     - Elements sorted front-to-back with normalized matrix[6] = 10*idx/N - 5.
"""
from __future__ import annotations

import copy
import math

from wili_run_front import RUN_HIP_LIFT, run_hip_y, sample_run_leg
from wili_run_swing import project_swing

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
    "swap_hat",
    "swap_hat_helmet",
    "swap_hat_top",
    "hairpigtails",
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
}

# Exact local joint coordinates measured from anim/wili.zip & anim/wili_body_fit.zip
LEG3_VIS_TOP = (-1.6, 0.0)
LEG3_VIS_BOT = (-5.4, 37.5)
_REAR_ANKLE = (0.0, 39.5)
_REAR_SOLE_Y = 15.0
# Painted outline of the splayed idle boot, used only during start/stop.
_FOOT3_HULL = (
    (-25.5, 4.43), (-20.5, 4.43), (-0.5, 8.43), (1.5, 9.43), (2.5, 10.43),
    (2.5, 23.43), (1.5, 24.43), (-1.5, 25.43), (-7.5, 25.43), (-9.5, 24.43),
    (-15.5, 20.43), (-22.5, 13.43), (-24.5, 9.43), (-25.5, 6.43),
)
AU0_ELBOW_LOCAL_FLIP = (-1.83, 33.06)    # exact idle_loop joint for flip_x=True (det<0)
AU0_ELBOW_LOCAL_POS = (-1.30, 31.89)     # exact idle_loop joint for flip_x=False (det>0)
AL0_WRIST_LOCAL = (-1.45, 27.6)          # snug seating of hand:25 into arm_lower:0 cuff
AU1_ELBOW_LOCAL = (0.30, 35.56)
AU1_ELBOW_LOCAL_CARRY = (0.30, 33.2)     # organic forearm seating inside dark left sleeve
AL1_WRIST_LOCAL = (-0.06, 38.18)
HA4_WEAPON_LOCAL = (0.96, 12.62)

# Torso-local shoulder anchors (f=2, torso:6; visual torso center x = -1.2)
# Matched directly to wili_carry_idle_loop:0 & wili_scimitar_idle_loop:0 so shoulders NEVER shrink or shrug!
SH_L_TORSO_LOCAL = (-18.2, -59.0)
SH_R_TORSO_LOCAL = (15.9, -59.6)
SH_L_SCIMITAR_FREE_LOCAL = (-17.8, -58.5)
SH_L_CARRY_LOCAL = (-18.4, -59.0)
SH_R_SCIMITAR_LOCAL = (16.0, -56.2)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _lerp_angle_deg(a: float, b: float, t: float) -> float:
    diff = (b - a + 180.0) % 360.0 - 180.0
    return a + diff * t


def _is_head_sym(sym: str) -> bool:
    return sym in HEAD_SYMS or sym.startswith(("swap_hat_", "swap_face_", "beard_", "hair_"))


def _is_torso_sym(sym: str) -> bool:
    return sym in TORSO_SYMS or sym.startswith("swap_body_")


def _mat_det(m: list[float]) -> float:
    return m[0] * m[3] - m[1] * m[2]


def _make_mat(
    tx: float,
    ty: float,
    sx: float,
    sy: float,
    rot_deg: float,
    flip_x: bool = False,
    z: float = 0.0,
) -> list[float]:
    """Construct ANIM v4 2D affine matrix [a, b, c, d, tx, ty, z].

    Column 0 (local +X) = (-1 if flip_x else +1) * sx * (cos, sin)
    Column 1 (local +Y) = sy * (-sin, cos)
    Notice det = (-1 if flip_x else +1) * sx * sy, and atan2(-c, d) == rot_deg.
    """
    rad = math.radians(rot_deg)
    cs, sn = math.cos(rad), math.sin(rad)
    sgn = -1.0 if flip_x else 1.0
    return [sgn * sx * cs, sgn * sx * sn, -sy * sn, sy * cs, tx, ty, z]


def _decomp(m: list[float]) -> dict:
    a, b, c, d, tx, ty, z = m
    sx = math.hypot(a, b)
    sy = math.hypot(c, d)
    det = a * d - b * c
    rot_y = math.degrees(math.atan2(-c, d))
    return dict(tx=tx, ty=ty, sx=sx, sy=sy, rot_y=rot_y, flip_x=(det < 0.0), det=det, z=z)


def _from_local(m: list[float], lx: float, ly: float) -> tuple[float, float]:
    return (
        m[4] + m[0] * lx + m[2] * ly,
        m[5] + m[1] * lx + m[3] * ly,
    )


def _to_local(m: list[float], wx: float, wy: float) -> tuple[float, float]:
    a, b, c, d, tx, ty, _ = m
    det = a * d - b * c
    if abs(det) < 1e-9:
        return 0.0, 0.0
    dx, dy = wx - tx, wy - ty
    return (d * dx - c * dy) / det, (-b * dx + a * dy) / det


def _mat_mul_affine(
    m_new: list[float],
    m_old_inv: tuple[float, float, float, float, float, float],
    m_elem: list[float],
) -> list[float]:
    """Compute M_new @ inv(M_old) @ M_elem while preserving m_elem[6] (z)."""
    a1, b1, c1, d1, tx1, ty1 = m_new[:6]
    a2, b2, c2, d2, tx2, ty2 = m_old_inv
    ta = a1 * a2 + c1 * b2
    tb = b1 * a2 + d1 * b2
    tc = a1 * c2 + c1 * d2
    td = b1 * c2 + d1 * d2
    ttx = a1 * tx2 + c1 * ty2 + tx1
    tty = b1 * tx2 + d1 * ty2 + ty1
    ea, eb, ec, ed, etx, ety, ez = m_elem
    return [
        ta * ea + tc * eb,
        tb * ea + td * eb,
        ta * ec + tc * ed,
        tb * ec + td * ed,
        ta * etx + tc * ety + ttx,
        tb * etx + td * ety + tty,
        ez,
    ]


def _invert_2x3(m: list[float]) -> tuple[float, float, float, float, float, float]:
    a, b, c, d, tx, ty = m[:6]
    det = a * d - b * c
    if abs(det) < 1e-9:
        return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    ia = d / det
    ib = -b / det
    ic = -c / det
    id_ = a / det
    itx = -(ia * tx + ic * ty)
    ity = -(ib * tx + id_ * ty)
    return (ia, ib, ic, id_, itx, ity)


def _aim_bone_mat(
    start: tuple[float, float],
    end: tuple[float, float],
    local_tip: tuple[float, float],
    width_sx: float,
    flip_x: bool,
    z: float,
    min_sy: float = 0.66,
    max_sy: float = 1.10,
) -> list[float]:
    """Build bone matrix anchored at `start` whose `local_tip` aims cleanly at `end`."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dist = math.hypot(dx, dy)
    lx, ly = local_tip
    eff_lx = (-lx if flip_x else lx) * width_sx
    sy_len_sq = max(16.0, dist * dist - eff_lx * eff_lx)
    sy = _clamp(math.sqrt(sy_len_sq) / max(1.0, abs(ly)), min_sy, max_sy)
    eff_ly = sy * ly
    ang_target = math.atan2(dy, dx)
    ang_local = math.atan2(eff_ly, eff_lx)
    rot_deg = math.degrees(ang_target - ang_local)
    return _make_mat(start[0], start[1], width_sx, sy, rot_deg, flip_x=flip_x, z=z)


def _foot_sole_y(foot_mat: list[float], foot_frame: int) -> float:
    if foot_frame == 3:
        return max(_from_local(foot_mat, x, y)[1] for x, y in _FOOT3_HULL)
    return _from_local(foot_mat, 0.0, _REAR_SOLE_Y)[1]


def _rear_leg(fi: float, side: int, torso_tx: float, torso_ty: float) -> dict:
    # The center of the rear pelvis is 1.6 local units left of the torso pivot.
    pose = sample_run_leg(fi, side, -0.84, torso_tx - 0.94, torso_ty + RUN_HIP_LIFT)
    hx, hy, ax, ay, _, _, fsy, _, _, _, leg, foot, front_depth = pose
    depth = -front_depth
    planted = foot == 20
    sole_y = ay + (15.0 if planted else 15.5) * fsy
    if planted:
        boot = 22  # heel down
    elif leg != 22:
        boot = 25  # receding
    elif depth >= 0.72:
        boot = 24  # sole facing the camera
    else:
        boot = 23  # rolling through toe-off or recovery

    # Change perspective around the sole so that the step height stays the same.
    scale = 0.98 + 0.09 * depth
    flip = side > 0
    # The rear boot is broader at the ball than the front toe. Leave a
    # sliver of daylight between the passing soles.
    ankle = (ax + 0.30 * side, sole_y - _REAR_SOLE_Y * scale)
    hy = run_hip_y(hx, hy, *ankle)
    return dict(
        leg_mat=_aim_bone_mat((hx, hy), ankle, _REAR_ANKLE, scale, flip, 0.0, 0.5, 1.2),
        leg_frame={20: 23, 21: 24, 22: 25}[leg],
        foot_mat=_make_mat(*ankle, scale, scale, 0.0, flip),
        foot_frame=boot,
        depth=depth,
        foot_in_front=True,
        sole_y=sole_y,
    )


def _compute_run_loop_pose(u: float, clip_kind: str) -> dict:
    """Compute complete back-view (facing=2) assassin sprint pose at phase u in [0, 1).

    clip_kind: "scimitar", "carry", or "weapon".
    Phase alignment matches side-view f=5 cadence:
      - f03 (u=0.15) & f13 (u=0.65): flight / torso apex & peak rear heel kick-up
      - f08 (u=0.40) & f18 (u=0.90): mid-stance low crouch absorption
    """
    u = u % 1.0
    bob = math.cos(4.0 * math.pi * (u - 0.15))
    bob_h = math.cos(4.0 * math.pi * (u - 0.18))
    stride = math.sin(2.0 * math.pi * (u - 0.10))
    arm_back_l = math.cos(2.0 * math.pi * (u - 0.025))
    arm_back_r = -arm_back_l

    # --- 1. TORSO (Open, sleek athletic back sprint posture — ZERO vertical crush or barrel squash!) ---
    torso_tx = 0.94 - 1.6 * stride
    torso_ty = -51.0 - 3.0 * bob - RUN_HIP_LIFT
    torso_sx = 1.112 - 0.008 * bob  # 1.104..1.120 (sleek athletic match to idle 1.100, NO wide barrel!)
    torso_sy = 1.035 + 0.015 * bob  # 1.020..1.050 (open sleek sprint height vs idle 1.100!)
    torso_ry = -2.0 * stride        # subtle +/-2.0 deg stride micro-bank
    torso_mat = _make_mat(torso_tx, torso_ty, torso_sx, torso_sy, torso_ry, flip_x=False)

    # --- 2. HEAD (Lifted cleanly above collar, open neckband, predator-stabilized!) ---
    # In idle:0, headbase sits at torso-local (-3.81, -77.2) -> H_y - T_y = -84.92.
    # At torso.sy ~ 1.035, collar top sits at -79.9; placing head_ty at torso_ty - 81.0 +/- 0.6
    # gives H_y - T_y in -80.4..-81.6px (only 3-4px subtle forward focus below idle, ZERO turtle-neck!).
    neck_ref_x, _ = _from_local(torso_mat, -3.81, -77.2)
    head_tx = _lerp(-3.25 - 1.6 * stride, neck_ref_x, 0.70)
    head_ty = torso_ty - 81.0 - 0.6 * bob_h
    head_sx = 0.988
    head_sy = 0.982
    head_ry = -3.52 - 0.8 * stride
    head_mat = _make_mat(head_tx, head_ty, head_sx, head_sy, head_ry, flip_x=True)

    # --- 3. LEGS & FEET ---
    leg_l = _rear_leg(u * 20.0, -1, torso_tx, torso_ty)
    leg_r = _rear_leg(u * 20.0, +1, torso_tx, torso_ty)

    # --- 4. FREE ARM KINEMATICS (Left and Right, matching idle_loop per-side det signs!) ---
    # Notice:
    #   - wili_scimitar_idle_loop[0]: Left free arm uses au=det<0, al=det<0, ha=det<0.
    #   - wili_carry_idle_loop[0] & pst[5..7]:
    #       Left  free arm (x<0): au=det>0 (flip=False), al=det>0 (flip=False), ha=det<0 (flip=True)
    #       Right free arm (x>0): au=det<0 (flip=True),  al=det<0 (flip=True),  ha=det>0 (flip=False)
    # Anchored on full open idle shoulder sockets with relaxed downward slope and natural scale
    # so shoulders NEVER shrink inward behind the cape or shrug upward!
    def build_free_arm(side: str, back_val: float, sh_local: tuple[float, float]) -> dict:
        is_left = (side == "L")
        sgn = +1.0 if is_left else -1.0

        if clip_kind == "scimitar":
            au_flip = True
            al_flip = True
            ha_flip = True
        else:
            au_flip = not is_left   # Left: det>0 (False), Right: det<0 (True) -> matches idle_loop[0]!
            al_flip = not is_left
            ha_flip = is_left       # Left: det<0 (True),  Right: det>0 (False) -> matches idle_loop[0]!

        b_pos = max(0.0, back_val)
        b_neg = max(0.0, -back_val)

        sh_x, sh_y = _from_local(torso_mat, sh_local[0], sh_local[1])
        # Subtle anatomical swing only — keep shoulders relaxed downward & NEVER pull inward behind cape!
        sh_x += (-0.7 if is_left else +0.7) * b_pos + (+0.5 if is_left else -0.5) * b_neg
        sh_y += 1.2 * b_pos + 1.0 * b_neg

        base_rot = 27.0 if clip_kind == "scimitar" else 25.5
        up_rot = sgn * (base_rot + 6.5 * b_pos - 3.0 * b_neg)
        base_up_sx = 1.10 if clip_kind == "scimitar" else 1.07
        up_sx = base_up_sx + 0.04 * b_pos - 0.04 * b_neg
        up_sy = 0.94 + 0.03 * b_pos - 0.06 * b_neg
        au_mat = _make_mat(sh_x, sh_y, up_sx, up_sy, up_rot, flip_x=au_flip)
        el_loc = AU0_ELBOW_LOCAL_FLIP if au_flip else AU0_ELBOW_LOCAL_POS
        elbow = _from_local(au_mat, el_loc[0], el_loc[1])

        lo_rot = sgn * (-5.0 + 6.0 * b_pos - 13.5 * b_neg)
        lo_sx = 1.03 + 0.05 * b_pos - 0.07 * b_neg
        lo_sy = 0.78 + 0.05 * b_pos - 0.09 * b_neg
        al_mat = _make_mat(elbow[0], elbow[1], lo_sx, lo_sy, lo_rot, flip_x=al_flip)
        wrist = _from_local(al_mat, AL0_WRIST_LOCAL[0], AL0_WRIST_LOCAL[1])

        h_scale = 1.02 + 0.06 * b_pos - 0.08 * b_neg
        h_rot = sgn * (4.0 + 12.0 * b_pos - 12.0 * b_neg)
        ha_mat = _make_mat(wrist[0], wrist[1], h_scale, h_scale, h_rot, flip_x=ha_flip)

        return dict(
            au_mat=au_mat,
            al_mat=al_mat,
            ha_mat=ha_mat,
            back_val=back_val,
        )

    sh_l_free = SH_L_SCIMITAR_FREE_LOCAL if clip_kind == "scimitar" else SH_L_TORSO_LOCAL
    free_l = build_free_arm("L", arm_back_l, sh_l_free)
    free_r = build_free_arm("R", arm_back_r, SH_R_TORSO_LOCAL)

    def normal_arm(arm: dict, side: int) -> dict:
        if clip_kind != "carry":
            return arm
        shoulder = tuple(arm["au_mat"][4:6])
        el, wr, upper, lower, scale, angle, near = project_swing(u, side, shoulder, rear=True)
        flip = side > 0
        elbow_tip = AU0_ELBOW_LOCAL_FLIP if flip else AU0_ELBOW_LOCAL_POS
        return dict(
            au_mat=_aim_bone_mat(shoulder, el, elbow_tip, upper, flip, 0.0, 0.50, 1.15),
            al_mat=_aim_bone_mat(el, wr, AL0_WRIST_LOCAL, lower, flip, 0.0, 0.36, 1.18),
            ha_mat=_make_mat(*wr, scale, scale, angle, flip_x=not flip),
            back_val=near,
        )

    # --- 5. SCIMITAR GUARD CARRY ARM (screen-RIGHT, wili_scimitar_run_*) ---
    # Open proud right shoulder matching idle:0 breadth, sleek tucked reverse-grip silhouette
    # (zero elbow wing fin, zero left-shoulder pommel poke), crescent blade >= +18px clear of +14.1!
    sc_sh = _from_local(torso_mat, SH_R_SCIMITAR_LOCAL[0], SH_R_SCIMITAR_LOCAL[1])
    sc_sway = math.cos(2.0 * math.pi * (u - 0.60))
    sc_bob_lag = math.cos(4.0 * math.pi * (u - 0.20))
    sc_up_rot = -42.5 - 3.0 * sc_sway - 1.2 * sc_bob_lag
    sc_up_sx = 1.01
    sc_up_sy = 0.88 - 0.02 * sc_sway
    sc_au_mat = _make_mat(sc_sh[0], sc_sh[1], sc_up_sx, sc_up_sy, sc_up_rot, flip_x=True)
    sc_elbow = _from_local(sc_au_mat, AU1_ELBOW_LOCAL[0], AU1_ELBOW_LOCAL[1])

    sc_lo_rot = 109.0 + 2.4 * sc_sway
    sc_lo_sx = 1.00
    sc_lo_sy = 0.88
    sc_al_mat = _make_mat(sc_elbow[0], sc_elbow[1], sc_lo_sx, sc_lo_sy, sc_lo_rot, flip_x=True)
    sc_wrist = _from_local(sc_al_mat, AL1_WRIST_LOCAL[0], AL1_WRIST_LOCAL[1])

    sc_ha_rot = 71.0 + 2.4 * sc_sway
    sc_ha_mat = _make_mat(sc_wrist[0], sc_wrist[1], 1.091, 1.091, sc_ha_rot, flip_x=True)
    sc_sw_pos = _from_local(sc_ha_mat, HA4_WEAPON_LOCAL[0], HA4_WEAPON_LOCAL[1])
    sc_sw_rot = -43.0 + 2.4 * sc_sway + 2.0 * bob
    sc_sw_mat = _make_mat(sc_sw_pos[0], sc_sw_pos[1], 0.949, 0.949, sc_sw_rot, flip_x=True)

    scimitar_carry = dict(
        au_mat=sc_au_mat,
        al_mat=sc_al_mat,
        ha_mat=sc_ha_mat,
        sw_mat=sc_sw_mat,
    )

    # --- 6. LEFT-HAND CARRY / WEAPON ARM (screen-LEFT, wili_carry_run_* & wili_weapon_run_*) ---
    # Open downward-outward shoulder slope matching idle:0's exact breadth (-18.4, -59.2, up_sy ~ 0.98),
    # natural rib-height elbow bend angling forearm cleanly outward-and-upward (well clear of hair/ear/leg!),
    # 140px downward blade proxy >= +8.5px clear above +14.1, and LANTERN_OVERLAY 0.00px locked!
    lc_sh = _from_local(torso_mat, SH_L_CARRY_LOCAL[0], SH_L_CARRY_LOCAL[1])
    lc_sway = math.cos(2.0 * math.pi * (u - 0.10))
    lc_bob_lag = math.cos(4.0 * math.pi * (u - 0.20))

    if clip_kind == "weapon":
        lc_up_rot = 56.5 + 2.6 * lc_sway - 1.8 * bob     # ~33.5 deg below horizontal, organic open shoulder!
        lc_up_sy = 0.98 + 0.02 * lc_sway
        lc_lo_rot = 136.0 + 2.2 * lc_sway                # 44 deg outward from vertical (clear of ear & hair!)
        lc_lo_sy = 0.94
        lc_ha_rot = 104.0 + 2.2 * lc_sway
        lc_sw_rot = 24.0 + 2.2 * lc_sway - 2.6 * bob     # clean outward diagonal carry, >= +8.5px ground clr!
    else:
        lc_up_rot = 57.0 + 2.2 * lc_sway - 1.6 * bob
        lc_up_sy = 0.98 + 0.02 * lc_sway
        lc_lo_rot = 135.0 + 2.0 * lc_sway
        lc_lo_sy = 0.94
        lc_ha_rot = 104.0 + 2.0 * lc_sway
        lc_sw_rot = 22.0 + 2.0 * lc_sway - 2.4 * bob

    lc_au_mat = _make_mat(lc_sh[0], lc_sh[1], 1.08, lc_up_sy, lc_up_rot, flip_x=True)
    lc_elbow = _from_local(lc_au_mat, AU1_ELBOW_LOCAL_CARRY[0], AU1_ELBOW_LOCAL_CARRY[1])
    lc_al_mat = _make_mat(lc_elbow[0], lc_elbow[1], 1.04, lc_lo_sy, lc_lo_rot, flip_x=True)
    lc_wrist = _from_local(lc_al_mat, AL1_WRIST_LOCAL[0], AL1_WRIST_LOCAL[1])
    lc_ha_mat = _make_mat(lc_wrist[0], lc_wrist[1], 1.091, 1.091, lc_ha_rot, flip_x=True)
    lc_sw_pos = _from_local(lc_ha_mat, HA4_WEAPON_LOCAL[0], HA4_WEAPON_LOCAL[1])
    lc_sw_mat = _make_mat(lc_sw_pos[0], lc_sw_pos[1], 0.949, 0.949, lc_sw_rot, flip_x=True)

    left_carry = dict(
        au_mat=lc_au_mat,
        al_mat=lc_al_mat,
        ha_mat=lc_ha_mat,
        sw_mat=lc_sw_mat,
    )

    return dict(
        torso_mat=torso_mat,
        head_mat=head_mat,
        leg_l=leg_l,
        leg_r=leg_r,
        free_l=free_l,
        free_r=free_r,
        normal_l=normal_arm(free_l, -1),
        normal_r=normal_arm(free_r, 1),
        scimitar_carry=scimitar_carry,
        left_carry=left_carry,
    )


def _extract_pose_from_frame(frame: dict, names: dict[int, str], clip_kind: str) -> dict:
    """Extract a structured pose dictionary from an existing reference frame (e.g. idle_ref_frame)."""
    elems = frame["elements"]
    torso = next(e for e in elems if names.get(e["symbol"], "").lower() == "torso")
    head = next(e for e in elems if names.get(e["symbol"], "").lower() == "headbase")
    legs = [e for e in elems if names.get(e["symbol"], "").lower() == "leg"]
    feet = [e for e in elems if names.get(e["symbol"], "").lower() == "foot"]

    leg_l_e = next((e for e in legs if _mat_det(e["matrix"]) > 0), legs[0])
    leg_r_e = next((e for e in legs if _mat_det(e["matrix"]) < 0), legs[-1])
    foot_l_e = next((e for e in feet if _mat_det(e["matrix"]) > 0), feet[0])
    foot_r_e = next((e for e in feet if _mat_det(e["matrix"]) < 0), feet[-1])

    def pick_arm(layer_set: set[str], side_sign: int, is_carry_weapon: bool = False):
        target_fr = 1 if is_carry_weapon else 0
        aus = [
            e for e in elems
            if names.get(e["symbol"], "").lower() == "arm_upper"
            and names.get(e["layer"], "").lower() in layer_set
            and e["frame"] == target_fr
            and (e["matrix"][4] * side_sign > 0)
        ]
        if not aus:
            return None
        au = aus[0]
        al_layers = {"arm_lower"} if names.get(au["layer"], "").lower() == "arm_upper" else layer_set
        ha_layers = {"hand"} if names.get(au["layer"], "").lower() == "arm_upper" else layer_set
        als = [
            e for e in elems
            if names.get(e["symbol"], "").lower() == "arm_lower"
            and names.get(e["layer"], "").lower() in al_layers
            and e["frame"] == target_fr
            and (is_carry_weapon or e["matrix"][4] * side_sign > 0)
        ]
        has = [
            e for e in elems
            if names.get(e["symbol"], "").lower() == "hand"
            and names.get(e["layer"], "").lower() in ha_layers
            and ((is_carry_weapon and e["frame"] == 4) or (not is_carry_weapon and e["frame"] != 4))
            and (is_carry_weapon or e["matrix"][4] * side_sign > 0)
        ]
        if not als or not has:
            return None
        al = als[0]
        ha = has[0]
        res = dict(au_mat=list(au["matrix"]), al_mat=list(al["matrix"]), ha_mat=list(ha["matrix"]))
        if is_carry_weapon:
            sw = next((e for e in elems if names.get(e["symbol"], "").lower() == "swap_object"), None)
            if sw is not None:
                res["sw_mat"] = list(sw["matrix"])
        else:
            res["back_val"] = 0.0
        return res

    free_l = pick_arm({"arm_upper", "arm_normal"}, -1, False)
    free_r = pick_arm({"arm_upper", "arm_normal", "arm_carry"}, +1, False)
    scimitar_carry = pick_arm({"arm_carry"}, +1, True)
    left_carry = pick_arm({"arm_carry"}, -1, True)

    fl_fr = foot_l_e["frame"]
    fr_fr = foot_r_e["frame"]
    return dict(
        torso_mat=list(torso["matrix"]),
        head_mat=list(head["matrix"]),
        leg_l=dict(
            leg_mat=list(leg_l_e["matrix"]),
            leg_frame=leg_l_e["frame"],
            foot_mat=list(foot_l_e["matrix"]),
            foot_frame=fl_fr,
            depth=0.0,
            foot_in_front=fl_fr >= 22,
            sole_y=_foot_sole_y(foot_l_e["matrix"], fl_fr),
        ),
        leg_r=dict(
            leg_mat=list(leg_r_e["matrix"]),
            leg_frame=leg_r_e["frame"],
            foot_mat=list(foot_r_e["matrix"]),
            foot_frame=fr_fr,
            depth=0.0,
            foot_in_front=fr_fr >= 22,
            sole_y=_foot_sole_y(foot_r_e["matrix"], fr_fr),
        ),
        free_l=free_l,
        free_r=free_r,
        normal_l=free_l,
        normal_r=free_r,
        scimitar_carry=scimitar_carry,
        left_carry=left_carry,
    )


def _blend_mat(m0: list[float], m1: list[float], t: float) -> list[float]:
    """Blend two 2D affine matrices with exact 0.000px endpoint fidelity."""
    if t <= 1e-7:
        return list(m0)
    if t >= 1.0 - 1e-7:
        return list(m1)
    d0 = _decomp(m0)
    d1 = _decomp(m1)
    flip = d0["flip_x"] if t < 0.5 else d1["flip_x"]
    tx = _lerp(d0["tx"], d1["tx"], t)
    ty = _lerp(d0["ty"], d1["ty"], t)
    sx = _lerp(d0["sx"], d1["sx"], t)
    sy = _lerp(d0["sy"], d1["sy"], t)
    rot = _lerp_angle_deg(d0["rot_y"], d1["rot_y"], t)
    return _make_mat(tx, ty, sx, sy, rot, flip_x=flip)


def _blend_arm_chain(a0: dict | None, a1: dict | None, t: float, is_carry: bool = False) -> dict | None:
    """Blend an articulated arm chain with exact 0.000px endpoint & intermediate joint locking!"""
    if a0 is None:
        return copy.deepcopy(a1)
    if a1 is None:
        return copy.deepcopy(a0)
    if t <= 1e-7:
        return copy.deepcopy(a0)
    if t >= 1.0 - 1e-7:
        return copy.deepcopy(a1)

    # Interpolate actual local joint offsets so t=0 matches a0 and t=1 matches a1 to 0.000px!
    el_loc0 = _to_local(a0["au_mat"], a0["al_mat"][4], a0["al_mat"][5])
    el_loc1 = _to_local(a1["au_mat"], a1["al_mat"][4], a1["al_mat"][5])
    wr_loc0 = _to_local(a0["al_mat"], a0["ha_mat"][4], a0["ha_mat"][5])
    wr_loc1 = _to_local(a1["al_mat"], a1["ha_mat"][4], a1["ha_mat"][5])

    au_mat = _blend_mat(a0["au_mat"], a1["au_mat"], t)
    elbow = _from_local(au_mat, _lerp(el_loc0[0], el_loc1[0], t), _lerp(el_loc0[1], el_loc1[1], t))

    al_raw = _blend_mat(a0["al_mat"], a1["al_mat"], t)
    al_raw[4], al_raw[5] = elbow[0], elbow[1]

    wrist = _from_local(al_raw, _lerp(wr_loc0[0], wr_loc1[0], t), _lerp(wr_loc0[1], wr_loc1[1], t))
    ha_raw = _blend_mat(a0["ha_mat"], a1["ha_mat"], t)
    ha_raw[4], ha_raw[5] = wrist[0], wrist[1]

    out = dict(au_mat=au_mat, al_mat=al_raw, ha_mat=ha_raw)
    if is_carry and "sw_mat" in a0 and "sw_mat" in a1:
        sw_loc0 = _to_local(a0["ha_mat"], a0["sw_mat"][4], a0["sw_mat"][5])
        sw_loc1 = _to_local(a1["ha_mat"], a1["sw_mat"][4], a1["sw_mat"][5])
        sw_pos = _from_local(ha_raw, _lerp(sw_loc0[0], sw_loc1[0], t), _lerp(sw_loc0[1], sw_loc1[1], t))
        sw_raw = _blend_mat(a0["sw_mat"], a1["sw_mat"], t)
        sw_raw[4], sw_raw[5] = sw_pos[0], sw_pos[1]
        out["sw_mat"] = sw_raw
    else:
        out["back_val"] = _lerp(a0.get("back_val", 0.0), a1.get("back_val", 0.0), t)
    return out


def _blend_leg_chain(l0: dict, l1: dict, t: float) -> dict:
    """Turn the idle boot inward, then blend the planted heel into the stride."""
    if t <= 0.0:
        return l0
    if t >= 1.0:
        return l1

    if l0["foot_frame"] != 3 and l1["foot_frame"] != 3:
        # Both poses are ankle-centred. Interpolate the hip and the planted
        # heel independently, then aim the shin at the new ankle each frame.
        hip = tuple(_lerp(l0["leg_mat"][i], l1["leg_mat"][i], t) for i in (4, 5))
        foot = _blend_mat(l0["foot_mat"], l1["foot_mat"], t)
        width = _lerp(math.hypot(*l0["leg_mat"][:2]), math.hypot(*l1["leg_mat"][:2]), t)
        near = l0 if t < 0.5 else l1
        return dict(
            leg_mat=_aim_bone_mat(hip, foot[4:6], _REAR_ANKLE, width, _mat_det(foot) < 0, 0.0, 0.5, 1.2),
            leg_frame=near["leg_frame"], foot_mat=foot, foot_frame=near["foot_frame"],
            depth=_lerp(l0["depth"], l1["depth"], t), foot_in_front=True,
            sole_y=_lerp(l0["sole_y"], l1["sole_y"], t),
        )

    idle, run, w = (l0, l1, t) if l0["foot_frame"] == 3 else (l1, l0, 1.0 - t)
    flip = _mat_det(run["foot_mat"]) < 0.0
    sole_y = _lerp(idle["sole_y"], run["sole_y"], w)
    hip0 = _from_local(idle["leg_mat"], *LEG3_VIS_TOP)
    tip0 = _from_local(idle["leg_mat"], *LEG3_VIS_BOT)
    hip = tuple(_lerp(hip0[i], run["leg_mat"][4 + i], w) for i in (0, 1))
    ax = _lerp(tip0[0], run["foot_mat"][4], w)
    if w < 0.35:
        # Keep the idle artwork and its ankle registration as the feet turn in.
        turn = _smoothstep(w / 0.35)
        foot = _make_mat(0.0, 0.0, _lerp(1.1, 0.76, turn), _lerp(1.1, 0.92, turn),
                         (-54.0 if flip else 54.0) * turn, flip)
        xs = [_from_local(foot, x, y)[0] for x, y in _FOOT3_HULL]
        foot[4] = _lerp(idle["foot_mat"][4] + ax - tip0[0], ax - (min(xs) + max(xs)) / 2, turn)
        foot[5] = sole_y - _foot_sole_y(foot, 3)
        leg = list(idle["leg_mat"])
        leg[4] += ax - tip0[0]
        leg[5] += sole_y - idle["sole_y"]
        return dict(idle, leg_mat=leg, foot_mat=foot, sole_y=sole_y)

    scale = _lerp(1.0, abs(run["foot_mat"][0]), w)
    ankle = (ax, sole_y - _REAR_SOLE_Y * scale)
    return dict(
        leg_mat=_aim_bone_mat(hip, ankle, _REAR_ANKLE, scale, flip, 0.0, 0.5, 1.2),
        leg_frame=24 if w < 0.6 else run["leg_frame"],
        foot_mat=_make_mat(*ankle, scale, scale, 0.0, flip),
        foot_frame=22 if w < 0.6 else run["foot_frame"],
        depth=run["depth"] * w,
        foot_in_front=True,
        sole_y=sole_y,
    )


def _blend_poses(p0: dict, p1: dict, t: float) -> dict:
    torso_mat = _blend_mat(p0["torso_mat"], p1["torso_mat"], t)
    head_mat = _blend_mat(p0["head_mat"], p1["head_mat"], t)
    return dict(
        torso_mat=torso_mat,
        head_mat=head_mat,
        leg_l=_blend_leg_chain(p0["leg_l"], p1["leg_l"], t),
        leg_r=_blend_leg_chain(p0["leg_r"], p1["leg_r"], t),
        free_l=_blend_arm_chain(p0.get("free_l"), p1.get("free_l"), t, is_carry=False),
        free_r=_blend_arm_chain(p0.get("free_r"), p1.get("free_r"), t, is_carry=False),
        normal_l=_blend_arm_chain(p0["normal_l"], p1["normal_l"], t),
        normal_r=_blend_arm_chain(p0["normal_r"], p1["normal_r"], t),
        scimitar_carry=_blend_arm_chain(p0.get("scimitar_carry"), p1.get("scimitar_carry"), t, is_carry=True),
        left_carry=_blend_arm_chain(p0.get("left_carry"), p1.get("left_carry"), t, is_carry=True),
    )


def _apply_pose_to_frame(frame: dict, names: dict[int, str], pose: dict) -> None:
    """Apply target pose onto frame elements, preserving hats, cuffs, exact per-side det signs, and z-order."""
    elems = frame["elements"]
    torso_e = next((e for e in elems if names.get(e["symbol"], "").lower() == "torso"), None)
    head_e = next((e for e in elems if names.get(e["symbol"], "").lower() == "headbase"), None)
    if torso_e is None or head_e is None:
        return

    old_torso_tx, old_torso_ty = torso_e["matrix"][4], torso_e["matrix"][5]
    old_torso_inv = _invert_2x3(torso_e["matrix"])
    old_head_inv = _invert_2x3(head_e["matrix"])
    new_torso_m = pose["torso_mat"]
    new_head_m = pose["head_mat"]
    torso_dx = new_torso_m[4] - old_torso_tx
    torso_dy = new_torso_m[5] - old_torso_ty

    # Record original cuff & arm_upper_skin relative transforms BEFORE updating parent bones
    arm_lowers = [e for e in elems if names.get(e["symbol"], "").lower() == "arm_lower"]
    cuff_info: dict[int, tuple[int, tuple[float, float, float, float, float, float], list[float]]] = {}
    for e in elems:
        if names.get(e["symbol"], "").lower() == "arm_lower_cuff":
            ln = names.get(e["layer"], "").lower()
            cands = [al for al in arm_lowers if names.get(al["layer"], "").lower() == ln]
            if cands:
                parent_al = min(cands, key=lambda al: math.hypot(al["matrix"][4] - e["matrix"][4], al["matrix"][5] - e["matrix"][5]))
                cuff_info[id(e)] = (id(parent_al), _invert_2x3(parent_al["matrix"]), list(e["matrix"]))

    arm_uppers = [e for e in elems if names.get(e["symbol"], "").lower() == "arm_upper"]
    aus_info: dict[int, tuple[int, tuple[float, float, float, float, float, float], list[float]]] = {}
    for e in elems:
        if names.get(e["symbol"], "").lower() == "arm_upper_skin":
            ln = names.get(e["layer"], "").lower()
            cands = [au for au in arm_uppers if names.get(au["layer"], "").lower() == ln]
            if cands:
                parent_au = min(cands, key=lambda au: math.hypot(au["matrix"][4] - e["matrix"][4], au["matrix"][5] - e["matrix"][5]))
                aus_info[id(e)] = (id(parent_au), _invert_2x3(parent_au["matrix"]), list(e["matrix"]))

    # 1. Transform torso-group & head-group rigidly; translate tail cleanly with torso root (no 160px lever-arm jump!)
    for e in elems:
        sn = names.get(e["symbol"], "").lower()
        if sn == "tail":
            e["matrix"][4] += torso_dx
            e["matrix"][5] += torso_dy
        elif _is_torso_sym(sn):
            e["matrix"] = _mat_mul_affine(new_torso_m, old_torso_inv, e["matrix"])
        elif _is_head_sym(sn):
            e["matrix"] = _mat_mul_affine(new_head_m, old_head_inv, e["matrix"])

    # 2. Update legs & feet
    legs = [e for e in elems if names.get(e["symbol"], "").lower() == "leg"]
    feet = [e for e in elems if names.get(e["symbol"], "").lower() == "foot"]
    lskins = [e for e in elems if names.get(e["symbol"], "").lower() == "leg_skin"]
    fskins = [e for e in elems if names.get(e["symbol"], "").lower() == "foot_skin"]

    leg_l_e = next((e for e in legs if _mat_det(e["matrix"]) > 0), legs[0] if legs else None)
    leg_r_e = next((e for e in legs if _mat_det(e["matrix"]) < 0), legs[-1] if len(legs) > 1 else None)
    foot_l_e = next((e for e in feet if _mat_det(e["matrix"]) > 0), feet[0] if len(feet) >= 1 else None)
    foot_r_e = next((e for e in feet if _mat_det(e["matrix"]) < 0), feet[1] if len(feet) >= 2 else None)

    def _set_mat_exact(e: dict, target_m: list[float]) -> None:
        m = list(target_m)
        m[6] = e["matrix"][6]
        e["matrix"] = m

    def _set_mat_preserve_det(e: dict, target_m: list[float]) -> None:
        orig_neg = (_mat_det(e["matrix"]) < 0.0)
        targ_neg = (_mat_det(target_m) < 0.0)
        m = list(target_m)
        if orig_neg != targ_neg:
            m[0] = -m[0]
            m[1] = -m[1]
        m[6] = e["matrix"][6]
        e["matrix"] = m

    if leg_l_e is not None:
        leg_l_e["frame"] = pose["leg_l"]["leg_frame"]
        _set_mat_preserve_det(leg_l_e, pose["leg_l"]["leg_mat"])
    if leg_r_e is not None:
        leg_r_e["frame"] = pose["leg_r"]["leg_frame"]
        _set_mat_preserve_det(leg_r_e, pose["leg_r"]["leg_mat"])
    if foot_l_e is not None:
        foot_l_e["frame"] = pose["leg_l"]["foot_frame"]
        _set_mat_preserve_det(foot_l_e, pose["leg_l"]["foot_mat"])
    if foot_r_e is not None:
        foot_r_e["frame"] = pose["leg_r"]["foot_frame"]
        _set_mat_preserve_det(foot_r_e, pose["leg_r"]["foot_mat"])
    if len(lskins) >= 1 and leg_l_e is not None:
        _set_mat_preserve_det(lskins[0], pose["leg_l"]["leg_mat"])
    if len(lskins) >= 2 and leg_r_e is not None:
        _set_mat_preserve_det(lskins[1], pose["leg_r"]["leg_mat"])
    if len(fskins) >= 1 and foot_l_e is not None:
        _set_mat_preserve_det(fskins[0], pose["leg_l"]["foot_mat"])
    if len(fskins) >= 2 and foot_r_e is not None:
        _set_mat_preserve_det(fskins[1], pose["leg_r"]["foot_mat"])

    # 3. Classify and update ALL arm chains
    elem_role: dict[int, tuple[str, str]] = {}
    updated_parent_mats: dict[int, list[float]] = {}

    def assign_chain(
        au_list: list[dict],
        al_e: dict | None,
        ha_e: dict | None,
        sw_e: dict | None,
        arm_pose: dict | None,
        tag: str,
        exact_det: bool = False,
    ) -> None:
        if arm_pose is None:
            return
        setter = _set_mat_exact if exact_det else _set_mat_preserve_det
        for au in au_list:
            setter(au, arm_pose["au_mat"])
            updated_parent_mats[id(au)] = au["matrix"]
            elem_role[id(au)] = (tag, "arm_upper")
        if al_e is not None:
            setter(al_e, arm_pose["al_mat"])
            updated_parent_mats[id(al_e)] = al_e["matrix"]
            elem_role[id(al_e)] = (tag, "arm_lower")
        if ha_e is not None:
            setter(ha_e, arm_pose["ha_mat"])
            elem_role[id(ha_e)] = (tag, "hand")
        if sw_e is not None and "sw_mat" in arm_pose:
            setter(sw_e, arm_pose["sw_mat"])
            elem_role[id(sw_e)] = (tag, "swap_object")

    def find_es(sym_l: str, lay_l: str | None = None):
        return [
            e for e in elems
            if names.get(e["symbol"], "").lower() == sym_l
            and (lay_l is None or names.get(e["layer"], "").lower() == lay_l)
        ]

    # 3a. Non-ARM_carry / Non-ARM_normal free arm (layers arm_upper, arm_lower, hand)
    plain_aus = find_es("arm_upper", "arm_upper")
    plain_als = find_es("arm_lower", "arm_lower")
    plain_has = find_es("hand", "hand")
    if plain_aus:
        is_left_plain = (plain_aus[0]["matrix"][4] < 0.0)
        assign_chain(
            plain_aus,
            plain_als[0] if plain_als else None,
            plain_has[0] if plain_has else None,
            None,
            pose["free_l"] if is_left_plain else pose["free_r"],
            "free_l" if is_left_plain else "free_r",
            exact_det=True,
        )

    # 3b. ARM_normal arms:
    #   - If 2 arms exist (carry/weapon pre/loop/pst[0..4]): there is ONE det>0 slot and ONE det<0 slot
    #     for arm_upper, arm_lower, and hand. Match each arm to the slot with matching target det sign so
    #     ZERO elements flip det sign AND sleeves match idle_loop[0] exactly (L=det>0, R=det<0)!
    #   - If 1 arm exists (carry/weapon pst[5..7]): it is the left arm (x<0, already det>0!).
    norm_aus = find_es("arm_upper", "arm_normal")
    norm_als = find_es("arm_lower", "arm_normal")
    norm_has = find_es("hand", "arm_normal")
    if len(norm_aus) >= 2:
        def pick_by_det(pool: list[dict], want_neg: bool) -> dict | None:
            if not pool:
                return None
            match = next((e for e in pool if (_mat_det(e["matrix"]) < 0.0) == want_neg), None)
            return match if match is not None else pool[0]

        used_au: set[int] = set()
        used_al: set[int] = set()
        used_ha: set[int] = set()
        for tag, apose in (("free_l_norm", pose["normal_l"]), ("free_r_norm", pose["normal_r"])):
            if apose is None:
                continue
            rem_au = [e for e in norm_aus if id(e) not in used_au]
            rem_al = [e for e in norm_als if id(e) not in used_al]
            rem_ha = [e for e in norm_has if id(e) not in used_ha]
            au_e = pick_by_det(rem_au, _mat_det(apose["au_mat"]) < 0.0)
            al_e = pick_by_det(rem_al, _mat_det(apose["al_mat"]) < 0.0)
            ha_e = pick_by_det(rem_ha, _mat_det(apose["ha_mat"]) < 0.0)
            if au_e is not None:
                used_au.add(id(au_e))
            if al_e is not None:
                used_al.add(id(al_e))
            if ha_e is not None:
                used_ha.add(id(ha_e))
            assign_chain([au_e] if au_e else [], al_e, ha_e, None, apose, tag, exact_det=True)
    elif len(norm_aus) == 1:
        is_left_n = (norm_aus[0]["matrix"][4] < 0.0)
        assign_chain(
            norm_aus,
            norm_als[0] if norm_als else None,
            norm_has[0] if norm_has else None,
            None,
            pose["normal_l"] if is_left_n else pose["normal_r"],
            "free_l_norm" if is_left_n else "free_r_norm",
            exact_det=True,
        )

    # 3c. ARM_carry weapon/item holding arm (frame == 1 upper/lower, frame == 4 hand, swap_object)
    carry_aus_w = [e for e in find_es("arm_upper", "arm_carry") if e["frame"] == 1]
    carry_als_w = [e for e in find_es("arm_lower", "arm_carry") if e["frame"] == 1]
    carry_has_w = [e for e in find_es("hand", "arm_carry") if e["frame"] == 4]
    carry_sws = find_es("swap_object", "arm_carry")
    if carry_aus_w:
        is_right_scim = (carry_aus_w[0]["matrix"][4] > 0.0)
        cpose = pose["scimitar_carry"] if is_right_scim else pose["left_carry"]
        ctag = "scimitar_carry" if is_right_scim else "left_carry"
        assign_chain(
            carry_aus_w,
            carry_als_w[0] if carry_als_w else None,
            carry_has_w[0] if carry_has_w else None,
            carry_sws[0] if carry_sws else None,
            cpose,
            ctag,
            exact_det=False,
        )
        if carry_sws and cpose and "sw_mat" in cpose:
            for lo in find_es("lantern_overlay"):
                _set_mat_preserve_det(lo, carry_sws[0]["matrix"])

    # 3d. ARM_carry free right arm (frame == 0 upper/lower, hand:25 on carry/weapon pre/loop/pst[0..4])
    # Uses exact idle-matched right-arm det signs (au/al det<0, ha det>0) so pre[0] matches idle_loop[0]
    # to 0.00px visually and pst[4]->pst[5] has zero sleeve-flip pop!
    carry_aus_f = [e for e in find_es("arm_upper", "arm_carry") if e["frame"] == 0]
    carry_als_f = [e for e in find_es("arm_lower", "arm_carry") if e["frame"] == 0]
    carry_has_f = [e for e in find_es("hand", "arm_carry") if e["frame"] != 4]
    if carry_aus_f:
        is_left_cf = (carry_aus_f[0]["matrix"][4] < 0.0)
        assign_chain(
            carry_aus_f,
            carry_als_f[0] if carry_als_f else None,
            carry_has_f[0] if carry_has_f else None,
            None,
            pose["free_l"] if is_left_cf else pose["free_r"],
            "free_l_carry" if is_left_cf else "free_r_carry",
            exact_det=True,
        )

    # 3e. Re-lock all arm_upper_skin & arm_lower_cuff strictly to their updated parent bones
    for e in elems:
        eid = id(e)
        if eid in aus_info:
            pid, p_inv, orig_m = aus_info[eid]
            if pid in updated_parent_mats:
                e["matrix"] = _mat_mul_affine(updated_parent_mats[pid], p_inv, orig_m)
                if pid in elem_role:
                    elem_role[eid] = (elem_role[pid][0], "arm_upper_skin")
        elif eid in cuff_info:
            pid, p_inv, orig_m = cuff_info[eid]
            if pid in updated_parent_mats:
                e["matrix"] = _mat_mul_affine(updated_parent_mats[pid], p_inv, orig_m)
                if pid in elem_role:
                    elem_role[eid] = (elem_role[pid][0], "arm_lower_cuff")

    # 4. Clean 2.5D back-view z-order sorting (index 0 = frontmost, index N-1 = backmost)
    depth_l = pose["leg_l"].get("depth", 0.0)
    depth_r = pose["leg_r"].get("depth", 0.0)
    l_closer = (depth_l >= depth_r)
    l_foot_front = pose["leg_l"].get("foot_in_front", False)
    r_foot_front = pose["leg_r"].get("foot_in_front", False)

    def sort_key(pair: tuple[int, dict]) -> tuple[float, int]:
        orig_idx, e = pair
        sn = names.get(e["symbol"], "").lower()
        eid = id(e)

        if sn == "lantern_overlay":
            return (0.0, orig_idx)
        if sn == "tail":
            return (1.0, orig_idx)
        if sn in ("swap_body_tall", "swap_hat", "swap_hat_helmet", "swap_hat_top", "hairpigtails", "swap_body", "hair_hat", "hair", "skirt"):
            return (2.0, orig_idx)
        if sn == "torso":
            return (10.0, orig_idx)
        if sn in ("torso_skin", "torso_pelvis"):
            return (11.0, orig_idx)

        if eid in elem_role:
            tag, part = elem_role[eid]
            if tag in ("scimitar_carry", "left_carry"):
                if part == "arm_upper":
                    return (14.0, orig_idx)
                if part == "arm_upper_skin":
                    return (14.5, orig_idx)
                if part == "hand":
                    return (60.0, orig_idx)
                if part == "arm_lower_cuff":
                    return (61.0, orig_idx)
                if part == "arm_lower":
                    return (62.0, orig_idx)
                if part == "swap_object":
                    return (63.0, orig_idx)
            else:
                group = "normal" if tag.endswith("_norm") else "free"
                side = "l" if tag.startswith("free_l") else "r"
                bval = pose[f"{group}_{side}"]["back_val"]
                if part == "arm_upper":
                    return (13.0 if bval >= 0.0 else 15.0, orig_idx)
                if part == "arm_upper_skin":
                    return (13.5 if bval >= 0.0 else 15.5, orig_idx)
                if bval > 0.15:
                    if part == "hand":
                        return (16.0, orig_idx)
                    if part == "arm_lower_cuff":
                        return (16.5, orig_idx)
                    if part == "arm_lower":
                        return (17.0, orig_idx)
                else:
                    if part == "hand":
                        return (50.0, orig_idx)
                    if part == "arm_lower_cuff":
                        return (51.0, orig_idx)
                    if part == "arm_lower":
                        return (52.0, orig_idx)

        if e is leg_l_e or (len(lskins) >= 1 and e is lskins[0]):
            base = 20.0 if l_closer else 30.0
            return (base + (2.0 if l_foot_front else 0.0), orig_idx)
        if e is foot_l_e or (len(fskins) >= 1 and e is fskins[0]):
            base = 20.0 if l_closer else 30.0
            return (base + (0.0 if l_foot_front else 2.0), orig_idx)
        if e is leg_r_e or (len(lskins) >= 2 and e is lskins[1]):
            base = 20.0 if not l_closer else 30.0
            return (base + (2.0 if r_foot_front else 0.0), orig_idx)
        if e is foot_r_e or (len(fskins) >= 2 and e is fskins[1]):
            base = 20.0 if not l_closer else 30.0
            return (base + (0.0 if r_foot_front else 2.0), orig_idx)

        if sn in ("headbase_hat", "headbase", "beard", "beard_skin", "face", "cheeks", "swap_face"):
            return (40.0, orig_idx)

        return (45.0, orig_idx)

    indexed = list(enumerate(elems))
    indexed.sort(key=sort_key)
    new_elems = [e for _, e in indexed]
    n = len(new_elems)
    for idx, e in enumerate(new_elems):
        e["matrix"][6] = 10.0 * idx / n - 5.0
    frame["elements"] = new_elems


def _detect_clip_kind(clip_name: str) -> tuple[str, str]:
    base = clip_name
    for suf in ("_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf"):
        if base.endswith(suf):
            base = base[: -len(suf)]
            break
    if base.startswith("wili_scimitar_run_"):
        kind = "scimitar"
    elif base.startswith("wili_carry_run_"):
        kind = "carry"
    elif base.startswith("wili_weapon_run_"):
        kind = "weapon"
    else:
        return ("", "")

    if base.endswith("_pre"):
        return (kind, "pre")
    if base.endswith("_loop"):
        return (kind, "loop")
    if base.endswith("_pst"):
        return (kind, "pst")
    return ("", "")


def apply_back_run_clip(clip: dict, names: dict[int, str], idle_ref_frame: dict | None = None) -> dict:
    """Transform a back-facing (facing=2) running clip in-place and return it."""
    if clip.get("facing") != 2:
        return clip
    clip_kind, phase_kind = _detect_clip_kind(clip.get("name", ""))
    if not clip_kind:
        return clip

    frames = clip["frames"]
    nframes = len(frames)
    if nframes == 0:
        return clip

    if phase_kind == "loop":
        for fi, fr in enumerate(frames):
            u = fi / float(nframes)
            pose = _compute_run_loop_pose(u, clip_kind)
            _apply_pose_to_frame(fr, names, pose)
        return clip

    loop0_pose = _compute_run_loop_pose(0.0, clip_kind)

    if phase_kind == "pre":
        if idle_ref_frame is not None:
            idle_pose = _extract_pose_from_frame(idle_ref_frame, names, clip_kind)
        else:
            idle_pose = _extract_pose_from_frame(frames[0], names, clip_kind)
        for fi, fr in enumerate(frames):
            t = _smoothstep(fi / float(max(1, nframes)))
            pose = _blend_poses(idle_pose, loop0_pose, t)
            _apply_pose_to_frame(fr, names, pose)
        return clip

    if phase_kind == "pst":
        if idle_ref_frame is not None:
            idle_pose = _extract_pose_from_frame(idle_ref_frame, names, clip_kind)
        else:
            idle_pose = _extract_pose_from_frame(frames[-1], names, clip_kind)
        for fi, fr in enumerate(frames):
            t = _smoothstep(fi / float(max(1, nframes - 1)))
            pose = _blend_poses(loop0_pose, idle_pose, t)
            _apply_pose_to_frame(fr, names, pose)
        return clip

    return clip
