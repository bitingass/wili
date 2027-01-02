"""Bake the end-view stride after the body, sleeve and guard fitting passes.

Use the v1.2.29 fitted body as input and the character build with the new
rear boots. Replaying with the same input does not accumulate offsets.
    git show v1.2.29:anim/wili_body_fit.zip > /tmp/body.zip
    python art/tools/build_wili_stride.py --body /tmp/body.zip --out art/.work/stride

The result uses the existing two texture pages and ANIM element slots.
Idle, profile and other actions still reference the original BILD frames.
"""
import argparse
import math
from pathlib import Path
from zipfile import ZipFile

import build_wili_run_perspective as run
from wili_build_bin import parse_build_bin, serialize_build_bin
from wili_front_recovery import _float32, _recover_mesh, _RECOVERY
from wili_mantle import BASE_FRAME
from wili_rear_waist import fit_waist
from wili_sheathe import add_sheathe
from wili_short_hem import WAIST, shorten
from wili_view_spacing import fit_front_toes, fit_guard_spacing, fit_rear_spacing
from wili_run_front import LEG_CUSTOM_ANKLE_Y, _det2, _make_bone_matrix, _make_trs, _smoothstep
from wili_stance import GROUND, _pair
from wili_stride_mesh import stride_mesh

# The two feet are ten frames apart. These heights are measured from
# the sole, independent of the pitch or drawing of the boot. Keep the
# contact frames 6..9 and pull the heel up immediately after toe-off.
HEIGHT = (11.9, 13.7, 15.45, 16.25, 15.35, 10.65, 0., 0., 0., 0.,
          11.75, 21.6, 27.1, 28.2, 25.85, 21.1, 15.35, 11.45, 9.8, 10.25)

# The ankle drops as weight settles, then lifts off the fixed toe.
# Flex in the direction of travel, with no lateral rotation or drift.
BOOT_HEIGHT = {5: .975, 6: 1.025, 7: .855, 8: 1.062, 9: 1.235,
               10: 1.15, 11: 1.04, 12: .965, 13: .93, 14: .96}
HIP_DROP = {7: 2.25, 8: .85, 9: -.35}
# Measure from the character centre, independent of how the front and
# back artists registered the ankle within the boot. Keep the support
# foot fixed, then draw it back under the body as the other leg loads.
TRACK = (11.10, 11.22, 11.40, 11.65, 11.86, 12.02, 12.10, 12.10, 12.10, 12.10,
         11.94, 11.69, 11.52, 11.40, 11.32, 11.20, 10.98, 10.80, 10.77, 10.93)
TRANSFER = {8: (0., 0., 0., 0., -.68, -2.12, -1.48, 0., -.12, -.09),
            2: (0., 0., 0., 0., -.32, -1.38, -1.05, .32, 0., -.14)}
WEIGHT = (0., 0., 0., 0., .08, .30, .6, .95, .8, .3)
RUN_LEG_WIDTH = 1.15
FIRST = {"leg": 32, "foot": 32, "torso": 164}


def _samples(clip):
    """Match the original start and stop curves at the phase-zero seam."""
    base, _ = run._split_hat_variant(clip["name"])
    phase = base.rsplit("_", 1)[1]
    front = clip["facing"] == 8
    if phase == "loop":
        return [(i, 1.) for i in range(20)]
    if phase == "pre":
        weights = (0., .28, .62, .88) if front else [_smoothstep(i/4) for i in range(4)]
    else:
        weights = ((1., .86, .66, .44, .24, .10, .02, 0.) if front
                   else [1. - _smoothstep(i/7) for i in range(8)])
    return [(0, w) for w in weights]


def _bind(leg, foot, amount=1.):
    lm, fm = leg["matrix"], foot["matrix"]
    length = LEG_CUSTOM_ANKLE_Y.get(leg["frame"], 39.5)
    # Ease width with the stride. Only the transverse axis changes, so the
    # hip, ankle and boot stay registered throughout the contact phase.
    width = math.hypot(*lm[:2]) * (1. + (RUN_LEG_WIDTH - 1.) * amount)
    lm[:4] = _make_bone_matrix(lm[4:6], fm[4:6], width,
                               length, _det2(lm), .50, 1.25)[:4]


