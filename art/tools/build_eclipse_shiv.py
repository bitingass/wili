"""Build the registered Eclipse Shiv sprites and its eight natural moon loops."""
from functools import lru_cache
from pathlib import Path
import argparse
import json
import math
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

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
# Native DST density (~2.2x texels/world, matching Klei headbase 2.0x) in 100% lossless RGBA (comp=4):
# prevents OpenGL from jumping down to blurry Mip 2/3 on 720p/1080p monitors and eliminates all BC3/DXT5 block artifacts!
WEAPON_RESOLUTION = 2.0
ATLAS_FORMAT = "argb"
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
reference_span = np.linalg.norm(np.subtract(held_size["reference_tip_px"], held_size["reference_palm_px"]))
target_reach = reference_span / held_size["reference_figure_height_px"] * held_size["game_front_idle_height_units"]
held_scale = target_reach / held_size["prior_projected_palm_to_tip_units"]
REACH = (np.array(PLACEMENT["source_tip"]) - old["source_grip_anchor"]) * old["pixel_scale"] * held_scale
MATRIX = (axes(REACH) @ np.diag((1., -1.)) @ axes(SOURCE_TIP - SOURCE_GRIP).T
          * (np.linalg.norm(REACH) / np.linalg.norm(SOURCE_TIP - SOURCE_GRIP)))


def project(art, dest=PIVOT, size=CANVAS, scale=1.):
    inverse = np.linalg.inv(MATRIX * scale)
    shift = SOURCE_GRIP - inverse @ dest
    src_step = float(np.linalg.norm(inverse[:, 0]))
    # Transform in premultiplied alpha so translucent moonlight/veins never pick up dark fringe halos.
    src_pm = art.convert("RGBa")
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


