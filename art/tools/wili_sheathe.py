"""Build the right-handed return from Wili's fitted draw, on Wilson's item_in clock."""
import copy
import struct

import build_wili_run_perspective as run
from build_wili_hold_pickup import hash_name
from wili_action_legs import _ankle
from wili_mantle import follow_sleeves
from wili_run_front import LEG_CUSTOM_ANKLE_Y

NAME = "wili_scimitar_item_in"
BLADE = "wili_sheathe_blade"
CARRY, NORMAL = map(hash_name, ("ARM_carry", "ARM_normal"))
ARM = {"hand", "arm_upper", "arm_upper_skin", "arm_lower", "arm_lower_cuff"}
# Keep the first five blade frames. Ease through the empty wrist swing
# without tweening across the grip change or the side view's depth swap.
KEYS = (15, 13.75, 12.5, 11.25, 10, 9, 8.4, 7.9, 7.45, 7, 6.5,
        6, 5.5, 5, 4, 3.5, 3, 2.5, 2, 1.4, .7, 0)


def _sample(draw, t):
    i = int(t)
    frame = copy.deepcopy(draw[round(t)])
    if i == t:
        return frame
    for a, b, dst in zip(draw[i]["elements"], draw[i+1]["elements"], frame["elements"], strict=True):
        if (a["symbol"], a["layer"]) != (b["symbol"], b["layer"]):
            raise ValueError(f"Different draw layers at {t}")
        dst["matrix"] = [x + (y-x)*(t-i) for x, y in zip(a["matrix"], b["matrix"])]
    return frame


def _settle(e, rest, t):
    # The off-hand in the draw uses a different reflection from idle.
    # Switch at release, then ease the wrist angle into the standing glove.
    m, r = e["matrix"], rest["matrix"]
    def det(v):
        return v[0]*v[3] - v[1]*v[2]
    if det(m)*det(r) < 0:
        m[0], m[1] = -m[0], -m[1]
    w = min(1., t/5)
    w = w*w*(3-2*w)
    for j in range(4):
        m[j] = r[j] + w*(m[j]-r[j])


def _seat_profile(frame, names):
    # The profile idle boots have their own pivots. Keep the exact sole
    # and hip positions while binding the end of each shin to the boot.
    def parts(name):
        return (e for e in frame["elements"] if names[e["symbol"]] == name)
    for shin, boot in zip(parts("leg"), parts("foot"), strict=True):
        m = shin["matrix"]
        x, y = _ankle(boot)
        span = LEG_CUSTOM_ANKLE_Y[shin["frame"]]
        m[2], m[3] = (x-m[4])/span, (y-m[5])/span


def _lower_sleeves(elements, names):
    # Once the hand has cleared the chest, the resting sleeve covers
    # the elbow again. Keep each hand in front of its own sleeve.
    for carry in (False, True):
        arm = {names[e["symbol"]]: e for e in elements
               if names[e["symbol"]] in ARM and (e["layer"] == CARRY) == carry}
        elements.remove(arm["hand"])
        elements.insert(elements.index(arm["arm_upper"]), arm["hand"])
        lower = [arm["arm_lower_cuff"], arm["arm_lower"]]
        for e in lower:
            elements.remove(e)
        pos = elements.index(arm["arm_upper_skin"]) + 1
        elements[pos:pos] = lower


