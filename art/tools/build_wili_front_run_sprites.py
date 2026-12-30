"""Generate and pack Wili's running sprites for all three views into anim/wili.zip.

The front and rear views use the same hip and ankle registration. A folded cloth cuff
marks the widest part of the calf above a narrow ankle. The boot has a
slightly turned-out toe, a fitted heel and a level sole in both contact poses.

  - leg:20..22   Front knee drive, stance and trailing leg.
  - leg:23..25   Rear reach, stance and recovery.
  - foot:20..21  Front contact and swing.
  - foot:22..25  Rear heel, roll, exposed sole and reach.
  - leg:26..27   Side stride and folded knee.
  - foot:26      Side boot with a level contact surface in the planted pose.

Packing & Binary Guarantees:
  - Pure Python 3.12 + Pillow (no numpy).
  - Supersampled 4x (8 px/world-unit) -> Lanczos downsampled to exact 2x DST density
    (2 texels per world unit, 4px-aligned BC3 rects).
  - Packed ONLY into unused empty tiles of `atlas-head-tips.tex` (page 1, 2048x512).
  - `atlas-0.tex` is copied 100% BYTE-FOR-BYTE UNTOUCHED.
  - Native leg and boot IDs reuse the new UVs with the original rig's pivots.
    The electric shock skeleton, head, hands and all unrelated art stay intact.
  - Untouched 4x4 BC3 blocks of `atlas-head-tips.tex` mip 0 are spliced byte-identically
    from the source atlas (zero generational BC3 loss on `headbase:0..3` & `hand:13,25`),
    while mips 1..11 are cleanly regenerated via `art/tools/encode_ktex.py`.
  - Re-running replaces the custom frames without growing the vertex table.

Usage:
    # Prototype build + 4x comparison & mock-assembled inspection sheet:
    python3 art/tools/build_wili_front_run_sprites.py \\
        --out /path/to/wili_proto.zip \\
        --render-sheet /path/to/new_sprites_4x.png \\
        --verify

    # Production in-place rebuild (updates anim/wili.zip + wili_drape.zip + manifest.json):
    python3 art/tools/build_wili_front_run_sprites.py --in-place --update-manifest --verify
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import struct
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import encode_ktex as ktex  # noqa: E402

WILI_ZIP = ROOT / "anim/wili.zip"
WILI_DRAPE_ZIP = ROOT / "art/source/anim/wili/wili_drape.zip"
MANIFEST_JSON = ROOT / "art/source/manifest.json"
SYMBOL_NAMES_JSON = TOOLS_DIR / "symbol-names.json"

PAGE1_ATLAS_NAME = "atlas-head-tips.tex"
PAGE1_SIZE = (2048, 512)
TEXEL_DENSITY = 2  # 2 atlas texels per 1 world unit
SUPERSAMPLE = 4    # draw at 4x atlas resolution = 8 px per world unit
PX_PER_WU = TEXEL_DENSITY * SUPERSAMPLE  # 8

# Fixed timestamp for deterministic archives
ZIP_DATE_TIME = (2026, 12, 30, 0, 0, 0)

# Exact Wili palette sampled from anim/wili.zip (leg:0..7, foot:0..6, torso:0, hand:13)
INK = (10, 11, 13)

CHAR_DEEP = (22, 23, 27)
CHAR_DARK = (34, 34, 38)
CHAR_MID = (48, 49, 53)
CHAR_LIGHT = (66, 68, 74)
CHAR_HI = (82, 85, 92)

NAVY_DEEP = (23, 30, 48)
NAVY_DARK = (34, 44, 69)
NAVY_BASE = (46, 58, 89)
NAVY_LIGHT = (65, 81, 120)
NAVY_HI = (84, 102, 146)

# Sprite geometry, 4px-aligned atlas placement (strictly inside unused tiles of
# atlas-head-tips.tex with >=8px clearance from headbase:0..3 and hand:13,25),
# and documented anatomical anchor coordinates in local world space.
SPRITE_SPECS: dict[tuple[str, int], dict] = {
    ("leg", 20): {
        "name": "leg_front_knee_drive",
        "w": 28.0,
        "h": 60.0,
        "x": 0.0,
        "y": 16.0,
        "atlas_xy": (1664, 16),  # 56x120 -> (1664,16)..(1720,136)
        "anchors": {
            "hip_pivot": (0.0, 0.0),
            "hip_top_edge": (0.0, -7.0),
            "knee_center": (0.0, 23.5),
            "knee_crease_y": 28.4,
            "ankle_center": (0.0, 36.5),
            "bottom_edge": (0.0, 39.5),
        },
    },
    ("leg", 21): {
        "name": "leg_front_mid_stride",
        "w": 28.0,
        "h": 64.0,
        "x": 0.0,
        "y": 18.0,
        "atlas_xy": (1744, 16),  # 56x128 -> (1744,16)..(1800,144)
        "anchors": {
            "hip_pivot": (0.0, 0.0),
            "hip_top_edge": (0.0, -7.0),
            "knee_center": (0.0, 22.0),
            "knee_crease_y": 25.8,
            "shin_cuff_y": (26.2, 32.8),
            "ankle_center": (0.0, 39.5),
            "bottom_edge": (0.0, 43.0),
        },
    },
    ("leg", 22): {
        "name": "leg_front_trailing",
        "w": 28.0,
        "h": 64.0,
        "x": 0.0,
        "y": 18.0,
        "atlas_xy": (1824, 16),  # 56x128 -> (1824,16)..(1880,144)
        "anchors": {
            "hip_pivot": (0.0, 0.0),
            "hip_top_edge": (0.0, -7.0),
            "knee_center": (0.0, 22.0),
            "knee_crease_y": 25.8,
            "shin_cuff_y": (26.2, 32.8),
            "ankle_center": (0.0, 39.5),
            "bottom_edge": (0.0, 43.0),
        },
    },
    ("foot", 20): {
        "name": "foot_front_planted",
        "w": 28.0,
        "h": 28.0,
        "x": 0.0,
        "y": 7.0,
        "atlas_xy": (1664, 336),  # 56x56 -> (1664,336)..(1720,392)
        "anchors": {
            "ankle_pivot": (0.0, 0.0),
            "cuff_top_edge": (0.0, -1.6),
            "cuff_center": (0.0, 1.8),
            "sole_bottom_y": 15.0,
            "sole_flat_span_x": (-4.0, 4.0),
        },
    },
    ("foot", 21): {
        "name": "foot_front_lifted",
        "w": 28.0,
        "h": 28.0,
        "x": 0.0,
        "y": 7.0,
        "atlas_xy": (1744, 336),  # 56x56 -> (1744,336)..(1800,392)
        "anchors": {
            "ankle_pivot": (0.0, 0.0),
            "cuff_top_edge": (0.0, -1.6),
            "cuff_center": (0.0, 1.5),
            "toe_tip_y": 15.5,
            "sole_underside_y": 15.5,
        },
    },
}

# Keep the same UV density, local origins and ankle positions in both views.
for fid, pose, xy in (
    (23, "reach", (1904, 16)), (24, "stance", (1984, 16)), (25, "kick", (1824, 336)),
):
    SPRITE_SPECS["leg", fid] = {
        **SPRITE_SPECS["leg", 21], "name": f"leg_back_{pose}", "atlas_xy": xy,
    }
for fid, pose, xy in (
    (22, "heel", (1664, 416)), (23, "roll", (1744, 416)),
    (24, "sole", (1904, 336)), (25, "reach", (1984, 336)),
):
    SPRITE_SPECS["foot", fid] = {
        **SPRITE_SPECS["foot", 20], "name": f"foot_back_{pose}", "atlas_xy": xy,
        "anchors": {"ankle_pivot": (0.0, 0.0), "sole_bottom_y": 15.0},
    }
SPRITE_SPECS["foot", 22]["anchors"]["sole_flat_span_x"] = (-4.0, 4.0)

# Side runs use the original bent-knee registration. The boot rotates about
# its artwork's origin, with the leg meeting it at (0, 10) inside the shaft.
SPRITE_SPECS["leg", 26] = {
    "name": "leg_side_stride", "w": 48.0, "h": 42.0, "x": -14.0, "y": 14.0,
    "atlas_xy": (1920, 412),
    "anchors": {"hip_pivot": (0.0, 0.0), "knee_center": (-9.3, 24.5),
                "ankle_center": (-29.0, 24.5)},
}
SPRITE_SPECS["leg", 27] = {
    "name": "leg_side_fold", "w": 44.0, "h": 48.0, "x": -14.0, "y": 12.0,
    "atlas_xy": (1648, 156),
    "anchors": {"hip_pivot": (0.0, 0.0), "knee_center": (-25.0, 5.5),
                "ankle_center": (-6.6, 25.0)},
}
SPRITE_SPECS["foot", 26] = {
    "name": "foot_side_boot", "w": 38.0, "h": 26.0, "x": 8.0, "y": 13.0,
    "atlas_xy": (1656, 264),
    "anchors": {"ankle_center": (0.0, 10.0), "sole_y": 21.25, "sole_slope": 0.066},
}

CUSTOM_FRAME_IDS = {
    name: tuple(fid for symbol, fid in SPRITE_SPECS if symbol == name)
    for name in ("leg", "foot")
}


def _world_spec(symbol: str, fid: int) -> dict:
    """Fit the art to the character without resampling or moving its UVs.

    Expand each boot about the ground plane so the enlarged cuff overlaps
    the shin and the heel stays planted. Keep the slope of the side sole.
    """
    spec = SPRITE_SPECS[symbol, fid]
    anchors = spec["anchors"]
    px = py = 0.0
    if symbol == "leg":
        if fid >= 26:  # bent side legs already match the side boot
            return spec
        sx, sy = 1.18, 1.0
    elif fid == 26:
        sx = sy = 1.19
        px = 4.0
        py = anchors["sole_y"] + px * anchors["sole_slope"]
    else:
        sx, sy = (1.56 if fid < 22 else 1.64), 1.22
        py = anchors["toe_tip_y" if fid == 21 else "sole_bottom_y"]

    def x(v):
        return px + sx * (v - px)

    def y(v):
        return py + sy * (v - py)

    fitted = dict(anchors)
    for key, value in anchors.items():
        if key == "sole_flat_span_x":
            fitted[key] = tuple(map(x, value))
        elif key in ("ankle_center", "cuff_center", "ankle_pivot", "cuff_top_edge"):
            fitted[key] = (x(value[0]), y(value[1]))
    return dict(spec, x=x(spec["x"]), y=y(spec["y"]), w=sx*spec["w"], h=sy*spec["h"], anchors=fitted)


WORLD_SPECS = {key: _world_spec(*key) for key in SPRITE_SPECS}


# ---------------------------------------------------------------------------
# Pure Python + Pillow Painterly DST Drawing Primitives
# ---------------------------------------------------------------------------

def _hash2d(ix: int, iy: int, seed: int) -> float:
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n = n ^ (n >> 16)
    return (n & 0xFFFF) / 65535.0


def _make_grain_tile(w: int, h: int, seed: int = 42) -> Image.Image:
    """Deterministic subtle painterly DST charcoal/parchment grain tile (mode 'L', centered ~128)."""
    gw, gh = max(8, w // 4), max(8, h // 4)
    small = Image.new("L", (gw, gh), 128)
    px = small.load()
    for y in range(gh):
        for x in range(gw):
            v1 = _hash2d(x, y, seed)
            v2 = _hash2d(x // 2, y // 2, seed + 17)
            v = 0.58 * v1 + 0.42 * v2
            px[x, y] = max(0, min(255, round(128 + (v - 0.5) * 165)))
    grain = small.resize((w, h), Image.Resampling.BICUBIC)
    return grain.filter(ImageFilter.GaussianBlur(radius=1.1))


def _catmull_rom(pts: list[tuple[float, float]], closed: bool = True, steps: int = 10) -> list[tuple[float, float]]:
    """Smooth Catmull-Rom spline sampling through control points."""
    n = len(pts)
    if n < 3:
        return list(pts)
    out: list[tuple[float, float]] = []
    count = n if closed else n - 1
    for i in range(count):
        if closed:
            p0 = pts[(i - 1) % n]
            p1 = pts[i % n]
            p2 = pts[(i + 1) % n]
            p3 = pts[(i + 2) % n]
        else:
            p0 = pts[max(0, i - 1)]
            p1 = pts[i]
            p2 = pts[min(n - 1, i + 1)]
            p3 = pts[min(n - 1, i + 2)]
        for s in range(steps):
            t = s / steps
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    if not closed:
        out.append(pts[-1])
    return out


def _chaikin_poly(pts: list[tuple[float, float]], iterations: int = 1, closed: bool = True) -> list[tuple[float, float]]:
    """Subtle corner-softening Chaikin subdivision that preserves crisp DST angular facets."""
    cur = list(pts)
    for _ in range(iterations):
        nxt: list[tuple[float, float]] = []
        n = len(cur)
        end = n if closed else n - 1
        for i in range(end):
            ax, ay = cur[i]
            bx, by = cur[(i + 1) % n]
            nxt.append((0.82 * ax + 0.18 * bx, 0.82 * ay + 0.18 * by))
            nxt.append((0.18 * ax + 0.82 * bx, 0.18 * ay + 0.82 * by))
        if not closed:
            nxt.insert(0, cur[0])
            nxt.append(cur[-1])
        cur = nxt
    return cur


class SpriteCanvas:
    """4x-supersampled world-coordinate painterly DST sprite canvas."""

    def __init__(self, spec: dict, grain_seed: int = 101):
        self.spec = spec
        self.world_w = spec["w"]
        self.world_h = spec["h"]
        self.left = spec["x"] - self.world_w / 2.0
        self.top = spec["y"] - self.world_h / 2.0
        self.atlas_w = round(self.world_w * TEXEL_DENSITY)
        self.atlas_h = round(self.world_h * TEXEL_DENSITY)
        self.w = self.atlas_w * SUPERSAMPLE
        self.h = self.atlas_h * SUPERSAMPLE
        self.img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.grain = _make_grain_tile(self.w, self.h, seed=grain_seed)

    def pt(self, wx: float, wy: float) -> tuple[float, float]:
        return ((wx - self.left) * PX_PER_WU, (wy - self.top) * PX_PER_WU)

    def pts(self, coords: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.pt(x, y) for x, y in coords]

    def smooth_mask(self, coords: list[tuple[float, float]], closed: bool = True, steps: int = 10) -> Image.Image:
        m = Image.new("L", (self.w, self.h), 0)
        poly = _catmull_rom(self.pts(coords), closed=closed, steps=steps)
        ImageDraw.Draw(m).polygon(poly, fill=255)
        return m

    def faceted_mask(self, coords: list[tuple[float, float]], iters: int = 1) -> Image.Image:
        """Crisp Klei/DST angular-organic mask (preserves faceted ninja-cloth character)."""
        m = Image.new("L", (self.w, self.h), 0)
        poly = _chaikin_poly(self.pts(coords), iterations=iters, closed=True)
        ImageDraw.Draw(m).polygon(poly, fill=255)
        return m

    def poly_mask(self, coords: list[tuple[float, float]]) -> Image.Image:
        m = Image.new("L", (self.w, self.h), 0)
        ImageDraw.Draw(m).polygon(self.pts(coords), fill=255)
        return m

    def ellipse_mask(self, cx: float, cy: float, rx: float, ry: float) -> Image.Image:
        m = Image.new("L", (self.w, self.h), 0)
        x0, y0 = self.pt(cx - rx, cy - ry)
        x1, y1 = self.pt(cx + rx, cy + ry)
        ImageDraw.Draw(m).ellipse([x0, y0, x1, y1], fill=255)
        return m

    def fill_region(
        self,
        mask: Image.Image,
        base_rgb: tuple[int, int, int],
        overlays: list[tuple[Image.Image, tuple[int, int, int], float, float]] | None = None,
        grain_amp: float = 0.08,
    ) -> None:
        layer = Image.new("RGBA", (self.w, self.h), (*base_rgb, 255))
        if overlays:
            for omask, rgb, blur_wu, strength in overlays:
                om = omask.filter(ImageFilter.GaussianBlur(radius=blur_wu * PX_PER_WU)) if blur_wu > 0 else omask
                if strength < 1.0:
                    om = om.point(lambda a, s=strength: round(a * s))
                tint = Image.new("RGBA", (self.w, self.h), (*rgb, 255))
                tint.putalpha(om)
                layer = Image.alpha_composite(layer, tint)

        if grain_amp > 0:
            hi_g = self.grain.point(lambda v, g=grain_amp: round(max(0, v - 128) * 2.0 * g))
            lo_g = self.grain.point(lambda v, g=grain_amp: round(max(0, 128 - v) * 2.0 * g))
            warm_hi = Image.new("RGBA", (self.w, self.h), (185, 190, 210, 255))
            warm_hi.putalpha(hi_g)
            cool_lo = Image.new("RGBA", (self.w, self.h), (8, 9, 13, 255))
            cool_lo.putalpha(lo_g)
            layer = Image.alpha_composite(layer, warm_hi)
            layer = Image.alpha_composite(layer, cool_lo)

        layer.putalpha(mask)
        self.img = Image.alpha_composite(self.img, layer)

    def draw_ink_curve(
        self,
        coords: list[tuple[float, float]],
        width_start: float,
        width_mid: float,
        width_end: float,
        color: tuple[int, int, int] = INK,
        clip_mask: Image.Image | None = None,
        steps: int = 14,
        closed: bool = False,
        alpha: float = 1.0,
        smooth: bool = True,
    ) -> None:
        """Draw a tapered DST brush ink stroke along smooth or crisp faceted coordinates."""
        raw_pts = self.pts(coords)
        pts = _catmull_rom(raw_pts, closed=closed, steps=steps) if (smooth and len(raw_pts) >= 3) else raw_pts
        if closed and pts:
            pts.append(pts[0])
        if len(pts) < 2:
            return
        dists = [0.0]
        for i in range(1, len(pts)):
            dists.append(dists[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        total = max(1e-6, dists[-1])

        stroke_m = Image.new("L", (self.w, self.h), 0)
        d = ImageDraw.Draw(stroke_m)
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            seg_len = math.hypot(x1 - x0, y1 - y0)
            n_sub = max(1, int(math.ceil(seg_len / 1.5)))
            for j in range(n_sub + 1):
                frac = j / n_sub
                px = x0 + (x1 - x0) * frac
                py = y0 + (y1 - y0) * frac
                u = (dists[i] + seg_len * frac) / total
                if u <= 0.5:
                    s = u * 2.0
                    wu = width_start + (width_mid - width_start) * (s * s * (3 - 2 * s))
                else:
                    s = (u - 0.5) * 2.0
                    wu = width_mid + (width_end - width_mid) * (s * s * (3 - 2 * s))
                rad = 0.5 * wu * PX_PER_WU
                if rad >= 0.4:
                    d.ellipse([px - rad, py - rad, px + rad, py + rad], fill=255)

        if clip_mask is not None:
            stroke_m = ImageChops.darker(stroke_m, clip_mask)
        if alpha < 1.0:
            stroke_m = stroke_m.point(lambda a, al=alpha: round(a * al))
        layer = Image.new("RGBA", (self.w, self.h), (*color, 255))
        layer.putalpha(stroke_m)
        self.img = Image.alpha_composite(self.img, layer)

    def draw_outer_contour(
        self,
        sil_mask: Image.Image,
        thickness_wu: float = 1.65,
        bottom_boost_wu: float = 0.22,
        color: tuple[int, int, int] = INK,
    ) -> None:
        """Crisp DST hand-inked outer silhouette contour matching anim/wili.zip ink weight (~1.65-1.9 wu)."""
        r_px = thickness_wu * PX_PER_WU
        expanded = sil_mask.copy()
        angles = 24
        for ring in (0.5, 1.0):
            rr = r_px * ring
            for k in range(angles):
                ang = (2.0 * math.pi * k) / angles
                dx = round(math.cos(ang) * rr)
                dy = round(math.sin(ang) * rr)
                if dy > 0 and bottom_boost_wu > 0:
                    dy += round(math.sin(ang) * bottom_boost_wu * PX_PER_WU * ring)
                shifted = ImageChops.offset(sil_mask, dx, dy)
                if dx > 0:
                    shifted.paste(0, (0, 0, dx, self.h))
                elif dx < 0:
                    shifted.paste(0, (self.w + dx, 0, self.w, self.h))
                if dy > 0:
                    shifted.paste(0, (0, 0, self.w, dy))
                elif dy < 0:
                    shifted.paste(0, (0, self.h + dy, self.w, self.h))
                expanded = ImageChops.lighter(expanded, shifted)

        expanded = expanded.filter(ImageFilter.GaussianBlur(radius=0.7))
        expanded = expanded.point(lambda v: 0 if v < 64 else (255 if v > 192 else round((v - 64) * 255 / 128)))

        ink_underlay = Image.new("RGBA", (self.w, self.h), (*color, 255))
        ink_underlay.putalpha(expanded)
        self.img = Image.alpha_composite(ink_underlay, self.img)

    def downsample(self) -> Image.Image:
        """Crisp Lanczos downsample from 4x supersample (8 px/wu) to exact 2x atlas density."""
        premul = Image.frombytes("RGBA", self.img.size, self.img.convert("RGBa").tobytes())
        r, g, b, a = [ch.resize((self.atlas_w, self.atlas_h), Image.Resampling.LANCZOS) for ch in premul.split()]
        r = ImageChops.darker(r, a)
        g = ImageChops.darker(g, a)
        b = ImageChops.darker(b, a)
        merged = Image.merge("RGBA", (r, g, b, a))
        out = Image.frombytes("RGBa", merged.size, merged.tobytes()).convert("RGBA")
        alpha = out.getchannel("A").point(lambda v: 0 if v < 5 else v)
        out.putalpha(alpha)
        return out


# Running legs and boots. The rig mirrors each sprite for the opposite leg.
# In both views negative local X is the outer edge of the leg.

def _render_leg(fid: int) -> Image.Image:
    """Draw a bent cloth knee, a folded gaiter and a tapered boot shaft."""
    spec = SPRITE_SPECS["leg", fid]
    c = SpriteCanvas(spec, grain_seed=211)
    rear = fid >= 23
    far = fid in (22, 23)
    drive = fid == 20
    # Project the same cut of cloth onto the different knee and ankle
    # positions. Keep the crease under the knee when the shin foreshortens.
    knee = spec["anchors"]["knee_center"][1]
    ankle = spec["anchors"]["ankle_center"][1]
    width = 0.92 if far else 1.0

    reference = SPRITE_SPECS["leg", 21]["anchors"]
    knee_y = reference["knee_center"][1]
    shin = reference["ankle_center"][1] - knee_y

    def project_y(y: float) -> float:
        if y < knee_y:
            return y + (knee - knee_y) * max(0.0, y / knee_y)
        return knee + (y - knee_y) * (ankle - knee) / shin

    def shape(points):
        return [(x * width, project_y(y)) for x, y in points]

    # The outside of the calf flares at the fold. The inner contour
    # stays close to the shin, leaving clear space between passing legs.
    trousers = c.faceted_mask(shape([
        (-4.2, -5.5), (0, -6.0), (3.9, -4.0), (3.3, 10.0), (2.1, 16),
        (3.5, 21.0), (2.3, 26.9), (2.1, 30), (-3.1, 29), (-3.4, 25.5),
        (-5.2 if drive else -4.0, 21.7), (-2.9, 16.0), (-4.7, 9.0),
    ]))
    gaiter = c.poly_mask(shape([
        (-5.35, 24.5), (-0.5, 26.0), (3.7, 24.0), (2.9, 28.0),
        (3.8, 30.3), (2.5, 32.3), (1.7, 37.3), (2.0, 41.5),
        (-1.7, 41.5), (-1.9, 37.7), (-3.65, 31.6), (-5.3, 32.0),
        (-3.7, 28.0),
    ]))
    silhouette = ImageChops.lighter(trousers, gaiter)

    def panel(points, color, clip):
        c.fill_region(ImageChops.darker(clip, c.poly_mask(shape(points))), color)

    def stroke(points, size, color=INK):
        c.draw_ink_curve(shape(points), 0.25, size, 0.35, color,
                         clip_mask=silhouette, smooth=False)

    # Broad graphite planes and a narrow outer fold, like the side view.
    c.fill_region(trousers, CHAR_DARK, [
        (c.poly_mask(shape([(-5, 0), (0.5, 8), (-3.7, 21)])), CHAR_LIGHT, 0.8, 0.8),
        (c.poly_mask(shape([(3, 4), (6, 25), (-1.7, 25)])), CHAR_DEEP, 0.6, 1.0),
    ])
    stroke([(-4.4, 12), (-1.6, 15.7), (1.8, 13.3)], 1.15)
    if rear:
        # Knee hollow in shadow, with the compressed fabric above the calf.
        fold = 19.1 if fid == 25 else 21.6
        panel([(-5, fold - 3), (1, fold), (4, 17), (3, 26), (-4, 26)], CHAR_DEEP, trousers)
        panel([(-4, 22.7), (2.9, fold), (0.4, 24.8), (-2, 26)], CHAR_MID, trousers)
        stroke([(-4.4, fold - 1.9), (0.5, fold + 0.7), (4.1, fold - 1.3)], 1.8)
    else:
        # The angled blue inset is confined to the outside of the knee.
        panel([(-5.5, 18.7), (1.9, 15.1), (-0.9, 25.9), (-5.5, 24.5)], NAVY_DARK, trousers)
        panel([(-4.6, 19.0), (-1.1, 17.8), (-3.0, 23.7)], NAVY_BASE, trousers)
        stroke([(-5.2, 19.5), (1.9, 15.1), (-0.5, 24.4)], 1.45)
        stroke([(-3.9, 24), (0.2, 25.6), (3.8, 22.9)], 1.3)

    c.fill_region(gaiter, CHAR_DEEP, [
        (c.poly_mask(shape([(-4.0, 27), (1.0, 30), (-0.8, 40), (-3.3, 37)])),
         (54, 53, 55), 0.45, 0.95),
    ])
    # A loose corner and two unequal facets give the cuff a direction
    # even when only a few texels show below the hem.
    panel([(-5.5, 24.6), (3.9, 28.0), (3.1, 33.0), (-5.5, 30.0)], (54, 51, 52), gaiter)
    panel([(-5.5, 25.1), (1.3, 28.4), (-4.6, 29.3)], (105, 100, 95), gaiter)
    panel([(-4.2, 27.3), (3.9, 24.0), (2.2, 28.6), (0, 29.5)], (78, 74, 72), gaiter)
    stroke([(-5.7, 24.2), (-0.9, 26.2), (4.1, 23.8)], 1.7)
    stroke([(-4.9, 29.5), (0, 27.9), (3.6, 25.9)], 1.1)
    stroke([(-5.5, 30.9), (-1.3, 31.4), (3.6, 33.4)], 1.65)
    stroke([(-2.2, 32.2), (-1.65, 34.0), (-1.15, 37.5)], 1.1, (80, 78, 77))
    if far:
        c.img = ImageChops.multiply(c.img, Image.new("RGBA", c.img.size, (188, 192, 198, 255)))
    c.draw_outer_contour(silhouette, thickness_wu=1.48, bottom_boost_wu=0.12)
    return c.downsample()


def _finish_boot(c: SpriteCanvas, mask: Image.Image, planted: bool) -> Image.Image:
    c.draw_outer_contour(mask, thickness_wu=1.6, bottom_boost_wu=0.2)
    if planted:
        # Limit the final ink edge to the contact plane. The full-width
        # bottom of the heel and toe box must survive downsampling to BC3.
        upper = c.poly_mask([(-12, -5), (12, -5), (12, 14.9), (-12, 14.9)])
        c.img.putalpha(ImageChops.darker(c.img.getchannel("A"), upper))
    return c.downsample()


def _render_front_boot(fid: int) -> Image.Image:
    """A narrow throat opens into a turned-out, bevelled toe box."""
    c = SpriteCanvas(SPRITE_SPECS["foot", fid], grain_seed=301)
    planted = fid == 20
    # Keep the outer corner of the toe visible in flight. The inner edge
    # is nearly vertical and stays clear of the other foot as it passes.
    top = [(-2.15, 1.1), (2.1, -0.65), (1.9, 3.1), (2.9, 5.9)]
    if planted:
        lower = [(3.6, 9.0), (3.65, 12.3), (3.25, 13.65), (-4.8, 13.65),
                 (-6.6, 12.9), (-6.65, 11.8), (-5.5, 8.4)]
    else:
        lower = [(3.2, 9.2), (2.7, 12.3), (1.7, 13.1), (-3.9, 13.7),
                 (-5.8, 13.1), (-6.1, 11.2), (-5.2, 8.5)]
    mask = c.poly_mask(top + lower + [(-2.8, 4.3), (-1.9, 2.5)])
    c.fill_region(mask, CHAR_DARK, [
        (c.poly_mask([(-2.0, 0.0), (0.5, 0), (-3.7, 7)]), (57, 55, 55), 0.4, 0.95),
        (c.poly_mask([(1.9, 0.5), (5, 9.7), (-0.2, 9.5)]), CHAR_DEEP, 0.35, 0.9),
    ])
    # A single diagonal leather binding continues the line of the side boot.
    strap = [(-4.7, 5.2), (0.3, 6.5), (3.4, 8)]
    c.draw_ink_curve(strap, 4.0, 4.3, 3.8, clip_mask=mask)
    c.draw_ink_curve(strap, 1.8, 2.0, 1.3, NAVY_DARK, clip_mask=mask)
    c.draw_ink_curve([(-4.0, 4.5), (-1.3, 5.2), (1.3, 6.4)],
                     0.15, 0.85, 0.2, NAVY_LIGHT, clip_mask=mask)
    # The point on the side-view boot reads as a ridge here. Keep the
    # weight on a flat sole, with the highlight above its outer corner.
    ridge = 7.2 if planted else 7.9
    cap = c.poly_mask([(-7, ridge - 0.6), (-3.6, ridge), (1.2, ridge + 1.35),
                       (4.8, 12.1), (-6.8, 13.1)])
    c.fill_region(ImageChops.darker(mask, cap), (55, 54, 58), [
        (c.poly_mask([(-6.6, 11.9), (-3.4, ridge), (-0.5, 9.1)]), (99, 97, 100), 0.28, 1.0),
        (c.poly_mask([(-6.0, 12.4), (0.5, 10.0), (4.0, 12.8)]), (36, 36, 41), 0.3, 0.92),
    ])
    c.draw_ink_curve([(-6.1, ridge - 0.5), (-3.6, ridge), (1.0, ridge + 1.45), (3.7, 11.6)],
                     0.65, 1.05, 0.3, clip_mask=mask)
    c.draw_ink_curve([(-6.9, 12.7), (-0.7, 12.0), (4, 11.65 if planted else 10.6)],
                     0.7, 1.25, 1.2, clip_mask=mask, smooth=False)
    return _finish_boot(c, mask, planted)


def _render_rear_boot(fid: int) -> Image.Image:
    """Show the heel counter at reach and the two sole pads as the foot rolls."""
    c = SpriteCanvas(SPRITE_SPECS["foot", fid], grain_seed=330)
    planted, far = fid == 22, fid == 25
    if planted or far:
        edge = [(-2.15, 0.95), (2.0, -0.6), (1.6, 3.5), (3.25, 6.8)]
        if planted:
            edge += [(3.9, 11.3), (3.6, 13.6), (-4.4, 13.6), (-5.4, 12.1),
                     (-5.4, 10.1), (-3.3, 8.3)]
        else:
            edge += [(3.7, 11.2), (2.9, 13.0), (-3.5, 13.35), (-4.6, 12.0),
                     (-4.6, 10.3), (-3.2, 8.7)]
        mask = c.poly_mask(edge + [(-3.5, 6.4), (-2.0, 3.0)])
        c.fill_region(mask, CHAR_DARK, [
            (c.poly_mask([(-3.9, 4.3), (0, 7.0), (-2.0, 12.2)]), (76, 73, 72), 0.4, 1.0),
            (c.poly_mask([(0, 2.2), (5.0, 4), (4, 12.3), (1.4, 10.5)]), CHAR_DEEP, 0.5, 0.95),
            (c.poly_mask([(-6.1, 8.6), (-2.7, 8.6), (-3.3, 12.6), (-5.8, 13.8)]), NAVY_DARK, 0.15, 0.9),
        ])
        c.draw_ink_curve([(-4.2, 5.0), (-0.3, 6.6), (3.9, 4.0)], 0.8, 1.45, 0.7,
                         clip_mask=mask, smooth=False)
        c.draw_ink_curve([(-0.3, 7.2), (0.2, 11.9)], 0.3, 0.95, 0.4, clip_mask=mask)
        c.draw_ink_curve([(-5.2, 10.5), (-1.2, 11.8), (4, 11.0)], 0.9, 1.6, 1.0, clip_mask=mask)
    else:
        # At toe-off the lower part of the heel is visible. At peak kick
        # the full sole faces the camera, with the arch cut into its inside.
        kick = fid == 24
        outside = -4.8 if kick else -4.3
        mask = c.poly_mask([
            (-2.85, 1.4), (-1.85, 0.0), (1.65, -0.3), (2.6, 1.25),
            (2.3, 3.8), (1.25, 5.8), (3.55, 8.6), (3.05, 11.9),
            (1.3, 13.0), (-3.65, 13.4), (outside - 0.85, 12.45),
            (outside, 8.3), (-2.5, 5.4),
        ])
        # The worn heel is a small trapezoid. The broad ball has a chipped
        # outside corner and a pair of grooves that stop short of the arch.
        sole = 6.4 if kick else 8.2
        c.fill_region(mask, CHAR_DEEP, [
            (c.poly_mask([(-3.5, 0), (2.7, -0.3), (2.3, 3.4), (-2.6, 4.8)]),
             (65, 60, 57) if kick else CHAR_MID, 0.22, 1.0),
            (c.poly_mask([(-5.7, sole + 0.9), (2.7, sole - 0.7), (3.5, 13.7), (-6.0, 13.9)]),
             (79, 75, 72) if kick else (65, 61, 59), 0.3, 1.0),
            (c.poly_mask([(-1, sole + 0.6), (3.7, sole - 0.7), (3.4, 13.8), (1, 14.1)]),
             CHAR_DARK, 0.18, 0.8),
        ])
        c.draw_ink_curve([(-3.8, 4.8), (2.8, 3.7 if kick else 5.9)],
                         0.7, 1.4, 1.1, clip_mask=mask)
        c.draw_ink_curve([(-5.6, sole + 0.8), (-0.7, sole), (3.8, sole - 0.1)],
                         0.85, 1.3, 0.9, clip_mask=mask, smooth=False)
        c.draw_ink_curve([(-5.0, 11.9), (-3.4, 13.0), (0.6, 12.7), (3.2, 11.6)],
                         0.3, 0.8, 0.25, (102, 95, 89), clip_mask=mask, smooth=False)
        c.draw_ink_curve([(-5.7, 10.5), (-2.2, 10.2), (-0.6, 9.3)],
                         1.6, 1.1, 0.1, clip_mask=mask, smooth=False)
        c.draw_ink_curve([(3.8, 10.8), (0.0, 11.6)], 1.5, 1.0, 0.2, clip_mask=mask)
    if far:
        c.img = ImageChops.multiply(c.img, Image.new("RGBA", c.img.size, (192, 192, 198, 255)))
    return _finish_boot(c, mask, planted)


def _render_side_leg(fid: int) -> Image.Image:
    """Fit the same knee patch and folded cuff to both side-view bends."""
    spec = SPRITE_SPECS["leg", fid]
    c = SpriteCanvas(spec, grain_seed=211)
    folded = fid == 27
    knee_x, knee_y = spec["anchors"]["knee_center"]
    ankle_x, ankle_y = spec["anchors"]["ankle_center"]
    dx, dy = ankle_x - knee_x, ankle_y - knee_y
    length = math.hypot(dx, dy)
    # The second bend is mirrored by the rig. Positive across points to
    # the outside of the shin in either pose. Leave the ankle on its pivot.
    width = 1.0 if folded else -0.90

    def shin(points):
        return [(knee_x + along * dx - across * width * dy / length,
                 knee_y + along * dy + across * width * dx / length)
                for along, across in points]

    if folded:
        thigh = [(-0.4, -5.9), (2.5, -1), (1.1, 1), (-9.8, 5.3),
                 (-17.6, 8.0), (-23.8, 10.4), (-29.7, 6.2), (-28.2, 2.5),
                 (-21, -0.4), (-15, -4.1), (-7.5, -6.6)]
        fold = [(-22.2, 0.7), (-10, -3.2), (-2.1, -3.5), (-11, 0.5)]
        patch = [(-29.8, 6.0), (-24.7, 1.0), (-20.4, 5.8), (-23.0, 10.9),
                 (-26.1, 10.3)]
        glint = [(-29.5, 5.9), (-24.3, 3.5), (-20.1, 6.0), (-24.9, 5.5)]
        crease = [(-29.3, 6.4), (-20.0, 6.1), (-22.2, 12.7)]
    else:
        thigh = [(-3.9, 0), (2.6, 1), (2.4, 6), (-2.8, 15.6),
                 (-5.6, 25.3), (-8.3, 27.0), (-12.8, 26.1), (-13.8, 21.9),
                 (-10.2, 16), (-7.1, 8.5)]
        fold = [(-1.4, 5.0), (1.9, 4.7), (-4, 14.2), (-7.9, 18.6)]
        patch = [(-8.2, 19.5), (-3.8, 16.1), (-5.4, 25.7), (-8.7, 27.5),
                 (-10.4, 25.3)]
        glint = [(-9.0, 21.5), (-4.1, 17.2), (-5.9, 22.8), (-6.6, 20.4)]
        crease = [(-5.8, 17.3), (-10.0, 21.8), (-8.4, 26.9)]

    pants = c.faceted_mask(thigh)
    shaft = c.poly_mask(shin([
        (-0.02, 3.2), (0.15, 3.0), (0.19, 4.9), (0.43, 3.4), (0.60, 4.55),
        (0.63, 3.0), (0.88, 1.9), (1.08, 1.9), (1.1, -1.8),
        (0.85, -1.7), (0.56, -2.8), (0.49, -4.55), (0.37, -3.3),
        (0.19, -4.45), (0.11, -3.0), (-0.05, -2.3),
    ]))
    mask = ImageChops.lighter(pants, shaft)
    c.fill_region(mask, CHAR_DARK, [
        (c.poly_mask(fold), CHAR_LIGHT, 0.42, 0.88),
        (c.poly_mask(shin([(0.50, -4), (1.15, -3), (1.13, 2), (0.61, 0)])),
         CHAR_DEEP, 0.25, 1.0),
    ])

    def panel(points, color):
        c.fill_region(ImageChops.darker(mask, c.poly_mask(points)), color)

    def stroke(points, size, color=INK):
        c.draw_ink_curve(points, 0.35, size, 0.5, color, clip_mask=mask, smooth=False)

    panel(patch, NAVY_DARK)
    panel(glint, NAVY_BASE)
    stroke(crease, 1.5)
    # Cross the grey cloth strips over the calf, clear of the ankle hinge.
    panel(shin([(0.16, 5), (0.27, 0.1), (0.16, -5), (0.48, -5),
                (0.61, 4.6)]), (65, 61, 59))
    panel(shin([(0.16, 4.7), (0.3, -1.4), (0.44, -2.4), (0.38, 4.1)]), (110, 104, 97))
    panel(shin([(0.21, -4.0), (0.4, -3.2), (0.59, 3.9), (0.42, 2.1)]), (88, 84, 80))
    stroke(shin([(0.15, 4.7), (0.27, -0.2), (0.17, -4.6)]), 1.65)
    stroke(shin([(0.25, -4.4), (0.37, -0.1), (0.48, 3.9)]), 1.2)
    stroke(shin([(0.48, -4.5), (0.53, -0.6), (0.63, 4.6)]), 1.6)
    stroke(shin([(0.58, 2.3), (0.72, 1.4), (0.91, 1.0)]), 1.1, (77, 75, 74))
    c.draw_outer_contour(mask, thickness_wu=1.48 if folded else 1.22, bottom_boost_wu=0.12)
    return c.downsample()


def _render_side_boot() -> Image.Image:
    """Short leather heel, recessed arch and a bevel above the toe pad."""
    spec = SPRITE_SPECS["foot", 26]
    c = SpriteCanvas(spec, grain_seed=301)
    # Compensate for the -4 degree contact pose and its unequal X/Y scales.
    # In this coordinate system the heel and ball land on one level line.
    slope = spec["anchors"]["sole_slope"]
    floor = spec["anchors"]["sole_y"]

    def level(points):
        return [(x, y + x * slope) for x, y in points]

    mask = c.poly_mask(level([
        (-3.65, 8.3), (-1.6, 8.55), (2.4, 6.9), (2.2, 9.7), (6.5, 11.5), (8.3, 10.9),
        (12.0, 13.1), (15.4, 14.25), (20.6, 17.8), (20.9, 18.3),
        (17.4, 19.6), (7.4, 19.6), (5.3, 18.8), (1.4, 18.2),
        (0.5, 19.6), (-4.7, 19.6), (-5.15, 17.8), (-3.1, 11.6),
    ]))
    c.fill_region(mask, CHAR_DARK, [
        (c.poly_mask(level([(-5, 8), (3.5, 8), (0, 13.4), (-5, 15.7)])), (41, 40, 42), 0.5, 0.96),
        (c.poly_mask(level([(0.5, 13), (13, 17.4), (5, 20.4), (-4, 20.3)])), CHAR_DEEP, 0.25, 0.9),
    ])

    def stroke(points, start, mid, end, color=INK):
        c.draw_ink_curve(level(points), start, mid, end, color, clip_mask=mask, smooth=False)

    stroke([(-4.1, 10.2), (-0.65, 11.2), (3.8, 9.3)], 0.95, 1.4, 0.7)
    # Single diagonal instep strap continues the binding in the front view.
    strap = [(-0.7, 17.6), (2.6, 13.0), (7.5, 9.7)]
    stroke(strap, 4.1, 5.2, 4.3)
    stroke(strap, 1.75, 2.45, 2.2, NAVY_DARK)
    stroke([(1.2, 14.3), (2.6, 12.3), (5.9, 10.4)], 0.12, 0.95, 0.3, NAVY_LIGHT)
    cap = level([(6.3, 18.7), (10.4, 12.0), (17.2, 12.7), (21, 18.6)])
    c.fill_region(ImageChops.darker(mask, c.poly_mask(cap)), (56, 55, 59), [
        (c.poly_mask(level([(8.5, 17.0), (11, 12.5), (15.2, 14.5)])), (99, 97, 100), 0.35, 0.95),
        (c.poly_mask(level([(10.3, 18.3), (16, 15.1), (20, 18.8)])), CHAR_DARK, 0.24, 0.95),
    ])
    stroke([(6.1, 18.6), (8.3, 14.6), (11.9, 11.8)], 1.3, 1.55, 0.55)
    stroke([(-5.4, 15), (-2.1, 13.9), (0.4, 14.4)], 0.5, 1.5, 0.45)
    stroke([(-5.4, 17.5), (1, 17.0), (8, 18.0), (18.5, 17.8), (20.0, 17.0)], 1.2, 1.55, 0.8)
    c.draw_outer_contour(mask, thickness_wu=1.55, bottom_boost_wu=0.23)
    ground = c.poly_mask(level([(-9, 0), (24, 0), (24, floor), (-9, floor)]))
    c.img.putalpha(ImageChops.darker(c.img.getchannel("A"), ground))
    return c.downsample()


RENDERERS = {
    ("leg", 26): lambda: _render_side_leg(26),
    ("leg", 27): lambda: _render_side_leg(27),
    ("foot", 26): _render_side_boot,
    **{("leg", i): (lambda fid=i: _render_leg(fid)) for i in range(20, 26)},
    **{("foot", i): (lambda fid=i: _render_front_boot(fid)) for i in (20, 21)},
    **{("foot", i): (lambda fid=i: _render_rear_boot(fid)) for i in (22, 23, 24, 25)},
}


def generate_all_sprites() -> dict[tuple[str, int], Image.Image]:
    sprites = {}
    for key, fn in RENDERERS.items():
        spec = SPRITE_SPECS[key]
        im = fn()
        exp_size = (round(spec["w"] * TEXEL_DENSITY), round(spec["h"] * TEXEL_DENSITY))
        if im.size != exp_size:
            raise ValueError(f"{key} rendered size {im.size} != expected {exp_size}")
        sprites[key] = im
    return sprites


# ---------------------------------------------------------------------------
# Pure Python BILD v6 & KTEX Atlas Patching (Zero NumPy, Byte-Exact Preservation)
# ---------------------------------------------------------------------------

def parse_build_bin(data: bytes) -> dict:
    off = 0

    def rd(fmt: str):
        nonlocal off
        vals = struct.unpack_from("<" + fmt, data, off)
        off += struct.calcsize("<" + fmt)
        return vals[0] if len(vals) == 1 else vals

    def rstr() -> str:
        return rd(f"{rd('I')}s").decode("utf-8")

    magic = rd("4s")
    if magic != b"BILD":
        raise ValueError(f"Expected BILD magic, got {magic!r}")
    version, sym_cnt, frame_cnt = rd("III")
    if version != 6:
        raise ValueError(f"Expected BILD v6, got {version}")
    name = rstr()
    atlases = [rstr() for _ in range(rd("I"))]
    symbols = []
    for _ in range(sym_cnt):
        sh, fcnt = rd("II")
        frames = []
        for _ in range(fcnt):
            vals = rd("IIffffII")
            frames.append(dict(zip(
                ("frame", "duration", "x", "y", "w", "h", "vertex_start", "vertex_count"),
                vals,
            )))
        symbols.append({"hash": sh, "frames": frames})
    vertices = [rd("ffffff") for _ in range(rd("I"))]
    stored_names = {}
    if off < len(data):
        for _ in range(rd("I")):
            k = rd("I")
            stored_names[k] = rstr()
    if off != len(data):
        raise ValueError(f"Trailing bytes in build.bin: {off} != {len(data)}")
    known = {int(k): v for k, v in json.loads(SYMBOL_NAMES_JSON.read_text(encoding="utf-8")).items()}
    names = {**known, **stored_names}
    for sym in symbols:
        sym["name"] = names.get(sym["hash"], f"hash_{sym['hash']}")
    return {
        "name": name,
        "version": version,
        "atlases": atlases,
        "symbols": symbols,
        "vertices": vertices,
        "stored_names": stored_names,
    }


def serialize_build_bin(build: dict) -> bytes:
    data = bytearray()

    def wr(fmt: str, *values):
        data.extend(struct.pack("<" + fmt, *values))

    def wstr(val: str):
        enc = val.encode("utf-8")
        wr("I", len(enc))
        data.extend(enc)

    total_frames = sum(len(s["frames"]) for s in build["symbols"])
    wr("4sIII", b"BILD", 6, len(build["symbols"]), total_frames)
    wstr(build["name"])
    wr("I", len(build["atlases"]))
    for a in build["atlases"]:
        wstr(a)
    for sym in build["symbols"]:
        wr("II", sym["hash"], len(sym["frames"]))
        for fr in sym["frames"]:
            wr(
                "IIffffII",
                fr["frame"],
                fr["duration"],
                fr["x"],
                fr["y"],
                fr["w"],
                fr["h"],
                fr["vertex_start"],
                fr["vertex_count"],
            )
    wr("I", len(build["vertices"]))
    for v in build["vertices"]:
        wr("ffffff", *v)
    wr("I", len(build["stored_names"]))
    for k, v in build["stored_names"].items():
        wr("I", k)
        wstr(v)
    return bytes(data)


# Native Wilson actions and other mods can play on the Wili skin without
# going through our pose builder. Keep their frame numbers, including the
# extra airborne foot poses in run_monkey_loop. The X-ray flash in shock
# deliberately uses skeletal leg:9/10 and foot:7 and must remain independent.
#
# (donor, x, y, angle in degrees, local x scale, local y scale). Offsets are
# in the old symbol's coordinates, not offsets from the frame's atlas box.
_FALLBACKS = {
    "leg": {
        0: (21, -2.8, 0, 0, 1, 1),
        1: (21, -4, 0, 0, 1, 1),
        2: (21, 0, 0, 0, 1, 1),  # Far leg was a seven-pixel strip.
        3: (24, -4, 0, 0, 1, 1),
        4: (26, -1, 0, 0, 1, 1),
        5: (21, -4, 3, 0, 1, 1),
        6: (27, -2, 0, 0, 1, 1),
        7: (27, -5, 0, -37, .96, .72),
        8: (22, -1, 1, 6, 1, 1),
    },
    "foot": {
        # Keep the standing sole edges at y=20, 24.9, 22.5 and 25.9.
        0: (20, -4, 5, 0, 1, 1),
        1: (26, -3.5, 3.5, -3.78, 1, 1),
        2: (26, .7, 1.1, -3.78, .96, 1),
        3: (22, -4, 10.9, 0, 1, 1),
        # Turn the boot about the cuff for the three oblique toe poses.
        4: (26, -18.5, -15, -28, -.88, .94),
        5: (26, -7, 5, -24, .95, .96),
        6: (26, .5, 8, 38, -.95, .96),
        # Monkey leaps have a much wider X scale and a separate shoe pivot.
        8: (24, -6, -17, 0, .76, 1),
        9: (26, -8, -11, -15, .68, .9),
        10: (24, -5, -13, -20, .86, 1),
        11: (23, 9, 1, 0, .9, 1),
    },
}


def patch_fallbacks(build: dict) -> None:
    """Fit native frame IDs to the same artwork as the custom animations."""
    vertices = build["vertices"]
    symbols = {s["name"]: s for s in build["symbols"]}
    for name, poses in _FALLBACKS.items():
        frames = symbols[name]["frames"]
        by_id = {f["frame"]: f for f in frames}
        for fid, (donor, tx, ty, angle, sx, sy) in poses.items():
            source = by_id[donor]
            if fid not in by_id:
                if name != "foot" or fid not in (8, 9, 10, 11):
                    raise ValueError(f"Missing native frame {name}:{fid}")
                by_id[fid] = dict(frame=fid, duration=1, vertex_start=len(vertices), vertex_count=6)
                frames.append(by_id[fid])
                vertices.extend([None] * 6)
            target = by_id[fid]
            if source["vertex_count"] != 6 or target["vertex_count"] != 6:
                raise ValueError(f"Expected a single quad for {name}:{fid} and {name}:{donor}")
            start = source["vertex_start"]
            co, si = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            quad = []
            for v in vertices[start:start + 6]:
                # Match the precision of a donor read back from BILD v6.
                x, y, z, u, uv_y, page = struct.unpack("<6f", struct.pack("<6f", *v))
                quad.append((tx + co*sx*x - si*sy*y, ty + si*sx*x + co*sy*y, z, u, uv_y, page))
            if sx < 0:
                # Keep both triangles front-facing when mirroring the toe.
                quad = [quad[j] for j in (0, 2, 1, 3, 5, 4)]
            xs, ys = zip(*(v[:2] for v in quad))
            target.update(x=(min(xs) + max(xs))/2, y=(min(ys) + max(ys))/2,
                          w=max(xs) - min(xs), h=max(ys) - min(ys))
            dst = target["vertex_start"]
            vertices[dst:dst + 6] = quad
        frames.sort(key=lambda f: f["frame"])


def _patch_page1_ktex(orig_ktex: bytes, sprites: dict[tuple[str, int], Image.Image]) -> tuple[bytes, Image.Image]:
    """Paste custom sprites into empty 4px-aligned tiles of `atlas-head-tips.tex`.

    Preserves untouched 4x4 BC3 blocks of mip 0 BYTE-FOR-BYTE from `orig_ktex` (zero
    recompression drift on `headbase:0..3` & `hand:13,25`) while encoding the new
    sprite blocks and full mip 1..11 chain via `encode_ktex.encode_image(..., "bc3")`.
    """
    orig_info = ktex.tex_info(orig_ktex)
    if orig_info["compression"] != 2:
        raise ValueError(f"Expected BC3 compression on {PAGE1_ATLAS_NAME}, got {orig_info['compression']}")
    aw, ah, orig_pitch0, orig_size0 = orig_info["mips"][0]
    if (aw, ah) != PAGE1_SIZE:
        raise ValueError(f"Unexpected {PAGE1_ATLAS_NAME} dimensions {(aw, ah)} != {PAGE1_SIZE}")

    merged = ktex.decode_mip(orig_ktex, 0, unpremultiply=True)

    # Known occupied regions on page 1:
    #   headbase:0..3 -> x in [0..1640], y in [0..480]
    #   hand:13,25    -> x in [1736..2048], y in [168..312]
    occupied = [
        (0, 0, 1640, 480),
        (1736, 168, 2048, 312),
    ]
    patched_rects: list[tuple[int, int, int, int]] = []
    for key, im in sprites.items():
        ax, ay = SPRITE_SPECS[key]["atlas_xy"]
        sw, sh = im.size
        if ax % 4 != 0 or ay % 4 != 0 or sw % 4 != 0 or sh % 4 != 0:
            raise ValueError(f"Sprite {key} rect {(ax, ay, sw, sh)} must be 4px BC3-block aligned")
        if ax < 0 or ay < 0 or ax + sw > aw or ay + sh > ah:
            raise ValueError(f"Sprite {key} rect {(ax, ay, sw, sh)} out of {PAGE1_SIZE}")
        for ox0, oy0, ox1, oy1 in occupied:
            if not (ax + sw <= ox0 or ax >= ox1 or ay + sh <= oy0 or ay >= oy1):
                raise ValueError(f"Sprite {key} overlaps occupied region {(ox0, oy0, ox1, oy1)}")
        for px0, py0, px1, py1 in patched_rects:
            if not (ax + sw <= px0 or ax >= px1 or ay + sh <= py0 or ay >= py1):
                raise ValueError(f"Sprite {key} overlaps another new sprite rect {(px0, py0, px1, py1)}")
        patched_rects.append((ax, ay, ax + sw, ay + sh))
        merged.paste(im, (ax, ay))

    fresh_ktex = ktex.encode_image(merged, texture_format="bc3")
    fresh_info = ktex.tex_info(fresh_ktex)
    assert fresh_info["mips"] == orig_info["mips"], "KTEX mip chain mismatch"

    header_len = ktex.HEADER.size + len(orig_info["mips"]) * ktex.MIP_HEADER.size
    orig_mip0 = orig_ktex[header_len : header_len + orig_size0]
    fresh_mip0 = fresh_ktex[header_len : header_len + orig_size0]

    by_total = ah // 4
    spliced_mip0 = bytearray(orig_mip0)
    for x0, y0, x1, y1 in patched_rects:
        for by in range(y0 // 4, y1 // 4):
            gl_by = (by_total - 1) - by
            row_start = gl_by * orig_pitch0 + (x0 // 4) * 16
            row_end = gl_by * orig_pitch0 + (x1 // 4) * 16
            spliced_mip0[row_start:row_end] = fresh_mip0[row_start:row_end]

    final_ktex = (
        fresh_ktex[:header_len]
        + bytes(spliced_mip0)
        + fresh_ktex[header_len + orig_size0 :]
    )
    ktex.tex_info(final_ktex)
    return final_ktex, merged


def patch_wili_archive(
    source_zip: Path,
    out_zip: Path,
    sprites: dict[tuple[str, int], Image.Image],
) -> dict:
    """Pack all three views of the running legs and boots into the character atlas."""
    with zipfile.ZipFile(source_zip, "r") as zsrc:
        orig_entries = {info.filename: (info, zsrc.read(info.filename)) for info in zsrc.infolist()}

    if "build.bin" not in orig_entries or PAGE1_ATLAS_NAME not in orig_entries:
        raise ValueError(f"{source_zip} missing build.bin or {PAGE1_ATLAS_NAME}")

    build = parse_build_bin(orig_entries["build.bin"][1])
    if PAGE1_ATLAS_NAME not in build["atlases"]:
        raise ValueError(f"{PAGE1_ATLAS_NAME} not listed in build.bin atlases: {build['atlases']}")
    page_idx = float(build["atlases"].index(PAGE1_ATLAS_NAME))
    aw, ah = PAGE1_SIZE

    new_page1_ktex, merged_page1_img = _patch_page1_ktex(orig_entries[PAGE1_ATLAS_NAME][1], sprites)

    changed = copy.deepcopy(build)
    sym_by_name = {s["name"]: s for s in changed["symbols"]}

    for sym_name, fids in CUSTOM_FRAME_IDS.items():
        if sym_name not in sym_by_name:
            raise ValueError(f"Symbol {sym_name!r} not found in {source_zip}")
        sym = sym_by_name[sym_name]
        existing_by_id = {f["frame"]: f for f in sym["frames"]}

        for fid in fids:
            spec = WORLD_SPECS[(sym_name, fid)]
            ax, ay = spec["atlas_xy"]
            sw, sh = sprites[(sym_name, fid)].size
            left = spec["x"] - spec["w"] / 2.0
            top = spec["y"] - spec["h"] / 2.0
            right = left + spec["w"]
            bottom = top + spec["h"]
            u0 = ax / aw
            u1 = (ax + sw) / aw
            v0 = 1.0 - ay / ah
            v1 = 1.0 - (ay + sh) / ah
            quad_verts = [
                (left, top, 0.0, u0, v0, page_idx),
                (right, top, 0.0, u1, v0, page_idx),
                (left, bottom, 0.0, u0, v1, page_idx),
                (right, top, 0.0, u1, v0, page_idx),
                (right, bottom, 0.0, u1, v1, page_idx),
                (left, bottom, 0.0, u0, v1, page_idx),
            ]
            if fid in existing_by_id:
                fr = existing_by_id[fid]
                if fr["vertex_count"] != 6:
                    raise ValueError(f"Existing custom frame {sym_name}:{fid} has vertex_count={fr['vertex_count']}")
                vstart = fr["vertex_start"]
                changed["vertices"][vstart : vstart + 6] = quad_verts
                fr.update(duration=1, x=spec["x"], y=spec["y"], w=spec["w"], h=spec["h"])
            else:
                vstart = len(changed["vertices"])
                changed["vertices"].extend(quad_verts)
                sym["frames"].append({
                    "frame": fid,
                    "duration": 1,
                    "x": spec["x"],
                    "y": spec["y"],
                    "w": spec["w"],
                    "h": spec["h"],
                    "vertex_start": vstart,
                    "vertex_count": 6,
                })
        sym["frames"].sort(key=lambda f: f["frame"])

    patch_fallbacks(changed)
    new_build_bin = serialize_build_bin(changed)
    parsed_check = parse_build_bin(new_build_bin)
    total_frames = sum(len(s["frames"]) for s in parsed_check["symbols"])

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = out_zip.with_suffix(out_zip.suffix + ".tmp")
    with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zdst:
        for filename, (orig_info, orig_bytes) in orig_entries.items():
            if filename == "build.bin":
                zi = zipfile.ZipInfo("build.bin", ZIP_DATE_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zdst.writestr(zi, new_build_bin)
            elif filename == PAGE1_ATLAS_NAME:
                zi = zipfile.ZipInfo(PAGE1_ATLAS_NAME, ZIP_DATE_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zdst.writestr(zi, new_page1_ktex)
            else:
                zi = zipfile.ZipInfo(orig_info.filename, orig_info.date_time)
                zi.compress_type = orig_info.compress_type
                zdst.writestr(zi, orig_bytes)
    tmp_zip.replace(out_zip)

    return {
        "out_zip": str(out_zip),
        "sha256": hashlib.sha256(out_zip.read_bytes()).hexdigest(),
        "total_frames": total_frames,
        "total_vertices": len(parsed_check["vertices"]),
        "atlases": parsed_check["atlases"],
        "atlas0_sha256": hashlib.sha256(orig_entries["atlas-0.tex"][1]).hexdigest(),
        "merged_page1": merged_page1_img,
    }


# ---------------------------------------------------------------------------
# Verification & Style-Parity / Mock-Assembled Inspection Sheet
# ---------------------------------------------------------------------------

def verify_archive(source_zip: Path, patched_zip: Path) -> dict:
    """Verify patched archive with rebuild_assets.verify_build_archive, KTEX checks, and byte identity."""
    import rebuild_assets as ra

    with zipfile.ZipFile(source_zip) as zs, zipfile.ZipFile(patched_zip) as zp:
        if zp.testzip() is not None:
            raise ValueError(f"Corrupted zip: {patched_zip}")
        if zs.read("atlas-0.tex") != zp.read("atlas-0.tex"):
            raise ValueError("atlas-0.tex is NOT byte-for-byte identical!")

        p1_src = zs.read(PAGE1_ATLAS_NAME)
        p1_pat = zp.read(PAGE1_ATLAS_NAME)
        ktex.tex_info(p1_pat)

        info0 = ktex.tex_info(p1_src)
        hdr = ktex.HEADER.size + len(info0["mips"]) * ktex.MIP_HEADER.size
        pitch0, size0 = info0["mips"][0][2], info0["mips"][0][3]
        orig_m0 = p1_src[hdr : hdr + size0]
        pat_m0 = p1_pat[hdr : hdr + size0]
        by_total = PAGE1_SIZE[1] // 4
        for by in range(by_total):
            gl_by = (by_total - 1) - by
            r0 = gl_by * pitch0
            r1 = r0 + (1648 // 4) * 16
            if orig_m0[r0:r1] != pat_m0[r0:r1]:
                raise ValueError(f"headbase mip-0 BC3 block modified at row by={by}")
            if 168 <= by * 4 < 312:
                h0 = gl_by * pitch0 + (1736 // 4) * 16
                h1 = gl_by * pitch0 + (2048 // 4) * 16
                if orig_m0[h0:h1] != pat_m0[h0:h1]:
                    raise ValueError(f"hand mip-0 BC3 block modified at row by={by}")

        b_src = parse_build_bin(zs.read("build.bin"))
        b_pat = parse_build_bin(zp.read("build.bin"))
        expected = copy.deepcopy(b_pat)
        patch_fallbacks(expected)
        if serialize_build_bin(expected) != zp.read("build.bin"):
            raise ValueError("Missing or misregistered native leg or boot fallback")

        src_map = {s["name"]: {f["frame"]: f for f in s["frames"]} for s in b_src["symbols"]}
        pat_map = {s["name"]: {f["frame"]: f for f in s["frames"]} for s in b_pat["symbols"]}
        for sname, fdict in src_map.items():
            for fid, sfr in fdict.items():
                if sname in CUSTOM_FRAME_IDS and fid in CUSTOM_FRAME_IDS[sname]:
                    continue
                if fid in _FALLBACKS.get(sname, {}):
                    continue
                pfr = pat_map[sname][fid]
                if pfr != sfr:
                    raise ValueError(f"Existing frame {sname}:{fid} changed")
                sv = b_src["vertices"][sfr["vertex_start"] : sfr["vertex_start"] + sfr["vertex_count"]]
                pv = b_pat["vertices"][pfr["vertex_start"] : pfr["vertex_start"] + pfr["vertex_count"]]
                if sv != pv:
                    raise ValueError(f"Existing frame {sname}:{fid} vertices changed")

        for sname, fids in CUSTOM_FRAME_IDS.items():
            for fid in fids:
                if fid not in pat_map[sname]:
                    raise ValueError(f"Missing custom frame {sname}:{fid}")

        # Check the decoded contact poses so a stray toe below the sole or a
        # rounded-off heel cannot become the only point touching the ground.
        pages = [ktex.decode_mip(zp.read(a), 0, unpremultiply=True) for a in b_pat["atlases"]]
        for fid in (20, 22):
            boot, fr = _extract_uv_sprite(b_pat, pages, "foot", fid)
            anchors = WORLD_SPECS["foot", fid]["anchors"]
            left, right = anchors["sole_flat_span_x"]
            x0 = round((fr["w"] / 2 - fr["x"] + left) * boot.width / fr["w"])
            x1 = round((fr["w"] / 2 - fr["x"] + right) * boot.width / fr["w"])
            bottom = round((fr["h"] / 2 - fr["y"] + anchors["sole_bottom_y"]) * boot.height / fr["h"])
            alpha = boot.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
            bounds = alpha.getbbox()
            if not bounds or bounds[3] != bottom or not all(alpha.getpixel((x, bottom - 1)) for x in range(x0, x1)):
                raise ValueError(f"Uneven or misplaced contact edge on foot:{fid}")

        # The side boot has a recessed arch. Check both pads after removing
        # the slope baked in for the planted foot's rotation, within a texel.
        boot, fr = _extract_uv_sprite(b_pat, pages, "foot", 26)
        anchors = WORLD_SPECS["foot", 26]["anchors"]
        alpha = boot.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        for column in range(boot.width):
            x = fr["x"] - fr["w"] / 2 + (column + 0.5) * fr["w"] / boot.width
            bounds = alpha.crop((column, 0, column + 1, boot.height)).getbbox()
            pad = -4 <= x <= 0 or 8 <= x <= 17
            if not bounds:
                if pad:
                    raise ValueError("Gap in side boot contact surface")
                continue
            y = fr["y"] - fr["h"] / 2 + bounds[3] * fr["h"] / boot.height
            height = y - x * anchors["sole_slope"] - anchors["sole_y"]
            texel = fr["h"] / boot.height
            if height > texel or (pad and height < -texel):
                raise ValueError(f"Misplaced side boot contact at x={x}")

    try:
        build_check = ra.verify_build_archive(patched_zip)
    except ValueError as err:
        if "is not in the subpath of" in str(err):
            with zipfile.ZipFile(patched_zip) as z:
                assert z.testzip() is None
                b = parse_build_bin(z.read("build.bin"))
                assert len(b["atlases"]) <= ra.MAX_SHADER_ATLASES
                for a in b["atlases"]:
                    ra.verify_ktex_header(z.read(a), f"{patched_zip.name}:{a}")
                build_check = {
                    "archive": str(patched_zip),
                    "build": b["name"],
                    "atlases": b["atlases"],
                    "symbols": len(b["symbols"]),
                    "frames": sum(len(s["frames"]) for s in b["symbols"]),
                }
        else:
            raise

    return {
        "verified": True,
        "atlas0_byte_identical": True,
        "page1_untouched_blocks_bit_exact": True,
        "unrelated_frames_verbatim": True,
        "native_fallbacks": sum(map(len, _FALLBACKS.values())),
        "build_check": build_check,
    }


def _extract_uv_sprite(build: dict, atlases: list[Image.Image], sym_name: str, fid: int) -> tuple[Image.Image, dict]:
    sym = next(s for s in build["symbols"] if s["name"] == sym_name)
    fr = next(f for f in sym["frames"] if f["frame"] == fid)
    verts = build["vertices"][fr["vertex_start"] : fr["vertex_start"] + fr["vertex_count"]]
    page = round(verts[0][5])
    atlas = atlases[page]
    aw, ah = atlas.size
    us = [v[3] * aw for v in verts]
    vs = [(1.0 - v[4]) * ah for v in verts]
    box = (round(min(us)), round(min(vs)), round(max(us)), round(max(vs)))
    sprite = atlas.crop(box)
    # A rotated native alias is not an axis-aligned atlas crop. Invert the
    # first triangle's map so offline previews retain its actual orientation.
    if fid in _FALLBACKS.get(sym_name, {}) and verts[0][1] != verts[1][1]:
        x, y = verts[0][:2]
        dx1, dy1 = verts[1][0] - x, verts[1][1] - y
        dx2, dy2 = verts[2][0] - x, verts[2][1] - y
        det = dx1*dy2 - dy1*dx2
        width, height = round(2*fr["w"]), round(2*fr["h"])
        left = fr["x"] - fr["w"]/2 - x
        top = fr["y"] - fr["h"]/2 - y

        def axis(coords, offset):
            d1, d2 = coords[1] - coords[0], coords[2] - coords[0]
            a = (d1*dy2 - d2*dy1) / det
            b = (d2*dx1 - d1*dx2) / det
            return a*fr["w"]/width, b*fr["h"]/height, a*left + b*top + coords[0] - offset

        affine = axis(us, box[0]) + axis(vs, box[1])
        sprite = sprite.transform((width, height), Image.Transform.AFFINE, affine, Image.Resampling.BICUBIC)
    return sprite, fr


def _composite_part(
    canvas: Image.Image,
    im: Image.Image,
    fr: dict,
    origin: tuple[float, float],
    scale: float,
    tx: float,
    ty: float,
    sx: float = 1.0,
    sy: float = 1.0,
) -> None:
    w_px = max(1, round(fr["w"] * abs(sx) * scale))
    h_px = max(1, round(fr["h"] * abs(sy) * scale))
    part = im.resize((w_px, h_px), Image.Resampling.LANCZOS)
    if sx < 0:
        part = part.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    left_local = fr["x"] - fr["w"] / 2.0
    top_local = fr["y"] - fr["h"] / 2.0
    if sx < 0:
        px = round(origin[0] + (tx + sx * (left_local + fr["w"])) * scale)
    else:
        px = round(origin[0] + (tx + sx * left_local) * scale)
    py = round(origin[1] + (ty + sy * top_local) * scale)
    canvas.alpha_composite(part, (px, py))


def render_comparison_sheet(patched_zip: Path, out_png: Path) -> None:
    """Render 4x side-by-side style-parity sheet + 1x gameplay check + mock-assembled skirt stride check."""
    with zipfile.ZipFile(patched_zip) as z:
        build = parse_build_bin(z.read("build.bin"))
        atlases = [ktex.decode_mip(z.read(a), 0, unpremultiply=True) for a in build["atlases"]]

    orig_specs = [("leg", 0), ("leg", 4), ("leg", 6), ("foot", 0), ("foot", 5)]
    new_specs = [("leg", 20), ("leg", 21), ("leg", 22), ("foot", 20), ("foot", 21)]

    col_w = 270
    cols = 5
    sheet_w = cols * col_w
    sheet_h = 1100
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (226, 230, 236, 255))
    draw = ImageDraw.Draw(sheet)

    draw.text(
        (12, 10),
        "Wili Front-Run Sprites Style-Parity & Mock Stride Sheet (decoded from BC3 KTEX in wili_proto.zip)",
        fill=(18, 22, 32, 255),
    )

    def draw_tile(col: int, top_y: int, cell_h: int, sym_name: str, fid: int, is_new: bool):
        cx = col * col_w
        cy = top_y
        draw.rectangle([cx, cy, cx + col_w - 1, cy + cell_h - 1], outline=(170, 176, 188, 255), width=1)
        im, fr = _extract_uv_sprite(build, atlases, sym_name, fid)
        sc = 4.0
        dw = round(fr["w"] * sc)
        dh = round(fr["h"] * sc)
        disp = im.resize((dw, dh), Image.Resampling.NEAREST)
        ox = cx + (col_w - dw) // 2
        oy = cy + 36 + (cell_h - 46 - dh) // 2
        sheet.alpha_composite(disp, (ox, oy))

        px0 = ox + (fr["w"] / 2.0 - fr["x"]) * sc
        py0 = oy + (fr["h"] / 2.0 - fr["y"]) * sc
        draw.line([(px0 - 10, py0), (px0 + 10, py0)], fill=(230, 45, 45, 255), width=2)
        draw.line([(px0, py0 - 10), (px0, py0 + 10)], fill=(230, 45, 45, 255), width=2)

        if is_new:
            draw.line([(px0, oy), (px0, oy + dh)], fill=(80, 140, 230, 120), width=1)
            anc = WORLD_SPECS[(sym_name, fid)]["anchors"]
            for k, v in anc.items():
                if k in ("knee_center", "ankle_center", "cuff_center"):
                    ly = py0 + v[1] * sc
                    col_t = (30, 160, 80, 255) if "knee" in k else (210, 110, 20, 255)
                    draw.line([(px0 - 22, ly), (px0 + 22, ly)], fill=col_t, width=1)
                elif k in ("sole_bottom_y", "toe_tip_y"):
                    ly = py0 + v * sc
                    draw.line([(px0 - 32, ly), (px0 + 32, ly)], fill=(220, 50, 50, 255), width=2)

        tag = "NEW" if is_new else "NATIVE"
        draw.text((cx + 8, cy + 6), f"[{tag}] {sym_name}:{fid} ({im.width}x{im.height}px)", fill=(20, 24, 34, 255))
        draw.text(
            (cx + 8, cy + 20),
            f"w={fr['w']:.0f} h={fr['h']:.0f} piv=({fr['x']:.1f},{fr['y']:.1f})",
            fill=(65, 72, 88, 255),
        )

    for i, (sn, fid) in enumerate(orig_specs):
        draw_tile(i, 36, 305, sn, fid, is_new=False)
    for i, (sn, fid) in enumerate(new_specs):
        draw_tile(i, 346, 315, sn, fid, is_new=True)

    # Row 3: Mock-Assembled Front Stride Poses WITH torso:0 skirt!
    row3_y = 670
    row3_h = sheet_h - row3_y - 10
    draw.text(
        (12, row3_y + 4),
        "Mock-Assembled Front Stride under actual torso:0 skirt (red line = +14.1 ground; last panel = 1.05x gameplay scale)",
        fill=(18, 22, 32, 255),
    )

    torso_im, torso_fr = _extract_uv_sprite(build, atlases, "torso", 0)
    parts = {}
    for sn, fid in [("leg", 0), ("leg", 20), ("leg", 21), ("leg", 22), ("foot", 0), ("foot", 20), ("foot", 21)]:
        parts[(sn, fid)] = _extract_uv_sprite(build, atlases, sn, fid)

    # Foot:20 sole_bottom_y = +15.0 -> grounded at +14.1 when foot.ty = -0.9 (sy=1.0) or -1.65 (sy=1.05)!
    # Leg:21 ankle_center = +39.5 -> at leg.ty = -41.5, sy = 1.02 -> ankle at -1.2 (plugs cleanly into foot cuff at -2.5)!
    # Leg:20 ankle_center = +36.5 -> at leg.ty = -43.5, sy = 0.96 -> knee crown at -21.0 (below skirt!), ankle at -8.5, foot:21 toe at +6.5!
    poses = [
        (
            "OLD leg:0 + foot:0 (flat stick)",
            -48.0,
            (0, 0, -7.2, -43.0, 1.05, 0.90, -7.2, -8.5, 0.85, 0.90),
            (0, 0, +7.2, -43.0, -0.90, 0.85, +7.2, -13.0, -0.80, 0.85),
        ),
        (
            "NEW High Knee-Drive (L=20+21, R=22+21)",
            -51.0,
            (20, 21, -6.2, -43.5, 1.12, 0.98, -6.2, -8.2, 1.10, 1.00),
            (22, 21, +6.2, -45.5, -0.90, 0.86, +6.2, -11.8, -0.88, 0.88),
        ),
        (
            "NEW Foot Strike (L=21+20, R=22+21)",
            -49.0,
            (21, 20, -6.2, -42.0, 1.08, 1.02, -6.2, -1.6, 1.06, 1.05),
            (22, 21, +6.2, -44.5, -0.90, 0.82, +6.2, -12.5, -0.86, 0.86),
        ),
        (
            "NEW Opposite Drive (R=20+21, L=22+20)",
            -50.5,
            (22, 20, -6.2, -43.5, 0.92, 1.00, -6.2, -1.2, 0.92, 1.02),
            (20, 21, +6.2, -43.5, -1.12, 0.98, +6.2, -8.2, -1.10, 1.00),
        ),
    ]

    def draw_pose(panel_img: Image.Image, origin: tuple[float, float], sc: float, pose: tuple):
        _, t_ty, l_spec, r_spec = pose
        d = ImageDraw.Draw(panel_img)
        gy = round(origin[1] + 14.1 * sc)
        d.line([(0, gy), (panel_img.width, gy)], fill=(215, 90, 90, 255), width=1)
        ordered = [r_spec, l_spec] if r_spec[0] == 22 or l_spec[0] == 20 else [l_spec, r_spec]
        for lfid, ffid, hx, hy, lsx, lsy, fx, fy, fsx, fsy in ordered:
            lim, lfr = parts[("leg", lfid)]
            fim, ffr = parts[("foot", ffid)]
            _composite_part(panel_img, lim, lfr, origin, sc, hx, hy, lsx, lsy)
            _composite_part(panel_img, fim, ffr, origin, sc, fx, fy, fsx, fsy)
        _composite_part(panel_img, torso_im, torso_fr, origin, sc, 0.8, t_ty, 1.10, 1.02)

    for idx, pose in enumerate(poses):
        pw, ph = col_w, row3_h - 24
        panel = Image.new("RGBA", (pw, ph), (226, 230, 236, 255))
        draw_pose(panel, (pw / 2.0, ph - 48.0), 2.55, pose)
        pd = ImageDraw.Draw(panel)
        pd.rectangle([0, 0, pw - 1, ph - 1], outline=(170, 176, 188, 255), width=1)
        pd.text((6, 6), pose[0], fill=(20, 24, 34, 255))
        sheet.paste(panel, (idx * col_w, row3_y + 24))

    pw, ph = col_w, row3_h - 24
    gpanel = Image.new("RGBA", (pw, ph), (226, 230, 236, 255))
    gd = ImageDraw.Draw(gpanel)
    gd.rectangle([0, 0, pw - 1, ph - 1], outline=(170, 176, 188, 255), width=1)
    gd.text((6, 6), "1.05x GAMEPLAY SCALE", fill=(20, 24, 34, 255))
    sub_w, sub_h = pw // 2, (ph - 24) // 2
    short_labels = ["OLD", "Drive L", "Strike L", "Drive R"]
    for idx, pose in enumerate(poses):
        sx0 = (idx % 2) * sub_w
        sy0 = 24 + (idx // 2) * sub_h
        sub = Image.new("RGBA", (sub_w, sub_h), (226, 230, 236, 255))
        draw_pose(sub, (sub_w / 2.0, sub_h - 26.0), 1.05, pose)
        sd = ImageDraw.Draw(sub)
        sd.rectangle([0, 0, sub_w - 1, sub_h - 1], outline=(195, 200, 210, 255), width=1)
        sd.text((4, 4), short_labels[idx], fill=(30, 35, 48, 255))
        gpanel.paste(sub, (sx0, sy0))
    sheet.paste(gpanel, (4 * col_w, row3_y + 24))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(out_png)


def update_manifest_wili_entry(wili_zip: Path, total_frames: int) -> None:
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    sha = hashlib.sha256(wili_zip.read_bytes()).hexdigest()
    updated = False
    for rec in manifest.get("animation_builds", []):
        if rec.get("archive") == "anim/wili.zip":
            rec["frames"] = total_frames
            rec["runtime_sha256"] = sha
            updated = True
            break
    if not updated:
        raise ValueError("anim/wili.zip entry not found in art/source/manifest.json")
    MANIFEST_JSON.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=WILI_ZIP, help="Source wili.zip build archive")
    parser.add_argument("--out", type=Path, default=None, help="Output patched wili.zip path")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Write patched archive to anim/wili.zip and art/source/anim/wili/wili_drape.zip",
    )
    parser.add_argument(
        "--update-manifest",
        action="store_true",
        help="Update anim/wili.zip frames & runtime_sha256 in art/source/manifest.json (with --in-place)",
    )
    parser.add_argument("--render-sheet", type=Path, default=None, help="Save 4x style-parity + mock stride sheet PNG")
    parser.add_argument("--verify", action="store_true", help="Run full KTEX/BILD/byte-identity verification")
    args = parser.parse_args()

    if not args.in_place and args.out is None:
        parser.error("Specify --out <path> or --in-place")
    if args.update_manifest and not args.in_place:
        parser.error("--update-manifest requires --in-place")

    sprites = generate_all_sprites()
    target_zip = WILI_ZIP if args.in_place else args.out
    source_bytes = args.source.read_bytes()
    if args.in_place:
        tmp_src = WILI_ZIP.with_suffix(".src_snap.tmp")
        tmp_src.write_bytes(source_bytes)
        try:
            res = patch_wili_archive(tmp_src, WILI_ZIP, sprites)
            WILI_DRAPE_ZIP.write_bytes(WILI_ZIP.read_bytes())
            if args.update_manifest:
                update_manifest_wili_entry(WILI_ZIP, res["total_frames"])
            ver = verify_archive(tmp_src, WILI_ZIP) if args.verify else None
        finally:
            tmp_src.unlink(missing_ok=True)
    else:
        res = patch_wili_archive(args.source, target_zip, sprites)
        ver = verify_archive(args.source, target_zip) if args.verify else None

    if args.render_sheet is not None:
        render_comparison_sheet(target_zip, args.render_sheet)

    report = {
        "out_zip": res["out_zip"],
        "sha256": res["sha256"],
        "total_frames": res["total_frames"],
        "total_vertices": res["total_vertices"],
        "atlases": res["atlases"],
        "atlas0_sha256": res["atlas0_sha256"],
        "sprites": {
            f"{sn}:{fid}": {
                "name": WORLD_SPECS[(sn, fid)]["name"],
                "world_wh": [WORLD_SPECS[(sn, fid)]["w"], WORLD_SPECS[(sn, fid)]["h"]],
                "pivot_xy": [WORLD_SPECS[(sn, fid)]["x"], WORLD_SPECS[(sn, fid)]["y"]],
                "atlas_xy": list(WORLD_SPECS[(sn, fid)]["atlas_xy"]),
                "atlas_wh": list(sprites[(sn, fid)].size),
                "anchors": WORLD_SPECS[(sn, fid)]["anchors"],
            }
            for sn, fid in sorted(SPRITE_SPECS.keys())
        },
        "verified": ver,
        "render_sheet": str(args.render_sheet) if args.render_sheet else None,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