def render_hd_inventory_icon(variant="base", size=128):
    """Compose a crisp 128x128 Klei-grade inventory/crafting icon for Base or Awakened Eclipse Shiv."""
    rot_deg = -7.0
    m_solid = eclipse_looks.master().getchannel("A")
    m_rot = m_solid.rotate(rot_deg, resample=R.BICUBIC, expand=True, fillcolor=0)
    bx0, by0, bx1, by1 = m_rot.point(lambda p: 255 if p > 127 else 0).getbbox()
    bw, bh = bx1 - bx0, by1 - by0
    pad = int(round(max(bw, bh) * 0.095))
    side = max(bw, bh) + 2 * pad
    cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
    x0 = int(round(cx - side / 2.0))
    y0 = int(round(cy - side / 2.0))
    hi = size * 2

    def to_hi(layer_img, offset=(0, 0)):
        full = Image.new("RGBA", eclipse_looks.SIZE, (0, 0, 0, 0))
        full.paste(layer_img, offset)
        rot = full.convert("RGBa").rotate(rot_deg, resample=R.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0)).convert("RGBA")
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.paste(rot, (-x0, -y0))
        return sq.convert("RGBa").resize((hi, hi), R.LANCZOS).convert("RGBA")

    edge_off = (eclipse_looks.FXBOX[0] + eclipse_looks.EDGE_SUB[0], eclipse_looks.FXBOX[1] + eclipse_looks.EDGE_SUB[1])
    flame_off = (eclipse_looks.FXBOX[0] + eclipse_looks.FLAME_SUB[0], eclipse_looks.FXBOX[1] + eclipse_looks.FLAME_SUB[1])

    if variant == "base":
        surf = eclipse_looks.surface("waxing_half", variant="base")
        s_hi = to_hi(surf)
        s_inked = apply_shiv_ink(s_hi, radius_px=5.8, taper_min=0.72, ink_rgb=(8, 9, 12), ink_lock=0.65, density=2.0)

        back_m, front_m = eclipse_looks._render_edge_moonlight_aura(0.25, +1, 0.72, variant="base")
        bm = np.asarray(back_m, dtype=np.float32).copy()
        bm[:, :, 3] = np.clip(bm[:, :, 3] * 0.52, 0, 255)
        bm_hi = to_hi(Image.fromarray(np.uint8(np.rint(bm)), "RGBA"), edge_off)
        fm_hi = to_hi(front_m, edge_off)

        out_hi = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        out_hi.alpha_composite(bm_hi)
        out_hi.alpha_composite(s_inked)
        out_hi.alpha_composite(fm_hi)
    else:
        surf = eclipse_looks.surface("waxing_half", variant="awakened").copy()
        eye_p = eclipse_looks.eye_patch("waxing_quarter", "center", variant="awakened")
        e_arr = np.asarray(eye_p, dtype=np.float32).copy()
        e_red = np.maximum(0.0, e_arr[:, :, 0] - np.maximum(e_arr[:, :, 1], e_arr[:, :, 2]))
        e_k = np.clip(e_red / 45.0, 0.0, 1.0)
        e_arr[:, :, 0] = np.clip(e_arr[:, :, 0] + e_k * 46.0, 0, 255)
        e_arr[:, :, 1] = np.clip(e_arr[:, :, 1] + e_k * 4.0, 0, 255)
        e_arr[:, :, 2] = np.clip(e_arr[:, :, 2] + e_k * 8.0, 0, 255)
        surf.alpha_composite(Image.fromarray(np.uint8(np.rint(e_arr)), "RGBA"))

        arr = np.asarray(surf, dtype=np.float32).copy()
        a = arr[:, :, 3] / 255.0
        rgb = arr[:, :, :3]
        mean_c = rgb.mean(axis=2, keepdims=True)
        sat_boost = np.clip((a - 0.5) * 2.0, 0.0, 1.0)[..., None] * 0.42
        arr[:, :, :3] = np.clip(mean_c + (rgb - mean_c) * (1.0 + sat_boost), 0, 255)
        surf = Image.fromarray(np.uint8(np.rint(arr)), "RGBA")

        s_hi = to_hi(surf)
        s_inked = apply_shiv_ink(s_hi, radius_px=5.8, taper_min=0.72, ink_rgb=(8, 9, 12), ink_lock=0.65, density=2.0)

        back_m, front_m = eclipse_looks._render_edge_moonlight_aura(0.25, +1, 1.00, variant="awakened")
        bm = np.asarray(back_m, dtype=np.float32).copy()
        bm[:, :, 0] = np.clip(bm[:, :, 0] * 0.62, 0, 255)
        bm[:, :, 1] = np.clip(bm[:, :, 1] * 1.04, 0, 255)
        bm[:, :, 2] = np.clip(bm[:, :, 2] * 1.15, 0, 255)
        bm[:, :, 3] = np.clip(bm[:, :, 3] * 1.75, 0, 255)
        bm_hi = to_hi(Image.fromarray(np.uint8(np.rint(bm)), "RGBA"), edge_off)
        bm_soft = bm_hi.filter(ImageFilter.GaussianBlur(4.0))
        fm_hi = to_hi(front_m, edge_off)

        _, ff = eclipse_looks._render_spine_torch_flame(6 / float(eclipse_looks.FRAMES), 1.00, 1.00, variant="awakened")
        ff_arr = np.asarray(ff, dtype=np.float32).copy()
        red_ex = np.maximum(0.0, ff_arr[:, :, 0] - np.maximum(ff_arr[:, :, 1], ff_arr[:, :, 2]))
        red_boost = np.clip(red_ex / 38.0, 0.0, 1.0)
        ff_arr[:, :, 0] = np.clip(ff_arr[:, :, 0] + red_boost * 110.0, 0, 255)
        ff_arr[:, :, 1] = np.clip(ff_arr[:, :, 1] + red_boost * 12.0, 0, 255)
        ff_arr[:, :, 2] = np.clip(ff_arr[:, :, 2] + red_boost * 16.0, 0, 255)
        ff_hi = to_hi(Image.fromarray(np.uint8(np.rint(ff_arr)), "RGBA"), flame_off)

        ff_hi_arr = np.asarray(ff_hi, dtype=np.float32)
        ember_only = np.clip(
            (ff_hi_arr[:, :, 0] - np.maximum(ff_hi_arr[:, :, 1], ff_hi_arr[:, :, 2]))
            * (ff_hi_arr[:, :, 3] / 255.0) * 1.8, 0, 255
        ).astype(np.uint8)
        ember_blur = np.asarray(Image.fromarray(ember_only).filter(ImageFilter.GaussianBlur(9.5)), dtype=np.float32)
        crimson_back = np.zeros((hi, hi, 4), dtype=np.uint8)
        crimson_back[:, :, 0] = 188
        crimson_back[:, :, 1] = 22
        crimson_back[:, :, 2] = 34
        crimson_back[:, :, 3] = np.clip(np.rint(ember_blur * 1.65), 0, 200).astype(np.uint8)

        out_hi = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        out_hi.alpha_composite(Image.fromarray(crimson_back, "RGBA"))
        out_hi.alpha_composite(bm_soft)
        out_hi.alpha_composite(bm_hi)
        out_hi.alpha_composite(s_inked)
        out_hi.alpha_composite(fm_hi)
        out_hi.alpha_composite(ff_hi)

    rgb_sharp = ImageEnhance.Contrast(out_hi.convert("RGB")).enhance(1.10).filter(
        ImageFilter.UnsharpMask(radius=1.1, percent=68, threshold=2)
    )
    out_hi = Image.merge("RGBA", (*rgb_sharp.split(), out_hi.getchannel("A")))
    # Two-stage premultiplied Lanczos downscale (256 -> 128 -> size) with delicate RGB micro-sharpen
    # produces razor-sharp 64x64 icons that fit DST's native 64x64 ItemTile hotbar slot 1:1 with zero overflow!
    mid = out_hi.convert("RGBa").resize((128, 128), R.LANCZOS).convert("RGBA")
    if size == 128:
        return mid
    final = mid.convert("RGBa").resize((size, size), R.LANCZOS).convert("RGBA")
    rgb_f = final.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.85, percent=45, threshold=3))
    return Image.merge("RGBA", (*rgb_f.split(), final.getchannel("A")))