def _stride(loop, names):
    facing = loop["facing"]
    frames = loop["frames"]
    center = .77 if facing == 8 else -.84
    for i, frame in enumerate(frames):
        shift = TRANSFER[facing][i % 10]
        side = (-1 if i < 10 else 1) * WEIGHT[i % 10]
        for element in frame["elements"]:
            if names[element["symbol"]] not in ("leg", "foot"):
                element["matrix"][4] += side
                element["matrix"][5] += shift
        for j, (leg, foot) in enumerate(zip(_pair(frame, names, "leg"),
                                            _pair(frame, names, "foot"), strict=True)):
            t, sign = (i + 10*j) % 20, 2*j - 1
            lm, fm = leg["matrix"], foot["matrix"]
            x = center + sign * TRACK[t]
            # Keep the knee over the instep instead of fanning the feet
            # out from a narrow pelvis. The body still shifts above it.
            lm[4] = x
            if facing != 2 or t != 6:
                lm[5] += shift
            lm[5] += HIP_DROP.get(t, 0.)
            sx = math.hypot(*fm[:2]) * {6: 1.005, 7: 1.04, 9: .985, 10: .99}.get(t, 1.)
            sy = math.hypot(*fm[2:4]) * BOOT_HEIGHT.get(t, 1.)
            sole = 15.5 if foot["frame"] == 21 else 15.
            y = GROUND - HEIGHT[t] - sole * sy
            fm[:6] = _make_trs(x, y, sx, sy, 0., _det2(fm))
            _bind(leg, foot)


def _transition(clip, names, idle, old, new):
    # Both views transition between their real stance and the same
    # lateral path. Leave the guard's stagger and vertical timing intact.
    hips = _pair(idle, names, "leg")
    boots = _pair(idle, names, "foot")
    end_hips = _pair(new, names, "leg")
    end_boots = _pair(new, names, "foot")
    # Keep the same spread on each transition frame even though the two
    # perspective drawings change height at slightly different rates.
    lateral = _samples(dict(clip, facing=8))
    for frame, (_, amount), (_, t) in zip(clip["frames"], _samples(clip), lateral, strict=True):
        for j, (leg, foot) in enumerate(zip(_pair(frame, names, "leg"),
                                            _pair(frame, names, "foot"), strict=True)):
            m, lm = foot["matrix"], leg["matrix"]
            if not amount:
                lm[:6] = hips[j]["matrix"][:6]
                m[:6] = boots[j]["matrix"][:6]
                continue
            end = end_boots[j]["matrix"]
            for k in (0, 1, 2, 3, 5):
                m[k] += (end[k] - old[j][k]) * amount
            m[2] += (1-amount) * boots[j]["matrix"][2]
            m[4] = (1-t) * boots[j]["matrix"][4] + t * end[4]
            lm[4] = (1-t) * hips[j]["matrix"][4] + t * end_hips[j]["matrix"][4]
            _bind(leg, foot, amount)


def _parts(clip, names):
    for frame, (i, amount) in zip(clip["frames"], _samples(clip), strict=True):
        for name in FIRST:
            parts = _pair(frame, names, name)
            if len(parts) != (1 if name == "torso" else 2):
                raise ValueError(f"Unexpected {name} count in {clip['name']}")
            for j, part in enumerate(parts):
                yield part, name, (i+10*j) % 20, amount


def _vertices(build, frame):
    start = frame["vertex_start"]
    return build["vertices"][start:start + frame["vertex_count"]]


