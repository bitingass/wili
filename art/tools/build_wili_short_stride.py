"""Rebuild the short coat, charcoal trousers and narrower running tracks.

Start with the two unmodified archives to avoid accumulating offsets:
    mkdir -p art/.work/v131
    git show v1.2.31:anim/wili.zip > art/.work/v131/wili.zip
    git show v1.2.31:anim/wili_body_fit.zip > art/.work/v131/wili_body_fit.zip
    python art/tools/build_wili_short_stride.py --source art/.work/v131 --out art/.work/stride
"""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

import build_wili_front_run_sprites as sprites
import build_wili_run_perspective as run
import encode_ktex
from build_blink_afterimage import build_archive
from build_wili_stride import _samples
from wili_build_bin import parse_build_bin, serialize_build_bin
from wili_front_recovery import apply_recovery
from wili_short_hem import fit_hem
from wili_stance import _pair

BASE = {
    "wili.zip": "cafdda05d76499958ba5a05b1b4be3716afd1376505273550190ae55646b47b2",
    "wili_body_fit.zip": "c66740953388922c6376929b929196bde9782256ea32de2d74188b10f9ad43e6",
}


def _charcoal(texture):
    """Use the colour half of changed BC3 blocks only. Keep every alpha block."""
    def render(palette):
        tiles = {}
        for fid in (20, 21, 22, 26, 27):
            draw = sprites._render_side_leg if fid >= 26 else sprites._render_leg
            tiles["leg", fid] = draw(fid, palette)
        return sprites._patch_page1_ktex(texture, tiles)[0]

    original = render(sprites.LEGACY_KNEE)
    charcoal = render(sprites.KNEE_CLOTH)
    result = bytearray(texture)
    levels = encode_ktex.tex_info(texture)["mips"]
    offset = encode_ktex.HEADER.size + len(levels)*encode_ktex.MIP_HEADER.size
    for i in range(offset, len(result), 16):
        if original[i:i+8] != charcoal[i:i+8]:
            raise ValueError("Knee palette changed the silhouette")
        if original[i+8:i+16] != charcoal[i+8:i+16]:
            result[i+8:i+16] = charcoal[i+8:i+16]
    return bytes(result)


def _tuck(frame, names):
    """Move the far boot behind its cuff while keeping the sorted depth slots."""
    parts = frame["elements"]
    for i, foot in enumerate(parts):
        if names[foot["symbol"]] != "foot" or foot["frame"] not in range(37, 46, 2):
            continue
        leg = parts[i+1]
        if (names[leg["symbol"]] != "leg" or foot["frame"] != leg["frame"]
                or leg["matrix"][4] != foot["matrix"][4]):
            raise ValueError("No matching shin over the recovering boot")
        fm, lm = foot["matrix"], leg["matrix"]
        fm[6], lm[6] = lm[6], fm[6]
        parts[i], parts[i+1] = leg, foot
        return


def _fit_tracks(bank, lookup, names):
    for facing, centre in ((8, .77), (2, -.84)):
        for family in ("carry", "weapon", "scimitar"):
            for suffix in ("", *run.HAT_SUFFIXES):
                for phase in ("loop", "pre", "pst"):
                    start, end = lookup[f"wili_{family}_run_{phase}{suffix}", facing]
                    clip = run._decode_clip_record(bank, start)
                    # Keep the two views in step through start and stop. Both
                    # use the first loop pose to join their respective stances.
                    weights = _samples(dict(clip, facing=8))
                    for i, (frame, (_, weight)) in enumerate(zip(clip["frames"], weights, strict=True)):
                        legs = _pair(frame, names, "leg")
                        feet = _pair(frame, names, "foot")
                        if phase == "loop":
                            offsets = [(centre-foot["matrix"][4])*.25 for foot in feet]
                            if i == 0:
                                seam = offsets
                            if facing == 8:
                                _tuck(frame, names)
                        else:
                            offsets = [dx*weight for dx in seam]
                        for leg, foot, dx in zip(legs, feet, offsets, strict=True):
                            leg["matrix"][4] += dx
                            foot["matrix"][4] += dx
                    payload = run._encode_clip_record(clip)
                    if len(payload) != end-start:
                        raise ValueError(f"Unexpected change in size of {clip['name']}")
                    bank[start:end] = payload


def build(source, out):
    for name, digest in BASE.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Expected {name} from v1.2.31")
    if source.resolve() == out.resolve():
        raise ValueError("Use a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with ZipFile(source / "wili_body_fit.zip") as archive:
        info = archive.getinfo("anim.bin")
        bank = bytearray(archive.read(info))
    _, lookup, _, names = run.index_clips(bank)
    _fit_tracks(bank, lookup, names)
    with ZipFile(out / "wili_body_fit.zip", "w") as target:
        target.writestr(info, bank, compress_type=ZIP_DEFLATED, compresslevel=6)
    loop = run._decode_clip_record(bank, lookup["wili_carry_run_loop", 8][0])
    with ZipFile(source / "wili.zip") as archive, ZipFile(out / "wili.zip", "w") as target:
        for info in archive.infolist():
            data = archive.read(info)
            if info.filename == "build.bin":
                character = parse_build_bin(data)
                fit_hem(character)
                apply_recovery(character, loop, names)
                data = serialize_build_bin(character)
            elif info.filename == sprites.PAGE1_ATLAS_NAME:
                data = _charcoal(data)
            target.writestr(info, data)
    build_archive(out / "wili_blink_afterimage.zip", out / "wili.zip", out / "wili_body_fit.zip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.out)
