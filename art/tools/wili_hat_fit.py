"""Refit the prebuilt Wili bank without rebuilding unrelated animation data.

python art/tools/wili_hat_fit.py --source path/to/old.zip --out path/to/wili_body_fit.zip
python art/tools/wili_hat_fit.py --source anim/wili_body_fit.zip --verify-only

The source may already be fitted. Detect its revision from the head-local
anchors of all 432 idle/walk/run records before applying any deltas.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from zipfile import ZipFile

import build_wili_run_perspective as run

HAT_LOCAL_Y_OFFSET = 30.0
HAT_FRONT_LOCAL_X_OFFSET = 2.0
HAT_BACK_LOCAL_X_OFFSET = -7.0
FACE_DEPTH = 26.0
GAITS = run.BASE_IDLE_CLIPS + run.BASE_WALK_CLIPS + run.BASE_RUN_CLIPS
# Original front/back custom positions. Keep the angled spiked top hat's
# pivot and rotation intact. The other values are in the hat's local basis.
LEGACY_X = {
    "": (7.5, 0.0), "_ct": (3.35, 0.0), "_fa": (0.25, 0.0),
    "_ba": (7.5, -8.8), "_fb": (2.15, -9.3), "_bb": (-1.4, -10.2),
    "_gf": (12.7, 0.0),
}


def seat(style, view, fitted):
    if style == "_sp":
        return ((-1.53, 30.584), (0.0, 22.0), (2.224, 21.673))[view]
    front, back = LEGACY_X[style]
    depth = 22.0
    if fitted:
        if front == 7.5:
            front = HAT_FRONT_LOCAL_X_OFFSET
        if back == 0.0:
            back = HAT_BACK_LOCAL_X_OFFSET
        depth = FACE_DEPTH if style in ("_ba", "_fb") else HAT_LOCAL_Y_OFFSET
    return (front, 0.0, back)[view], depth


def is_fitted(data, lookup, names):
    """Classify the whole bank. Mixed/unknown anchors must not be patched twice."""
    possible = {False, True}
    for base in GAITS:
        for style in ("", *run.HAT_SUFFIXES):
            for view, facing in enumerate((8, 5, 2)):
                name = base + style
                start, _ = lookup[name, facing]
                clip = run._decode_clip_record(data, start)
                for i, frame in enumerate(clip["frames"]):
                    parts = {names[e["symbol"]].lower(): e for e in frame["elements"]}
                    hat = parts["swap_hat"]
                    inv = run._mat_inv_2d(parts["headbase_hat"]["matrix"])
                    x, y = run._mat_mul_2d(inv, hat["matrix"])[4:6]
                    for fitted in tuple(possible):
                        u, v = seat(style, view, fitted)
                        # Side idle art has up to 0.052 units of authored drift.
                        if hat["frame"] != view or abs(x-u) > .06 or abs(y-v) > .06:
                            possible.remove(fitted)
                    if not possible:
                        raise ValueError(f"Unrecognized hat seat {name}/{facing}/{i}: {x}, {y}")
    return possible == {True}


def refit(data, verify_only=False):
    spans, lookup, _, names = run.index_clips(data)
    if is_fitted(data, lookup, names):
        return data
    if verify_only:
        raise ValueError("The bank still uses the previous hat positions")
    result = bytearray(data)
    for name, _, start, end in spans:
        clip = run._decode_clip_record(data, start)
        base, suffix = run._split_hat_variant(name)
        style = suffix if base in GAITS else ""
        for frame in clip["frames"]:
            for elem in frame["elements"]:
                view = elem["frame"]
                if names[elem["symbol"]].lower() != "swap_hat" or view not in (0, 1, 2):
                    continue  # Includes the hat on the ground in hide_idle.
                # Some attacks, transformations and jumps omit the head or
                # change views mid-clip. Follow each original hat transform.
                ox, oy = seat(style, view, False)
                nx, ny = seat(style, view, True)
                dx, dy = nx - ox, ny - oy
                if dx or dy:
                    mat = elem["matrix"]
                    a, b, c, d = mat[:4]
                    mat[4] += a * dx + c * dy
                    mat[5] += b * dx + d * dy
        result[start:end] = run._encode_clip_record(clip)
    if not is_fitted(result, lookup, names):
        raise ValueError("Failed to refit hat positions")
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        if z.namelist() != ["anim.bin"]:
            raise ValueError("Expected the standalone wili_body_fit bank")
        info = z.getinfo("anim.bin")
        data = z.read(info)
    fitted = refit(data, args.verify_only)
    if args.out and (args.out.resolve() != args.source.resolve() or fitted is not data):
        run._atomic_write_zip(args.out, info, fitted)
    print("Verified Wili hat anchors" if fitted is data else "Fitted and verified Wili hat anchors")


if __name__ == "__main__":
    main()