def build_inventory_icons():
    """Save exact native DST 64x64 source PNGs and lossless uncompressed ARGB (comp=4) .tex/.xml icons for Base & Awakened."""
    icon_specs = (
        ("base", "scimitar"),
        ("awakened", "scimitar_upgraded"),
    )
    for variant, stem in icon_specs:
        icon = render_hd_inventory_icon(variant=variant, size=64)
        png_path = SOURCE / f"ui/images/inventoryimages/{stem}.png"
        png_path.parent.mkdir(parents=True, exist_ok=True)
        icon.save(png_path)

        tex_path = ROOT / f"images/inventoryimages/{stem}.tex"
        tex_path.parent.mkdir(parents=True, exist_ok=True)
        tex_bytes = encode_image(icon, texture_format="argb")
        tex_path.write_bytes(tex_bytes)

        xml_path = ROOT / f"images/inventoryimages/{stem}.xml"
        xml_path.write_text(
            f'<Atlas><Texture filename="{stem}.tex" />\n'
            f'    <Elements><Element name="{stem}.tex" u1="0" u2="1" v1="0" v2="1" />\n'
            f'</Elements></Atlas>\n',
            encoding="utf-8",
        )
        print(f"  Icon ({variant}): {tex_path.relative_to(ROOT)} (64x64 lossless ARGB, {len(tex_bytes):,} bytes)")


def editable_sprites():
    art = eclipse_looks.surface("waxing_half")
    for idx, slot in enumerate(PLACEMENT["held"]):
        path = SOURCE / "anim/swap_scimitar/sprites" / slot["file"]
        sprite = project(art, np.array(slot["target_grip_anchor_png"]), slot["canvas_size"], HELD_SCALE)
        bounds = sprite.getchannel("A").point(lambda n: 255 if n > 40 else 0).getbbox()
        if min(bounds[0], bounds[1]) <= 0 or bounds[2] >= sprite.width or bounds[3] >= sprite.height:
            raise ValueError(f"Held frame {idx} clipped: {bounds}")
        sprite.save(path)
    binding = PLACEMENT["ground"]
    scale, anchor, _ = ground_layout()
    ground = project(art, anchor, binding["canvas_size"], scale)
    floor = round(binding["ground_line_png"])
    ground.paste((0, 0, 0, 0), (0, floor, ground.width, ground.height))
    ground.save(SOURCE / "anim/scimitar/sprites" / binding["file"])
    build_inventory_icons()


