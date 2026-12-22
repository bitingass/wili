"""Build the registered Eclipse Shiv sprites and its eight natural moon loops."""
from functools import lru_cache
from pathlib import Path
import argparse
import json
import math
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from PIL import Image

import dst_art_pipeline as codec
from build_wili_scimitar_attack import serialize
from anim_draw_order import normalize_draw_order
from encode_ktex import encode_image

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "art/source"
DESIGN = SOURCE / "illustrations/weapon/eclipse-shiv"
sys.path.insert(0, str(DESIGN))
import eclipse_looks

BANK = "wili_eclipse_shiv"
WORK = ROOT / "art/.work/envoy-model/weapon"
CANVAS = (320, 330)
PIVOT = np.array([138., 83.])
EDGE_RESOLUTION = 2
WEAPON_RESOLUTION = 4.0
GLINT_DENSITY_CANDIDATES = (3.6, 3.4, 3.2, 3.0, 2.8, 2.6, 2.4, 2.2, 2.0)
HELD_SCALE = 1.05
# Exact world scale applied to swap_object inside anim/wili_body_fit.zip (idle_loop / run_loop across all facings).
# Matching ground_unit = held_unit * SWAP_OBJECT_CARRY_SCALE ensures exact 1:1 held vs ground physical size in-game.
SWAP_OBJECT_CARRY_SCALE = 0.9486
GROUND_BURIAL_FRACTION = 0.165
OUTLINE_RADIUS = 2.15
OUTLINE_TAPER_MIN = 0.62
OUTLINE_INK_RGB = (6, 7, 10)
POST_INK_LOCK = 0.55
R = Image.Resampling
PLACEMENT = json.loads((DESIGN.parent / "placement.json").read_text(encoding="utf8"))
REGISTER = json.loads((DESIGN / "registration.json").read_text(encoding="utf8"))
SOURCE_GRIP = np.array(REGISTER["grip"], dtype=float)
SOURCE_TIP = np.array(REGISTER.get("alignment_tip", REGISTER["tip"]), dtype=float)
SWAP = json.loads((SOURCE / "anim/swap_scimitar/build.json").read_text(encoding="utf8"))
PROP = json.loads((SOURCE / "anim/scimitar/build.json").read_text(encoding="utf8"))


def axes(v):
    x, y = v / np.linalg.norm(v)
    return np.array(((x, -y), (y, x)))


# Use the original grip and direction; size the blade by the palm-to-tip
# fraction in the blueprint's held-weapon inset (the pommel is occluded).
old = PLACEMENT["held"][0]
held_size = json.loads((DESIGN / "design.json").read_text(encoding="utf8"))["held_size"]
reference_span = np.linalg.norm(np.subtract(held_size["reference_tip_px"],held_size["reference_palm_px"]))
target_reach = reference_span / held_size["reference_figure_height_px"] * held_size["game_front_idle_height_units"]
held_scale = target_reach / held_size["prior_projected_palm_to_tip_units"]
REACH = (np.array(PLACEMENT["source_tip"]) - old["source_grip_anchor"]) * old["pixel_scale"] * held_scale
MATRIX = (axes(REACH) @ np.diag((1., -1.)) @ axes(SOURCE_TIP-SOURCE_GRIP).T
          * (np.linalg.norm(REACH) / np.linalg.norm(SOURCE_TIP-SOURCE_GRIP)))


