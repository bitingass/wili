"""Upgrade Wili's action banks and the native sprite fallback.

Run after the stance/locomotion builder. Original and custom attack clips
live in separate banks. Even an animation loaded by another mod must use
the current boots when it requests the original artwork indices.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import build_wili_run_perspective as run
from build_wili_stride import StrideCheck
import wili_guard
import wili_hat_fit
import wili_sheathe
from wili_action_legs import check_ankles, fit_legs
from wili_action_upper import fit_upper
from wili_free_arm import check_arm_joins, check_swing, sync_free_arm
from wili_grip import ATTACK_EDGES, check_grip, join_attack
from wili_mantle import BASE_FRAME, FRONT_FRAMES, follow_sleeves
from wili_run_front import _is_head_sym
from wili_stance import refine_stance
from wili_view_spacing import check_view_spacing
from wili_stance_joins import check_front_idle, check_joins, join_actions, rest_changes

ROOT = Path(__file__).resolve().parents[2]
BODY = "wili_body_fit.zip"
ATTACK = "wili_scimitar_attack.zip"
BLINK = "wili_blink_afterimage.zip"
BONES = {"leg": (9, 10), "foot": (7,)}
TOGGLE_LAYERS = {"arm_normal", "head_hat", "head", "hair_pigtails", "swap_body"}


def legacy(frame, names, name):
    """Shock's X-ray cels show bones, not clothing."""
    pairs = [(names[e["symbol"]], e["frame"]) for e in frame["elements"]
             if names[e["symbol"]] in ("leg", "foot")]
    if name == "shock" and pairs and all(
            i in BONES[symbol] for symbol, i in pairs):
        return False
    return any(i < 20 for _, i in pairs)


# (first affected frame, reference frame, original head anchor, offsets).
# Ease the native walk correction in and out with the lean. Leave both
# standing endpoints and all custom locomotion clips untouched.
_BOOK_STRIKE = (11, 11, (66.055, -158.141), ((-40, 24),))
_SIDE_HEAD = {
    "attack_book": _BOOK_STRIKE,
    "wili_carry_attack_book": _BOOK_STRIKE,
    "walk_pre": (1, 4, (49.135, -117.956), ((-1, 1), (-4, 4), (-7, 7), (-8, 8))),
    "walk_loop": (0, 0, (50.930, -117.166), ((-8, 8),) * 20),
    "walk_pst": (0, 0, (50.893, -118.425), ((-8, 8), (-8, 8), (-7, 7), (-5, 5), (-1, 1))),
}


def _seat_side_head(clip, names, *, verify=False):
    """Keep the whole head group on the collar during the book strike and fallback walk."""
    if clip["facing"] != 5 or clip["name"] not in _SIDE_HEAD:
        return
    start, ref, (x, y), offsets = _SIDE_HEAD[clip["name"]]
    parts = clip["frames"][ref]["elements"]
    head = next(e for e in parts if names[e["symbol"]] == "headbase")
    anchor = head["matrix"][4:6]
    # The builder also runs on fitted banks. Only move the original poses.
    dx, dy = offsets[ref - start]
    if head["frame"] == 1 and math.dist(anchor, (x + dx, y + dy)) < .01:
        return
    if verify or head["frame"] != 1 or math.dist(anchor, (x, y)) > .01:
        raise ValueError(f"Unexpected head anchor in {clip['name']} (5) #{ref}")
    for i, (dx, dy) in enumerate(offsets, start):
        for e in clip["frames"][i]["elements"]:
            if _is_head_sym(names[e["symbol"]].lower()):
                e["matrix"][4] += dx
                e["matrix"][5] += dy


