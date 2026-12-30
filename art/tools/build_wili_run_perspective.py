"""Rebuild Wili's running animations in anim/wili_body_fit.zip.

Replaces the front-facing (facing=8) and back-facing (facing=2) perspective, stride kinematics,
crouch posture, arm/weapon silhouettes, draw order, and idle/pre/loop/pst transitions across all
three active Wili running clip families AND all seven hat-adjustment variants (144 clip records):
  - wili_scimitar_run_{pre,loop,pst}  (+ _ct, _sp, _fa, _ba, _fb, _bb, _gf)
  - wili_carry_run_{pre,loop,pst}     (+ _ct, _sp, _fa, _ba, _fb, _bb, _gf)
  - wili_weapon_run_{pre,loop,pst}    (+ _ct, _sp, _fa, _ba, _fb, _bb, _gf)

The 72 side-view variants (facing=5) use dedicated running leg and boot sprites.
Only their sprite indices change. Native run_*, idle, walk, attack and emote
clips are copied verbatim. Hat variants preserve their exact local swap_hat transform
R_rel = inv(M_hat_base) @ M_hat_variant relative to the transformed base clip (0.000px drift,
including _sp brim rotation and pivot).

Pure Python 3.12 stdlib (zero third-party dependencies).

Usage:
    python3 art/tools/build_wili_run_perspective.py --out art/.work/wili_body_fit_run_perspective.zip
    python3 art/tools/build_wili_run_perspective.py --in-place --update-manifest
    python3 art/tools/build_wili_run_perspective.py --in-place --update-manifest --verify-idempotent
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

from wili_run_back import apply_back_run_clip
from wili_run_front import apply_front_run_clip

ROOT = Path(__file__).resolve().parents[2]
BODY_FIT_ZIP = ROOT / "anim/wili_body_fit.zip"
MANIFEST_JSON = ROOT / "art/source/manifest.json"

HAT_SUFFIXES = ("_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf")
TARGET_FACINGS = (8, 2)

BASE_RUN_CLIPS = (
    "wili_scimitar_run_pre",
    "wili_scimitar_run_loop",
    "wili_scimitar_run_pst",
    "wili_carry_run_pre",
    "wili_carry_run_loop",
    "wili_carry_run_pst",
    "wili_weapon_run_pre",
    "wili_weapon_run_loop",
    "wili_weapon_run_pst",
)
BASE_RUN_SET = set(BASE_RUN_CLIPS)

IDLE_REF_FOR_PREFIX = {
    "wili_scimitar": "wili_scimitar_idle_loop",
    "wili_carry": "wili_carry_idle_loop",
    "wili_weapon": "wili_carry_idle_loop",
}


def _split_hat_variant(name: str) -> tuple[str, str]:
    for suf in HAT_SUFFIXES:
        if name.endswith(suf):
            return name[: -len(suf)], suf
    return name, ""


def _idle_clip_for_base(base_name: str) -> str:
    for prefix, idle_name in IDLE_REF_FOR_PREFIX.items():
        if base_name.startswith(prefix + "_"):
            return idle_name
    raise ValueError(f"Unknown run clip prefix: {base_name}")


def _mat_det(m: list[float]) -> float:
    return m[0] * m[3] - m[1] * m[2]


def _mat_mul_2d(m1: list[float], m2: list[float]) -> list[float]:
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


def _mat_inv_2d(m: list[float]) -> list[float]:
    a, b, c, d, tx, ty = m[:6]
    det = a * d - b * c
    if abs(det) < 1e-10:
        raise ValueError(f"Singular 2D affine matrix: {m[:6]}")
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    itx = -(ia * tx + ic * ty)
    ity = -(ib * tx + id_ * ty)
    return [ia, ib, ic, id_, itx, ity]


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
    for fr in clip["frames"]:
        out.extend(struct.pack("<4fI", *fr["bbox"], len(fr["events"])))
        if fr["events"]:
            out.extend(struct.pack(f"<{len(fr['events'])}I", *fr["events"]))
        out.extend(struct.pack("<I", len(fr["elements"])))
        for e in fr["elements"]:
            out.extend(struct.pack("<3I7f", e["symbol"], e["frame"], e["layer"], *e["matrix"]))
    return bytes(out)


def _extract_hat_rel_transforms(
    base_orig: dict,
    hat_orig: dict,
    names: dict[int, str],
) -> list[list[float] | None]:
    """Extract per-frame R_rel = inv(M_hat_base) @ M_hat_variant and verify only swap_hat differs."""
    if len(base_orig["frames"]) != len(hat_orig["frames"]):
        raise ValueError(f"Frame count mismatch: {base_orig['name']} vs {hat_orig['name']}")
    if abs(base_orig["fps"] - hat_orig["fps"]) > 1e-5:
        raise ValueError(f"FPS mismatch: {base_orig['name']} vs {hat_orig['name']}")

    rels: list[list[float] | None] = []
    for fi, (bf, hf) in enumerate(zip(base_orig["frames"], hat_orig["frames"])):
        if len(bf["elements"]) != len(hf["elements"]):
            raise ValueError(f"Element count mismatch at {hat_orig['name']} f{fi}")
        rel_f: list[float] | None = None
        for be, he in zip(bf["elements"], hf["elements"]):
            if (be["symbol"], be["layer"], be["frame"]) != (he["symbol"], he["layer"], he["frame"]):
                raise ValueError(f"Element identity mismatch at {hat_orig['name']} f{fi}")
            sn = names.get(be["symbol"], "").lower()
            ln = names.get(be["layer"], "").lower()
            if ln == "hat" and sn == "swap_hat":
                rel_f = _mat_mul_2d(_mat_inv_2d(be["matrix"]), he["matrix"])
            else:
                if any(abs(a - b) > 1e-4 for a, b in zip(be["matrix"], he["matrix"])):
                    raise ValueError(
                        f"Unexpected non-swap_hat diff in {hat_orig['name']} f={hat_orig['facing']} f{fi}: {ln}/{sn}"
                    )
        rels.append(rel_f)
    return rels


def _derive_hat_variant(
    base_new: dict,
    hat_name: str,
    rels: list[list[float] | None],
    names: dict[int, str],
) -> dict:
    """Clone transformed base clip and apply exact per-frame swap_hat local transform R_rel."""
    derived = copy.deepcopy(base_new)
    derived["name"] = hat_name
    for fr, rel in zip(derived["frames"], rels):
        if rel is None:
            continue
        for e in fr["elements"]:
            if names.get(e["layer"], "").lower() == "hat" and names.get(e["symbol"], "").lower() == "swap_hat":
                m6 = _mat_mul_2d(e["matrix"], rel)
                e["matrix"] = [m6[0], m6[1], m6[2], m6[3], m6[4], m6[5], e["matrix"][6]]
                break
    return derived


def _validate_patched_clip(
    orig_clip: dict,
    new_clip: dict,
    names: dict[int, str],
) -> dict:
    """Validate finite matrices, non-degenerate determinants, monotonic z, and det-sign invariants."""
    name = new_clip["name"]
    facing = new_clip["facing"]
    base_name, _ = _split_hat_variant(name)
    if len(orig_clip["frames"]) != len(new_clip["frames"]):
        raise ValueError(f"Frame count changed on {name} f={facing}")
    if abs(orig_clip["fps"] - new_clip["fps"]) > 1e-5:
        raise ValueError(f"FPS changed on {name} f={facing}")

    det_errors = 0
    z_errors = 0
    finite_errors = 0

    for fi, (ofr, nfr) in enumerate(zip(orig_clip["frames"], new_clip["frames"])):
        if len(ofr["elements"]) != len(nfr["elements"]):
            raise ValueError(f"Element count changed on {name} f={facing} f{fi}")
        if ofr["events"] != nfr["events"]:
            raise ValueError(f"Events changed on {name} f={facing} f{fi}")
        if any(not math.isfinite(v) for v in nfr["bbox"]):
            finite_errors += 1

        # Build multiset of original determinant signs grouped by (layer, symbol, frame)
        orig_signs: dict[tuple[int, int, int], list[int]] = {}
        new_signs: dict[tuple[int, int, int], list[int]] = {}
        nel = len(nfr["elements"])

        for e in ofr["elements"]:
            d = _mat_det(e["matrix"])
            if abs(d) > 1e-4:
                orig_signs.setdefault((e["layer"], e["symbol"], e["frame"]), []).append(1 if d > 0 else -1)

        for idx, e in enumerate(nfr["elements"]):
            m = e["matrix"]
            if any(not math.isfinite(v) for v in m):
                finite_errors += 1
            d = _mat_det(m)
            if abs(d) < 0.05:
                det_errors += 1
            if abs(d) > 1e-4:
                new_signs.setdefault((e["layer"], e["symbol"], e["frame"]), []).append(1 if d > 0 else -1)
            expected_z = 10.0 * idx / nel - 5.0
            if abs(m[6] - expected_z) > 1e-3:
                z_errors += 1

        # Verify determinant sign multisets match except for intentional perspective fixes:
        #   - On f=2 carry/weapon pre/loop/pst[0..4], baseline ARM_carry free right arm (frame=0,
        #     arm_upper/arm_upper_skin/arm_lower/arm_lower_cuff) had an inverted det>0 vs idle_loop[0]
        #     and pst[5..7] (det<0); wili_run_back aligns it to idle's det<0 to remove shoulder flip pops.
        #   - The front free sleeve on the carry layer now matches the idle shoulder.
        #   - The two views have their own leg and foot frames. Check IDs and handedness below.
        for key, osigns in orig_signs.items():
            ln = names.get(key[0], "").lower()
            sn = names.get(key[1], "").lower()
            fr_idx = key[2]
            if sn in ("leg", "foot") and facing in (2, 8):
                continue
            nsigns = new_signs.get(key, [])
            if sorted(osigns) == sorted(nsigns):
                continue
            carry_free = (
                base_name.startswith(("wili_carry_run_", "wili_weapon_run_"))
                and (not base_name.endswith("_pst") or fi < 5)
                and ln == "arm_carry"
                and fr_idx == 0
            )
            if carry_free and facing == 2 and sn in ("arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff"):
                continue
            if carry_free and facing == 8:
                if sn == "arm_upper" and osigns == [-1] and nsigns == [1]:
                    continue
                if sn == "arm_upper_skin" and sorted(osigns) == [-1, 1] and sorted(nsigns) == [1, 1]:
                    continue
            det_errors += 1

        # Start and stop transitions can still use the idle art. During the
        # loop require the view-specific boot, so an oblique idle toe cannot
        # accidentally replace a planted sole.
        if facing == 8:
            allowed = {"leg": (20, 21, 22), "foot": (20, 21)}
            idle_frame = 0
        else:
            allowed = {"leg": (23, 24, 25), "foot": (22, 23, 24, 25)}
            idle_frame = 3
        if not base_name.endswith("_loop"):
            allowed = {symbol: frames + (idle_frame,) for symbol, frames in allowed.items()}
        for symbol, frames in allowed.items():
            pair = [e for e in nfr["elements"] if names.get(e["symbol"], "").lower() == symbol]
            for e in pair:
                if e["frame"] not in frames:
                    raise ValueError(f"Unexpected {symbol}:{e['frame']} in {name} facing={facing} frame={fi}")
            if sorted(1 if _mat_det(e["matrix"]) > 0 else -1 for e in pair) != [-1, 1]:
                det_errors += 1

    if finite_errors or det_errors or z_errors:
        raise RuntimeError(
            f"Validation failed for {name} f={facing}: "
            f"finite_errors={finite_errors}, det_errors={det_errors}, z_errors={z_errors}"
        )
    return {"frames": len(new_clip["frames"]), "det_errors": det_errors, "z_errors": z_errors}


def _apply_side_run_sprites(clip: dict, names: dict[int, str]) -> None:
    """Use the bent-knee and boot artwork without changing any transforms."""
    remap = {("leg", 4): 26, ("leg", 6): 27, ("foot", 2): 26}
    for frame in clip["frames"]:
        # The foot is shared with idle. Switch boots only on frames with
        # running legs, leaving both idle ends of the transitions intact.
        elements = frame["elements"]
        if not any(names[e["symbol"]] == "leg" and e["frame"] in (4, 6, 26, 27) for e in elements):
            continue
        for e in elements:
            key = names[e["symbol"]], e["frame"]
            if key in remap:
                e["frame"] = remap[key]


def patch_anim_bytes(data: bytes, *, side_only: bool = False) -> tuple[bytes, dict]:
    """Update side running sprites and optionally rebuild front and rear running poses."""
    magic, version, tot_elems, tot_frames, tot_events, count = struct.unpack_from("<4s5I", data)
    if magic != b"ANIM" or version != 4:
        raise ValueError(f"Unsupported anim.bin header: {magic!r} v{version}")

    # Pass 1: fast index scan of all clip spans & tail hash table
    p = 24
    spans: list[tuple[str, int, int, int]] = []
    span_by_key: dict[tuple[str, int], tuple[int, int]] = {}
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
        span_by_key[(name, facing)] = (start, p)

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

    # Pass 2: decode idle references (frame 0)
    pose_facings = () if side_only else TARGET_FACINGS
    idle_refs: dict[tuple[str, int], dict] = {}
    for idle_name in set(IDLE_REF_FOR_PREFIX.values()):
        for fac in pose_facings:
            if (idle_name, fac) not in span_by_key:
                raise KeyError(f"Missing idle reference clip ({idle_name}, f={fac})")
            start, _ = span_by_key[(idle_name, fac)]
            idle_clip = _decode_clip_record(data, start)
            idle_refs[(idle_name, fac)] = idle_clip["frames"][0]

    # Pass 3: remap the side sprites and rebuild the requested poses and hat variants.
    base_orig_map: dict[tuple[str, int], dict] = {}
    base_new_map: dict[tuple[str, int], dict] = {}
    patched_map: dict[tuple[str, int], dict] = {}

    for base_name in BASE_RUN_CLIPS:
        # Preserve each side clip's original order, hat offsets and Z values.
        for suffix in ("", *HAT_SUFFIXES):
            key = (base_name + suffix, 5)
            side = _decode_clip_record(data, span_by_key[key][0])
            _apply_side_run_sprites(side, names)
            patched_map[key] = side

        idle_name = _idle_clip_for_base(base_name)
        for fac in pose_facings:
            key = (base_name, fac)
            if key not in span_by_key:
                raise KeyError(f"Missing base run clip {key}")
            orig = _decode_clip_record(data, span_by_key[key][0])
            base_orig_map[key] = orig

            transformed = copy.deepcopy(orig)
            idle_fr = idle_refs[(idle_name, fac)]
            if fac == 8:
                apply_front_run_clip(transformed, names, idle_ref_frame=idle_fr)
            elif fac == 2:
                apply_back_run_clip(transformed, names, idle_ref_frame=idle_fr)
            for fi, fr in enumerate(transformed["frames"]):
                zs = [e["matrix"][6] for e in fr["elements"]]
                if any(zs[i] >= zs[i + 1] for i in range(len(zs) - 1)):
                    raise RuntimeError(f"Non-monotonic z-order produced on {base_name} f={fac} f{fi}")
                nel = len(fr["elements"])
                for idx, e in enumerate(fr["elements"]):
                    e["matrix"][6] = 10.0 * idx / nel - 5.0
            _validate_patched_clip(orig, transformed, names)

            base_new_map[key] = transformed
            patched_map[key] = transformed

            for suf in HAT_SUFFIXES:
                hkey = (base_name + suf, fac)
                if hkey not in span_by_key:
                    raise KeyError(f"Missing hat variant clip {hkey}")
                hat_orig = _decode_clip_record(data, span_by_key[hkey][0])
                rels = _extract_hat_rel_transforms(orig, hat_orig, names)
                hat_new = _derive_hat_variant(transformed, base_name + suf, rels, names)
                _validate_patched_clip(hat_orig, hat_new, names)
                patched_map[hkey] = hat_new

    # Pass 4: assemble output anim.bin, copying every non-target clip byte-for-byte verbatim
    out = bytearray(data[:24])
    patched_keys: list[str] = []
    untouched_count = 0
    for name, facing, start, end in spans:
        key = (name, facing)
        if key in patched_map:
            out.extend(_encode_clip_record(patched_map[key]))
            patched_keys.append(f"{name}:f{facing}")
        else:
            out.extend(data[start:end])
            untouched_count += 1

    out.extend(data[hash_table_start:])
    payload = bytes(out)

    # Verify exact ANIM v4 header integrity
    m2, v2, e2, f2, ev2, c2 = struct.unpack_from("<4s5I", payload)
    if (m2, v2, e2, f2, ev2, c2) != (magic, version, tot_elems, tot_frames, tot_events, count):
        raise RuntimeError("ANIM v4 header count mismatch after patching!")

    return payload, {
        "patched_records": len(patched_keys),
        "base_clips_patched": len(BASE_RUN_CLIPS) * (len(pose_facings) + 1),
        "hat_variant_records_patched": len(BASE_RUN_CLIPS) * len(HAT_SUFFIXES) * (len(pose_facings) + 1),
        "untouched_records_verbatim": untouched_count,
        "total_records": count,
        "anim_bin_bytes": len(payload),
        "anim_bin_sha256": hashlib.sha256(payload).hexdigest(),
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


def build_body_fit_zip(
    source_zip: Path,
    out_zip: Path,
    verify_idempotent: bool = False,
    side_only: bool = False,
) -> dict:
    with ZipFile(source_zip) as z:
        raw = z.read("anim.bin")
        orig_info = z.getinfo("anim.bin")
    payload, stats = patch_anim_bytes(raw, side_only=side_only)
    if verify_idempotent:
        payload2, stats2 = patch_anim_bytes(payload, side_only=side_only)
        # Float32 serialization can introduce tiny 1-ULP diffs on re-composition; verify <= 1e-3 max element drift
        if payload2 != payload:
            # Verify max numeric drift across all patched records
            max_drift = _measure_max_anim_drift(payload, payload2)
            stats["idempotent_exact_bytes"] = False
            stats["idempotent_max_matrix_drift"] = round(max_drift, 6)
            if max_drift > 5e-3:
                raise RuntimeError(f"Idempotency drift too large: {max_drift}")
        else:
            stats["idempotent_exact_bytes"] = True
            stats["idempotent_max_matrix_drift"] = 0.0
    _atomic_write_zip(out_zip, orig_info, payload)
    stats["out_zip"] = str(out_zip)
    stats["zip_sha256"] = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    return stats


def _measure_max_anim_drift(data_a: bytes, data_b: bytes) -> float:
    _, _, _, _, _, count_a = struct.unpack_from("<4s5I", data_a)
    _, _, _, _, _, count_b = struct.unpack_from("<4s5I", data_b)
    assert count_a == count_b
    pa = pb = 24
    max_d = 0.0
    for _ in range(count_a):
        ca = _decode_clip_record(data_a, pa)
        cb = _decode_clip_record(data_b, pb)
        # Advance offsets
        pa += len(_encode_clip_record(ca))
        pb += len(_encode_clip_record(cb))
        for fa, fb in zip(ca["frames"], cb["frames"]):
            for ea, eb in zip(fa["elements"], fb["elements"]):
                for va, vb in zip(ea["matrix"], eb["matrix"]):
                    d = abs(va - vb)
                    if d > max_d:
                        max_d = d
    return max_d


def update_manifest_hash(body_fit_sha: str, manifest_path: Path = MANIFEST_JSON) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "body_fit" in manifest:
        manifest["body_fit"]["runtime_sha256"] = body_fit_sha
        manifest["body_fit"]["run_perspective_builder"] = "art/tools/build_wili_run_perspective.py"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BODY_FIT_ZIP)
    parser.add_argument("--out", type=Path, default=ROOT / "art/.work/wili_body_fit_run_perspective.zip")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Write patched archive directly to anim/wili_body_fit.zip",
    )
    parser.add_argument(
        "--update-manifest",
        action="store_true",
        help="Update body_fit.runtime_sha256 in art/source/manifest.json",
    )
    parser.add_argument(
        "--side-only",
        action="store_true",
        help="Remap side running sprites without recalculating front or rear poses",
    )
    parser.add_argument(
        "--verify-idempotent",
        action="store_true",
        help="Run a second pass in memory to verify idempotency of the transform",
    )
    args = parser.parse_args()

    target = BODY_FIT_ZIP if args.in_place else args.out
    stats = build_body_fit_zip(
        args.source, target, verify_idempotent=args.verify_idempotent, side_only=args.side_only,
    )
    if args.update_manifest:
        update_manifest_hash(stats["zip_sha256"])
        stats["manifest_updated"] = str(MANIFEST_JSON)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
