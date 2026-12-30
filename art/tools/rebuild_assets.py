"""Recompile editable art into a separate output folder or verify runtime manifests.

Usage:
    python art/tools/rebuild_assets.py --verify-manifest
    python art/tools/rebuild_assets.py --out art/.work/rebuilt --verify-runtime
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
import zipfile
from pathlib import Path

from build_wili_hold_pickup import HOLD_CLIP_NAMES, patch_body_fit
from build_wili_run_perspective import index_clips
import package_release as pr

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "art/source"
MAX_SHADER_ATLASES = 2


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_ktex_header(data: bytes, label: str) -> None:
    if len(data) < 8 or data[:4] != b"KTEX":
        raise ValueError(f"Invalid KTEX magic in {label}")
    flags = struct.unpack_from("<I", data, 4)[0]
    mip_count = (flags >> 13) & 31
    if mip_count <= 0:
        raise ValueError(f"Invalid KTEX mip count in {label}")
    mips = [struct.unpack_from("<HHHI", data, 8 + 10 * i) for i in range(mip_count)]
    expected = 8 + 10 * mip_count + sum(m[3] for m in mips)
    if expected != len(data):
        raise ValueError(f"KTEX size mismatch in {label}: expected {expected}, got {len(data)}")


def verify_build_archive(archive_path: Path, expected_clips: list[str] | None = None, max_atlases: int = MAX_SHADER_ATLASES) -> dict:
    with zipfile.ZipFile(archive_path) as z:
        if z.testzip() is not None:
            raise ValueError(f"Corrupted zip archive: {archive_path}")
        names = set(z.namelist())
        info: dict = {"archive": archive_path.relative_to(ROOT).as_posix()}
        if "build.bin" in names:
            data = z.read("build.bin")
            off = 0

            def rd(fmt: str):
                nonlocal off
                vals = struct.unpack_from("<" + fmt, data, off)
                off += struct.calcsize("<" + fmt)
                return vals[0] if len(vals) == 1 else vals

            def rstr() -> str:
                return rd(f"{rd('I')}s").decode("utf-8")

            if rd("4s") != b"BILD":
                raise ValueError(f"Invalid build.bin magic in {archive_path}")
            ver, sym_cnt, frame_cnt = rd("III")
            if ver != 6:
                raise ValueError(f"Unsupported build.bin version {ver} in {archive_path}")
            bname = rstr()
            atlases = [rstr() for _ in range(rd("I"))]
            if len(atlases) > max_atlases:
                raise ValueError(
                    f"{archive_path} uses {len(atlases)} atlases (max {max_atlases} for DST standard shader)"
                )
            for atlas in atlases:
                if atlas not in names:
                    raise ValueError(f"Missing atlas {atlas} in {archive_path}")
                verify_ktex_header(z.read(atlas), f"{archive_path.name}:{atlas}")
            info["build"] = bname
            info["atlases"] = atlases
            info["symbols"] = sym_cnt
            info["frames"] = frame_cnt
        if "anim.bin" in names:
            spans, _, _, _ = index_clips(z.read("anim.bin"))
            clip_names = {name for name, *_ in spans}
            if expected_clips is not None:
                missing = sorted(set(expected_clips) - set(clip_names))
                if missing:
                    raise ValueError(f"Missing expected clips in {archive_path}: {missing}")
            info["unique_clips"] = len(clip_names)
        return info


def verify_body_fit_clips_lua(archive_path: Path, clips_lua: Path) -> int:
    with zipfile.ZipFile(archive_path) as z:
        spans, _, _, _ = index_clips(z.read("anim.bin"))
    actual = {name for name, *_ in spans}
    declared = set(re.findall(r'\["([^"]+)"\]\s*=\s*true', clips_lua.read_text(encoding="utf-8")))
    if actual != declared:
        raise ValueError(
            f"Mismatch between {archive_path} and {clips_lua}: "
            f"missing={sorted(actual - declared)}, extra={sorted(declared - actual)}"
        )
    missing_hold = sorted(HOLD_CLIP_NAMES - actual)
    if missing_hold:
        raise ValueError(f"Missing held-scimitar pickup clips in {archive_path}: {missing_hold}")
    return len(actual)


def verify_manifest_only(manifest: dict) -> dict:
    checked = []
    for record in manifest.get("animation_builds", []):
        path = ROOT / record["archive"]
        assert path.is_file(), record["archive"]
        if "runtime_sha256" in record:
            assert sha256_file(path) == record["runtime_sha256"], record["archive"]
        verify_build_archive(path)
        checked.append(record["archive"])

    for record in manifest.get("animation_only_archives", []):
        path = ROOT / record["archive"]
        src = SOURCE / record["source"]
        assert path.is_file() and src.is_file(), record["archive"]
        if "runtime_sha256" in record:
            assert sha256_file(path) == record["runtime_sha256"], record["archive"]
        with zipfile.ZipFile(path) as z:
            assert z.namelist() == ["anim.bin"] and z.read("anim.bin") == src.read_bytes(), record["archive"]
        checked.append(record["archive"])

    for key in ("blink_afterimage", "eclipse_shiv", "eclipse_shiv_awakened", "eye_anim"):
        if key not in manifest:
            continue
        record = manifest[key]
        path = ROOT / record["archive"]
        assert path.is_file(), record["archive"]
        if "runtime_sha256" in record:
            assert sha256_file(path) == record["runtime_sha256"], record["archive"]
        verify_build_archive(path)
        checked.append(record["archive"])

    for record in manifest.get("prebuilt_archives", []):
        path = ROOT / record["archive"]
        assert path.is_file(), record["archive"]
        if "runtime_sha256" in record:
            assert sha256_file(path) == record["runtime_sha256"], record["archive"]
        verify_build_archive(
            path,
            expected_clips=record.get("clips"),
            max_atlases=record.get("max_atlases", MAX_SHADER_ATLASES),
        )
        checked.append(record["archive"])

    actions = None
    if "body_fit" in manifest:
        record = manifest["body_fit"]
        if "action_builder" in record:
            from build_wili_actions import verify_actions
            actions = verify_actions(ROOT / "anim")
        path = ROOT / record["archive"]
        assert path.is_file(), record["archive"]
        if "runtime_sha256" in record:
            assert sha256_file(path) == record["runtime_sha256"], record["archive"]
        clip_count = verify_body_fit_clips_lua(path, ROOT / record["clip_manifest"])
        checked.append(record["archive"])
    else:
        clip_count = None

    for record in manifest.get("ui_textures", []):
        target = ROOT / record["target"]
        assert target.is_file(), record["target"]
        verify_ktex_header(target.read_bytes(), record["target"])
        checked.append(record["target"])

    # Verify mod.manifest matches runtime allow-list
    runtime_names = sorted(pr.runtime_paths() + ["mod.manifest"])
    expected_manifest = pr.make_manifest(runtime_names)
    actual_manifest = (ROOT / "mod.manifest").read_bytes()
    assert actual_manifest == expected_manifest, "mod.manifest is out of sync with runtime files"

    return {
        "mode": "verify-manifest",
        "revision": manifest.get("revision"),
        "verified_art_resources": len(checked),
        "body_fit_unique_clips": clip_count,
        "action_checks": actions,
        "runtime_files_in_manifest": len(runtime_names),
        "ok": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "art/.work/rebuilt")
    parser.add_argument("--verify-runtime", action="store_true")
    parser.add_argument(
        "--verify-manifest",
        action="store_true",
        help="Verify all runtime archives, hashes, KTEX/atlas limits, clip lists, and mod.manifest without recompiling",
    )
    args = parser.parse_args()
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))

    if args.verify_manifest:
        print(json.dumps(verify_manifest_only(manifest), indent=2))
        return

    import dst_art_pipeline as codec
    from build_blink_afterimage import build_archive as build_blink_afterimage
    from build_eclipse_shiv import build_archive as build_eclipse_shiv

    output = args.out.resolve()
    if output == ROOT:
        raise ValueError("Choose a separate output folder; review before replacing runtime assets")

    checked = []
    for record in manifest["animation_builds"]:
        folder = SOURCE / record["source"]
        destination = output / record["archive"]
        if "source_archive" in record:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / record["source_archive"], destination)
        else:
            codec.pack_archive(folder / "build.json", folder / "sprites", destination)
        if args.verify_runtime:
            with zipfile.ZipFile(destination) as compiled, zipfile.ZipFile(ROOT / record["archive"]) as runtime:
                assert set(compiled.namelist()) == set(runtime.namelist()), record["archive"]
                for name in runtime.namelist():
                    assert compiled.read(name) == runtime.read(name), (record["archive"], name)
        checked.append(record["archive"])

    for record in manifest.get("animation_only_archives", []):
        clip = (SOURCE / record["source"]).read_bytes()
        destination = output / record["archive"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(ROOT / record["archive"]) as runtime:
            info = runtime.getinfo("anim.bin")
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(info, clip)
        if args.verify_runtime:
            with zipfile.ZipFile(ROOT / record["archive"]) as runtime:
                assert runtime.namelist() == ["anim.bin"] and runtime.read("anim.bin") == clip, record["archive"]
        checked.append(record["archive"])

    shiv = manifest["eclipse_shiv"]["archive"]
    build_eclipse_shiv(output / shiv, variant="base")
    if args.verify_runtime:
        assert (output / shiv).read_bytes() == (ROOT / shiv).read_bytes(), shiv
    checked.append(shiv)

    if "eclipse_shiv_awakened" in manifest:
        shiv_awk = manifest["eclipse_shiv_awakened"]["archive"]
        build_eclipse_shiv(output / shiv_awk, variant="awakened")
        if args.verify_runtime:
            assert (output / shiv_awk).read_bytes() == (ROOT / shiv_awk).read_bytes(), shiv_awk
        checked.append(shiv_awk)

    for record in manifest.get("prebuilt_archives", []):
        src = ROOT / record["archive"]
        destination = output / record["archive"]
        verify_build_archive(
            src,
            expected_clips=record.get("clips"),
            max_atlases=record.get("max_atlases", MAX_SHADER_ATLASES),
        )
        if "runtime_sha256" in record:
            assert sha256_file(src) == record["runtime_sha256"], record["archive"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, destination)
        checked.append(record["archive"])

    if "body_fit" in manifest:
        body_record = manifest["body_fit"]
        destination = output / body_record["archive"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        if body_record.get("prebuilt") and "action_builder" in body_record:
            # These prebuilt poses include manual corrections made after
            # pickup synthesis. Reapply the final fitting pass, not an
            # earlier generator which would undo the grip transitions.
            from build_wili_actions import patch_archive, verify_actions
            patch_archive(ROOT / body_record["archive"], destination)
            if args.verify_runtime:
                verify_actions(output / "anim")
        elif body_record.get("prebuilt"):
            patch_body_fit(ROOT / body_record["archive"], destination, update_clips_lua=False)
        else:
            from build_wili_body_fit import build as build_body_fit

            generated = output / "body-fit-intermediate"
            build_body_fit(generated)
            patch_body_fit(generated / destination.name, destination, update_clips_lua=False)
        if args.verify_runtime:
            with zipfile.ZipFile(destination) as built, zipfile.ZipFile(ROOT / body_record["archive"]) as existing:
                assert built.read("anim.bin") == existing.read("anim.bin"), body_record["archive"]
            verify_body_fit_clips_lua(ROOT / body_record["archive"], ROOT / body_record["clip_manifest"])
        checked.append(body_record["archive"])

    blink = manifest["blink_afterimage"]["archive"]
    if "source_archive" in manifest["blink_afterimage"]:
        (output / blink).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / manifest["blink_afterimage"]["source_archive"], output / blink)
    else:
        build_blink_afterimage(output / blink, output / "anim/wili.zip",
                               output / manifest["body_fit"]["archive"], output / "anim/swap_scimitar.zip")
    if args.verify_runtime:
        assert (output / blink).read_bytes() == (ROOT / blink).read_bytes(), blink
    checked.append(blink)

    if "eye_anim" in manifest:
        from build_wili_eye_anim import build_archive as build_eye_anim

        eye_archive = manifest["eye_anim"]["archive"]
        build_eye_anim(output / eye_archive)
        if args.verify_runtime:
            assert (output / eye_archive).read_bytes() == (ROOT / eye_archive).read_bytes(), eye_archive
        checked.append(eye_archive)

    for record in manifest["ui_textures"]:
        destination = output / record["target"]
        codec.encode_tex(SOURCE / record["source"], destination, record["format"])
        atlas = Path(record["target"]).with_suffix(".xml")
        shutil.copy2(ROOT / atlas, output / atlas)
        if args.verify_runtime:
            assert destination.read_bytes() == (ROOT / record["target"]).read_bytes(), record["target"]
        checked.append(record["target"])

    print(
        json.dumps(
            {
                "output": str(output),
                "rebuilt_art_resources": len(checked),
                "runtime_content_identical": True if args.verify_runtime else None,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