def world_at(slot, canvas, location):
    unit = np.array((slot["w"], slot["h"])) / canvas
    center = np.array((slot["x"], slot["y"]))
    return center + (location - np.array(canvas) / 2) * unit, unit


def bank_for_variant(variant="base"):
    if variant == "base":
        return BANK
    if variant == "awakened":
        return BANK + "_awakened"
    raise ValueError(f"Unknown Eclipse Shiv variant: {variant}")


def _shelf_pack_sizes(size_items, max_w=2048, max_h=2048, padding=4):
    """Run DST 4-texel-aligned shelf packer on (name, w, h) tuples and return (pages, extents)."""
    pages = [[]]
    extents = [[0, 0]]
    x = y = padding
    row = 0
    for name, w, h in sorted(size_items, key=lambda t: (-t[2], -t[1], t[0])):
        if x + w + padding > max_w:
            x, y, row = padding, y + row + 2 * padding, 0
        if y + h + padding > max_h:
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


def _choose_single_atlas_packing(size_items, padding=4):
    """Pick the smallest power-of-two single atlas (e.g. 1024x1024, 2048x1024, 2048x2048) that fits all tiles."""
    for max_w, max_h in ((1024, 1024), (2048, 1024), (2048, 2048)):
        pages, extents = _shelf_pack_sizes(size_items, max_w=max_w, max_h=max_h, padding=padding)
        if len(pages) == 1:
            return pages, extents, (max_w, max_h)
    raise ValueError("Eclipse Shiv tiles exceeded 2048x2048 single lossless atlas budget")