def project(art, dest=PIVOT, size=CANVAS, scale=1.):
    inverse = np.linalg.inv(MATRIX * scale)
    shift = SOURCE_GRIP - inverse @ dest
    src_step = float(np.linalg.norm(inverse[:, 0]))
    # Transform in premultiplied alpha so translucent flames/stardust never pick up dark fringe halos.
    src_pm = art.convert("RGBa")
    # Only prefilter by 0.5x when downsampling strongly (e.g. 1x layout/ground sprites).
    # At HD atlas densities (>=2x), sample directly from the full 1536x1024 master for razor sharpness!
    if src_step > 2.2:
        pre = 0.5
        src_pm = src_pm.resize((art.width // 2, art.height // 2), R.LANCZOS)
    else:
        pre = 1.0
    m = pre * inverse
    p = pre * shift
    out_pm = src_pm.transform(tuple(size), Image.Transform.AFFINE,
                              (*m[0], p[0], *m[1], p[1]), R.BICUBIC)
    return out_pm.convert("RGBA")


def apply_shiv_ink(sprite, radius_px, taper_min=OUTLINE_TAPER_MIN, ink_rgb=OUTLINE_INK_RGB, ink_lock=POST_INK_LOCK, density=2.0):
    """Apply crisp DST jet-black outer contour and lock resampled interior ink."""
    bbox = sprite.getchannel("A").getbbox()
    if bbox is None:
        return sprite
    extent = math.ceil(radius_px + 0.5)
    pad = extent + 2
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(sprite.width, bbox[2] + pad)
    y1 = min(sprite.height, bbox[3] + pad)
    sub = sprite.crop((x0, y0, x1, y1))

    if ink_lock > 0:
        arr = np.asarray(sub, dtype=np.float32).copy()
        a = arr[:, :, 3] / 255.0
        rgb = arr[:, :, :3]
        lum = rgb @ np.array((0.253, 0.60, 0.147), dtype=np.float32)
        dark = np.clip((34.0 - lum) / 20.0, 0.0, 1.0) * np.clip((a - 0.4) / 0.4, 0.0, 1.0) * ink_lock
        ink_arr = np.array(ink_rgb, dtype=np.float32)
        arr[:, :, :3] = rgb * (1.0 - dark[..., None]) + ink_arr * dark[..., None]
        sub = Image.fromarray(np.rint(np.clip(arr, 0, 255)).astype(np.uint8), "RGBA")
    alpha = np.asarray(sub.getchannel("A"), dtype=np.float32) / 255.0
    solid = alpha > 0.5
    left = np.argmax(solid, axis=1)
    right = alpha.shape[1] - np.argmax(solid[:, ::-1], axis=1)
    width = np.where(solid.any(axis=1), right - left, 0)
    tip_width = max(8.5, 8.5 * float(density))
    row_radius = radius_px * (taper_min + (1.0 - taper_min) * np.clip(width / tip_width, 0.0, 1.0))
    height, cols = alpha.shape
    padded = np.pad(alpha, extent)
    expanded = alpha.copy()
    for dy in range(-extent, extent + 1):
        for dx in range(-extent, extent + 1):
            distance = math.hypot(dx, dy)
            if distance >= radius_px + 0.5:
                continue
            nearby = padded[extent + dy:extent + dy + height, extent + dx:extent + dx + cols]
            coverage = np.clip(row_radius + 0.5 - distance, 0, 1)
            np.maximum(expanded, nearby * coverage[:, None], out=expanded)
    underlay = Image.new("RGBA", sub.size, (*ink_rgb, 0))
    underlay.putalpha(Image.fromarray(np.rint(expanded * 255).astype(np.uint8)))
    underlay.alpha_composite(sub)
    out = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    out.paste(underlay, (x0, y0))
    return out


@lru_cache(maxsize=1)
def ground_layout():
    art = project(eclipse_looks.master())
    solid = np.asarray(art.getchannel("A")) > 127
    rows = np.where(solid)[0]
    binding = PLACEMENT["ground"]
    # Exact 1:1 physical scale match between in-game held weapon (including wili_body_fit's
    # swap_object carry matrix scale) and the planted ground prop.
    _, base_held_unit = world_at(
        SWAP["symbols"][0]["frames"][0],
        np.array(PLACEMENT["held"][0]["canvas_size"], dtype=float),
        np.array(PLACEMENT["held"][0]["target_grip_anchor_png"], dtype=float),
    )
    _, base_ground_unit = world_at(
        PROP["symbols"][0]["frames"][0],
        np.array(binding["canvas_size"], dtype=float),
        np.zeros(2, dtype=float),
    )
    target_ground_unit = base_held_unit * HELD_SCALE * SWAP_OBJECT_CARRY_SCALE
    scale = float(target_ground_unit[0] / base_ground_unit[0])
    floor = binding["ground_line_png"]
    # Bury a consistent fraction of the sharp tip into the soil while keeping both cutting-edge
    # barbs and both black dorsal hooks cleanly above the front grass tuft.
    cut = round(rows.max() - GROUND_BURIAL_FRACTION * (rows.max() - rows.min() + 1))
    xs = np.flatnonzero(solid[cut - 1])
    if not len(xs):
        raise ValueError("The planted knife does not cross the soil plane.")
    gx = binding["contact_center_png"][0] - ((xs[0] + xs[-1]) / 2 - PIVOT[0]) * scale
    # Match the native soil line exactly at the clipped atlas row.
    gy = floor - (cut - PIVOT[1]) * scale
    return scale, np.array((gx, gy)), cut


def editable_sprites():
    art = eclipse_looks.surface("waxing_half")
    for idx, slot in enumerate(PLACEMENT["held"]):
        path = SOURCE/"anim/swap_scimitar/sprites"/slot["file"]
        sprite = project(art, np.array(slot["target_grip_anchor_png"]), slot["canvas_size"], HELD_SCALE)
        bounds = sprite.getchannel("A").point(lambda n:255 if n>40 else 0).getbbox()
        if min(bounds[0], bounds[1]) <= 0 or bounds[2]>=sprite.width or bounds[3]>=sprite.height:
            raise ValueError(f"Held frame {idx} clipped: {bounds}")
        sprite.save(path)
    binding = PLACEMENT["ground"]
    scale, anchor, _ = ground_layout()
    ground = project(art, anchor, binding["canvas_size"], scale)
    floor = round(binding["ground_line_png"])
    ground.paste((0,0,0,0),(0,floor,ground.width,ground.height))
    ground.save(SOURCE/"anim/scimitar/sprites"/binding["file"])
    icon = art.crop(art.getbbox())
    icon.thumbnail((56,56),R.LANCZOS)
    inventory = Image.new("RGBA",(64,64))
    inventory.paste(icon,((64-icon.width)//2,(64-icon.height)//2))
    inventory = apply_shiv_ink(inventory, radius_px=1.25, taper_min=0.70, ink_lock=0.45, density=1.0)
    inventory.save(SOURCE/"ui/images/inventoryimages/scimitar.png")


def world_at(slot, canvas, location):
    unit = np.array((slot["w"],slot["h"]))/canvas
    center = np.array((slot["x"],slot["y"]))
    return center+(location-np.array(canvas)/2)*unit, unit


def light_overlay(surface, lit):
    """Extract only changing light/particles from two registered straight-alpha cels."""
    # In premultiplied colour, target = layer + surface * (1 - layer_alpha).
    # On opaque metal the colour channels give the smallest possible layer
    # alpha. Unchanged ink therefore stays entirely on the physical weapon.
    base = np.asarray(surface).astype(np.float32)/255
    target = np.asarray(lit).astype(np.float32)/255
    base[:,:,:3] *= base[:,:,3:4]
    target[:,:,:3] *= target[:,:,3:4]
    delta = target - base
    cover = np.where(delta >= 0, delta/np.maximum(1-base, 1e-6),
                     -delta/np.maximum(base, 1e-6))
    alpha = np.clip(cover.max(axis=2,keepdims=True), 0, 1)
    # Strip sub-LSB resampling dust (<= 2/255) so unchanged handle pixels never inflate glint atlas rects.
    alpha = np.where(alpha <= (2.5 / 255.0), 0.0, alpha)
    rgb = base[:,:,:3] + delta[:,:,:3]/np.maximum(alpha, 1e-6)
    rgb = np.where(alpha > 0.0, np.clip(rgb, 0, 1), 0.0)
    rgba = np.concatenate((rgb, alpha), axis=2)
    return Image.fromarray(np.rint(rgba*255).astype(np.uint8))


def bank_for_variant(variant="base"):
    if variant == "base":
        return BANK
    if variant == "awakened":
        return BANK + "_awakened"
    raise ValueError(f"Unknown Eclipse Shiv variant: {variant}")


def _shelf_pack_sizes(size_items, side=4096, padding=4):
    """Run DST 4-texel-aligned shelf packer on (name, w, h) tuples and return (pages, extents)."""
    pages = [[]]
    extents = [[0, 0]]
    x = y = padding
    row = 0
    for name, w, h in sorted(size_items, key=lambda t: (-t[2], -t[1], t[0])):
        if x + w + padding > side:
            x, y, row = padding, y + row + 2 * padding, 0
        if y + h + padding > side:
            pages.append([])
            extents.append([0, 0])
            x = y = padding
            row = 0
        pages[-1].append((name, x, y))
        ex = extents[-1]
        ex[0] = max(ex[0], x + w + padding)
        ex[1] = max(ex[1], y + h + padding)
        x += 4 * math.ceil((w + 2 * padding) / 4)
        row = max(row, 4 * math.ceil(h / 4))
    return pages, extents


def build_assets(variant="base"):
    bank = bank_for_variant(variant)
    norm_size = np.array(PLACEMENT["held"][0]["canvas_size"])
    hand_origins = []
    for i, slot in enumerate(SWAP["symbols"][0]["frames"]):
        grip = np.array(PLACEMENT["held"][i]["target_grip_anchor_png"])
        origin, held_unit = world_at(slot,norm_size,grip)
        hand_origins.append(origin)
    held_unit *= HELD_SCALE
    ground_record = PLACEMENT["ground"]
    ground_scale, ground_grip, cut = ground_layout()
    ground_origin, ground_unit = world_at(PROP["symbols"][0]["frames"][0],
                                          np.array(ground_record["canvas_size"]),ground_grip)
    ground_unit *= ground_scale
    symbols = []; clips = []; tiles = {}; alias = {}
    names = {codec.hash_name(bank):bank}

    def symbol(name,frames):
        key=codec.hash_name(name)
        names[key]=name
        symbols.append(dict(name=name,hash=key,frames=frames))
        return key

    def record(frame,duration,rect,origin,unit,png):
        l,t,r,b=rect
        center=origin+(np.array(((l+r)/2,(t+b)/2))-PIVOT)*unit
        return dict(frame=frame,duration=duration,x=center[0],y=center[1],
                    w=(r-l)*unit[0],h=(b-t)*unit[1],png=png)

    def element(key,frame,translation=(0,0),depth=-5):
        return dict(symbol=key,layer=key,frame=frame,matrix=[1,0,0,1,*translation,depth])

    def clip(name,timeline,boxes):
        # These coordinates are conservative, stable throughout a single loop.
        left=min(x-w/2 for x,y,w,h in boxes);right=max(x+w/2 for x,y,w,h in boxes)
        top=min(y-h/2 for x,y,w,h in boxes);bottom=max(y+h/2 for x,y,w,h in boxes)
        bbox=[(left+right)/2,(top+bottom)/2,right-left,bottom-top]
        frames = [normalize_draw_order(dict(bbox=bbox, events=[], elements=els))
                  for els in timeline]
        clips.append(dict(name=name,root=codec.hash_name(bank),facing=255,fps=25,frames=frames))

    grass=PROP["symbols"][1]
    grass_frame=grass["frames"][0].copy();grass_frame["png"]="grass"
    tiles["grass"]=codec.read_sprite(SOURCE/"anim/scimitar/sprites",grass["frames"][0],grass)
    grass_key=symbol("shiv_ground_grass",[grass_frame])
    def bbox(fr,offset=(0,0)):
        return [fr["x"]+offset[0],fr["y"]+offset[1],fr["w"],fr["h"]]

    def project_cel(image, cel_density):
        edge_canvas = tuple(int(round(v * cel_density)) for v in CANVAS)
        return project(image, dest=PIVOT * cel_density, size=edge_canvas, scale=cel_density)

    def tile(name, image):
        rect = image.getchannel("A").getbbox()
        if rect is None:
            raise ValueError(f"Empty shiv tile: {name}")
        tiles[name] = image.crop(rect)
        return np.array(rect, dtype=float)

    def planted(name, frame, rect, cel_density):
        l, t, r, b = rect
        bottom = min(b, int(round(cut * cel_density)))
        if bottom <= t:
            raise ValueError(f"No pixels above soil: {name}")
        alias[name + "_cut"] = (name, (bottom - t) / max(b - t, 1.0))
        return record(frame, 1, np.array((l, t, r, bottom), dtype=float) / cel_density,
                      ground_origin, ground_unit, name + "_cut")

    # Dual-density HD single-atlas packing:
    # 1) Render the 8 physical weapons & 56 living Phase Eyes at 4x native sharpness (~12% of 4096x4096).
    # 2) Probe glint bounding boxes to auto-pick the highest glint density (~2.8x-3.4x) that packs ALL 305 tiles into ONE 4096x4096 atlas!
    weapon_density = WEAPON_RESOLUTION
    count = eclipse_looks.FRAMES
    eye_default_held = None
    eye_default_ground = None
    phase_meta = {}

    for phase in eclipse_looks.PHASES:
        raw_surf = eclipse_looks.surface(phase, variant=variant)
        surface_hi = project_cel(raw_surf, weapon_density)
        weapon_name = "shiv_weapon_" + phase
        outlined = apply_shiv_ink(surface_hi, OUTLINE_RADIUS * weapon_density, density=weapon_density)
        weapon_rect = tile(weapon_name, outlined)
        symbol(weapon_name, [record(idx, 3, weapon_rect / weapon_density, origin, held_unit, weapon_name)
                             for idx, origin in zip((0, 5), hand_origins)])
        ground_weapon = planted(weapon_name, 0, weapon_rect, weapon_density)
        ground_weapon_key = symbol("shiv_planted_" + phase, [ground_weapon])

        # Living Phase Eye layer at 4x HD: 7 gaze/blink poses per moon phase (~44x108 sharp texels!)
        eye_center_held_fr = None
        eye_center_ground_fr = None
        for pose in eclipse_looks.EYE_POSES:
            ep_tile_name = f"eye_{phase}_{pose}"
            ep_cel = project_cel(eclipse_looks.eye_patch(phase, pose, variant=variant), weapon_density)
            ep_rect = tile(ep_tile_name, ep_cel)
            held_eye_fr = record(0, 1, ep_rect / weapon_density, np.zeros(2), held_unit, ep_tile_name)
            ground_eye_fr = record(0, 1, ep_rect / weapon_density, ground_origin, ground_unit, ep_tile_name)
            symbol(f"shiv_eye_{phase}_{pose}", [held_eye_fr])
            symbol(f"shiv_ground_eye_{phase}_{pose}", [ground_eye_fr])
            if pose == "center":
                eye_center_held_fr = held_eye_fr
                eye_center_ground_fr = ground_eye_fr

        if eye_default_held is None:
            eye_default_held = symbol("shiv_eye", [eye_center_held_fr])
            eye_default_ground = symbol("shiv_ground_eye", [eye_center_ground_fr])
        phase_meta[phase] = (raw_surf, ground_weapon, ground_weapon_key, eye_center_held_fr, eye_center_ground_fr)

    # Probe representative glint frame sizes at 2.0x to select the highest single-atlas HD glint density
    probe_density = 2.0
    probe_sizes = {}
    for phase in eclipse_looks.PHASES:
        raw_surf = phase_meta[phase][0]
        surf_p = project_cel(raw_surf, probe_density)
        mw = mh = 0
        for fi in (0, 6, 15, 22):
            lit_p = project_cel(eclipse_looks.weapon(phase, time=fi * eclipse_looks.PERIOD / count, variant=variant), probe_density)
            ov = light_overlay(surf_p, lit_p)
            bb = ov.getchannel("A").getbbox()
            if bb:
                mw = max(mw, bb[2] - bb[0])
                mh = max(mh, bb[3] - bb[1])
        probe_sizes[phase] = (mw / probe_density, mh / probe_density)

    fixed_items = [(n, im.width, im.height) for n, im in tiles.items()]
    glint_density = GLINT_DENSITY_CANDIDATES[-1]
    for cand in GLINT_DENSITY_CANDIDATES:
        est_items = list(fixed_items)
        for phase in eclipse_looks.PHASES:
            bw, bh = probe_sizes[phase]
            ew = int(math.ceil(bw * cand * 1.05)) + 4
            eh = int(math.ceil(bh * cand * 1.05)) + 4
            for i in range(count):
                est_items.append((f"{phase}_{i}", ew, eh))
        est_pages, _ = _shelf_pack_sizes(est_items, side=4096, padding=4)
        if len(est_pages) == 1:
            glint_density = cand
            break

    glint_tile_names = []
    for phase in eclipse_looks.PHASES:
        raw_surf, ground_weapon, ground_weapon_key, eye_center_held_fr, eye_center_ground_fr = phase_meta[phase]
        surface_g = project_cel(raw_surf, glint_density)
        held_frames = []; ground_frames = []
        for i in range(count):
            key = f"{phase}_{i}"
            lit = project_cel(eclipse_looks.weapon(phase, time=i * eclipse_looks.PERIOD / count, variant=variant), glint_density)
            rect = tile(key, light_overlay(surface_g, lit))
            glint_tile_names.append(key)
            held_frames.append(record(i, 1, rect / glint_density, np.zeros(2), held_unit, key))
            ground_frames.append(planted(key, i, rect, glint_density))
        held = symbol("shiv_glint_" + phase, held_frames)
        ground_glint = symbol("shiv_ground_glint_" + phase, ground_frames)
        for group, offset in zip(("a", "b"), hand_origins):
            clip("held_" + group + "_" + phase,
                 [[element(eye_default_held, 0, offset, -5.2), element(held, n, offset, -5.0)] for n in range(count)],
                 [bbox(fr, offset) for fr in held_frames] + [bbox(eye_center_held_fr, offset)])
        prop_shift = (.45, .10); grass_shift = (0, -2.15)
        clip("ground_" + phase,
             [[element(grass_key, 0, grass_shift, -6), element(eye_default_ground, 0, prop_shift, -5.2),
               element(ground_glint, n, prop_shift, -5.1), element(ground_weapon_key, 0, prop_shift)] for n in range(count)],
             [bbox(fr, prop_shift) for fr in ground_frames] + [bbox(eye_center_ground_fr, prop_shift), bbox(ground_weapon, prop_shift), bbox(grass_frame, grass_shift)])

    # The game's ordinary two-atlas shader maps every z>=.5 to sampler 1.
    # Use one atlas so neither normal nor bloom paths can sample another cel.
    side = 4096; padding = 4; placements = {}
    pages, extents = _shelf_pack_sizes([(n, im.width, im.height) for n, im in tiles.items()], side=side, padding=padding)
    # Safety fallback: if any frame bbox slightly exceeded the probe estimate, gently rescale only glint tiles in memory.
    shrink_passes = 0
    while len(pages) != 1 and shrink_passes < 4:
        shrink_passes += 1
        glint_density *= 0.94
        for key in glint_tile_names:
            im = tiles[key]
            nw = max(4, int(round(im.width * 0.94)))
            nh = max(4, int(round(im.height * 0.94)))
            tiles[key] = im.convert("RGBa").resize((nw, nh), R.LANCZOS).convert("RGBA")
        pages, extents = _shelf_pack_sizes([(n, im.width, im.height) for n, im in tiles.items()], side=side, padding=padding)
    if len(pages) != 1:
        raise ValueError(f"Eclipse Shiv ({variant}) must fit one atlas; additional pages can flicker in the game renderer")

    atlas_names = []; assets = {}
    for idx, (items, extent) in enumerate(zip(pages, extents)):
        w, h = (1 << (s - 1).bit_length() for s in extent)
        print(f"  HD atlas ({variant}): weapon={weapon_density:.1f}x, glint={glint_density:.2f}x, "
              f"atlas={w}x{h}, rows={extent[1]}/{h} ({100.0 * extent[1] / h:.1f}%), tiles={len(items)}")
        atlas = Image.new("RGBA", (w, h))
        for name, x, y in items:
            im = tiles[name]; atlas.paste(im, (x, y))
            placements[name] = dict(x=x, y=y, w=im.width, h=im.height, aw=w, ah=h, page=idx)
        name = f"atlas-{idx}.tex"; atlas_names.append(name); assets[name] = encode_image(atlas)
    for name, (original, height_ratio) in alias.items():
        orig_h = placements[original]["h"]
        placements[name] = dict(placements[original], h=max(1, int(round(orig_h * height_ratio))))
    symbols.sort(key=lambda s: s["hash"])
    assets["build.bin"] = codec.serialize_build(dict(name=bank, symbols=symbols), atlas_names, placements)
    assets["anim.bin"] = serialize(clips, names)
    return assets


def build_archive(out, variant="base"):
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(out,"w") as archive:
        for name,data in build_assets(variant=variant).items():
            info=ZipInfo(name,(1980,1,1,0,0,0));archive.writestr(info,data,compress_type=ZIP_DEFLATED)
    print(f"{out} ({out.stat().st_size:,} bytes)")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--variant",choices=eclipse_looks.VARIANTS,default="base")
    cli.add_argument("--out",type=Path,default=None)
    cli.add_argument("--update-sprites",action="store_true")
    args=cli.parse_args()
    if args.update_sprites:editable_sprites()
    out_path = args.out if args.out is not None else WORK/(bank_for_variant(args.variant)+".zip")
    build_archive(out_path, variant=args.variant)