class Poses:
    """Share a pose across hats, hands and weapons when its drawing agrees."""
    def __init__(self, build):
        self.build = build
        self.frames = {s["name"]: s["frames"] for s in build["symbols"] if s["name"] in FIRST}
        self.sources = {(n, a["frame"]): a for n, frames in self.frames.items() for a in frames
                        if a["frame"] < FIRST[n]}
        self.ids = {name: {} for name in FIRST}

    def clear_baked(self):
        # The generated meshes are appended in one block. Preserve all
        # original offsets so the new boots can also be rebuilt in place.
        end = max(f["vertex_start"] + f["vertex_count"] for s in self.build["symbols"]
                  for f in s["frames"] if f["frame"] < FIRST.get(s["name"], math.inf))
        del self.build["vertices"][end:]
        for name, frames in self.frames.items():
            frames[:] = [a for a in frames if a["frame"] < FIRST[name]]

    def bake(self, clip, names):
        facing = clip["facing"]
        for part, name, phase, amount in _parts(clip, names):
            if not amount:
                continue
            fid = part["frame"]
            key = (fid, facing, phase, amount)
            lookup = self.ids[name]
            if key not in lookup:
                src = self.sources[name, fid]
                vs = stride_mesh(name, fid, _vertices(self.build, src), facing, phase, amount)
                index = FIRST[name] + len(lookup)
                lookup[key] = index
                self.frames[name].append(dict(src, frame=index, duration=1,
                                              vertex_start=len(self.build["vertices"]), vertex_count=len(vs)))
                self.build["vertices"].extend(vs)
            part["frame"] = lookup[key]


def _panel_source(vertices, frame):
    """Restore the two original corner pins used to generate the moving hem.

    The short cut was applied *after* the stride bake. Its waist row still
    encodes the untrimmed width and the frame bounds retain the old length.
    Keep all the original mantle and seam vertices for the full pose check.
    """
    waist = [p for p in vertices if p[1] == WAIST]
    edge = min(p[4] for p in vertices if p[1] > WAIST)
    # Recover the original four-decimal pin before rounding to BILD float32.
    y = round(frame["y"] + frame["h"] / 2, 4)
    pins = {p[3]: p[0] for p in (min(waist), max(waist))}
    return _float32((pins[p[3]], y, *p[2:]) if p[4] == edge and p[3] in pins else p
                    for p in vertices)


class StrideCheck:
    """Validate each compiled mesh against its source and actual stride phase.

    Resolve the original drawing from the containing UV tile or the
    upper mantle. This keeps sleeve and ankle checks independent of the
    order in which the stride frames were added to the build.
    """

    def __init__(self, character):
        with ZipFile(character) as z:
            self.build = parse_build_bin(z.read("build.bin"))
        self.frames = {}
        self.used = {}
        self.source = {}
        self.short_hem = False
        for symbol in self.build["symbols"]:
            name = symbol["name"]
            if name not in FIRST:
                continue
            for a in symbol["frames"]:
                fid = a["frame"]
                if fid >= FIRST[name]:
                    self.frames[name, fid] = a
                elif (BASE_FRAME.get(fid, fid) in (0, 6) if name == "torso" else 20 <= fid <= 25):
                    self.source[name, self._registration(name, a)] = a
                    if name == "torso" and fid == 0:
                        end = max(p[1] for p in _vertices(self.build, a))
                        self.short_hem = end < a["y"] + a["h"]/2 - .01
        # The rolling boot samples inside its tile instead of starting at
        # the corner of the original UV quad. Older banks retain that corner.
        self.recovery = any((name, self._registration(name, a)) not in self.source
                            for (name, _), a in self.frames.items() if name == "foot")

    def _registration(self, name, frame):
        vs = _vertices(self.build, frame)
        if name == "torso":
            return tuple(p for p in vs if p[1] < -14)
        return vs[0][3:]

    def resolve(self, clip, names):
        """Restore the source ids on the temporary, decoded validation copy."""
        facing = clip["facing"]
        for part, name, phase, amount in _parts(clip, names):
            key = (name, part["frame"])
            if not amount:
                if key[1] >= FIRST[name]:
                    raise ValueError(f"Running mesh at rest in {clip['name']}")
                continue
            if key not in self.used:
                frame = self.frames[key]
                turning = self.recovery and facing == 8 and phase in _RECOVERY and name != "torso"
                if turning and name == "foot":
                    # The turn uses only the interior of foot:21. Recompute
                    # the entire cropped UV mesh below before accepting it.
                    src = next(a for (n, _), a in self.source.items() if n == name and a["frame"] == 21)
                else:
                    src = self.source[name, self._registration(name, frame)]
                vertices = _vertices(self.build, src)
                if self.short_hem and name == "torso":
                    vertices = _panel_source(vertices, src)
                expected = stride_mesh(name, src["frame"], vertices, facing, phase, amount)
                if self.short_hem and name == "torso":
                    expected = shorten(_float32(expected))
                elif turning:
                    expected = _recover_mesh(name, expected, phase, part["matrix"][3])
                actual = _vertices(self.build, frame)
                if len(expected) != len(actual) or any(
                        math.dist(p, q) > 1e-5 for p, q in zip(expected, actual)):
                    raise ValueError(f"Wrong stride mesh {key} in {clip['name']} at phase {phase}")
                self.used[key] = (facing, phase, amount, src["frame"])
            if self.used[key][:3] != (facing, phase, amount):
                raise ValueError(f"Wrong stride phase for {key} in {clip['name']}")
            part["frame"] = self.used[key][3]
            if name == "foot" and amount == 1.:
                m = part["matrix"]
                sole = 15.5 if part["frame"] == 21 else 15.
                clearance = GROUND - (m[5] + sole * m[3])
                if abs(clearance - HEIGHT[phase]) > .001:
                    raise ValueError(f"Incorrect sole height in {clip['name']} at phase {phase}")