def build_assets(variant="base"):
    """Build compact native-density (2.0x) lossless RGBA single-atlas bank for native DST VFXEffect + SetSymbolBloom."""
    bank = bank_for_variant(variant)
    norm_size = np.array(PLACEMENT["held"][0]["canvas_size"])
    hand_origins = []
    for i, slot in enumerate(SWAP["symbols"][0]["frames"]):
        grip = np.array(PLACEMENT["held"][i]["target_grip_anchor_png"])
        origin, held_unit = world_at(slot, norm_size, grip)
        hand_origins.append(origin)
    held_unit *= HELD_SCALE
    ground_record = PLACEMENT["ground"]
    ground_scale, ground_grip, cut = ground_layout()
    ground_origin, ground_unit = world_at(PROP["symbols"][0]["frames"][0],
                                          np.array(ground_record["canvas_size"]), ground_grip)
    ground_unit *= ground_scale
    symbols = []
    clips = []
    tiles = {}
    alias = {}
    names = {codec.hash_name(bank): bank}

    def symbol(name, frames):
        key = codec.hash_name(name)
        names[key] = name
        symbols.append(dict(name=name, hash=key, frames=frames))
        return key

    def record(frame, duration, rect, origin, unit, png):
        l, t, r, b = rect
        center = origin + (np.array(((l + r) / 2, (t + b) / 2)) - PIVOT) * unit
        return dict(frame=frame, duration=duration, x=center[0], y=center[1],
                    w=(r - l) * unit[0], h=(b - t) * unit[1], png=png)

    def element(key, frame, translation=(0, 0), depth=-5):
        return dict(symbol=key, layer=key, frame=frame, matrix=[1, 0, 0, 1, *translation, depth])

    def clip(name, timeline, boxes):
        left = min(x - w / 2 for x, y, w, h in boxes)
        right = max(x + w / 2 for x, y, w, h in boxes)
        top = min(y - h / 2 for x, y, w, h in boxes)
        bottom = max(y + h / 2 for x, y, w, h in boxes)
        bbox = [(left + right) / 2, (top + bottom) / 2, right - left, bottom - top]
        frames = [normalize_draw_order(dict(bbox=bbox, events=[], elements=els))
                  for els in timeline]
        clips.append(dict(name=name, root=codec.hash_name(bank), facing=255, fps=25, frames=frames))

    grass = PROP["symbols"][1]
    grass_frame = grass["frames"][0].copy()
    grass_frame["png"] = "grass"
    tiles["grass"] = codec.read_sprite(SOURCE / "anim/scimitar/sprites", grass["frames"][0], grass)
    grass_key = symbol("shiv_ground_grass", [grass_frame])

    def bbox(fr, offset=(0, 0)):
        return [fr["x"] + offset[0], fr["y"] + offset[1], fr["w"], fr["h"]]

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

    density = WEAPON_RESOLUTION
    count = eclipse_looks.FRAMES  # 30 frames @ 25fps = 1.2s loop
    moon_count = eclipse_looks.MOON_EDGE_FRAMES  # 15 frames mapped 2:1 cleanly onto 30-frame loop
    eye_default_held = None
    eye_default_ground = None
    phase_meta = {}

    held_ink_window = None
    # 1. Crisp 2.0x physical weapon blades & living Phase Eyes across all 8 moon phases
    for phase in eclipse_looks.PHASES:
        raw_surf = eclipse_looks.surface(phase, variant=variant)
        surface_hi = project_cel(raw_surf, density)
        # Use the bare weapon's shared painted surface, before the existing
        # variable-width outer ink is applied. The tip tapers with the original ink.
        body = np.asarray(surface_hi)
        lumen = body[:, :, :3] @ np.array((.253,.60,.147))
        inside = (body[:, :, 3] == 255) & (lumen > 34)
        held_ink_window = inside if held_ink_window is None else (held_ink_window & inside)
        weapon_name = "shiv_weapon_" + phase
        outlined = apply_shiv_ink(surface_hi, OUTLINE_RADIUS * density, density=density)
        weapon_rect = tile(weapon_name, outlined)
        symbol(weapon_name, [record(idx, 3, weapon_rect / density, origin, held_unit, weapon_name)
                             for idx, origin in zip((0, 5), hand_origins)])
        ground_weapon = planted(weapon_name, 0, weapon_rect, density)
        ground_weapon_key = symbol("shiv_planted_" + phase, [ground_weapon])

        eye_center_held_fr = None
        eye_center_ground_fr = None
        if variant == "base":
            # Base keeps a still centered 8-phase moon eye (alias all 7 pose symbols to the single center tile)
            ep_tile_name = f"eye_{phase}_center"
            ep_cel = project_cel(eclipse_looks.eye_patch(phase, "center", variant="base"), density)
            ep_rect = tile(ep_tile_name, ep_cel)
            held_eye_fr = record(0, 1, ep_rect / density, np.zeros(2), held_unit, ep_tile_name)
            ground_eye_fr = record(0, 1, ep_rect / density, ground_origin, ground_unit, ep_tile_name)
            for pose in eclipse_looks.EYE_POSES:
                symbol(f"shiv_eye_{phase}_{pose}", [held_eye_fr])
                symbol(f"shiv_ground_eye_{phase}_{pose}", [ground_eye_fr])
            eye_center_held_fr = held_eye_fr
            eye_center_ground_fr = ground_eye_fr
        else:
            for pose in eclipse_looks.EYE_POSES:
                ep_tile_name = f"eye_{phase}_{pose}"
                ep_cel = project_cel(eclipse_looks.eye_patch(phase, pose, variant="awakened"), density)
                ep_rect = tile(ep_tile_name, ep_cel)
                held_eye_fr = record(0, 1, ep_rect / density, np.zeros(2), held_unit, ep_tile_name)
                ground_eye_fr = record(0, 1, ep_rect / density, ground_origin, ground_unit, ep_tile_name)
                symbol(f"shiv_eye_{phase}_{pose}", [held_eye_fr])
                symbol(f"shiv_ground_eye_{phase}_{pose}", [ground_eye_fr])
                if pose == "center":
                    eye_center_held_fr = held_eye_fr
                    eye_center_ground_fr = ground_eye_fr

        if eye_default_held is None:
            eye_default_held = symbol("shiv_eye", [eye_center_held_fr])
            eye_default_ground = symbol("shiv_ground_eye", [eye_center_ground_fr])
        phase_meta[phase] = (ground_weapon, ground_weapon_key, eye_center_held_fr, eye_center_ground_fr)

    # 2. Direct straight-alpha cutting-edge moonlight symbol tailored for DST native GPU SetSymbolBloom
    moon_held_frames = []
    moon_ground_frames = []
    for m_idx in range(moon_count):
        m_key = f"moon_edge_{m_idx}"
        m_cel = project_cel(eclipse_looks.moon_edge_bloom_cel(m_idx, flow_dir=+1, variant=variant), density)
        m_rect = tile(m_key, m_cel)
        # The planted and held symbols originally shared UVs. Keep the planted
        # animation intact and clip only the held moonlight to the blade interior.
        held_key = m_key + "_held"
        held_light = m_cel.copy()
        held_light.putalpha(Image.fromarray(np.where(held_ink_window,
            np.asarray(m_cel.getchannel("A")), 0).astype(np.uint8)))
        held_rect = tile(held_key, held_light)
        moon_held_frames.append(record(m_idx, 1, held_rect / density, np.zeros(2), held_unit, held_key))
        moon_ground_frames.append(planted(m_key, m_idx, m_rect, density))
    moon_edge_key = symbol("shiv_moon_edge", moon_held_frames)
    ground_moon_edge_key = symbol("shiv_ground_moon_edge", moon_ground_frames)

    # 2b. Direct straight-alpha 2.0x lossless dorsal shadow flame (exact original 3-slot silhouette, official voidcloth_scythe FollowSymbol method)
    flame_held_frames = []
    flame_ground_frames = []
    for f_idx in range(count):
        f_key = f"spine_flame_{f_idx}"
        f_cel = project_cel(eclipse_looks.spine_flame_cel(f_idx, variant=variant), density)
        f_rect = tile(f_key, f_cel)
        flame_held_frames.append(record(f_idx, 1, f_rect / density, np.zeros(2), held_unit, f_key))
        flame_ground_frames.append(planted(f_key, f_idx, f_rect, density))
    spine_flame_key = symbol("shiv_spine_flame", flame_held_frames)
    ground_spine_flame_key = symbol("shiv_ground_spine_flame", flame_ground_frames)

    # 3. Direct straight-alpha Shadow Atrium matte-black tree-branch vein pulsation (Awakened ONLY!)
    vein_held_key = None
    vein_ground_key = None
    vein_held_frames = []
    vein_ground_frames = []
    if variant == "awakened":
        for i in range(count):
            v_key = f"vein_pulse_{i}"
            v_cel = project_cel(eclipse_looks.nerve_pulse_cel(i), density)
            v_rect = tile(v_key, v_cel)
            vein_held_frames.append(record(i, 1, v_rect / density, np.zeros(2), held_unit, v_key))
            vein_ground_frames.append(planted(v_key, i, v_rect, density))
        vein_held_key = symbol("shiv_vein_pulse", vein_held_frames)
        vein_ground_key = symbol("shiv_ground_vein_pulse", vein_ground_frames)

    # 4. Assemble clips for all 8 moon phases (held_a_*, held_b_*, ground_*)
    prop_shift = (.45, .10)
    grass_shift = (0, -2.15)
    for j, phase in enumerate(eclipse_looks.PHASES):
        ground_weapon, ground_weapon_key, eye_center_held_fr, eye_center_ground_fr = phase_meta[phase]
        has_moon = (phase != "new")
        waning = (j >= 5)

        def moon_frame_for(n):
            idx = (n // 2) % moon_count
            return (moon_count - 1 - idx) if waning else idx

        for group, offset in zip(("a", "b"), hand_origins):
            timeline = []
            boxes = [bbox(eye_center_held_fr, offset)]
            boxes.extend(bbox(fr, offset) for fr in flame_held_frames)
            if has_moon:
                boxes.extend(bbox(fr, offset) for fr in moon_held_frames)
            if vein_held_key is not None:
                boxes.extend(bbox(fr, offset) for fr in vein_held_frames)
            for n in range(count):
                els = [
                    element(eye_default_held, 0, offset, -5.4),
                    element(spine_flame_key, n, offset, -5.2),
                ]
                if has_moon:
                    els.append(element(moon_edge_key, moon_frame_for(n), offset, -5.0))
                if vein_held_key is not None:
                    els.append(element(vein_held_key, n, offset, -4.8))
                timeline.append(els)
            clip("held_" + group + "_" + phase, timeline, boxes)

        g_timeline = []
        g_boxes = [
            bbox(eye_center_ground_fr, prop_shift),
            bbox(ground_weapon, prop_shift),
            bbox(grass_frame, grass_shift),
        ]
        g_boxes.extend(bbox(fr, prop_shift) for fr in flame_ground_frames)
        if has_moon:
            g_boxes.extend(bbox(fr, prop_shift) for fr in moon_ground_frames)
        if vein_ground_key is not None:
            g_boxes.extend(bbox(fr, prop_shift) for fr in vein_ground_frames)
        for n in range(count):
            els = [
                element(grass_key, 0, grass_shift, -6.0),
                element(eye_default_ground, 0, prop_shift, -5.4),
                element(ground_spine_flame_key, n, prop_shift, -5.2),
                element(ground_weapon_key, 0, prop_shift, 0.0),
            ]
            if has_moon:
                els.append(element(ground_moon_edge_key, moon_frame_for(n), prop_shift, -5.1))
            if vein_ground_key is not None:
                els.append(element(vein_ground_key, n, prop_shift, -4.8))
            g_timeline.append(els)
        clip("ground_" + phase, g_timeline, g_boxes)

    # 5. Pack strictly into ONE compact lossless RGBA (comp=4) atlas (2048x1024 for both Base & Awakened!)
    padding = 2
    placements = {}
    pages, extents, (target_w, target_h) = _choose_single_atlas_packing(
        [(n, im.width, im.height) for n, im in tiles.items()],
        padding=padding,
    )

    atlas_names = []
    assets = {}
    for idx, (items, extent) in enumerate(zip(pages, extents)):
        w, h = (1 << (s - 1).bit_length() for s in extent)
        print(f"  Lossless RGBA atlas ({variant}): density={density:.1f}x, format={ATLAS_FORMAT}, "
              f"atlas={w}x{h}, rows={extent[1]}/{h} ({100.0 * extent[1] / h:.1f}%), tiles={len(items)}")
        atlas = Image.new("RGBA", (w, h))
        for name, x, y in items:
            im = tiles[name]
            atlas.paste(im, (x, y))
            placements[name] = dict(x=x, y=y, w=im.width, h=im.height, aw=w, ah=h, page=idx)
        name = f"atlas-{idx}.tex"
        atlas_names.append(name)
        assets[name] = encode_image(atlas, texture_format=ATLAS_FORMAT)

    for name, (original, height_ratio) in alias.items():
        orig_h = placements[original]["h"]
        placements[name] = dict(placements[original], h=max(1, int(round(orig_h * height_ratio))))
    symbols.sort(key=lambda s: s["hash"])
    assets["build.bin"] = codec.serialize_build(dict(name=bank, symbols=symbols), atlas_names, placements)
    assets["anim.bin"] = serialize(clips, names)
    return assets


def build_archive(out, variant="base"):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, "w") as archive:
        for name, data in build_assets(variant=variant).items():
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    print(f"{out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--variant", choices=eclipse_looks.VARIANTS, default="base")
    cli.add_argument("--out", type=Path, default=None)
    cli.add_argument("--update-sprites", action="store_true")
    cli.add_argument("--update-icons", action="store_true")
    args = cli.parse_args()
    if args.update_sprites:
        editable_sprites()
    elif args.update_icons:
        build_inventory_icons()
    out_path = args.out if args.out is not None else WORK / (bank_for_variant(args.variant) + ".zip")
    build_archive(out_path, variant=args.variant)