def _make(read, facing, names):
    draw = read("wili_scimitar_item_out", facing)
    guard = read("wili_scimitar_idle_loop", facing)["frames"][0]
    idle = read("idle_loop", facing)["frames"][0]
    # In front and rear views the scimitar arm is idle's non-toggle arm.
    idle["elements"] = [e for e in idle["elements"] if e["layer"] != CARRY]
    rest = {}
    for e in idle["elements"]:
        part = names[e["symbol"]]
        if part not in ARM:
            continue
        holding = (e["layer"] == NORMAL) == (facing == 5)
        if holding:
            e["layer"] = CARRY
        elif e["layer"] == NORMAL:
            e["layer"] = hash_name(part.removesuffix("_skin").removesuffix("_cuff"))
        rest[e["symbol"], holding] = e

    frames = []
    for t in KEYS:
        if t == 0:
            frame = idle
        elif t == 15:
            frame = guard
        else:
            frame = _sample(draw["frames"], t)
        frame["elements"] = [e for e in frame["elements"] if e["layer"] != NORMAL]
        if facing == 5 and t in (0, 15):
            _seat_profile(frame, names)
        if 0 < t <= 5 and facing != 2:
            _lower_sleeves(frame["elements"], names)
        elements = []
        for e in frame["elements"]:
            part = names[e["symbol"]]
            if part == "swap_object":
                e["symbol"] = hash_name(BLADE)
            if part in ARM:
                dest = rest[e["symbol"], e["layer"] == CARRY]
                if part == "hand" and facing == 2 and e["frame"] == 5:
                    e["frame"] = dest["frame"]
                if 0 < t <= 9:
                    _settle(e, dest, t)
            elements.append(e)
            # The inventory has already restored ARM_normal on unequip.
            # Both mutually exclusive layers must show the same arm.
            if e["layer"] == CARRY:
                elements.append(dict(e, layer=NORMAL, matrix=e["matrix"][:]))
        for j, e in enumerate(elements):
            e["matrix"][6] = 10*j/len(elements)-5
        frame["elements"] = elements
        frames.append(frame)
    clip = dict(draw, name=NAME, frames=frames)
    follow_sleeves(clip, {**names, hash_name(BLADE): BLADE})
    return clip


def add_sheathe(data):
    """Append three records, preserving every original ANIM record verbatim."""
    spans, lookup, tail, names = run.index_clips(data)
    def read(name, facing):
        return run._decode_clip_record(data, lookup[name, facing][0])

    new = [_make(read, f, names) for f in (8, 5, 2)]
    counts = list(struct.unpack_from("<4I", data, 8))
    out = bytearray(data[:24])
    start = 24
    def count(clip, delta):
        for frame in clip["frames"]:
            counts[0] += delta*len(frame["elements"])
            counts[1] += delta
            counts[2] += delta*len(frame["events"])
        counts[3] += delta

    for name, facing, a, b in spans:
        if name == NAME:
            out.extend(memoryview(data)[start:a])
            start = b
            count(read(name, facing), -1)
    out.extend(memoryview(data)[start:tail])
    for clip in new:
        count(clip, 1)
        out.extend(run._encode_clip_record(clip))
    struct.pack_into("<4I", out, 8, *counts)
    table = len(out)
    out.extend(data[tail:])
    key = hash_name(BLADE)
    if key not in names:
        struct.pack_into("<I", out, table, len(names)+1)
        out.extend(struct.pack("<II", key, len(BLADE)) + BLADE.encode())
    elif names[key] != BLADE:
        raise ValueError("Hash collision for " + BLADE)
    return out


def check_sheathe(read, names):
    native = read("item_in", 255)
    for facing in (8, 5, 2):
        clip = read(NAME, facing)
        if clip["fps"] != native["fps"]:
            raise ValueError("Scimitar removal rate changed")
        for i, (frame, ref) in enumerate(zip(clip["frames"], native["frames"], strict=True)):
            visible = any(names[e["symbol"]] == "swap_object" for e in ref["elements"])
            def chain(layer):
                return [(names[e["symbol"]], e["frame"], e["matrix"][:6])
                        for e in frame["elements"] if e["layer"] == layer]
            arm = chain(NORMAL)
            if (arm != chain(CARRY) or sorted(e[0] for e in arm) != sorted(ARM | ({BLADE} if visible else set()))
                    or frame["events"] != ref["events"]):
                raise ValueError(f"Incorrect scimitar handoff facing {facing} frame {i}")