def _seat_eating_cheeks(clip, names, *, verify=False):
    """Keep the puffed pair over the mask throughout head tilts."""
    if clip["name"] not in {"eat", "float_eat", "feast_eat_pre", "feast_eat_loop", "feast_eat_pst"}:
        return
    for i, frame in enumerate(clip["frames"]):
        parts = frame["elements"]
        head = next((e for e in parts if names[e["symbol"]] == "headbase"), None)
        if head is None or head["frame"] != 0:
            continue
        cheeks = [e["matrix"] for e in parts if names[e["symbol"]] == "cheeks"]
        if len(cheeks) != 2:
            continue
        # The front mask spans pivot heights -16 to -7 in head space.
        # Move the midpoint only, retaining the asymmetric chewing motion.
        a, b, c, d, x, y = head["matrix"][:6]
        dx = (cheeks[0][4] + cheeks[1][4]) * .5 - x
        dy = (cheeks[0][5] + cheeks[1][5]) * .5 - y
        height = (a * dy - b * dx) / (a * d - b * c)
        shift = min(-7., max(-16., height)) - height
        if abs(shift) < .001:
            continue
        if verify:
            raise ValueError(f"Cheeks outside mask in {clip['name']} ({clip['facing']}) #{i}")
        for matrix in cheeks:
            matrix[4] += c * shift
            matrix[5] += d * shift


def _guard_mantle(clip, names, *, verify=False):
    """Keep the blade shoulder under the front mantle, including mid-spin."""
    if not clip["name"].startswith("wili_scimitar_"):
        return
    for i, frame in enumerate(clip["frames"]):
        elements = frame["elements"]
        # A side or rear spin briefly uses the front drawing.
        torso = next((j for j, e in enumerate(elements)
                      if names[e["symbol"]] == "torso" and BASE_FRAME.get(e["frame"], e["frame"]) in FRONT_FRAMES), None)
        if torso is None:
            continue
        upper = [j for j, e in enumerate(elements) if names[e["layer"]] == "ARM_carry"
                 and names[e["symbol"]] in ("arm_upper", "arm_upper_skin")]
        if len(upper) != 2 or elements[upper[0]]["symbol"] == elements[upper[1]]["symbol"]:
            raise ValueError(f"Missing blade shoulder pair in {clip['name']} ({clip['facing']}) #{i}")
        if upper[0] > torso:
            continue
        if verify:
            raise ValueError(f"Blade shoulder covers mantle in {clip['name']} ({clip['facing']}) #{i}")

        # Foreground first. Keep the original depth slots and the order of
        # everything else, including the forearm, glove and blade.
        depths = [e["matrix"][6] for e in elements]
        fixed = [e for j, e in enumerate(elements) if j not in upper]
        slot = fixed.index(elements[torso]) + 1
        fixed[slot:slot] = [elements[j] for j in upper]
        elements[:] = fixed
        for e, z in zip(elements, depths, strict=True):
            e["matrix"][6] = z


