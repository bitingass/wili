"""Polish Wili's held-scimitar animations in anim/wili_body_fit.zip and anim/wili_scimitar_attack.zip.

Applies three coordinated geometric adjustments across Wili's held-scimitar clips
(pure Python 3.12 stdlib, zero third-party dependencies):
  1. Front (facing=8) and back (facing=2) upright straightening: removes the
     crooked static ~3 deg torso/head lean and wide running tilt wobble so Wili
     stays upright on her feet plumb line (matching native idle_loop/walk/run),
     while preserving exact 0.00px boundary continuity into and out of attacks.
  2. Weapon-holding arm (layer ARM_carry) proportions across facings 8, 5, 2:
     lengthens arm_upper / arm_upper_skin by +10% and shortens the stretched
     arm_lower / arm_lower_cuff to natural proportions, keeping shoulder ->
     elbow -> wrist -> cuff -> hand -> swap_object seamlessly connected with
     no det flips, clear eyes/mask, and blade tip clear of the ground plane.
  3. Front (facing=8) and back (facing=2) running legs (wili_scimitar_run_pre,
     wili_scimitar_run_loop, wili_scimitar_run_pst): shortens legs by -10%
     along the bone axis while re-anchoring feet cleanly to ankles and
     applying a gentle ground-plane drop so feet neither float nor sink.

IMPORTANT:
  Upper-arm lengthening (+10%) and running-leg shortening (-10%) are relative
  transforms. Always supply pristine pre-polish baseline archives via
  --body-fit-source / --attack-source if re-tuning, to avoid compounding.

Usage:
    python3 art/tools/build_wili_scimitar_polish.py \
        --body-fit-source path/to/orig_body_fit.zip \
        --attack-source path/to/orig_scimitar_attack.zip \
        --body-fit-out path/to/polished_body_fit.zip \
        --attack-out path/to/polished_attack.zip

    python3 art/tools/build_wili_scimitar_polish.py \
        --body-fit-source path/to/orig_body_fit.zip \
        --attack-source path/to/orig_scimitar_attack.zip \
        --in-place --update-manifest
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import struct
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build_wili_hold_pickup import hash_name, parse_anim, patch_body_fit

ROOT = Path(__file__).resolve().parents[2]
BODY_FIT_ZIP = ROOT / "anim/wili_body_fit.zip"
ATTACK_ZIP = ROOT / "anim/wili_scimitar_attack.zip"
ATTACK_SOURCE_BIN = ROOT / "art/source/anim/wili_scimitar_attack/anim.bin"
MANIFEST_JSON = ROOT / "art/source/manifest.json"

BODY_FIT_BANK_HASH = hash_name("wili_body_fit")
WILSON_BANK_HASH = hash_name("wilson")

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
    "tail",
}
ARM_SYMS = {
    "arm_upper",
    "arm_upper_skin",
    "arm_lower",
    "arm_lower_skin",
    "arm_lower_cuff",
    "hand",
    "hand_skin",
    "swap_object",
    "lantern_overlay",
}

# Upright posture targets: (target_torso_tilt_deg, target_torso_tx, target_head_tilt_deg, target_head_tx)
# Measured from native idle_loop / wili_scimitar_atk_pre f0 in each bank.
POSTURE_TARGETS_BODY_FIT = {
    8: (0.0, 0.77, 0.0, -1.30),
    2: (0.0, 0.94, -3.52, -3.25),
}
POSTURE_TARGETS_WILSON = {
    8: (0.0, 0.70, 0.0, 2.00),
    2: (0.0, 0.85, -3.52, -2.95),
}

# Weapon-holding arm (ARM_carry) specs in wili_body_fit (1.10x) space:
# (target_lo_sy, up_lift_deg, lo_lift_deg, hand_rot_deg)
# Note: f=2 originally started much shorter (0.709 vs 0.884 on f=8) and angled up under hair
# behind swap_object, so f=2 uses 1.24x upper scale (bringing idle up_sy to ~0.88), gentle
# outward/downward elbow pose (+14 deg), and proper 3D back-view z-order (arm_upper in front of blade).
ARM_UPPER_SCALE = {
    8: 1.10,
    5: 1.10,
    2: 1.24,
}
ARM_CARRY_SPEC_BODY_FIT = {
    8: (1.18, 5.0, -5.0, 8.0),
    5: (1.12, -10.0, -9.0, 0.0),
    2: (1.13, 14.0, -2.0, 0.0),
}
BACK_CARRY_SH_OFFSET_BODY_FIT = (3.0, 2.5)
WILSON_SCALE_INV = 1.0 / 1.10

# Front/back running leg shortening & ground-plane drop (wili_body_fit space)
RUN_LEG_SCALE = 0.90
RUN_GROUND_DROP_DY = 3.0

# Lower the weapon-holding arm shoulder while running (wili_body_fit space).
# Note: f=2 already applies BACK_CARRY_SH_OFFSET_BODY_FIT (+2.5 dy) and +14 deg downward
# upper-arm pose, which keeps the running shoulder level with the free shoulder without extra drop.
RUN_CARRY_SHOULDER_DROP_DY = {
    8: 9.0,
    5: 8.0,
    2: 0.0,
}

# Back-of-hand fist sprite frame (hand:2, 48x40) replacing palm-facing hand:1 on front (8) & side (5)
BACK_HAND_FRAME = 2

# Increase arm & leg swing frequency by +15% (30.0 -> 34.5 fps) on held-scimitar locomotion clips
GAIT_FPS_MULT = 1.15
GAIT_SPEED_CLIPS = {
    "wili_scimitar_walk_pre",
    "wili_scimitar_walk_loop",
    "wili_scimitar_walk_pst",
    "wili_scimitar_run_pre",
    "wili_scimitar_run_loop",
    "wili_scimitar_run_pst",
}

POLISHED_CLIPS = {
    "wili_scimitar_idle_loop",
    "wili_scimitar_walk_pre",
    "wili_scimitar_walk_loop",
    "wili_scimitar_walk_pst",
    "wili_scimitar_run_pre",
    "wili_scimitar_run_loop",
    "wili_scimitar_run_pst",
    "wili_scimitar_item_out",
    "wili_scimitar_pickup_pst",
    "wili_scimitar_guard_atk_pre",
    "wili_scimitar_guard_atk",
    "wili_scimitar_spin_atk",
}

# All direct Wili scimitar clips that should display the back-of-hand fist (hand:2) on f=8 & f=5.
# (wili_scimitar_hold_pickup* automatically inherit hand:2 when rebuilt from idle_loop.)
BACK_HAND_CLIPS = POLISHED_CLIPS | {
    "wili_scimitar_pickup",
    "wili_scimitar_pickup_lag",
    "wili_scimitar_chain_atk_pre",
    "wili_scimitar_spin_atk_pre",
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _is_head_sym(sym: str) -> bool:
    return sym in HEAD_SYMS or sym.startswith(("swap_hat_", "swap_face_", "beard_", "hair_"))


def _is_torso_sym(sym: str) -> bool:
    return sym in TORSO_SYMS or sym.startswith("swap_body_")


def _rot2(deg: float, x: float, y: float) -> tuple[float, float]:
    rad = math.radians(deg)
    cs, sn = math.cos(rad), math.sin(rad)
    return cs * x - sn * y, sn * x + cs * y


def _mat_tilt_y(m: list[float]) -> float:
    return math.degrees(math.atan2(-m[2], m[3]))


def _to_local(m: list[float], wx: float, wy: float) -> tuple[float, float]:
    a, b, c, d, tx, ty, _ = m
    det = a * d - b * c
    if abs(det) < 1e-9:
        return 0.0, 0.0
    dx, dy = wx - tx, wy - ty
    return (d * dx - c * dy) / det, (-b * dx + a * dy) / det


def _from_local(m: list[float], lx: float, ly: float) -> tuple[float, float]:
    a, b, c, d, tx, ty, _ = m
    return tx + a * lx + c * ly, ty + b * lx + d * ly


def _rot_elem_around(e: dict, deg: float, px: float, py: float, dx_shift: float = 0.0, dy_shift: float = 0.0) -> None:
    a, b, c, d, tx, ty, z = e["matrix"]
    rad = math.radians(deg)
    cs, sn = math.cos(rad), math.sin(rad)
    na = cs * a - sn * b
    nb = sn * a + cs * b
    nc = cs * c - sn * d
    nd = sn * c + cs * d
    rx = cs * (tx - px) - sn * (ty - py)
    ry = sn * (tx - px) + cs * (ty - py)
    e["matrix"] = [na, nb, nc, nd, px + rx + dx_shift, py + ry + dy_shift, z]


def _realign_bone_keep_width(
    e: dict,
    old_start: tuple[float, float],
    old_end: tuple[float, float],
    new_start: tuple[float, float],
    new_end: tuple[float, float],
    exact_sy_mult: float | None = None,
) -> None:
    """Rotate & scale bone along its +Y local axis (col 1) while preserving width (col 0) and det sign."""
    a, b, c, d, tx, ty, z = e["matrix"]
    odx, ody = old_end[0] - old_start[0], old_end[1] - old_start[1]
    ndx, ndy = new_end[0] - new_start[0], new_end[1] - new_start[1]
    olen = max(1e-5, math.hypot(odx, ody))
    nlen = max(1e-5, math.hypot(ndx, ndy))
    deg = math.degrees(math.atan2(ndy, ndx) - math.atan2(ody, odx))
    rad = math.radians(deg)
    cs, sn = math.cos(rad), math.sin(rad)
    ra, rb = cs * a - sn * b, sn * a + cs * b
    rc, rd = cs * c - sn * d, sn * c + cs * d
    sy_scale = exact_sy_mult if exact_sy_mult is not None else (nlen / olen)
    ox, oy = _rot2(deg, tx - old_start[0], ty - old_start[1])
    e["matrix"] = [
        ra,
        rb,
        rc * sy_scale,
        rd * sy_scale,
        new_start[0] + ox * sy_scale,
        new_start[1] + oy * sy_scale,
        z,
    ]


def straighten_frame(
    frame: dict,
    names: dict[int, str],
    facing: int,
    posture_targets: dict[int, tuple[float, float, float, float]],
    weight: float,
) -> None:
    """Straighten upper body & head on front (8) / back (2) facings and re-align legs to grounded feet."""
    if facing not in posture_targets or weight <= 1e-6:
        return
    elems = frame["elements"]
    torso = next((e for e in elems if names.get(e["symbol"], "").lower() == "torso"), None)
    hb = next((e for e in elems if names.get(e["symbol"], "").lower() == "headbase"), None)
    if torso is None or hb is None:
        return

    target_t_tilt, target_t_tx, target_h_tilt, target_h_tx = posture_targets[facing]
    cur_t_tilt = _mat_tilt_y(torso["matrix"])
    cur_t_tx, cur_t_ty = torso["matrix"][4], torso["matrix"][5]
    cur_h_tilt = _mat_tilt_y(hb["matrix"])
    cur_h_tx, cur_h_ty = hb["matrix"][4], hb["matrix"][5]

    dt_torso = (target_t_tilt - cur_t_tilt) * weight
    dx_torso = (target_t_tx - cur_t_tx) * weight
    dt_head = (target_h_tilt - cur_h_tilt) * weight
    dx_head = (target_h_tx - cur_h_tx) * weight

    rx_h, ry_h = _rot2(dt_torso, cur_h_tx - cur_t_tx, cur_h_ty - cur_t_ty)
    dy_head = (cur_t_ty + ry_h) - cur_h_ty

    # Record leg -> foot pairings BEFORE moving torso/hips
    legs = [e for e in elems if names.get(e["symbol"], "").lower() == "leg"]
    lskins = [e for e in elems if names.get(e["symbol"], "").lower() == "leg_skin"]
    feet = [e for e in elems if names.get(e["symbol"], "").lower() == "foot"]
    leg_pairs = []
    for li, leg in enumerate(legs):
        ft = feet[li] if li < len(feet) else None
        if ft is None:
            continue
        lskin = lskins[li] if li < len(lskins) else None
        ltx, lty = leg["matrix"][4], leg["matrix"][5]
        ftx, fty = ft["matrix"][4], ft["matrix"][5]
        rhx, rhy = _rot2(dt_torso, ltx - cur_t_tx, lty - cur_t_ty)
        new_hip = (cur_t_tx + rhx + dx_torso, cur_t_ty + rhy)
        leg_pairs.append((leg, lskin, (ltx, lty), (ftx, fty), new_hip))

    for e in elems:
        sn = names.get(e["symbol"], "").lower()
        ln = names.get(e["layer"], "").lower()
        if _is_torso_sym(sn) or sn in ARM_SYMS or ln in ("arm_carry", "arm_normal", "lantern_overlay"):
            _rot_elem_around(e, dt_torso, cur_t_tx, cur_t_ty, dx_torso, 0.0)
        elif _is_head_sym(sn):
            _rot_elem_around(e, dt_head, cur_h_tx, cur_h_ty, dx_head, dy_head)

    for leg, lskin, old_hip, old_foot, new_hip in leg_pairs:
        _realign_bone_keep_width(leg, old_hip, old_foot, new_hip, old_foot)
        if lskin is not None:
            _realign_bone_keep_width(lskin, old_hip, old_foot, new_hip, old_foot)


def adjust_arm_carry(
    frame: dict,
    names: dict[int, str],
    facing: int,
    arm_specs: dict[int, tuple[float, float, float, float]],
    lo_mult: float,
    weight: float,
    k_upper: float = ARM_UPPER_SCALE,
) -> None:
    """Lengthen ARM_carry upper arm (+10%) and shorten forearm to natural proportions with exact joint locking."""
    if facing not in arm_specs or weight <= 1e-6:
        return
    elems = frame["elements"]
    carry = {
        names.get(e["symbol"], "").lower(): e
        for e in elems
        if names.get(e["layer"], "").lower() == "arm_carry"
    }
    if not {"arm_upper", "arm_lower", "hand"}.issubset(carry):
        return

    u = carry["arm_upper"]
    us = carry.get("arm_upper_skin")
    l = carry["arm_lower"]
    cuff = carry.get("arm_lower_cuff")
    h = carry["hand"]
    sw = carry.get("swap_object")
    lantern = next((e for e in elems if names.get(e["layer"], "").lower() == "lantern_overlay"), None)

    sh = (u["matrix"][4], u["matrix"][5])
    el = (l["matrix"][4], l["matrix"][5])
    wr = (h["matrix"][4], h["matrix"][5])

    cur_lo_sy = math.hypot(l["matrix"][2], l["matrix"][3])
    if cur_lo_sy < 1e-4:
        return

    base_lo_sy, up_lift_deg, lo_lift_deg, hand_rot_deg = arm_specs[facing]
    target_lo_sy = base_lo_sy * lo_mult

    eff_k_up = 1.0 + (k_upper - 1.0) * weight
    desired_k_lo = target_lo_sy / cur_lo_sy
    eff_k_lo = 1.0 + (desired_k_lo - 1.0) * weight

    se_dx, se_dy = el[0] - sh[0], el[1] - sh[1]
    nse_dx, nse_dy = _rot2(up_lift_deg * weight, se_dx * eff_k_up, se_dy * eff_k_up)
    new_el = (sh[0] + nse_dx, sh[1] + nse_dy)

    ew_dx, ew_dy = wr[0] - el[0], wr[1] - el[1]
    new_dx, new_dy = _rot2(lo_lift_deg * weight, ew_dx * eff_k_lo, ew_dy * eff_k_lo)
    new_wr = (new_el[0] + new_dx, new_el[1] + new_dy)

    # Preserve exact cuff local position in arm_lower space before updating arm_lower
    cuff_local = _to_local(l["matrix"], cuff["matrix"][4], cuff["matrix"][5]) if cuff is not None else None

    _realign_bone_keep_width(u, sh, el, sh, new_el, exact_sy_mult=eff_k_up)
    if us is not None:
        _realign_bone_keep_width(us, sh, el, sh, new_el, exact_sy_mult=eff_k_up)

    _realign_bone_keep_width(l, el, wr, new_el, new_wr, exact_sy_mult=eff_k_lo)
    if cuff is not None and cuff_local is not None:
        _realign_bone_keep_width(cuff, el, wr, new_el, new_wr, exact_sy_mult=eff_k_lo)
        cx, cy = _from_local(l["matrix"], cuff_local[0], cuff_local[1])
        cuff["matrix"][4] = cx
        cuff["matrix"][5] = cy

    dwx, dwy = new_wr[0] - wr[0], new_wr[1] - wr[1]
    h_rot = hand_rot_deg * weight
    for obj in (h, sw, lantern):
        if obj is not None:
            obj["matrix"][4] += dwx
            obj["matrix"][5] += dwy
            if abs(h_rot) > 1e-6:
                _rot_elem_around(obj, h_rot, new_wr[0], new_wr[1])


def shorten_run_legs(
    frame: dict,
    names: dict[int, str],
    facing: int,
    weight: float,
    leg_scale: float = RUN_LEG_SCALE,
    ground_drop_dy: float = RUN_GROUND_DROP_DY,
) -> None:
    """Shorten front (8) & back (2) running legs by -10% along col 1, keeping feet locked to ankles and grounded."""
    if facing not in (8, 2) or weight <= 1e-6:
        return
    eff_s = 1.0 + (leg_scale - 1.0) * weight
    elems = frame["elements"]
    legs = [e for e in elems if names.get(e["symbol"], "").lower() == "leg"]
    feet = [e for e in elems if names.get(e["symbol"], "").lower() == "foot"]
    lskins = [e for e in elems if names.get(e["symbol"], "").lower() == "leg_skin"]
    fskins = [e for e in elems if names.get(e["symbol"], "").lower() == "foot_skin"]

    for li, leg in enumerate(legs):
        ft = feet[li] if li < len(feet) else None
        if ft is None:
            continue
        flx, fly = _to_local(leg["matrix"], ft["matrix"][4], ft["matrix"][5])
        leg["matrix"][2] *= eff_s
        leg["matrix"][3] *= eff_s
        if li < len(lskins):
            lskins[li]["matrix"][2] *= eff_s
            lskins[li]["matrix"][3] *= eff_s
        new_fx, new_fy = _from_local(leg["matrix"], flx, fly)
        dfx, dfy = new_fx - ft["matrix"][4], new_fy - ft["matrix"][5]
        ft["matrix"][4] = new_fx
        ft["matrix"][5] = new_fy
        if li < len(fskins):
            fskins[li]["matrix"][4] += dfx
            fskins[li]["matrix"][5] += dfy

    dy = ground_drop_dy * weight
    if abs(dy) > 1e-6:
        for e in elems:
            e["matrix"][5] += dy
        frame["bbox"][1] += dy


def drop_run_carry_shoulder(
    frame: dict,
    names: dict[int, str],
    facing: int,
    weight: float,
    drop_table: dict[int, float],
) -> None:
    """Lower the weapon-holding arm (ARM_carry) smoothly while running so the shoulder sits naturally."""
    dy = drop_table.get(facing, 0.0) * weight
    if abs(dy) <= 1e-6:
        return
    for e in frame["elements"]:
        sym = names.get(e["symbol"], "").lower()
        lay = names.get(e["layer"], "").lower()
        if lay == "arm_carry" or sym == "lantern_overlay":
            e["matrix"][5] += dy


def enhance_back_run_free_arm(
    frame: dict,
    names: dict[int, str],
    facing: int,
    clip_name: str,
    fi: int,
    nframes: int,
    w_run: float,
) -> None:
    """Give the back-facing (f=2) free left upper arm clear forward/backward perspective swing."""
    if facing != 2 or w_run <= 1e-6:
        return
    if clip_name == "wili_scimitar_run_loop":
        phase_idx = float(fi)
        loop_len = float(max(1, nframes))
    else:
        # run_pre blends into run_loop[0]; run_pst blends out of run_loop[0]
        phase_idx = 0.0
        loop_len = 16.0

    phi = 2.0 * math.pi * ((phase_idx - 14.5) / loop_len)
    s = math.cos(phi) * w_run  # >0 backswing toward camera, <0 forward swing away

    elems = frame["elements"]
    au = next(
        (e for e in elems if names.get(e["symbol"], "").lower() == "arm_upper" and names.get(e["layer"], "").lower() == "arm_upper"),
        None,
    )
    aus = next(
        (e for e in elems if names.get(e["symbol"], "").lower() == "arm_upper_skin" and names.get(e["layer"], "").lower() == "arm_upper"),
        None,
    )
    al = next(
        (e for e in elems if names.get(e["symbol"], "").lower() == "arm_lower" and names.get(e["layer"], "").lower() == "arm_lower"),
        None,
    )
    cu = next(
        (e for e in elems if names.get(e["symbol"], "").lower() == "arm_lower_cuff" and names.get(e["layer"], "").lower() == "arm_lower"),
        None,
    )
    ha = next(
        (e for e in elems if names.get(e["symbol"], "").lower() == "hand" and names.get(e["layer"], "").lower() == "hand"),
        None,
    )
    if au is None or al is None:
        return

    sh_x, sh_y = au["matrix"][4], au["matrix"][5]
    old_el_x, old_el_y = al["matrix"][4], al["matrix"][5]

    if s >= 0.0:
        sx_mult = 1.0 + 0.14 * s
        sy_mult = 1.0 + 0.26 * s
        deg = 16.0 * s
    else:
        sx_mult = 1.0 + 0.14 * s
        sy_mult = 1.0 + 0.34 * s
        deg = 14.0 * s

    rad = math.radians(deg)
    cs, sn = math.cos(rad), math.sin(rad)

    def xform_upper(el: dict) -> None:
        a, b, c, d, tx, ty, z = el["matrix"]
        ra, rb = cs * a - sn * b, sn * a + cs * b
        rc, rd = cs * c - sn * d, sn * c + cs * d
        el["matrix"] = [ra * sx_mult, rb * sx_mult, rc * sy_mult, rd * sy_mult, tx, ty, z]

    xform_upper(au)
    if aus is not None:
        xform_upper(aus)

    # Keep forearm, cuff, and hand strictly locked to the moving elbow
    rdx, rdy = _rot2(deg, old_el_x - sh_x, old_el_y - sh_y)
    new_el_x = sh_x + rdx * sy_mult
    new_el_y = sh_y + rdy * sy_mult
    dx_el, dy_el = new_el_x - old_el_x, new_el_y - old_el_y
    for part in (al, cu, ha):
        if part is not None:
            part["matrix"][4] += dx_el
            part["matrix"][5] += dy_el


def swap_carry_hand_to_back(frame: dict, names: dict[int, str], facing: int) -> None:
    """Show the gloved back-of-hand fist (hand:2) instead of palm-side hand:1 on front (8) & side (5)."""
    if facing not in (8, 5):
        return
    for e in frame["elements"]:
        if (
            names.get(e["symbol"], "").lower() == "hand"
            and names.get(e["layer"], "").lower() == "arm_carry"
            and e["frame"] == 1
        ):
            e["frame"] = BACK_HAND_FRAME


def fix_back_arm_draw_order(frame: dict, names: dict[int, str], facing: int) -> None:
    """Fix back-view (facing 2) arm draw order in DST's element array and re-normalize monotonic z.

    DST renders elements in reverse array order (index 0 = frontmost, index N-1 = backmost),
    not by re-sorting on matrix[6] at runtime. Native DST f=2 clips place both upper arms right
    behind torso/torso_pelvis (under the back cape) and in front of their forearms, hands, and
    swap_object. Preserve any frame where an arm is intentionally in front of torso (e.g. spin_atk).
    """
    if facing != 2:
        return
    elems = frame["elements"]
    if not elems:
        return

    torso_zs = [
        e["matrix"][6]
        for e in elems
        if names.get(e["symbol"], "").lower() in ("torso", "torso_pelvis")
    ]
    if not torso_zs:
        return
    torso_z = max(torso_zs)

    # Anchor for behind-body forearms/hands/weapon: strictly after head/beard/legs/feet
    non_arm_behind_zs = [
        e["matrix"][6]
        for e in elems
        if names.get(e["layer"], "").lower() not in ("arm_carry", "arm_upper", "arm_lower", "hand")
    ]
    body_back_z = max(non_arm_behind_zs) if non_arm_behind_zs else torso_z + 2.0

    # Check whether each arm is currently behind torso (skip front-facing frames of 360 spin_atk)
    carry_au = next(
        (
            e for e in elems
            if names.get(e["layer"], "").lower() == "arm_carry"
            and names.get(e["symbol"], "").lower() == "arm_upper"
        ),
        None,
    )
    free_au = next(
        (
            e for e in elems
            if names.get(e["layer"], "").lower() == "arm_upper"
            and names.get(e["symbol"], "").lower() == "arm_upper"
        ),
        None,
    )

    changed = False
    if free_au is not None and free_au["matrix"][6] > torso_z:
        free_z_map = {
            "arm_upper": torso_z + 0.02,
            "arm_upper_skin": torso_z + 0.03,
            "hand": body_back_z + 0.10,
            "arm_lower_cuff": body_back_z + 0.20,
            "arm_lower": body_back_z + 0.30,
        }
        for e in elems:
            ln = names.get(e["layer"], "").lower()
            sn = names.get(e["symbol"], "").lower()
            if ln in ("arm_upper", "arm_lower", "hand") and sn in free_z_map:
                e["matrix"][6] = free_z_map[sn]
                changed = True

    if carry_au is not None and carry_au["matrix"][6] > torso_z:
        carry_z_map = {
            "arm_upper": torso_z + 0.04,
            "arm_upper_skin": torso_z + 0.05,
            "hand": body_back_z + 0.50,
            "arm_lower_cuff": body_back_z + 0.60,
            "arm_lower": body_back_z + 0.70,
            "swap_object": body_back_z + 0.80,
        }
        for e in elems:
            ln = names.get(e["layer"], "").lower()
            sn = names.get(e["symbol"], "").lower()
            if ln == "arm_carry" and sn in carry_z_map:
                e["matrix"][6] = carry_z_map[sn]
                changed = True

    if changed:
        elems.sort(key=lambda item: item["matrix"][6])
        n = len(elems)
        for idx, item in enumerate(elems):
            item["matrix"][6] = 10.0 * idx / n - 5.0


def clip_frame_weights(clip_name: str, fi: int, nframes: int) -> tuple[float, float, float, float]:
    """Return (w_posture, w_arm, lo_mult, w_leg) for frame index fi of clip_name."""
    if clip_name == "wili_scimitar_idle_loop":
        return 1.0, 1.0, 1.0, 0.0
    if clip_name == "wili_scimitar_walk_pre":
        p = _smoothstep(fi / float(max(1, nframes)))
        return 1.0, 1.0, 1.0 + 0.03 * p, 0.0
    if clip_name == "wili_scimitar_walk_loop":
        return 1.0, 1.0, 1.03, 0.0
    if clip_name == "wili_scimitar_walk_pst":
        p = 1.0 - _smoothstep(fi / float(max(1, nframes - 1)))
        return 1.0, 1.0, 1.0 + 0.03 * p, 0.0
    if clip_name == "wili_scimitar_run_pre":
        p = _smoothstep(fi / float(max(1, nframes)))
        return 1.0, 1.0, 1.0 + 0.06 * p, p
    if clip_name == "wili_scimitar_run_loop":
        return 1.0, 1.0, 1.06, 1.0
    if clip_name == "wili_scimitar_run_pst":
        p = 1.0 - _smoothstep(fi / float(max(1, nframes - 1)))
        return 1.0, 1.0, 1.0 + 0.06 * p, p
    if clip_name == "wili_scimitar_item_out":
        w_arm = 0.0 if fi < 10 else _smoothstep((fi - 10) / 5.0)
        return 1.0, w_arm, 1.0, 0.0
    if clip_name == "wili_scimitar_pickup_pst":
        w = 0.0 if fi < 5 else _smoothstep((fi - 5) / 4.0)
        return w, w, 1.0, 0.0
    if clip_name == "wili_scimitar_guard_atk_pre":
        table = (1.0, 0.65, 0.25, 0.0, 0.0, 0.0)
        w = table[fi] if fi < len(table) else 0.0
        return w, w, 1.0, 0.0
    if clip_name in ("wili_scimitar_guard_atk", "wili_scimitar_spin_atk"):
        w = 0.0 if fi <= 12 else _smoothstep((fi - 13) / 5.0)
        return w, w, 1.0, 0.0
    return 0.0, 0.0, 1.0, 0.0


def _decode_clip_record(data: bytes, start: int) -> dict:
    p = start
    (n,) = struct.unpack_from("<I", data, p)
    p += 4
    name = data[p : p + n].decode("utf-8")
    p += n
    facing, root, fps, frame_count = struct.unpack_from("<BIfI", data, p)
    p += 13
    frames = []
    for _ in range(frame_count):
        bbox = list(struct.unpack_from("<4f", data, p))
        p += 16
        (nev,) = struct.unpack_from("<I", data, p)
        p += 4
        events = list(struct.unpack_from(f"<{nev}I", data, p)) if nev else []
        p += 4 * nev
        (nel,) = struct.unpack_from("<I", data, p)
        p += 4
        elements = []
        for _ in range(nel):
            sh, sf, lh, *mat = struct.unpack_from("<3I7f", data, p)
            elements.append({"symbol": sh, "frame": sf, "layer": lh, "matrix": mat})
            p += 40
        frames.append({"bbox": bbox, "events": events, "elements": elements})
    return {"name": name, "facing": facing, "root": root, "fps": fps, "frames": frames}


def _encode_clip_record(clip: dict) -> bytes:
    out = bytearray()
    raw_name = clip["name"].encode("utf-8")
    out.extend(struct.pack("<I", len(raw_name)))
    out.extend(raw_name)
    out.extend(struct.pack("<BIfI", clip["facing"], clip["root"], clip["fps"], len(clip["frames"])))
    for f in clip["frames"]:
        out.extend(struct.pack("<4fI", *f["bbox"], len(f["events"])))
        if f["events"]:
            out.extend(struct.pack(f"<{len(f['events'])}I", *f["events"]))
        out.extend(struct.pack("<I", len(f["elements"])))
        for e in f["elements"]:
            out.extend(struct.pack("<3I7f", e["symbol"], e["frame"], e["layer"], *e["matrix"]))
    return bytes(out)


def polish_anim_bytes(data: bytes, is_wilson_bank: bool = False) -> tuple[bytes, dict]:
    """Selectively polish targeted wili_scimitar_* clips while copying untouched clips verbatim."""
    magic, version, tot_elems, tot_frames, tot_events, count = struct.unpack_from("<4s5I", data)
    if magic != b"ANIM" or version != 4:
        raise ValueError(f"Unsupported anim.bin header: {magic!r} v{version}")

    # Pass 1: locate clip byte slices and hash table at tail
    p = 24
    spans: list[tuple[str, int, int, int]] = []
    for _ in range(count):
        start = p
        (n,) = struct.unpack_from("<I", data, p)
        p += 4
        name = data[p : p + n].decode("utf-8")
        p += n
        facing, _root, _fps, nframes = struct.unpack_from("<BIfI", data, p)
        p += 13
        for _ in range(nframes):
            p += 16
            (nev,) = struct.unpack_from("<I", data, p)
            p += 4 + 4 * nev
            (nel,) = struct.unpack_from("<I", data, p)
            p += 4 + 40 * nel
        spans.append((name, facing, start, p))

    hash_table_start = p
    (hcount,) = struct.unpack_from("<I", data, p)
    p += 4
    names: dict[int, str] = {}
    for _ in range(hcount):
        key, slen = struct.unpack_from("<II", data, p)
        p += 8
        names[key] = data[p : p + slen].decode("utf-8")
        p += slen
    if p != len(data):
        raise ValueError(f"Trailing bytes in anim.bin: {p} != {len(data)}")

    posture_targets = POSTURE_TARGETS_WILSON if is_wilson_bank else POSTURE_TARGETS_BODY_FIT
    if is_wilson_bank:
        arm_specs = {
            fac: (lo * WILSON_SCALE_INV, ul, ll, hr)
            for fac, (lo, ul, ll, hr) in ARM_CARRY_SPEC_BODY_FIT.items()
        }
        ground_drop = RUN_GROUND_DROP_DY * WILSON_SCALE_INV
        shoulder_drop_table = {fac: dy * WILSON_SCALE_INV for fac, dy in RUN_CARRY_SHOULDER_DROP_DY.items()}
        back_sh_offset = (
            BACK_CARRY_SH_OFFSET_BODY_FIT[0] * WILSON_SCALE_INV,
            BACK_CARRY_SH_OFFSET_BODY_FIT[1] * WILSON_SCALE_INV,
        )
    else:
        arm_specs = ARM_CARRY_SPEC_BODY_FIT
        ground_drop = RUN_GROUND_DROP_DY
        shoulder_drop_table = RUN_CARRY_SHOULDER_DROP_DY
        back_sh_offset = BACK_CARRY_SH_OFFSET_BODY_FIT

    out = bytearray(data[:24])
    polished_clip_keys: list[str] = []
    det_flip_errors = 0

    for name, facing, start, end in spans:
        if name not in BACK_HAND_CLIPS or facing not in (8, 5, 2):
            out.extend(data[start:end])
            continue
        clip = _decode_clip_record(data, start)
        if name in GAIT_SPEED_CLIPS:
            clip["fps"] = clip["fps"] * GAIT_FPS_MULT
        nframes = len(clip["frames"])
        for fi, fr in enumerate(clip["frames"]):
            orig_dets = [e["matrix"][0] * e["matrix"][3] - e["matrix"][1] * e["matrix"][2] for e in fr["elements"]]
            if name in POLISHED_CLIPS:
                w_posture, w_arm, lo_mult, w_leg = clip_frame_weights(name, fi, nframes)
                if w_posture > 1e-6:
                    straighten_frame(fr, names, facing, posture_targets, w_posture)
                if w_arm > 1e-6:
                    if facing == 2:
                        sdx, sdy = back_sh_offset[0] * w_arm, back_sh_offset[1] * w_arm
                        for e in fr["elements"]:
                            sn = names.get(e["symbol"], "").lower()
                            ln = names.get(e["layer"], "").lower()
                            if ln == "arm_carry" or sn == "lantern_overlay":
                                e["matrix"][4] += sdx
                                e["matrix"][5] += sdy
                    adjust_arm_carry(fr, names, facing, arm_specs, lo_mult, w_arm, k_upper=ARM_UPPER_SCALE[facing])
                if w_leg > 1e-6:
                    shorten_run_legs(fr, names, facing, w_leg, leg_scale=RUN_LEG_SCALE, ground_drop_dy=ground_drop)
                    drop_run_carry_shoulder(fr, names, facing, w_leg, shoulder_drop_table)
                    enhance_back_run_free_arm(fr, names, facing, name, fi, nframes, w_leg)
            swap_carry_hand_to_back(fr, names, facing)
            for orig_d, e in zip(orig_dets, fr["elements"]):
                new_d = e["matrix"][0] * e["matrix"][3] - e["matrix"][1] * e["matrix"][2]
                if abs(orig_d) > 1e-4 and (orig_d * new_d) < 0:
                    det_flip_errors += 1
            fix_back_arm_draw_order(fr, names, facing)
        out.extend(_encode_clip_record(clip))
        polished_clip_keys.append(f"{name}:f{facing}")

    if det_flip_errors:
        raise RuntimeError(f"Detected {det_flip_errors} determinant sign flip(s) during polish!")

    out.extend(data[hash_table_start:])
    payload = bytes(out)
    # Verify exact header counts remain valid
    m2, v2, e2, f2, ev2, c2 = struct.unpack_from("<4s5I", payload)
    assert (m2, v2, e2, f2, ev2, c2) == (magic, version, tot_elems, tot_frames, tot_events, count)
    return payload, {
        "bank": "wilson" if is_wilson_bank else "wili_body_fit",
        "polished_entries": len(polished_clip_keys),
        "polished_clips": sorted({k.split(":")[0] for k in polished_clip_keys}),
        "det_flip_errors": det_flip_errors,
        "anim_bin_bytes": len(payload),
    }


def _atomic_write_zip(out_zip: Path, orig_info, payload: bytes) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out_zip.parent, delete=False, suffix=".zip") as tmp:
        tmp_path = Path(tmp.name)
    try:
        with ZipFile(tmp_path, "w", ZIP_DEFLATED) as z:
            info = copy.copy(orig_info)
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, payload)
        tmp_path.replace(out_zip)
    finally:
        tmp_path.unlink(missing_ok=True)


def polish_body_fit_zip(
    source_zip: Path,
    out_zip: Path,
    rebuild_hold_pickup: bool = True,
    update_clips_lua: bool = False,
) -> dict:
    with ZipFile(source_zip) as z:
        raw = z.read("anim.bin")
        orig_info = z.getinfo("anim.bin")
    payload, stats = polish_anim_bytes(raw, is_wilson_bank=False)
    _atomic_write_zip(out_zip, orig_info, payload)
    if rebuild_hold_pickup:
        hp_stats = patch_body_fit(out_zip, out_zip, update_clips_lua=update_clips_lua)
        stats["hold_pickup_rebuilt"] = hp_stats["added_clips"]
    stats["out_zip"] = str(out_zip)
    stats["zip_sha256"] = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    return stats


def polish_attack_zip(
    source_zip: Path,
    out_zip: Path,
    out_source_bin: Path | None = None,
) -> dict:
    with ZipFile(source_zip) as z:
        raw = z.read("anim.bin")
        orig_info = z.getinfo("anim.bin")
    payload, stats = polish_anim_bytes(raw, is_wilson_bank=True)
    # Full parse sanity check on the smaller attack archive
    parse_anim(payload)
    _atomic_write_zip(out_zip, orig_info, payload)
    if out_source_bin is not None:
        out_source_bin.parent.mkdir(parents=True, exist_ok=True)
        out_source_bin.write_bytes(payload)
        stats["out_source_bin"] = str(out_source_bin)
    stats["out_zip"] = str(out_zip)
    stats["zip_sha256"] = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    return stats


def update_manifest_hashes(body_fit_sha: str, attack_sha: str, manifest_path: Path = MANIFEST_JSON) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "body_fit" in manifest:
        manifest["body_fit"]["runtime_sha256"] = body_fit_sha
        manifest["body_fit"]["scimitar_polish_builder"] = "art/tools/build_wili_scimitar_polish.py"
    for rec in manifest.get("animation_only_archives", []):
        if rec.get("archive") == "anim/wili_scimitar_attack.zip":
            rec["runtime_sha256"] = attack_sha
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body-fit-source", type=Path, default=BODY_FIT_ZIP)
    parser.add_argument("--body-fit-out", type=Path, default=ROOT / "art/.work/wili_body_fit_polished.zip")
    parser.add_argument("--attack-source", type=Path, default=ATTACK_ZIP)
    parser.add_argument("--attack-out", type=Path, default=ROOT / "art/.work/wili_scimitar_attack_polished.zip")
    parser.add_argument("--attack-bin-out", type=Path, default=None)
    parser.add_argument("--skip-hold-pickup", action="store_true", help="Skip re-running build_wili_hold_pickup.py")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Write polished archives directly to anim/wili_body_fit.zip, anim/wili_scimitar_attack.zip, and art/source/anim/wili_scimitar_attack/anim.bin",
    )
    parser.add_argument(
        "--update-manifest",
        action="store_true",
        help="Update runtime_sha256 hashes in art/source/manifest.json",
    )
    args = parser.parse_args()

    bf_out = BODY_FIT_ZIP if args.in_place else args.body_fit_out
    atk_out = ATTACK_ZIP if args.in_place else args.attack_out
    atk_bin = ATTACK_SOURCE_BIN if args.in_place else args.attack_bin_out

    bf_stats = polish_body_fit_zip(
        args.body_fit_source,
        bf_out,
        rebuild_hold_pickup=not args.skip_hold_pickup,
        update_clips_lua=args.in_place,
    )
    atk_stats = polish_attack_zip(args.attack_source, atk_out, out_source_bin=atk_bin)

    if args.update_manifest:
        update_manifest_hashes(bf_stats["zip_sha256"], atk_stats["zip_sha256"])

    print(json.dumps({"body_fit": bf_stats, "scimitar_attack": atk_stats}, indent=2))


if __name__ == "__main__":
    main()