def build_archives(character, body, out):
    with ZipFile(character) as z:
        entries = [(info, z.read(info)) for info in z.infolist()]
        build = parse_build_bin(z.read("build.bin"))
    poses = Poses(build)
    poses.clear_baked()
    fit_waist(build)
    with ZipFile(body) as z:
        info = z.getinfo("anim.bin")
        bank = bytearray(z.read(info))
    _, lookup, _, names = run.index_clips(bank)
    fit_rear_spacing(bank, lookup, names)
    fit_guard_spacing(bank, lookup, names, True)
    fit_front_toes(bank, lookup, names)
    for facing in run.TARGET_FACINGS:
        for family in ("carry", "weapon", "scimitar"):
            for suffix in ("", *run.HAT_SUFFIXES):
                def load(phase):
                    key = f"wili_{family}_run_{phase}{suffix}", facing
                    return run._decode_clip_record(bank, lookup[key][0])

                loop = load("loop")
                first = _pair(loop["frames"][0], names, "foot")
                if any(e["frame"] >= FIRST["foot"] for e in first):
                    raise ValueError("Use the original fitted body bank from v1.2.29")
                old = [e["matrix"][:] for e in first]
                _stride(loop, names)
                idle_name = run._idle_clip_for_base(f"wili_{family}_run_loop") + suffix
                idle = run._decode_clip_record(bank, lookup[idle_name, facing][0])["frames"][0]
                for clip in (loop, load("pre"), load("pst")):
                    if clip is not loop:
                        _transition(clip, names, idle, old, loop["frames"][0])
                    poses.bake(clip, names)
                    start, stop = lookup[clip["name"], facing]
                    record = run._encode_clip_record(clip)
                    if len(record) != stop-start:
                        raise ValueError("Run event, layer or duration changed")
                    bank[start:stop] = record
    out.mkdir(parents=True, exist_ok=True)
    run._atomic_write_zip(out / "wili_body_fit.zip", info, add_sheathe(bank))
    with ZipFile(out / "wili.zip", "w") as z:
        for entry, data in entries:
            z.writestr(entry, serialize_build_bin(build) if entry.filename == "build.bin" else data)
    # The fallback scimitar bank uses a smaller rig and its own guard.
    attack = character.with_name("wili_scimitar_attack.zip")
    if attack.exists():
        with ZipFile(attack) as z:
            info = z.getinfo("anim.bin")
            bank = bytearray(z.read(info))
        _, lookup, _, names = run.index_clips(bank)
        fit_guard_spacing(bank, lookup, names, False)
        run._atomic_write_zip(out / attack.name, info, bank)
    print({name: len(ids) for name, ids in poses.ids.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--character", type=Path, default=run.ROOT / "anim/wili.zip")
    parser.add_argument("--body", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.resolve() in (args.character.resolve().parent, args.body.resolve().parent):
        parser.error("Stage outputs separately from the originals")
    build_archives(args.character, args.body, args.out)