def verify_actions(folder):
    """Check every clip, including equipment variants and the secondary bank.

    This runs in --verify-manifest, so keep the read-only path stdlib-only.
    """
    allowed = {part: set().union(*(v[part] for v in run.FITTED_SPRITES.values()))
               for part in BONES}
    stances = set(run.BASE_RUN_CLIPS + run.BASE_IDLE_CLIPS + run.BASE_WALK_CLIPS)
    count = Counter()
    stride = StrideCheck(folder / "wili.zip")
    for filename in (BODY, ATTACK):
        with ZipFile(folder / filename) as z:
            data = z.read("anim.bin")
        spans, lookup, _, names = run.index_clips(data)
        def read(name, facing=8):
            return run._decode_clip_record(data, lookup[name, facing][0])

        if filename == BODY and not wili_hat_fit.is_fitted(data, lookup, names):
            raise ValueError("Unfitted hat anchors in " + filename)
        if filename == BODY:
            wili_sheathe.check_sheathe(read, names)
        check_joins(read, names, filename == BODY)
        if stride.frames:
            check_view_spacing(read, names, filename == BODY)
        wili_guard.check_guard(read, names, filename == BODY, run.HAT_SUFFIXES)
        rests = {}
        for name, facing, start, stop in spans:
            clip = run._decode_clip_record(data, start)
            base, suffix = run._split_hat_variant(name)
            head_on_run = facing in run.TARGET_FACINGS and base in run.BASE_RUN_CLIPS
            if filename == BODY:
                if head_on_run and stride.frames:
                    stride.resolve(clip, names)
                    count["stride_records"] += 1
                _seat_side_head(clip, names, verify=True)
                _seat_eating_cheeks(clip, names, verify=True)
            _guard_mantle(clip, names, verify=True)
            follow_sleeves(clip, names, verify=True)
            count["records"] += 1
            # Profile runs and walk cycles have separate shoe registration.
            stance = filename == BODY and base in stances
            if stance and facing in run.TARGET_FACINGS and base.startswith(("wili_carry_", "wili_weapon_")):
                check_grip(clip, names)
            if head_on_run:
                key = run._idle_clip_for_base(base) + suffix, facing
                if key not in rests:
                    rests[key] = read(*key)["frames"][0]
                check_arm_joins(clip, names, rests[key], base.startswith("wili_scimitar_"),
                                base.rsplit("_", 1)[1])
            if filename == BODY and facing == 8 and base in run.BASE_IDLE_CLIPS:
                check_front_idle(clip, names)
            for i, frame in enumerate(clip["frames"]):
                count["frames"] += 1
                if (not stance or head_on_run) and name != "shock":
                    check_ankles(frame, names, f"{filename} {name} ({facing}) #{i}")
                for e in frame["elements"]:
                    symbol, fid = names[e["symbol"]], e["frame"]
                    if symbol not in allowed:
                        continue
                    if name == "shock" and fid in BONES[symbol]:
                        continue
                    if fid not in allowed[symbol] or names[e["layer"]].lower() in TOGGLE_LAYERS:
                        raise ValueError(f"{filename} {name} ({facing}) #{i}: "
                                         f"{symbol}:{fid} on {names[e['layer']]}")
        if filename == BODY:
            for facing in (8, 5, 2):
                for suffix in ("", *run.HAT_SUFFIXES):
                    def loop(family):
                        key = f"wili_{family}_run_loop{suffix}", facing
                        return run._decode_clip_record(data, lookup[key][0])

                    empty = loop("carry")
                    for family in ("carry", "weapon", "scimitar"):
                        check_swing(loop(family), empty, names, family == "scimitar")
                        count["run_loops"] += 1
    if stride.frames.keys() != stride.used.keys():
        raise ValueError("Unused run poses in character build")
    return dict(count)


def patch_bank(data, body):
    if body:
        # The secondary archive is also a native Wilson input. Do not seat
        # hats there, or a full native rebuild would apply the offsets twice.
        data = wili_hat_fit.refit(data)
    spans, lookup, _, names = run.index_clips(data)
    out = bytearray(data)
    stats = Counter(records=len(spans))
    stances = set(run.BASE_RUN_CLIPS + run.BASE_IDLE_CLIPS + run.BASE_WALK_CLIPS)
    guards = {}

    def store(clip):
        if body:
            _seat_side_head(clip, names)
            _seat_eating_cheeks(clip, names)
        _guard_mantle(clip, names)
        follow_sleeves(clip, names)
        key = clip["name"], clip["facing"]
        start, stop = lookup[key]
        record = run._encode_clip_record(clip)
        if len(record) != stop - start:
            raise ValueError(f"Unexpected structural change in {key}")
        if record != data[start:stop]:
            stats["modified_records"] += 1
            out[start:stop] = record

    def front(name):
        clip = run._decode_clip_record(data, lookup[name, 8][0])
        # Measure the setup on the same rig used in the per-frame pass.
        frame = clip["frames"][0]
        if legacy(frame, names, name):
            fit_upper(frame, names, name, 8)
            fit_legs(frame, names, 1. if body else 1/1.1, name)
        return clip

    changes = rest_changes(front, names, body)
    for name, facing, start, _ in spans:
        clip = run._decode_clip_record(data, start)
        base, suffix = run._split_hat_variant(name)
        stats["frames"] += len(clip["frames"])
        for frame in clip["frames"]:
            if legacy(frame, names, name):
                fit_upper(frame, names, name, facing)
                # Borrowed layers could hide a boot on equipping a hat or weapon.
                for e in frame["elements"]:
                    if names[e["symbol"]] in BONES and names[e["layer"]].lower() in TOGGLE_LAYERS:
                        e["layer"] = e["symbol"]
                fit_legs(frame, names, 1. if body else 1/1.1, name)
                stats["fitted_frames"] += 1
        if not body and facing == 8 and base == "wili_scimitar_idle_loop":
            refine_stance(clip, names, base)
        elif base not in stances:
            join_actions(clip, names, changes)
        if body and facing in run.TARGET_FACINGS and name in ATTACK_EDGES:
            idle = run._decode_clip_record(data, lookup["wili_carry_idle_loop", facing][0])
            join_attack(clip, names, idle["frames"][0])
        if body and facing in (2, 8) and base in run.BASE_RUN_CLIPS:
            phase = base.split("_")[-1]
            ref = run._decode_clip_record(data, lookup[f"wili_carry_run_{phase}{suffix}", facing][0])
            sync_free_arm(clip, ref, names, "scimitar" in base, phase)
        if facing in run.TARGET_FACINGS and base in wili_guard.GUARD_CLIPS:
            guards[name, facing] = clip
        else:
            store(clip)

    # Actions can precede their idle in the bank. Register them only once
    # the fitted idle in this bank's own coordinate system is available.
    targets = {f: wili_guard.guard_target(guards[wili_guard.IDLE, f]["frames"][0], names, body)
               for f in run.TARGET_FACINGS}
    for (name, facing), clip in guards.items():
        wili_guard.fit_guard(clip, names, run._split_hat_variant(name)[0], targets[facing])
        store(clip)
    return bytes(wili_sheathe.add_sheathe(out) if body else out), stats


