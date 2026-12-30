"""Generate and pack Wili's dedicated front-run leg & foot sprites into anim/wili.zip.

Adds 5 custom front-perspective sprites matching INN's Don't Starve Together ink-and-wash
art style and exact Wili costume palette (matte dark charcoal cloth/leather, midnight-navy
knee-guard panel & boot instep straps, steel-charcoal toe-cap highlight, crisp black DST ink):

  - leg:20  Front High Knee-Drive
            Sleek foreshortened upper thigh angling toward the camera + prominent
            sculpted raised front knee-cap (bright moonlit navy-slate crown + bold
            curved black under-knee crease & deep cast shadow) stepping sharply in
            to a shorter, narrower, darker receding shin tucked behind/below the knee.
            100% centered on x=0 (ZERO bowleg curve).
  - leg:21  Front Mid-Stride / Grounded Leg
            Sleek straight assassin leg matching leg:0's slender proportions with
            crisp anatomical articulation: dark charcoal thigh -> angular midnight-navy
            knee shield + dark curved knee crease -> Wili's signature flared upper-shin
            wrap cuff -> slender tapered lower shin. 100% centered on x=0.
  - leg:22  Front Trailing / Receding Push-Off Leg
            Sleeker (~86% width), deeper shadow-shaded receding leg sharing leg:21's
            registration so front-vs-back leg depth pops immediately at 1x zoom.
  - foot:20 True Front-Facing Straight-Ahead Planted Assassin Boot
            Sleek, symmetric straight-forward ninja boot pointing dead straight at the
            camera (matching foot-v1.png proportions & palette): compact dark ankle cuff,
            sleek curved midnight-navy instep strap, faceted steel-charcoal front toe-cap
            with crisp center highlight & subtle navy rim, flat solid grounded sole at
            y=+15.0. ZERO sideways toe, ZERO duck-foot twist, ZERO bowleg inward curl.
  - foot:21 Front Lifted / Driving Boot
            Sleek symmetric straight-forward mid-air boot pitched gently toe-down:
            narrower tapered vamp, steeper downward-V navy instep strap, and subtle dark
            rounded underside-sole tip at y=+15.5 (clearly airborne vs foot:20's flat sole).

Packing & Binary Guarantees:
  - Pure Python 3.12 + Pillow (no numpy).
  - Supersampled 4x (8 px/world-unit) -> Lanczos downsampled to exact 2x DST density
    (2 texels per world unit, 4px-aligned BC3 rects).
  - Packed ONLY into unused empty tiles of `atlas-head-tips.tex` (page 1, 2048x512).
  - `atlas-0.tex` is copied 100% BYTE-FOR-BYTE UNTOUCHED.
  - All existing frame IDs (`leg:0..10`, `foot:0..7`, `headbase:0..3`, `hand:0..25`,
    `torso:0..93`, etc.) and their vertices are preserved verbatim.
  - Untouched 4x4 BC3 blocks of `atlas-head-tips.tex` mip 0 are spliced byte-identically
    from the source atlas (zero generational BC3 loss on `headbase:0..3` & `hand:13,25`),
    while mips 1..11 are cleanly regenerated via `art/tools/encode_ktex.py`.
  - Idempotent: re-running against an already-patched archive replaces `leg:20..22` and
    `foot:20..21` cleanly without duplicating frames or growing vertices.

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
# atlas-head-tips.tex with >=24px clearance from headbase:0..3 and hand:13,25),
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
            "sole_flat_span_x": (-4.8, 4.8),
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

CUSTOM_FRAME_IDS: dict[str, tuple[int, ...]] = {
    "leg": (20, 21, 22),
    "foot": (20, 21),
}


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


# ---------------------------------------------------------------------------
# Individual Sprite Painters (5 Front-Run Sprites — Sleek INN Proportions!)
# ---------------------------------------------------------------------------

def render_leg_20() -> Image.Image:
    """leg:20 — Front High Knee-Drive (INN-style faceted cloth fold & matte charcoal parity).

    Sleek assassin silhouette matching orig leg:0's slender proportions (~11.5px thigh,
    ~13.5-14px raised knee, ~9.5px tucked shin) with crisp faceted DST cloth planes:
      - Matte dark-charcoal upper thigh (RGB ~32..46) with angled cloth crease
      - Prominent angular/faceted raised front midnight-navy knee-fold (peak ~RGB(80,96,138))
      - Bold dark curved under-knee crease (y=+28.4) + deep under-knee cast shadow
      - Sharp silhouette step-in to a narrower, darker receding tucked shin (y=+28..+39.5)
    100% centered on x=0 (ZERO bowleg curve); pivots & anchors unchanged.
    """
    spec = SPRITE_SPECS[("leg", 20)]
    c = SpriteCanvas(spec, grain_seed=201)

    # 1. Slender receding tucked LOWER SHIN (~9.5px total width w/ 2.05wu ink -> inner ±2.7!)
    shin_pts = [
        (-2.5, 26.8),
        (2.5, 26.8),
        (2.9, 30.6),   # compact foreshortened upper-shin puttee tucked under knee
        (2.5, 33.4),
        (2.1, 36.6),
        (1.5, 38.2),
        (0.0, 38.5),
        (-1.5, 38.2),
        (-2.1, 36.6),
        (-2.5, 33.4),
        (-2.9, 30.6),
    ]
    shin_mask = c.faceted_mask(shin_pts, iters=1)

    # 2. Sleek matte upper thigh (~11.5px w/ ink -> inner ±3.6) expanding cleanly to
    #    angular-faceted raised front knee (~13.5-14px w/ ink -> inner ±4.7)!
    thigh_knee_pts = [
        (-3.2, -5.0),
        (-1.2, -6.2),
        (1.2, -6.2),
        (3.2, -5.0),
        (3.6, 3.5),
        (4.1, 13.5),
        (4.8, 19.6),   # crisp angular raised knee fold jutting forward toward camera!
        (4.6, 24.8),
        (2.7, 27.6),
        (0.0, 28.4),   # crisp bottom ridge of bent knee overlapping dark tucked shin
        (-2.7, 27.6),
        (-4.6, 24.8),
        (-4.8, 19.6),
        (-4.1, 13.5),
        (-3.6, 3.5),
    ]
    thigh_mask = c.faceted_mask(thigh_knee_pts, iters=1)

    sil_mask = ImageChops.lighter(shin_mask, thigh_mask)

    # --- Paint Receding Tucked Lower Shin (deep recessed shadow behind raised knee) ---
    shin_cuff = ImageChops.darker(
        c.faceted_mask([(-3.2, 28.2), (3.2, 28.2), (3.0, 33.0), (0.0, 33.8), (-3.0, 33.0)], iters=1),
        shin_mask,
    )
    shin_cast_shadow = c.poly_mask([(-5.0, 25.5), (5.0, 25.5), (4.5, 32.4), (-4.5, 32.4)])
    shin_tip_plane = c.faceted_mask([(-1.2, 34.4), (1.2, 34.4), (1.0, 38.0), (-1.0, 38.0)], iters=1)

    c.fill_region(
        shin_mask,
        base_rgb=(21, 22, 26),
        overlays=[
            (shin_cuff, (30, 31, 36), 0.35, 0.78),
            (shin_tip_plane, (34, 36, 42), 0.45, 0.50),
            (shin_cast_shadow, (8, 9, 13), 0.9, 0.94),
        ],
        grain_amp=0.06,
    )
    c.draw_ink_curve(
        [(-2.7, 32.8), (0.0, 33.7), (2.7, 32.8)],
        0.85, 1.15, 0.85, color=INK, clip_mask=shin_mask,
    )

    # --- Paint Matte Dark-Charcoal Upper Thigh (matching orig leg:0 RGB ~32..46!) ---
    # Angular planar cloth highlight (NO bright smooth cylinder!) so bright raised knee POPS!
    thigh_plane_hi = c.faceted_mask([
        (-1.8, -4.5), (1.8, -4.5), (2.3, 12.8), (0.0, 15.6), (-2.3, 12.8)
    ], iters=1)
    thigh_sh_l = c.poly_mask([(-6.0, -7.0), (-2.0, -7.0), (-2.6, 29.0), (-6.0, 29.0)])
    thigh_sh_r = c.poly_mask([(2.0, -7.0), (6.0, -7.0), (6.0, 29.0), (2.6, 29.0)])

    c.fill_region(
        thigh_mask,
        base_rgb=(35, 36, 40),
        overlays=[
            (thigh_plane_hi, (46, 47, 52), 0.75, 0.82),
            (thigh_sh_l, (24, 25, 29), 0.85, 0.80),
            (thigh_sh_r, (24, 25, 29), 0.85, 0.80),
        ],
        grain_amp=0.08,
    )

    # Crisp diagonal matte-charcoal trouser hem fold framing top of raised knee (orig leg:0 motif)
    hem_band = ImageChops.darker(
        c.faceted_mask([
            (-4.6, 12.2), (-1.2, 15.4), (1.2, 15.4), (4.6, 12.2),
            (5.0, 16.4), (1.8, 18.4), (-1.8, 18.4), (-5.0, 16.4),
        ], iters=1),
        thigh_mask,
    )
    hem_edge_hi = c.faceted_mask([
        (-3.2, 15.4), (0.0, 16.6), (3.2, 15.4), (2.6, 17.6), (0.0, 18.2), (-2.6, 17.6)
    ], iters=1)
    c.fill_region(
        hem_band,
        base_rgb=(30, 31, 36),
        overlays=[(hem_edge_hi, (50, 52, 58), 0.4, 0.72)],
        grain_amp=0.07,
    )

    # --- HERO LANDMARK: Crisp Angular/Faceted Raised Front Navy Knee-Fold (ZERO round orb!) ---
    # 3 distinct DST planar facets: bright top-front chevron ridge -> mid navy sides -> deep under-fold!
    knee_pts = [
        (-3.6, 19.2),
        (-1.5, 17.3),
        (1.5, 17.3),
        (3.6, 19.2),
        (4.2, 23.4),
        (2.6, 27.1),
        (0.0, 28.0),
        (-2.6, 27.1),
        (-4.2, 23.4),
    ]
    knee_mask = ImageChops.darker(c.faceted_mask(knee_pts, iters=1), thigh_mask)

    # Facet 1: crisp angled top-front lit cloth plane catching moonlit highlight (peak ~RGB(80,96,138))
    knee_top_facet = c.faceted_mask([
        (-3.0, 19.6),
        (-1.3, 18.0),
        (1.3, 18.0),
        (3.0, 19.6),
        (3.3, 23.0),
        (1.6, 24.4),
        (0.0, 24.7),
        (-1.6, 24.4),
        (-3.3, 23.0),
    ], iters=1)
    # Facet 2: sharp linear bent-knee crease catch-light across the forward cloth fold (not a circle!)
    knee_ridge_facet = c.faceted_mask([
        (-2.4, 21.0),
        (0.0, 20.2),
        (2.4, 21.0),
        (2.0, 23.3),
        (0.0, 23.8),
        (-2.0, 23.3),
    ], iters=1)
    # Facet 3: crisp angular underside shadow plane turning under the knee crease
    knee_under_facet = c.faceted_mask([
        (-4.4, 24.6), (0.0, 25.4), (4.4, 24.6), (4.4, 28.8), (-4.4, 28.8)
    ], iters=1)

    c.fill_region(
        knee_mask,
        base_rgb=(45, 57, 88),
        overlays=[
            (knee_top_facet, (67, 83, 122), 0.45, 0.90),
            (knee_ridge_facet, (82, 98, 140), 0.35, 0.88),
            (knee_under_facet, (22, 29, 47), 0.45, 0.90),
        ],
        grain_amp=0.08,
    )

    # Crisp internal DST ink lines (faceted angular cloth folds!)
    c.draw_ink_curve(
        [(-4.3, 12.2), (-1.8, 15.1), (0.0, 15.6), (1.8, 15.1), (4.3, 12.2)],
        0.85, 1.15, 0.85, color=INK, clip_mask=thigh_mask, smooth=False,
    )
    c.draw_ink_curve(
        [(-3.7, 19.1), (-1.5, 17.3), (1.5, 17.3), (3.7, 19.1)],
        0.95, 1.25, 0.95, color=INK, clip_mask=thigh_mask, smooth=False,
    )
    c.draw_ink_curve(
        [(-3.7, 19.1), (-4.2, 23.4), (-2.7, 27.1)],
        0.85, 1.1, 0.95, color=INK, clip_mask=thigh_mask, smooth=False,
    )
    c.draw_ink_curve(
        [(3.7, 19.1), (4.2, 23.4), (2.7, 27.1)],
        0.85, 1.1, 0.95, color=INK, clip_mask=thigh_mask, smooth=False,
    )

    # BOLD CURVED BLACK UNDER-KNEE CREASE ARC separating bright raised knee from darker tucked shin!
    c.draw_ink_curve(
        [(-4.8, 24.8), (-2.8, 27.6), (0.0, 28.5), (2.8, 27.6), (4.8, 24.8)],
        1.55, 2.25, 1.55, color=INK, clip_mask=sil_mask,
    )

    # Thicker authentic DST hand-inked outer silhouette contour (matches orig leg:0 ink weight!)
    c.draw_outer_contour(sil_mask, thickness_wu=2.05, bottom_boost_wu=0.22, color=INK)
    return c.downsample()


def _render_straight_front_leg(spec: dict, receding: bool = False, grain_seed: int = 211) -> Image.Image:
    """Sleek straight front leg matching orig leg:0's matte charcoal & slender ninja silhouette.

    - leg:21 (receding=False): Mid-stride / grounded leg (thigh ~11.2px, sleek puttee wrap
      ~12.2px, tapered ankle ~9.2px, fill_pct ~43%, matte charcoal + faceted navy knee).
    - leg:22 (receding=True):  Trailing push-off leg with aligned contour (~94% width, maxW
      ~11.5-12px so leg:21 <-> leg:22 swaps never pop in width) & deeper atmospheric shadow.
    """
    c = SpriteCanvas(spec, grain_seed=grain_seed)
    ws = 0.94 if receding else 1.00  # aligned width so leg:21 <-> leg:22 never pops!

    def spts(raw: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(x * ws, y) for x, y in raw]

    # Slender DST silhouette: ~11.2px thigh -> ~11.2px knee -> sleek ~12.2px puttee fold -> ~9.2px ankle!
    leg_pts = spts([
        (-3.2, -5.0),
        (-1.2, -6.2),
        (1.2, -6.2),
        (3.2, -5.0),
        (3.6, 3.5),
        (3.6, 13.5),
        (3.6, 20.5),   # slender articulated knee
        (3.2, 25.2),   # crisp below-knee crease pinch
        (4.1, 27.4),   # sleek wrapped puttee upper fold (maxW ~12.2px w/ ink, NO chunky block!)
        (3.8, 31.8),   # tapered puttee lower rim
        (2.8, 33.4),   # clean step-in to sleek lower shin
        (2.5, 38.6),
        (1.9, 41.2),
        (0.0, 41.6),   # ankle bottom (outer ink hits y=+43.5)
        (-1.9, 41.2),
        (-2.5, 38.6),
        (-2.8, 33.4),
        (-3.8, 31.8),
        (-4.1, 27.4),
        (-3.2, 25.2),
        (-3.6, 20.5),
        (-3.6, 13.5),
        (-3.6, 3.5),
    ])
    sil_mask = c.faceted_mask(leg_pts, iters=1)

    if receding:
        base_thigh = (24, 25, 29)
        hi_thigh = (34, 35, 40)
        sh_edge = (14, 15, 19)
        cuff_base = (27, 28, 33)
        cuff_hi = (38, 39, 45)
        shin_base = (19, 20, 24)
        shin_hi = (28, 29, 35)
        navy_b = (26, 34, 53)
        navy_l = (38, 49, 75)
        navy_s = (15, 21, 35)
    else:
        # Matte charcoal matching orig leg:0 (avg_fill_RGB ~(42,42,45), p90_lum ~51-55)
        base_thigh = (36, 37, 41)
        hi_thigh = (48, 49, 54)
        sh_edge = (24, 25, 29)
        cuff_base = (42, 43, 48)
        cuff_hi = (58, 59, 65)
        shin_base = (31, 32, 36)
        shin_hi = (45, 46, 52)
        navy_b = (44, 56, 86)
        navy_l = (66, 81, 118)
        navy_s = (22, 29, 47)

    # --- 1. Matte Charcoal Thigh & Tapered Lower Shin ---
    thigh_plane = c.faceted_mask(spts([
        (-1.7, -4.5), (1.7, -4.5), (2.0, 14.5), (0.0, 16.5), (-2.0, 14.5)
    ]), iters=1)
    edge_l = c.poly_mask(spts([(-6.0, -8.0), (-1.9, -8.0), (-1.8, 44.0), (-6.0, 44.0)]))
    edge_r = c.poly_mask(spts([(1.9, -8.0), (6.0, -8.0), (6.0, 44.0), (1.8, 44.0)]))
    lower_shin_area = ImageChops.darker(
        c.poly_mask(spts([(-6.0, 32.4), (6.0, 32.4), (6.0, 44.0), (-6.0, 44.0)])),
        sil_mask,
    )
    shin_plane_hi = c.faceted_mask(spts([
        (-1.1, 34.4), (1.1, 34.4), (0.9, 40.5), (-0.9, 40.5)
    ]), iters=1)

    c.fill_region(
        sil_mask,
        base_rgb=base_thigh,
        overlays=[
            (thigh_plane, hi_thigh, 0.7, 0.84),
            (edge_l, sh_edge, 0.8, 0.80),
            (edge_r, sh_edge, 0.8, 0.80),
        ],
        grain_amp=0.08 if not receding else 0.06,
    )
    c.fill_region(
        lower_shin_area,
        base_rgb=shin_base,
        overlays=[
            (shin_plane_hi, shin_hi, 0.5, 0.72),
            (c.poly_mask(spts([(-5.0, 32.0), (5.0, 32.0), (5.0, 34.8), (-5.0, 34.8)])), INK, 0.6, 0.62),
        ],
        grain_amp=0.07,
    )

    # --- 2. Crisp Angular/Faceted Midnight-Navy Knee Panel (y=+17.6..+25.8) ---
    knee_pts = spts([
        (-2.8, 19.2),
        (-1.0, 17.5),
        (1.0, 17.5),
        (2.8, 19.2),
        (3.1, 22.8),
        (1.9, 25.4),
        (0.0, 25.9),
        (-1.9, 25.4),
        (-3.1, 22.8),
    ])
    knee_mask = ImageChops.darker(c.faceted_mask(knee_pts, iters=1), sil_mask)
    knee_top_facet = c.faceted_mask(spts([
        (-2.2, 19.6), (-0.8, 18.2), (0.8, 18.2), (2.2, 19.6),
        (2.3, 22.5), (0.0, 23.4), (-2.3, 22.5),
    ]), iters=1)
    knee_sh = c.poly_mask(spts([(-4.5, 23.6), (4.5, 23.6), (4.5, 27.0), (-4.5, 27.0)]))
    c.fill_region(
        knee_mask,
        base_rgb=navy_b,
        overlays=[
            (knee_top_facet, navy_l, 0.4, 0.90),
            (knee_sh, navy_s, 0.45, 0.84),
        ],
        grain_amp=0.08,
    )

    # --- 3. Sleek Wrapped Puttee Shin Fold (y=+26.2..+32.6, maxW ~12.2px, tapered!) ---
    cuff_pts = spts([
        (-3.5, 26.2),
        (0.0, 27.0),
        (3.5, 26.2),
        (4.3, 27.6),
        (3.9, 32.0),
        (0.0, 32.9),
        (-3.9, 32.0),
        (-4.3, 27.6),
    ])
    cuff_mask = ImageChops.darker(c.faceted_mask(cuff_pts, iters=1), sil_mask)
    cuff_ridge_facet = c.faceted_mask(spts([
        (-3.1, 27.4), (0.0, 28.0), (3.1, 27.4), (2.9, 29.6), (0.0, 30.1), (-2.9, 29.6)
    ]), iters=1)
    cuff_bot_sh = c.poly_mask(spts([(-5.0, 30.6), (5.0, 30.6), (5.0, 33.8), (-5.0, 33.8)]))
    c.fill_region(
        cuff_mask,
        base_rgb=cuff_base,
        overlays=[
            (cuff_ridge_facet, cuff_hi, 0.45, 0.82),
            (cuff_bot_sh, CHAR_DEEP, 0.55, 0.78),
        ],
        grain_amp=0.08,
    )

    # --- 4. Crisp Internal DST Ink Seams ---
    c.draw_ink_curve(
        spts([(-3.7, 13.8), (-1.4, 16.7), (0.0, 17.3), (1.4, 16.7), (3.7, 13.8)]),
        0.8, 1.1, 0.8, color=INK, clip_mask=sil_mask, smooth=False,
    )
    c.draw_ink_curve(
        spts([(-2.8, 19.2), (-3.1, 22.8), (-2.0, 25.5)]),
        0.75, 0.95, 0.75, color=INK, clip_mask=sil_mask, smooth=False,
    )
    c.draw_ink_curve(
        spts([(2.8, 19.2), (3.1, 22.8), (2.0, 25.5)]),
        0.75, 0.95, 0.75, color=INK, clip_mask=sil_mask, smooth=False,
    )
    c.draw_ink_curve(
        spts([(-3.8, 25.5), (-1.6, 26.5), (0.0, 26.8), (1.6, 26.5), (3.8, 25.5)]),
        1.1, 1.65, 1.1, color=INK, clip_mask=sil_mask,
    )
    c.draw_ink_curve(
        spts([(-4.0, 31.8), (-1.6, 32.7), (0.0, 33.0), (1.6, 32.7), (4.0, 31.8)]),
        0.95, 1.35, 0.95, color=INK, clip_mask=sil_mask,
    )

    # Thicker authentic DST hand-inked outer silhouette contour (matches orig leg:0!)
    c.draw_outer_contour(sil_mask, thickness_wu=2.0, bottom_boost_wu=0.22, color=INK)
    return c.downsample()


def render_leg_21() -> Image.Image:
    """leg:21 — Front Mid-Stride / Grounded Leg."""
    return _render_straight_front_leg(SPRITE_SPECS[("leg", 21)], receding=False, grain_seed=211)


def render_leg_22() -> Image.Image:
    """leg:22 — Front Trailing / Receding Push-Off Leg."""
    return _render_straight_front_leg(SPRITE_SPECS[("leg", 22)], receding=True, grain_seed=222)


def render_foot_20() -> Image.Image:
    """foot:20 — True Front-Facing Straight-Ahead Planted Assassin Boot.

    Sleek, sharp, symmetric ninja tabi-boot pointing DEAD STRAIGHT AT THE CAMERA,
    matching foot:0's exact size (~14 wu wide x ~16.6 wu tall including ink) and
    predominantly matte-charcoal + slender dark-navy-strap palette:
      - Compact dark charcoal ankle collar (top ink at y=-1.6, centered at 0,0)
      - Sleek curved dark-navy instep wrap strap (y=+3.5..+6.8)
      - Faceted steel-charcoal armored front toe-cap with crisp center ridge highlight
      - Subtle dark-navy U-trim hugging the lower vamp rim
      - Solid, flat, grounded black DST sole cleanly level at y=+15.0!
    """
    spec = SPRITE_SPECS[("foot", 20)]
    c = SpriteCanvas(spec, grain_seed=301)

    # Sleek, agile assassin boot silhouette (inner bottom at y=+13.1 -> outer ink lands squarely at y=+15.0!)
    boot_pts = [
        (-3.2, 0.0),    # compact ankle cuff top-left (ink at y=-1.6)
        (0.0, -0.2),    # ankle cuff top-center
        (3.2, 0.0),     # ankle cuff top-right
        (3.6, 3.4),     # ankle collar side
        (4.8, 7.0),     # instep flare
        (5.5, 10.4),    # sleek grounded toe-box max width (~14.2 wu w/ ink!)
        (4.7, 12.6),    # angular grounded sole corner
        (2.8, 13.1),    # flat grounded sole base right
        (0.0, 13.2),    # flat grounded sole center (outer ink hits y=+15.0!)
        (-2.8, 13.1),
        (-4.7, 12.6),
        (-5.5, 10.4),
        (-4.8, 7.0),
        (-3.6, 3.4),
    ]
    sil_mask = c.faceted_mask(boot_pts, iters=2)

    # --- 1. Base Matte Charcoal-Black Leather Body ---
    side_sh_l = c.poly_mask([(-8.0, -2.0), (-2.8, -2.0), (-3.4, 15.0), (-8.0, 15.0)])
    side_sh_r = c.poly_mask([(2.8, -2.0), (8.0, -2.0), (8.0, 15.0), (3.4, 15.0)])
    cuff_top_sh = c.poly_mask([(-5.0, -2.0), (5.0, -2.0), (5.0, 3.2), (-5.0, 3.2)])

    c.fill_region(
        sil_mask,
        base_rgb=CHAR_DARK,
        overlays=[
            (cuff_top_sh, (23, 24, 28), 0.8, 0.85),
            (side_sh_l, CHAR_DEEP, 1.0, 0.78),
            (side_sh_r, CHAR_DEEP, 1.0, 0.78),
        ],
        grain_amp=0.07,
    )

    # --- 2. Sleek Curved Midnight-Navy Instep Strap (narrow & refined like foot-v1.png!) ---
    strap_pts = [
        (-4.4, 3.2),
        (0.0, 4.4),
        (4.4, 3.2),
        (5.1, 5.9),
        (0.0, 7.2),
        (-5.1, 5.9),
    ]
    strap_mask = ImageChops.darker(c.faceted_mask(strap_pts, iters=1), sil_mask)
    strap_hi = c.ellipse_mask(0.0, 5.4, 2.3, 1.1)
    c.fill_region(
        strap_mask,
        base_rgb=(41, 53, 83),
        overlays=[
            (strap_hi, (59, 75, 112), 0.8, 0.88),
            (side_sh_l, NAVY_DEEP, 1.0, 0.82),
            (side_sh_r, NAVY_DEEP, 1.0, 0.82),
        ],
        grain_amp=0.07,
    )

    # --- 3. Subtle Dark-Navy Lower Toe Trim Hugging Sole Rim (matching foot-v1.png!) ---
    utrim_pts = [
        (-5.6, 9.2),
        (-4.4, 12.2),
        (0.0, 13.4),
        (4.4, 12.2),
        (5.6, 9.2),
        (6.0, 14.5),
        (-6.0, 14.5),
    ]
    utrim_mask = ImageChops.darker(c.faceted_mask(utrim_pts, iters=1), sil_mask)
    c.fill_region(
        utrim_mask,
        base_rgb=NAVY_DARK,
        overlays=[(c.ellipse_mask(0.0, 12.4, 2.8, 0.9), (48, 60, 91), 0.7, 0.80)],
        grain_amp=0.06,
    )

    # --- 4. Faceted Steel-Charcoal Straight-Ahead Armored Toe-Cap (y=+7.2..+12.4) ---
    toecap_pts = [
        (-4.0, 7.2),
        (0.0, 8.0),
        (4.0, 7.2),
        (4.6, 10.2),
        (3.0, 12.0),
        (0.0, 12.6),
        (-3.0, 12.0),
        (-4.6, 10.2),
    ]
    toecap_mask = ImageChops.darker(c.faceted_mask(toecap_pts, iters=1), sil_mask)
    toe_center_hi = c.ellipse_mask(0.0, 9.9, 2.2, 1.9)
    toe_ridge_hi = c.ellipse_mask(0.0, 9.6, 1.1, 1.3)
    c.fill_region(
        toecap_mask,
        base_rgb=(56, 59, 67),
        overlays=[
            (toe_center_hi, (78, 82, 91), 0.9, 0.92),
            (toe_ridge_hi, (94, 98, 108), 0.5, 0.80),
        ],
        grain_amp=0.08,
    )

    # --- 5. Crisp Internal DST Ink Lines ---
    c.draw_ink_curve(
        [(-3.3, 1.0), (0.0, 1.7), (3.3, 1.0)],
        0.75, 1.0, 0.75, color=INK, clip_mask=sil_mask, alpha=0.85,
    )
    c.draw_ink_curve(
        [(-4.4, 3.3), (0.0, 4.5), (4.4, 3.3)],
        0.95, 1.25, 0.95, color=INK, clip_mask=sil_mask,
    )
    c.draw_ink_curve(
        [(-5.0, 6.1), (0.0, 7.4), (5.0, 6.1)],
        1.0, 1.35, 1.0, color=INK, clip_mask=sil_mask,
    )
    c.draw_ink_curve(
        [(-4.5, 10.2), (-2.8, 11.9), (0.0, 12.6), (2.8, 11.9), (4.5, 10.2)],
        0.85, 1.15, 0.85, color=INK, clip_mask=sil_mask,
    )

    # Crisp DST outer silhouette contour (solid flat grounded sole at y=+15.0!)
    c.draw_outer_contour(sil_mask, thickness_wu=1.65, bottom_boost_wu=0.25, color=INK)

    # Keep flat ground-contact plane razor-clean at y=+15.0
    sole_trim = c.poly_mask([(-12.0, 15.1), (12.0, 15.1), (12.0, 22.0), (-12.0, 22.0)])
    inv_trim = ImageChops.invert(sole_trim.filter(ImageFilter.GaussianBlur(radius=1.0)))
    c.img.putalpha(ImageChops.darker(c.img.getchannel("A"), inv_trim))
    return c.downsample()


def render_foot_21() -> Image.Image:
    """foot:21 — Front Lifted / Driving Boot (Mid-Air Toe-Down Straight-Forward Assassin Boot).

    Sleek symmetric straight-forward airborne boot pitched nose-down toward the camera:
      - Compact dark ankle collar at top (y=-1.6..+2.8)
      - Steeper downward-V dark-navy instep strap
      - Sleek narrower pointed-front steel-charcoal toe-cap
      - Subtle dark rounded sole-underside tip at y=+15.5 (clearly LIFTED vs foot:20's flat sole!)
    """
    spec = SPRITE_SPECS[("foot", 21)]
    c = SpriteCanvas(spec, grain_seed=311)

    # Narrower, pointed-down symmetric airborne boot silhouette (inner tip at y=+13.6 -> ink at y=+15.5)
    boot_pts = [
        (-2.9, -0.1),   # compact cuff top-left
        (0.0, -0.3),
        (2.9, -0.1),
        (3.3, 3.1),
        (4.1, 6.4),     # sleeker mid-air instep
        (4.1, 9.2),     # tapered toe shoulders (~11.6 wu max width w/ ink!)
        (2.7, 12.0),    # crisp pointed-down airborne taper!
        (1.0, 13.4),
        (0.0, 13.7),    # pointed-rounded airborne toe tip (outer ink hits y=+15.5!)
        (-1.0, 13.4),
        (-2.7, 12.0),
        (-4.1, 9.2),
        (-4.1, 6.4),
        (-3.3, 3.1),
    ]
    sil_mask = c.faceted_mask(boot_pts, iters=2)

    # --- 1. Base Deeper Matte Charcoal Body ---
    side_sh_l = c.poly_mask([(-8.0, -2.0), (-2.2, -2.0), (-2.6, 16.0), (-8.0, 16.0)])
    side_sh_r = c.poly_mask([(2.2, -2.0), (8.0, -2.0), (8.0, 16.0), (2.6, 16.0)])
    cuff_top_sh = c.poly_mask([(-5.0, -2.0), (5.0, -2.0), (5.0, 2.8), (-5.0, 2.8)])

    c.fill_region(
        sil_mask,
        base_rgb=(27, 28, 33),
        overlays=[
            (cuff_top_sh, (19, 20, 24), 0.8, 0.85),
            (side_sh_l, CHAR_DEEP, 0.9, 0.82),
            (side_sh_r, CHAR_DEEP, 0.9, 0.82),
        ],
        grain_amp=0.07,
    )

    # --- 2. Steeper Downward-V Dark-Navy Instep Strap (reads pitched nose-down!) ---
    strap_pts = [
        (-3.9, 2.6),
        (0.0, 4.9),
        (3.9, 2.6),
        (4.3, 5.6),
        (0.0, 7.8),
        (-4.3, 5.6),
    ]
    strap_mask = ImageChops.darker(c.faceted_mask(strap_pts, iters=1), sil_mask)
    strap_hi = c.ellipse_mask(0.0, 5.8, 1.8, 1.1)
    c.fill_region(
        strap_mask,
        base_rgb=(36, 47, 74),
        overlays=[
            (strap_hi, (51, 65, 99), 0.7, 0.86),
            (side_sh_l, NAVY_DEEP, 0.9, 0.84),
            (side_sh_r, NAVY_DEEP, 0.9, 0.84),
        ],
        grain_amp=0.07,
    )

    # --- 3. Tapered Nose-Down Steel-Charcoal Toe-Cap ---
    toecap_pts = [
        (-3.2, 6.9),
        (0.0, 8.6),
        (3.2, 6.9),
        (3.4, 9.5),
        (1.8, 11.4),
        (0.0, 12.0),
        (-1.8, 11.4),
        (-3.4, 9.5),
    ]
    toecap_mask = ImageChops.darker(c.faceted_mask(toecap_pts, iters=1), sil_mask)
    toe_hi = c.ellipse_mask(0.0, 9.5, 1.4, 1.3)
    c.fill_region(
        toecap_mask,
        base_rgb=(46, 49, 56),
        overlays=[(toe_hi, (68, 72, 81), 0.7, 0.88)],
        grain_amp=0.07,
    )

    # --- 4. Dark Angled Sole-Underside Tip (clearly airborne / toe-down!) ---
    sole_under_pts = [
        (-4.0, 9.8),
        (-1.8, 11.6),
        (0.0, 12.1),
        (1.8, 11.6),
        (4.0, 9.8),
        (4.2, 15.0),
        (-4.2, 15.0),
    ]
    sole_under_mask = ImageChops.darker(c.faceted_mask(sole_under_pts, iters=1), sil_mask)
    c.fill_region(
        sole_under_mask,
        base_rgb=(17, 19, 24),
        overlays=[(c.ellipse_mask(0.0, 12.8, 1.6, 0.7), (30, 38, 56), 0.6, 0.50)],
        grain_amp=0.05,
    )

    # --- 5. Crisp Internal DST Ink Lines ---
    c.draw_ink_curve(
        [(-3.0, 0.8), (0.0, 1.6), (3.0, 0.8)],
        0.75, 1.0, 0.75, color=INK, clip_mask=sil_mask, alpha=0.85,
    )
    c.draw_ink_curve(
        [(-3.9, 2.8), (0.0, 5.0), (3.9, 2.8)],
        0.95, 1.25, 0.95, color=INK, clip_mask=sil_mask,
    )
    c.draw_ink_curve(
        [(-4.2, 5.8), (0.0, 8.0), (4.2, 5.8)],
        0.95, 1.3, 0.95, color=INK, clip_mask=sil_mask,
    )
    c.draw_ink_curve(
        [(-3.3, 10.0), (-1.6, 11.6), (0.0, 12.1), (1.6, 11.6), (3.3, 10.0)],
        0.9, 1.25, 0.9, color=INK, clip_mask=sil_mask,
    )

    c.draw_outer_contour(sil_mask, thickness_wu=1.65, bottom_boost_wu=0.22, color=INK)
    return c.downsample()


RENDERERS = {
    ("leg", 20): render_leg_20,
    ("leg", 21): render_leg_21,
    ("leg", 22): render_leg_22,
    ("foot", 20): render_foot_20,
    ("foot", 21): render_foot_21,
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
    """Patch `source_zip` -> `out_zip` with custom front-run leg & foot frames."""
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
            spec = SPRITE_SPECS[(sym_name, fid)]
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

        src_map = {s["name"]: {f["frame"]: f for f in s["frames"]} for s in b_src["symbols"]}
        pat_map = {s["name"]: {f["frame"]: f for f in s["frames"]} for s in b_pat["symbols"]}
        for sname, fdict in src_map.items():
            for fid, sfr in fdict.items():
                if sname in CUSTOM_FRAME_IDS and fid in CUSTOM_FRAME_IDS[sname]:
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
        "existing_frames_verbatim": True,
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
    return atlas.crop(box), fr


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
            anc = SPRITE_SPECS[(sym_name, fid)]["anchors"]
            for k, v in anc.items():
                if k in ("knee_center", "ankle_center", "cuff_center"):
                    ly = py0 + v[1] * sc
                    col_t = (30, 160, 80, 255) if "knee" in k else (210, 110, 20, 255)
                    draw.line([(px0 - 22, ly), (px0 + 22, ly)], fill=col_t, width=1)
                elif k in ("sole_bottom_y", "toe_tip_y"):
                    ly = py0 + v * sc
                    draw.line([(px0 - 32, ly), (px0 + 32, ly)], fill=(220, 50, 50, 255), width=2)

        tag = "NEW" if is_new else "ORIG"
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
                "name": SPRITE_SPECS[(sn, fid)]["name"],
                "world_wh": [SPRITE_SPECS[(sn, fid)]["w"], SPRITE_SPECS[(sn, fid)]["h"]],
                "pivot_xy": [SPRITE_SPECS[(sn, fid)]["x"], SPRITE_SPECS[(sn, fid)]["y"]],
                "atlas_xy": list(SPRITE_SPECS[(sn, fid)]["atlas_xy"]),
                "atlas_wh": list(sprites[(sn, fid)].size),
                "anchors": SPRITE_SPECS[(sn, fid)]["anchors"],
            }
            for sn, fid in sorted(SPRITE_SPECS.keys())
        },
        "verified": ver,
        "render_sheet": str(args.render_sheet) if args.render_sheet else None,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
