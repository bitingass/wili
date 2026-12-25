"""Synthesize held-scimitar ground pickup clips into anim/wili_body_fit.zip.

Adds three clips (4-way facings 8/5/2) so Wili keeps her Silver Moon Scimitar
or Awakened Silver Moon Scimitar poised in her right hand (reverse grip) while
her free left hand reaches down to pick up ground items or harvest resources:
  - wili_scimitar_hold_pickup     (5 frames, matching pickup)
  - wili_scimitar_hold_pickup_lag (15 frames, matching pickup_lag)
  - wili_scimitar_hold_pickup_pst (10 frames, matching pickup_pst)

Usage:
    python3 art/tools/build_wili_hold_pickup.py --out art/.work/wili_body_fit.zip
    python3 art/tools/build_wili_hold_pickup.py --in-place
"""
from __future__ import annotations

import argparse
import copy
import math
import re
import struct
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
BODY_FIT_ZIP = ROOT / "anim/wili_body_fit.zip"
CLIPS_LUA = ROOT / "scripts/wili_body_fit_clips.lua"

HOLD_CLIP_SPECS = (
    ("wili_scimitar_hold_pickup", "wili_scimitar_pickup", "pickup"),
    ("wili_scimitar_hold_pickup_lag", "wili_scimitar_pickup_lag", "pickup_lag"),
    ("wili_scimitar_hold_pickup_pst", "wili_scimitar_pickup_pst", "pickup_pst"),
)
HOLD_CLIP_NAMES = {name for name, _, _ in HOLD_CLIP_SPECS}
FACINGS = (8, 5, 2)


def hash_name(value: str) -> int:
    result = 0
    for ch in value.lower():
        result = (ord(ch) + (result << 6) + (result << 16) - result) & 0xFFFFFFFF
    return result


def parse_anim(data: bytes) -> dict:
    magic, version, _, _, _, count = struct.unpack_from("<4s5I", data)
    if magic != b"ANIM" or version != 4:
        raise ValueError(f"Unsupported anim.bin header: {magic!r} v{version}")
    p = 24
    anims = []
    for _ in range(count):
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
        anims.append({"name": name, "facing": facing, "root": root, "fps": fps, "frames": frames})
    (hcount,) = struct.unpack_from("<I", data, p)
    p += 4
    names = {}
    for _ in range(hcount):
        key, slen = struct.unpack_from("<II", data, p)
        p += 8
        names[key] = data[p : p + slen].decode("utf-8")
        p += slen
    if p != len(data):
        raise ValueError(f"Trailing bytes in anim.bin: {p} != {len(data)}")
    return {"anims": anims, "names": names}