def patch_archive(src, dst):
    with ZipFile(src) as z:
        raw = z.read("anim.bin")
        info = z.getinfo("anim.bin")
    patched, stats = patch_bank(raw, src.name == BODY)
    run._atomic_write_zip(dst, info, patched)
    return dict(stats)


def build(src, dst):
    import build_wili_front_run_sprites as sprites
    from build_blink_afterimage import build_archive

    if src.resolve() == dst.resolve():
        raise ValueError("Stage into a separate directory before installing")
    dst.mkdir(parents=True, exist_ok=True)
    with ZipFile(src / "wili.zip") as z:
        build = sprites.parse_build_bin(z.read("build.bin"))
        sprites.patch_fallbacks(build)
        entries = [(i, sprites.serialize_build_bin(build) if i.filename == "build.bin"
                    else z.read(i)) for i in z.infolist()]
    with ZipFile(dst / "wili.zip", "w") as z:
        for info, payload in entries:
            z.writestr(info, payload)
    sprites.verify_archive(src / "wili.zip", dst / "wili.zip")
    for filename in (ATTACK, BODY):
        print(filename, patch_archive(src / filename, dst / filename), flush=True)
    swap = src / "swap_scimitar.zip"
    build_archive(dst / BLINK, dst / "wili.zip", dst / BODY,
                  swap if swap.exists() else ROOT / "anim/swap_scimitar.zip")


def install(folder):
    """Synchronize the runtime, editable mirrors and SHA-256 manifest."""
    source = ROOT / "art/source"
    path = source / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    character = next(e for e in manifest["animation_builds"] if e["archive"] == "anim/wili.zip")
    attack = next(e for e in manifest["animation_only_archives"] if e["archive"] == f"anim/{ATTACK}")
    body, blink = manifest["body_fit"], manifest["blink_afterimage"]
    for record in (character, attack, body, blink):
        archive = folder / Path(record["archive"]).name
        shutil.copyfile(archive, ROOT / record["archive"])
        record["runtime_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    shutil.copyfile(folder / "wili.zip", source / character["source_archive"])
    with ZipFile(folder / "wili.zip") as z:
        character["frames"] = int.from_bytes(z.read("build.bin")[12:16], "little")
    with ZipFile(folder / ATTACK) as z:
        (source / attack["source"]).write_bytes(z.read("anim.bin"))
    body["action_builder"] = "art/tools/build_wili_actions.py"
    blink.pop("source_archive", None)
    blink.pop("reference_release", None)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "anim")
    parser.add_argument("--out", type=Path, default=ROOT / "art/.work/actions")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true", help="Install verified output and update sources")
    mode.add_argument("--verify-only", action="store_true", help="Check the two input banks without writing")
    args = parser.parse_args()
    if args.verify_only:
        print(verify_actions(args.source))
    else:
        build(args.source, args.out)
        print(verify_actions(args.out))
        if args.install:
            install(args.out)
