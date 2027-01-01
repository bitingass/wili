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
from wili_mantle import BASE_FRAME
from wili_run_front import LEG_CUSTOM_ANKLE_Y, _det2, _make_bone_matrix, _make_trs, _smoothstep
from wili_stance import GROUND, _pair
from wili_stride_mesh import STRIDE_STRENGTH, stride_mesh

# The two feet are ten frames apart. Hold the sole through contact (6..9)
# while the hips pass over it. The swing foot travels mostly in depth.
HEIGHT = (11.9, 13.1, 14.6, 15.6, 14.8, 10.7, 0., 0., 0., 0.,
          8.1, 16.3, 21.75, 23.85, 23.35, 21.1, 17.4, 13.6, 11.5, 11.1)
TRACK = (0., .05, .28, .6, .8, .64, .35, .35, .35, .35,
         .65, 1., 1.2, 1.35, 1.25, 1.05, .78, .39, .12, 0.)
HEEL = (.23, .18, .12, .06, .04, .02, 0., 0., 0., 0.,
        .08, .22, .43, .61, .70, .69, .63, .52, .40, .30)
BANK = (.45, .55, .62, .6, .42, .15, 0., 0., 0., 0.,
        -.55, -1.28, -1.90, -2.15, -2.08, -1.62, -1.16, -.65, -.27, .15)
TRANSFER = {8: (0., 0., 0., 0., -.68, -2.12, -1.48, 0., -.12, -.09),
            2: (0., 0., 0., 0., -.32, -1.38, -1.05, .32, 0., -.14)}
WEIGHT = (0., 0., 0., 0., .08, .30, .6, .95, .8, .3)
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


def _bind(leg, foot):
    lm, fm = leg["matrix"], foot["matrix"]
    length = LEG_CUSTOM_ANKLE_Y.get(leg["frame"], 39.5)
    lm[:4] = _make_bone_matrix(lm[4:6], fm[4:6], math.hypot(*lm[:2]),
                               length, _det2(lm), .50, 1.25)[:4]


def _stride(loop, names):
    facing = loop["facing"]
    frames = loop["frames"]
    # Capture planted x before replacing any matrices, including frame 6.
    fixed = [_pair(frames[6+10*j], names, "foot")[j]["matrix"][4] for j in range(2)]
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
            lm[4] += side
            if facing != 2 or t != 6:
                lm[5] += shift
            lm[5] += {7: 1.05, 8: .42}.get(t, 0.)
            x = fixed[j] if 6 <= t <= 9 else fm[4]
            center = .98 if facing == 8 else .70
            x += sign * (TRACK[t] + STRIDE_STRENGTH * (HEEL[t] + center))
            sx = math.hypot(*fm[:2]) * {6: 1.015, 7: 1.04, 8: 1.015}.get(t, 1.)
            sy = math.hypot(*fm[2:4]) * {7: .952, 8: .994, 9: 1.047}.get(t, 1.)
            sole = 15.5 if foot["frame"] == 21 else 15.
            y = GROUND - HEIGHT[t] - sole * sy
            fm[:6] = _make_trs(x, y, sx, sy, -sign * BANK[t] * STRIDE_STRENGTH, _det2(fm))
            _bind(leg, foot)


def _transition(clip, names, old, new):
    # Only phase-zero feet have a nonzero correction at this join. Ease its
    # delta into each previously fitted pose, retaining the staggered guard.
    for frame, (_, amount) in zip(clip["frames"], _samples(clip), strict=True):
        if not amount:
            continue
        for leg, foot, start, end in zip(_pair(frame, names, "leg"), _pair(frame, names, "foot"),
                                        old, new, strict=True):
            m = foot["matrix"]
            for k in range(6):
                m[k] += (end[k] - start[k]) * amount
            _bind(leg, foot)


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


class StrideCheck:
    """Validate each compiled mesh against its source and actual stride phase.

    Resolve the original drawing from the unchanged UV origin or the
    upper mantle. This keeps sleeve and ankle checks independent of the
    order in which the stride frames were added to the build.
    """

    def __init__(self, character):
        with ZipFile(character) as z:
            self.build = parse_build_bin(z.read("build.bin"))
        self.frames = {}
        self.used = {}
        self.source = {}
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
                src = self.source[name, self._registration(name, frame)]
                expected = stride_mesh(name, src["frame"], _vertices(self.build, src), facing, phase, amount)
                actual = _vertices(self.build, frame)
                if len(expected) != len(actual) or any(
                        math.dist(p, q) > 1e-5 for p, q in zip(expected, actual)):
                    raise ValueError(f"Wrong stride mesh {key} in {clip['name']} at phase {phase}")
                self.used[key] = (facing, phase, amount, src["frame"])
            if self.used[key][:3] != (facing, phase, amount):
                raise ValueError(f"Wrong stride phase for {key} in {clip['name']}")
            part["frame"] = self.used[key][3]


def build_archives(character, body, out):
    with ZipFile(character) as z:
        entries = [(info, z.read(info)) for info in z.infolist()]
        build = parse_build_bin(z.read("build.bin"))
    poses = Poses(build)
    poses.clear_baked()
    with ZipFile(body) as z:
        info = z.getinfo("anim.bin")
        bank = bytearray(z.read(info))
    _, lookup, _, names = run.index_clips(bank)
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
                new = [e["matrix"] for e in first]
                for clip in (loop, load("pre"), load("pst")):
                    if clip is not loop:
                        _transition(clip, names, old, new)
                    poses.bake(clip, names)
                    start, stop = lookup[clip["name"], facing]
                    record = run._encode_clip_record(clip)
                    if len(record) != stop-start:
                        raise ValueError("Run event, layer or duration changed")
                    bank[start:stop] = record
    out.mkdir(parents=True, exist_ok=True)
    run._atomic_write_zip(out / "wili_body_fit.zip", info, bank)
    with ZipFile(out / "wili.zip", "w") as z:
        for entry, data in entries:
            z.writestr(entry, serialize_build_bin(build) if entry.filename == "build.bin" else data)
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