def serialize_anim(anims: list[dict], names: dict[int, str]) -> bytes:
    out = bytearray()

    def put(fmt: str, *values):
        out.extend(struct.pack("<" + fmt, *values))

    def put_str(value: str):
        raw = value.encode("utf-8")
        put("I", len(raw))
        out.extend(raw)

    all_frames = [f for a in anims for f in a["frames"]]
    put(
        "4s5I",
        b"ANIM",
        4,
        sum(len(f["elements"]) for f in all_frames),
        len(all_frames),
        sum(len(f["events"]) for f in all_frames),
        len(anims),
    )
    for a in anims:
        put_str(a["name"])
        put("BIfI", a["facing"], a["root"], a["fps"], len(a["frames"]))
        for f in a["frames"]:
            put("4fI", *f["bbox"], len(f["events"]))
            for ev in f["events"]:
                put("I", ev)
            put("I", len(f["elements"]))
            for e in f["elements"]:
                put("3I7f", e["symbol"], e["frame"], e["layer"], *e["matrix"])
    put("I", len(names))
    for key, value in names.items():
        put("I", key)
        put_str(value)
    return bytes(out)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _smoothstep(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rot_mat(deg: float, a: float, b: float, c: float, d: float):
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    # R * [[a, c], [b, d]]
    return (
        ca * a - sa * b,
        sa * a + ca * b,
        ca * c - sa * d,
        sa * c + ca * d,
    )


def _rot_pt(deg: float, dx: float, dy: float):
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    return ca * dx - sa * dy, sa * dx + ca * dy


def _elem_key(e: dict, names: dict[int, str]) -> tuple[str, str]:
    return names.get(e["symbol"], "").lower(), names.get(e["layer"], "").lower()


def _free_arm_keys(facing: int) -> set[tuple[str, str]]:
    if facing == 5:
        return {
            ("hand", "torso"),
            ("arm_lower_cuff", "leg"),
            ("arm_lower", "leg"),
            ("arm_upper", "leg"),
            ("arm_upper_skin", "leg"),
        }
    return {
        ("hand", "hand"),
        ("arm_lower_cuff", "arm_lower"),
        ("arm_lower", "arm_lower"),
        ("arm_upper", "arm_upper"),
        ("arm_upper_skin", "arm_upper"),
    }


def _native_reach_keys(facing: int) -> dict[str, tuple[str, str]]:
    if facing == 5:
        return {
            "hand": ("hand", "torso"),
            "cuff": ("arm_lower_cuff", "leg"),
            "lower": ("arm_lower", "leg"),
            "upper": ("arm_upper", "leg"),
            "upper_skin": ("arm_upper_skin", "leg"),
        }
    return {
        "hand": ("hand", "hand"),
        "cuff": ("arm_lower_cuff", "arm_lower"),
        "lower": ("arm_lower", "arm_lower"),
        "upper": ("arm_upper", "arm_upper"),
        "upper_skin": ("arm_upper_skin", "arm_upper"),
    }


def _lerp_angle(a0: float, a1: float, t: float) -> float:
    diff = (a1 - a0 + math.pi) % (2.0 * math.pi) - math.pi
    return a0 + diff * t


def _translate_arm(
    elems: dict[str, dict],
    native_sh: tuple[float, float],
    target_sh: tuple[float, float],
) -> dict[str, dict]:
    """Translate a rest arm chain rigidly from native_sh to target_sh."""
    out = {}
    dx = target_sh[0] - native_sh[0]
    dy = target_sh[1] - native_sh[1]
    for role, src in elems.items():
        e = copy.deepcopy(src)
        e["matrix"][4] += dx
        e["matrix"][5] += dy
        out[role] = e
    return out


def _align_bone_from_rest(
    rest_el: dict,
    rest_start: tuple[float, float],
    rest_end: tuple[float, float],
    new_start: tuple[float, float],
    new_end: tuple[float, float],
    keep_width: bool = True,
) -> dict:
    """Rotate & scale a rest bone element to span new_start -> new_end without flipping det sign."""
    e = copy.deepcopy(rest_el)
    a, b, c, d, tx, ty, z = e["matrix"]
    r_dx, r_dy = rest_end[0] - rest_start[0], rest_end[1] - rest_start[1]
    n_dx, n_dy = new_end[0] - new_start[0], new_end[1] - new_start[1]
    r_len = max(1e-4, math.hypot(r_dx, r_dy))
    n_len = max(1e-4, math.hypot(n_dx, n_dy))
    ang_deg = math.degrees(math.atan2(n_dy, n_dx) - math.atan2(r_dy, r_dx))
    ra, rb, rc, rd = _rot_mat(ang_deg, a, b, c, d)
    # Scale gently along the bone axis (+Y local) to match exact joint distance
    sy_scale = _clamp(n_len / r_len, 0.78, 1.28)
    sx_scale = 1.0 if keep_width else sy_scale
    # Column 0 = (ra, rb) is width; Column 1 = (rc, rd) is bone length
    off_x, off_y = _rot_pt(ang_deg, tx - rest_start[0], ty - rest_start[1])
    e["matrix"] = [
        ra * sx_scale,
        rb * sx_scale,
        rc * sy_scale,
        rd * sy_scale,
        new_start[0] + off_x * sy_scale,
        new_start[1] + off_y * sy_scale,
        z,
    ]
    return e


def _reconstruct_arm_from_joints(
    rest: dict[str, dict],
    target_sh: tuple[float, float],
    target_el: tuple[float, float],
    target_wr: tuple[float, float],
    hand_el: dict | None = None,
) -> dict[str, dict]:
    """Construct a solid 4-piece arm chain from rest sprites spanning sh -> el -> wr."""
    r_sh = (rest["upper"]["matrix"][4], rest["upper"]["matrix"][5])
    r_el = (rest["lower"]["matrix"][4], rest["lower"]["matrix"][5])
    r_wr = (rest["hand"]["matrix"][4], rest["hand"]["matrix"][5])

    out = {}
    out["upper"] = _align_bone_from_rest(rest["upper"], r_sh, r_el, target_sh, target_el)
    if "upper_skin" in rest:
        out["upper_skin"] = _align_bone_from_rest(rest["upper_skin"], r_sh, r_el, target_sh, target_el)
    out["lower"] = _align_bone_from_rest(rest["lower"], r_el, r_wr, target_el, target_wr)
    out["cuff"] = _align_bone_from_rest(rest["cuff"], r_el, r_wr, target_el, target_wr)
    if hand_el is not None:
        h = copy.deepcopy(hand_el)
        h["matrix"][4], h["matrix"][5] = target_wr[0], target_wr[1]
        out["hand"] = h
    else:
        # Rotate rest hand smoothly with the forearm direction
        r_ang = math.atan2(r_wr[1] - r_el[1], r_wr[0] - r_el[0])
        n_ang = math.atan2(target_wr[1] - target_el[1], target_wr[0] - target_el[0])
        deg = math.degrees(n_ang - r_ang)
        h = copy.deepcopy(rest["hand"])
        ha, hb, hc, hd = _rot_mat(deg, *h["matrix"][0:4])
        h["matrix"][0:6] = [ha, hb, hc, hd, target_wr[0], target_wr[1]]
        out["hand"] = h
    return out


def _blend_arm_chains(
    rest: dict[str, dict],
    reach_sh: tuple[float, float],
    reach_el: tuple[float, float],
    reach_wr: tuple[float, float],
    grab_hand_el: dict | None,
    w_reach: float,
    use_reach_hand_frame: bool,
) -> dict[str, dict]:
    """Blend rest arm to target reach joints in polar joint space without det-sign flips."""
    w = _smoothstep(w_reach)
    r_sh = (rest["upper"]["matrix"][4], rest["upper"]["matrix"][5])
    r_el = (rest["lower"]["matrix"][4], rest["lower"]["matrix"][5])
    r_wr = (rest["hand"]["matrix"][4], rest["hand"]["matrix"][5])

    sh_x = r_sh[0] + (reach_sh[0] - r_sh[0]) * w
    sh_y = r_sh[1] + (reach_sh[1] - r_sh[1]) * w

    v1r = (r_el[0] - r_sh[0], r_el[1] - r_sh[1])
    v1t = (reach_el[0] - reach_sh[0], reach_el[1] - reach_sh[1])
    a1 = _lerp_angle(math.atan2(v1r[1], v1r[0]), math.atan2(v1t[1], v1t[0]), w)
    l1 = math.hypot(*v1r) * (1.0 - w) + math.hypot(*v1t) * w
    el_x = sh_x + math.cos(a1) * l1
    el_y = sh_y + math.sin(a1) * l1

    v2r = (r_wr[0] - r_el[0], r_wr[1] - r_el[1])
    v2t = (reach_wr[0] - reach_el[0], reach_wr[1] - reach_el[1])
    a2 = _lerp_angle(math.atan2(v2r[1], v2r[0]), math.atan2(v2t[1], v2t[0]), w)
    l2 = math.hypot(*v2r) * (1.0 - w) + math.hypot(*v2t) * w
    wr_x = el_x + math.cos(a2) * l2
    wr_y = el_y + math.sin(a2) * l2

    hand_override = grab_hand_el if (use_reach_hand_frame and grab_hand_el is not None) else None
    return _reconstruct_arm_from_joints(rest, (sh_x, sh_y), (el_x, el_y), (wr_x, wr_y), hand_el=hand_override)


def _blend_body_to_idle(frame_elems: list[dict], idle_elems: list[dict], names: dict[int, str], w_idle: float, skip_keys: set[tuple[str, str]]):
    """Blend non-arm body elements toward idle_f00 on entry frames for seamless crouch transition."""
    if w_idle <= 1e-6:
        return
    # Group idle elements by (sym, layer) in order to handle duplicate keys (e.g. left/right foot)
    idle_buckets: dict[tuple[str, str], list[dict]] = {}
    for e in idle_elems:
        k = _elem_key(e, names)
        idle_buckets.setdefault(k, []).append(e)
    seen_counts: dict[tuple[str, str], int] = {}
    for e in frame_elems:
        k = _elem_key(e, names)
        if k in skip_keys or k[1] == "arm_carry":
            continue
        idx = seen_counts.get(k, 0)
        seen_counts[k] = idx + 1
        bucket = idle_buckets.get(k)
        if not bucket or idx >= len(bucket):
            continue
        ie = bucket[idx]
        if ie["frame"] != e["frame"]:
            continue
        m0 = e["matrix"]
        m1 = ie["matrix"]
        # Only blend if signs match (avoid crossing flip boundary)
        if (m0[0] * m1[0] + m0[1] * m1[1]) >= -0.2:
            e["matrix"] = [m0[i] * (1.0 - w_idle) + m1[i] * w_idle for i in range(6)] + [m0[6]]


def build_hold_pickup_clips(parsed: dict) -> list[dict]:
    names = parsed["names"]
    by_nf: dict[tuple[str, int], dict] = {}
    for a in parsed["anims"]:
        if a["name"] in {
            "wili_scimitar_idle_loop",
            "wili_scimitar_pickup",
            "wili_scimitar_pickup_lag",
            "wili_scimitar_pickup_pst",
            "pickup",
            "pickup_lag",
            "pickup_pst",
        }:
            by_nf[(a["name"], a["facing"])] = a

    result = []
    for new_name, scim_src_name, native_src_name in HOLD_CLIP_SPECS:
        for facing in FACINGS:
            idle_clip = by_nf[("wili_scimitar_idle_loop", facing)]
            scim_clip = by_nf[(scim_src_name, facing)]
            native_clip = by_nf[(native_src_name, facing)]

            idle_f0 = idle_clip["frames"][0]
            idle_carry = [copy.deepcopy(e) for e in idle_f0["elements"] if _elem_key(e, names)[1] == "arm_carry"]
            idle_rsh_el = next(e for e in idle_carry if _elem_key(e, names)[0] == "arm_upper")
            idle_rsh = (idle_rsh_el["matrix"][4], idle_rsh_el["matrix"][5])

            role_keys = _native_reach_keys(facing)
            free_keys = _free_arm_keys(facing)

            # Extract rest free arm from idle f00
            idle_free: dict[str, dict] = {}
            for e in idle_f0["elements"]:
                k = _elem_key(e, names)
                for role, rk in role_keys.items():
                    if k == rk and role not in idle_free:
                        idle_free[role] = copy.deepcopy(e)
            idle_lsh = (idle_free["upper"]["matrix"][4], idle_free["upper"]["matrix"][5])

            new_clip = copy.deepcopy(scim_clip)
            new_clip["name"] = new_name
            nframes = len(new_clip["frames"])

            for fi in range(nframes):
                fr = new_clip["frames"][fi]
                nat_fr = native_clip["frames"][min(fi, len(native_clip["frames"]) - 1)]

                # Determine entry blend weight to match wili_scimitar_idle_loop f00 seamlessly
                if new_name == "wili_scimitar_hold_pickup":
                    w_idle_body = (1.0, 0.62, 0.25, 0.0, 0.0)[fi]
                    w_reach = (0.0, 0.35, 0.72, 1.0, 1.0)[fi]
                    use_grab_hand = fi >= 3
                elif new_name == "wili_scimitar_hold_pickup_lag":
                    w_idle_body = 0.0
                    w_reach = 1.0
                    use_grab_hand = True
                else:  # hold_pickup_pst (10 frames: 0..9)
                    w_idle_body = 0.0
                    w_reach = (1.0, 1.0, 1.0, 0.92, 0.78, 0.56, 0.34, 0.16, 0.05, 0.0)[fi]
                    use_grab_hand = fi <= 2

                # 1) Blend torso/head/legs smoothly from guard crouch on entry frames
                _blend_body_to_idle(fr["elements"], idle_f0["elements"], names, w_idle_body, free_keys)

                # Read right & left shoulder positions for this frame (blended on entry frames)
                cur_rsh_el = next(e for e in fr["elements"] if _elem_key(e, names) == ("arm_upper", "arm_carry"))
                cur_lsh_el = next(e for e in fr["elements"] if _elem_key(e, names) == role_keys["upper"])
                rsh_x = cur_rsh_el["matrix"][4] * (1.0 - w_idle_body) + idle_rsh[0] * w_idle_body
                rsh_y = cur_rsh_el["matrix"][5] * (1.0 - w_idle_body) + idle_rsh[1] * w_idle_body
                lsh_x = cur_lsh_el["matrix"][4] * (1.0 - w_idle_body) + idle_lsh[0] * w_idle_body
                lsh_y = cur_lsh_el["matrix"][5] * (1.0 - w_idle_body) + idle_lsh[1] * w_idle_body

                # 2) Build poised right arm (ARM_carry) rigidly following right shoulder
                #    while keeping Wili's eyes completely unobstructed and blade above ground.
                crouch = _clamp((rsh_y - idle_rsh[1]) / 35.0, 0.0, 1.0)
                if facing == 8:
                    # Slight clockwise lower (+8 deg) + slight outward shift (-6u X, +4u Y)
                    # keeps the right wrist below her mask/eyes while the blade clears the ground.
                    tilt_deg = 8.0 * crouch
                    lift_x = -6.0 * crouch
                    lift_y = 4.0 * crouch
                elif facing == 5:
                    # Gentle clockwise poise (+8 deg) + slight back/down tuck (-6u X, +5u Y)
                    # leaves her profile eye unobstructed and blade well above the floor.
                    tilt_deg = 8.0 * crouch
                    lift_x = -6.0 * crouch
                    lift_y = 5.0 * crouch
                else:  # facing == 2 (back)
                    tilt_deg = 6.0 * crouch
                    lift_x = 2.0 * crouch
                    lift_y = -2.0 * crouch

                new_carry_by_sym: dict[str, dict] = {}
                for src in idle_carry:
                    e = copy.deepcopy(src)
                    a, b, c, d, tx, ty, _ = e["matrix"]
                    dx, dy = tx - idle_rsh[0], ty - idle_rsh[1]
                    if abs(tilt_deg) > 1e-6:
                        a, b, c, d = _rot_mat(tilt_deg, a, b, c, d)
                        dx, dy = _rot_pt(tilt_deg, dx, dy)
                    e["matrix"][0:6] = [a, b, c, d, rsh_x + dx + lift_x, rsh_y + dy + lift_y]
                    new_carry_by_sym[_elem_key(e, names)[0]] = e

                # 3) Build reaching free left arm from native pickup reaching joints
                nat_arm: dict[str, dict] = {}
                for e in nat_fr["elements"]:
                    k = _elem_key(e, names)
                    for role, rk in role_keys.items():
                        if k == rk and role not in nat_arm:
                            nat_arm[role] = copy.deepcopy(e)
                nat_sh = (nat_arm["upper"]["matrix"][4], nat_arm["upper"]["matrix"][5])
                nat_el = (nat_arm["lower"]["matrix"][4], nat_arm["lower"]["matrix"][5])
                nat_wr = (nat_arm["hand"]["matrix"][4], nat_arm["hand"]["matrix"][5])

                # Rest left arm anchored to current left shoulder
                rest_arm = _translate_arm(idle_free, idle_lsh, (lsh_x, lsh_y))

                if facing in (8, 2):
                    # Mirror native reaching joint positions onto left arm (solid det-preserving bones)
                    reach_sh = (lsh_x, lsh_y)
                    reach_el = (lsh_x - (nat_el[0] - nat_sh[0]), lsh_y + (nat_el[1] - nat_sh[1]))
                    reach_wr = (lsh_x - (nat_wr[0] - nat_sh[0]), lsh_y + (nat_wr[1] - nat_sh[1]))
                    # Mirror only the open grab hand sprite (hand:10) on grab frames
                    grab_hand = copy.deepcopy(nat_arm["hand"])
                    ga, gb, gc, gd = grab_hand["matrix"][0:4]
                    grab_hand["matrix"][0:4] = [-ga, gb, -gc, gd]
                else:
                    # Side view (5): far-side left arm reaches forward (+X) and down to ground
                    reach_sh = (lsh_x, lsh_y)
                    reach_el = (lsh_x + (nat_el[0] - nat_sh[0]) + 4.0, lsh_y + (nat_el[1] - nat_sh[1]) + 1.0)
                    reach_wr = (lsh_x + (nat_wr[0] - nat_sh[0]) + 8.0, lsh_y + (nat_wr[1] - nat_sh[1]) + 2.0)
                    grab_hand = copy.deepcopy(nat_arm["hand"])

                blended_free = _blend_arm_chains(
                    rest_arm,
                    reach_sh,
                    reach_el,
                    reach_wr,
                    grab_hand,
                    w_reach,
                    use_grab_hand,
                )

                # 4) Write back into frame preserving original element order & z-depths!
                role_by_key = {rk: role for role, rk in role_keys.items()}
                new_elements = []
                for e in fr["elements"]:
                    k = _elem_key(e, names)
                    orig_z = e["matrix"][6]
                    if k[1] == "arm_carry" and k[0] in new_carry_by_sym:
                        rep = copy.deepcopy(new_carry_by_sym[k[0]])
                        if facing != 2:
                            rep["matrix"][6] = orig_z
                        new_elements.append(rep)
                    elif k in role_by_key and role_by_key[k] in blended_free:
                        rep = copy.deepcopy(blended_free[role_by_key[k]])
                        # Keep original element's layer hash and z-depth
                        rep["layer"] = e["layer"]
                        rep["matrix"][6] = orig_z
                        new_elements.append(rep)
                    else:
                        new_elements.append(e)
                fr["elements"] = new_elements
                if facing == 2 and new_elements:
                    new_elements.sort(key=lambda item: item["matrix"][6])
                    n_el = len(new_elements)
                    for idx_el, item in enumerate(new_elements):
                        item["matrix"][6] = 10.0 * idx_el / n_el - 5.0

            result.append(new_clip)
    return result


def write_clips_lua(clip_names: set[str], target: Path) -> None:
    lines = [
        "-- Auto-generated by art/tools/build_wili_body_fit.py from anim/wili_body_fit.zip.",
        "-- Exact set of animation clip names present in the wili_body_fit bank.",
        "return {",
    ]
    for name in sorted(clip_names):
        lines.append(f'    ["{name}"] = true,')
    lines.append("}")
    lines.append("")
    target.write_text("\n".join(lines), encoding="utf-8")


def patch_body_fit(source_zip: Path, out_zip: Path, update_clips_lua: bool = False) -> dict:
    with ZipFile(source_zip) as z:
        raw = z.read("anim.bin")
        orig_info = z.getinfo("anim.bin")
        date_time = orig_info.date_time

    parsed = parse_anim(raw)
    # Remove any previous versions of the synthesized clips for idempotency
    base_anims = [a for a in parsed["anims"] if a["name"] not in HOLD_CLIP_NAMES]
    added = build_hold_pickup_clips({"anims": base_anims, "names": parsed["names"]})
    all_anims = base_anims + added
    payload = serialize_anim(all_anims, parsed["names"])

    # Round-trip sanity check
    verified = parse_anim(payload)
    unique_names = {a["name"] for a in verified["anims"]}
    assert HOLD_CLIP_NAMES.issubset(unique_names)

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out_zip.parent, delete=False, suffix=".zip") as tmp:
        tmp_path = Path(tmp.name)
    try:
        with ZipFile(tmp_path, "w", ZIP_DEFLATED) as z:
            info = copy.copy(orig_info)
            info.date_time = date_time
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, payload)
        tmp_path.replace(out_zip)
    finally:
        tmp_path.unlink(missing_ok=True)

    if update_clips_lua:
        write_clips_lua(unique_names, CLIPS_LUA)

    return {
        "out": str(out_zip),
        "total_clips": len(verified["anims"]),
        "unique_clips": len(unique_names),
        "added_clips": sorted(HOLD_CLIP_NAMES),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BODY_FIT_ZIP)
    parser.add_argument("--out", type=Path, default=ROOT / "art/.work/wili_body_fit.zip")
    parser.add_argument("--in-place", action="store_true", help="Patch anim/wili_body_fit.zip and scripts/wili_body_fit_clips.lua")
    args = parser.parse_args()
    out = BODY_FIT_ZIP if args.in_place else args.out
    summary = patch_body_fit(args.source, out, update_clips_lua=args.in_place)
    print(summary)


if __name__ == "__main__":
    main()
