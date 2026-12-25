"""Render a 2.5D isometric city-map animation (MP4) driven by the deterministic simulation.

The real simulation is ONE straight 2-lane highway with same-direction traffic.
It runs through a decorative isometric city (block grid, parks with trees,
extruded buildings, a river band, side avenues). The city is context only: it
does not feed the simulation, no cars drive on the side avenues, and its layout
comes from a separate fixed RNG (``CITY_LAYOUT_SEED``).

Three side-by-side panels replay the same runs as ``topology_k_comparison.gif``:

    A: low density,  k=1, urban, IDM
    B: high density, k=1, urban, IDM
    C: high density, k=5, urban, IDM

seed=42, 600 steps. Every step's ``active_links`` is asserted against the saved
``metrics.csv`` (``output/low``, ``output/high``, ``output/k5/high``); a mismatch
raises. This is a visualization of an existing result, not a new result.

Projection: standard 2:1 isometric, pure 2D (Pillow), no perspective:

    sx = (x - y) * cos(30 deg)
    sy = (x + y) * sin(30 deg) - z

World axes: x = metres along the highway (x = simulation x_m; traffic moves
toward +x, i.e. down-right on screen), y = metres across it (+y toward the
viewer, i.e. down-left on screen), z = height. The highway therefore appears as
a diagonal strip at 30 degrees. Everything static is drawn back-to-front by
x + y (painter's order); cars and link arcs are drawn on top each frame.

Camera: a top-down 3/4 isometric view at constant zoom that pans along the
highway, showing a ~800 m window. Only links whose two cars are both inside the
window are drawn, and links longer than 500 m are faded, so the arcs stay
readable. The HUD counts (active_links, degree) are network-wide, from the
simulation step, and match metrics.csv.

Link colours (same classification as ``scripts/render_3d_demo.py``):
    blue   - link up with viable received power this step (rx >= -90 dBm)
    orange - link held up by k-step NLOS persistence (no viable rx this step)

Rendering: Pillow 2D drawing (2x supersampled, then downsampled); frames are
piped to the ``ffmpeg`` binary (H.264, yuv420p, +faststart). Every 3rd step is
shown (200 states: steps 3, 6, ..., 600), each held for 2 video frames so the
camera pans smoothly: 400 frames at 24 fps = 16.7 s.

Usage (from the repository root):

    .venv/bin/python scripts/render_iso_city.py --preview 300   # one PNG, no MP4
    .venv/bin/python scripts/render_iso_city.py                 # full MP4 + poster

Writes ``<fig-dir>/topology_iso_city.mp4`` and ``<fig-dir>/topology_iso_city_poster.png``
(preview: ``<fig-dir>/topology_iso_city_preview_step300.png``).
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vanet_sim import config  # noqa: E402
from vanet_sim.sim import iter_simulation_steps  # noqa: E402

# ---------------------------------------------------------------------------
# Run / video parameters
# ---------------------------------------------------------------------------
SEED = 42
N_STEPS = 600
STEP_STRIDE = 3  # show every 3rd simulation step (200 states)
HOLD_FRAMES = 2  # each state held for 2 video frames -> 400 frames
FPS = 24
W, H = 1280, 720
SS = 2  # supersampling factor for anti-aliased drawing
TITLE_H = 64
PANEL_GAP = 4
PANEL_W = (W - 2 * PANEL_GAP) // 3  # 424
PANEL_H = H - TITLE_H  # 660
POSTER_STEP = 300
X264_CRF = "23"
CITY_LAYOUT_SEED = 7  # decorative layout only; independent of the simulation RNG

PANELS = (
    ("A", config.DENSITY_LOW, 1, Path(config.DENSITY_LOW) / "metrics.csv"),
    ("B", config.DENSITY_HIGH, 1, Path(config.DENSITY_HIGH) / "metrics.csv"),
    ("C", config.DENSITY_HIGH, 5, Path("k5") / config.DENSITY_HIGH / "metrics.csv"),
)

# ---------------------------------------------------------------------------
# Projection, world layout (metres; road and car widths exaggerated for visibility)
# ---------------------------------------------------------------------------
COS30, SIN30 = math.cos(math.pi / 6), 0.5

ROAD_LEN = 3000.0
X_MIN, X_MAX = -700.0, 3700.0  # map extent along the highway
Y_MIN, Y_MAX = -980.0, 820.0  # map extent across it
HW_HALF = 26.0  # highway half-width (2 lanes x 22 m + shoulders; real lanes ~3.5 m)
LANE_W = 22.0
VERGE_HALF = 68.0
RIVER_Y, RIVER_HALF, RIVER_WOBBLE = -390.0, 32.0, 18.0
BLOCK, STREET = 130.0, 18.0
AVENUE_EVERY = 4  # every 4th grid line x = i * BLOCK is a decorative avenue
AVENUE_W = 16.0
Z_TOP = 140.0

CAR_LEN, CAR_W = 28.0, 10.0  # ~6x real length
CAR_Z0, CAR_Z1, CAB_Z1 = 2.0, 8.0, 12.5
WHEEL_R = 2.4
ARC_BASE, ARC_PER_M, ARC_MAX = 14.0, 0.17, 120.0
ARC_FADE_SPAN = 500.0  # links longer than this are drawn faded

# Camera: constant zoom, pan along the highway.
ZOOM = 0.60  # panel px per screen unit -> ~800 m of road visible per panel
ROAD_Y_FRAC = 0.60  # highway centre at this fraction of panel height
PAN_START, PAN_END = 400.0, 2600.0
WINDOW_HALF_M = 400.0  # links drawn only if both cars are within +-this of the centre
MAP_SCALE = ZOOM * SS  # map pixels per screen unit (1:1 with the supersampled panel)

# ---------------------------------------------------------------------------
# Palette (clean city-builder look)
# ---------------------------------------------------------------------------
GROUND_C = (236, 233, 225)
PLAZA_C = (247, 245, 240)
PLAZA_EDGE = (226, 222, 213)
PARK_C, PARK_EDGE = (172, 211, 141), (150, 193, 118)
VERGE_C = (200, 224, 172)
RIVER_C, BANK_C = (140, 196, 232), (198, 227, 243)
HIGHWAY_C, SHOULDER_C = (58, 62, 70), (88, 93, 101)
AVENUE_C = (184, 188, 194)
MARK_C = (255, 255, 255)
BUILD_TOP = ((252, 252, 252), (241, 242, 244), (231, 234, 238), (246, 242, 233))
ROOF_C = ((212, 166, 138), (176, 188, 200))
EDGE_C = (150, 156, 165)
TREE_C, TREE_HI, TREE_SHADOW, TRUNK_C = (94, 163, 70), (140, 198, 108), (150, 178, 128), (115, 86, 60)
CAR_C = (((236, 96, 88), (206, 58, 52), (176, 44, 40)),  # lane 0: top, +y side, +x front
         ((255, 255, 255), (220, 224, 230), (196, 202, 210)))  # lane 1
GLASS_C, WHEEL_C, CAR_EDGE = (45, 60, 78), (28, 28, 28), (40, 40, 40)
BLUE, ORANGE = (29, 95, 180), (240, 138, 0)

FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def iso(x: float, y: float, z: float = 0.0) -> tuple[float, float]:
    """Standard 2:1 isometric projection of world (x, y, z) to screen units."""
    return (x - y) * COS30, (x + y) * SIN30 - z


def lane_y(lane: int) -> float:
    return LANE_W / 2 - LANE_W * lane  # lane 0 nearer the viewer (+y), lane 1 behind


def _shade(c, f):
    return tuple(max(0, min(255, int(round(v * f)))) for v in c)


def _river_edges(x: float) -> tuple[float, float]:
    c = RIVER_Y + RIVER_WOBBLE * math.sin(2 * math.pi * x / 850.0)
    return c - RIVER_HALF, c + RIVER_HALF


# Screen-space bounds of the map image.
SX0 = (X_MIN - Y_MAX) * COS30 - 20.0
SX1 = (X_MAX - Y_MIN) * COS30 + 20.0
SY0 = (X_MIN + Y_MIN) * SIN30 - Z_TOP - 20.0
SY1 = (X_MAX + Y_MAX) * SIN30 + 20.0


# ---------------------------------------------------------------------------
# Decorative city map (rendered once)
# ---------------------------------------------------------------------------
class MapCanvas:
    def __init__(self) -> None:
        self.w = int((SX1 - SX0) * MAP_SCALE)
        self.h = int((SY1 - SY0) * MAP_SCALE)
        self.img = Image.new("RGB", (self.w, self.h), GROUND_C)
        self.draw = ImageDraw.Draw(self.img)

    def px(self, sx: float, sy: float) -> tuple[float, float]:
        return (sx - SX0) * MAP_SCALE, (sy - SY0) * MAP_SCALE

    def poly(self, pts_xyz, fill, outline=None, width: int = 1) -> None:
        self.draw.polygon([self.px(*iso(*q)) for q in pts_xyz], fill=fill, outline=outline, width=width)

    def quad_xy(self, x0, y0, x1, y1, fill, outline=None) -> None:
        self.poly([(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], fill, outline)

    def line(self, a_xyz, b_xyz, fill, width_units: float) -> None:
        self.draw.line([self.px(*iso(*a_xyz)), self.px(*iso(*b_xyz))], fill=fill,
                       width=max(1, int(round(width_units * MAP_SCALE))))


def _blocked(x: float, y: float, margin: float) -> bool:
    """True if (x, y) is on the highway verge or in the river (no buildings/trees there)."""
    lo, hi = _river_edges(x)
    return abs(y) < VERGE_HALF + margin or (lo - margin <= y <= hi + margin)


def _avenue_lines() -> list[float]:
    return [i * BLOCK for i in range(int(X_MIN // BLOCK), int(X_MAX // BLOCK) + 1) if i % AVENUE_EVERY == 1]


def _building(cv: MapCanvas, x0, y0, x1, y1, h, top_c, pitched: bool, roof_c) -> None:
    """Extruded iso box: the two viewer-facing sides (+y face left, +x face right) and a diamond top."""
    cv.poly([(x0, y1, 0), (x1, y1, 0), (x1, y1, h), (x0, y1, h)], _shade(top_c, 0.88), EDGE_C)
    cv.poly([(x1, y0, 0), (x1, y1, 0), (x1, y1, h), (x1, y0, h)], _shade(top_c, 0.75), EDGE_C)
    if h > 26:  # floor lines
        for z in np.arange(8.0, h - 3.0, 7.5):
            cv.line((x0, y1, z), (x1, y1, z), _shade(top_c, 0.80), 0.8)
            cv.line((x1, y0, z), (x1, y1, z), _shade(top_c, 0.68), 0.8)
    if not pitched:
        cv.poly([(x0, y0, h), (x1, y0, h), (x1, y1, h), (x0, y1, h)], top_c, EDGE_C)
        return
    ym, r = (y0 + y1) / 2, 0.4 * (y1 - y0)  # ridge along x
    cv.poly([(x0, y0, h), (x1, y0, h), (x1, ym, h + r), (x0, ym, h + r)], _shade(roof_c, 1.06), EDGE_C)
    cv.poly([(x1, y0, h), (x1, y1, h), (x1, ym, h + r)], _shade(top_c, 0.75), EDGE_C)
    cv.poly([(x0, ym, h + r), (x1, ym, h + r), (x1, y1, h), (x0, y1, h)], _shade(roof_c, 0.86), EDGE_C)


def _tree(cv: MapCanvas, x: float, y: float, r: float) -> None:
    d = cv.draw
    k = MAP_SCALE
    gx, gy = cv.px(*iso(x + 3, y - 3, 0))
    d.ellipse([gx - r * 1.1 * k, gy - r * 0.55 * k, gx + r * 1.1 * k, gy + r * 0.55 * k], fill=TREE_SHADOW)
    d.line([cv.px(*iso(x, y, 0)), cv.px(*iso(x, y, 6.0))], fill=TRUNK_C, width=max(1, int(2 * k)))
    cx, cy = cv.px(*iso(x, y, 5.0 + r))
    rr = r * k
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=TREE_C, outline=_shade(TREE_C, 0.8))
    d.ellipse([cx - rr * 0.65, cy - rr * 0.7, cx + rr * 0.15, cy + rr * 0.05], fill=TREE_HI)


def build_city_map() -> Image.Image:
    rng = np.random.default_rng(CITY_LAYOUT_SEED)
    cv = MapCanvas()
    objects: list[tuple[float, str, tuple]] = []  # (depth x+y, kind, args)

    # Block grid: plaza (buildings) or park tiles.
    for i in range(int(math.floor(X_MIN / BLOCK)) - 1, int(math.ceil(X_MAX / BLOCK)) + 1):
        for j in range(int(math.floor(Y_MIN / BLOCK)) - 1, int(math.ceil(Y_MAX / BLOCK)) + 1):
            x0, y0 = i * BLOCK + STREET / 2, j * BLOCK + STREET / 2
            x1, y1 = (i + 1) * BLOCK - STREET / 2, (j + 1) * BLOCK - STREET / 2
            park = rng.random() < 0.25
            cv.quad_xy(x0, y0, x1, y1, PARK_C if park else PLAZA_C, PARK_EDGE if park else PLAZA_EDGE)
            if park:
                for _ in range(int(rng.integers(7, 15))):
                    tx, ty = rng.uniform(x0 + 9, x1 - 9), rng.uniform(y0 + 9, y1 - 9)
                    if not _blocked(tx, ty, 10.0):
                        objects.append((tx + ty, "tree", (tx, ty, float(rng.uniform(6.5, 10.0)))))
                continue
            downtown = 1000 < (x0 + x1) / 2 < 2100 and y1 < 0
            lot = (x1 - x0 - 4) / 2
            for a in range(2):
                for b in range(2):
                    lx0 = x0 + a * (lot + 4) + rng.uniform(2, 8)
                    ly0 = y0 + b * (lot + 4) + rng.uniform(2, 8)
                    lx1 = x0 + a * (lot + 4) + lot - rng.uniform(2, 8)
                    ly1 = y0 + b * (lot + 4) + lot - rng.uniform(2, 8)
                    if any(_blocked(px, py, 6.0) for px in (lx0, lx1) for py in (ly0, ly1)):
                        continue
                    h = float(rng.uniform(12, 46))
                    if downtown and rng.random() < 0.55:
                        h = float(rng.uniform(55, 115))
                    if ly0 > 0:  # viewer side: never tall enough to hide the highway
                        h = min(h, ly0 - 38.0)
                    pitched = h < 30 and rng.random() < 0.22
                    objects.append(((lx0 + lx1) / 2 + (ly0 + ly1) / 2, "bld",
                                    (lx0, ly0, lx1, ly1, h, BUILD_TOP[int(rng.integers(len(BUILD_TOP)))],
                                     pitched, ROOF_C[int(rng.integers(len(ROOF_C)))])))

    # River band (behind the highway, parallel to it).
    xs = np.arange(X_MIN - 200, X_MAX + 220, 20.0)
    for pad, col in ((9.0, BANK_C), (0.0, RIVER_C)):
        top = [cv.px(*iso(x, _river_edges(x)[0] - pad)) for x in xs]
        bot = [cv.px(*iso(x, _river_edges(x)[1] + pad)) for x in xs[::-1]]
        cv.draw.polygon(top + bot, fill=col)

    # Decorative side avenues (along y, i.e. crossing the highway diagonally on screen).
    # They stop at the river bank: the model has no bridges.
    for c in _avenue_lines():
        y_start = _river_edges(c)[1] + 12.0
        cv.quad_xy(c - AVENUE_W / 2, y_start, c + AVENUE_W / 2, Y_MAX + 200, AVENUE_C)

    # Highway verge, then the highway itself (wider, darker, proper lane markings).
    cv.quad_xy(X_MIN - 300, -VERGE_HALF, X_MAX + 300, VERGE_HALF, VERGE_C)
    for c in _avenue_lines():  # avenues continue across the verge up to the highway edge
        cv.quad_xy(c - AVENUE_W / 2, -VERGE_HALF - 1, c + AVENUE_W / 2, VERGE_HALF + 1, AVENUE_C)
    cv.quad_xy(X_MIN - 300, -HW_HALF - 4, X_MAX + 300, HW_HALF + 4, SHOULDER_C)
    cv.quad_xy(X_MIN - 300, -HW_HALF, X_MAX + 300, HW_HALF, HIGHWAY_C)
    for y in (-HW_HALF + 2.5, HW_HALF - 2.5):
        cv.line((X_MIN - 300, y, 0), (X_MAX + 300, y, 0), MARK_C, 1.6)
    for x in np.arange(X_MIN - 300, X_MAX + 300, 30.0):  # lane divider (same-direction traffic)
        cv.line((x, 0, 0), (x + 15, 0, 0), MARK_C, 1.3)
    for x in np.arange(-500.0, X_MAX, 250.0):  # direction arrows: both lanes travel toward +x
        for ly in (lane_y(0), lane_y(1)):
            cv.poly([(x, ly - 2.0, 0), (x + 9, ly - 2.0, 0), (x + 9, ly - 5.0, 0), (x + 18, ly, 0),
                     (x + 9, ly + 5.0, 0), (x + 9, ly + 2.0, 0), (x, ly + 2.0, 0)], (205, 208, 212))

    # Verge tree rows (front row low enough not to hide the highway).
    avenues = _avenue_lines()
    for x in np.arange(X_MIN, X_MAX, 48.0):
        if any(abs(x - c) < 16 for c in avenues):
            continue
        for y in (-50.0, 50.0):
            objects.append((x + y, "tree", (x, y, 7.0)))

    objects.sort(key=lambda o: o[0])  # painter's order, back (small x + y) to front
    for _, kind, args in objects:
        (_tree if kind == "tree" else _building)(cv, *args)
    return cv.img


# ---------------------------------------------------------------------------
# Camera + per-frame simulation layer
# ---------------------------------------------------------------------------
def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def camera_centre(u: float) -> float:
    return PAN_START + (PAN_END - PAN_START) * _smooth(min(1.0, max(0.0, u)))


class View:
    """Maps world points to panel pixels (scale = 1 final, SS supersampled)."""

    def __init__(self, x_c: float, scale: float = 1.0) -> None:
        self.k = ZOOM * scale
        cx, cy = iso(x_c, 0.0, 0.0)
        self.left = cx - PANEL_W / (2 * ZOOM)
        self.top = cy - ROAD_Y_FRAC * PANEL_H / ZOOM

    def p(self, x: float, y: float, z: float = 0.0) -> tuple[float, float]:
        sx, sy = iso(x, y, z)
        return (sx - self.left) * self.k, (sy - self.top) * self.k

    def map_box(self) -> tuple[float, float, float, float]:
        x0, y0 = (self.left - SX0) * MAP_SCALE, (self.top - SY0) * MAP_SCALE
        return x0, y0, x0 + PANEL_W / ZOOM * MAP_SCALE, y0 + PANEL_H / ZOOM * MAP_SCALE


def _box_faces(v: View, x0, y0, x1, y1, z0, z1):
    """Viewer-facing faces of a box: (+y side, +x front, top)."""
    side = [v.p(x0, y1, z0), v.p(x1, y1, z0), v.p(x1, y1, z1), v.p(x0, y1, z1)]
    front = [v.p(x1, y0, z0), v.p(x1, y1, z0), v.p(x1, y1, z1), v.p(x1, y0, z1)]
    top = [v.p(x0, y0, z1), v.p(x1, y0, z1), v.p(x1, y1, z1), v.p(x0, y1, z1)]
    return side, front, top


def _draw_car(d: ImageDraw.ImageDraw, v: View, x: float, lane: int) -> None:
    top_c, side_c, front_c = CAR_C[lane % 2]
    y = lane_y(lane)
    ew = max(1, int(round(v.k * 0.5)))
    hl, hw = CAR_LEN / 2, CAR_W / 2
    d.polygon([v.p(x - hl + 2, y - hw + 3), v.p(x + hl + 3, y - hw + 3), v.p(x + hl + 3, y + hw + 3),
               v.p(x - hl + 2, y + hw + 3)], fill=(15, 18, 22, 70))  # shadow
    side, front, top = _box_faces(v, x - hl, y - hw, x + hl, y + hw, CAR_Z0, CAR_Z1)
    d.polygon(side, fill=side_c, outline=CAR_EDGE, width=ew)
    d.polygon(front, fill=front_c, outline=CAR_EDGE, width=ew)
    d.polygon(top, fill=top_c, outline=CAR_EDGE, width=ew)
    for dx in (-hl + 6, hl - 6):  # two visible wheels on the +y side
        cx, cy = v.p(x + dx, y + hw, WHEEL_R)
        r = WHEEL_R * v.k
        d.ellipse([cx - r, cy - r * 0.9, cx + r, cy + r * 0.9], fill=WHEEL_C)
    c_side, c_front, c_top = _box_faces(v, x - 9, y - hw + 1, x + 3, y + hw - 1, CAR_Z1, CAB_Z1)
    d.polygon(c_side, fill=GLASS_C, outline=CAR_EDGE, width=ew)  # side windows
    d.polygon(c_front, fill=_shade(GLASS_C, 1.25), outline=CAR_EDGE, width=ew)  # windscreen
    d.polygon(c_top, fill=top_c, outline=CAR_EDGE, width=ew)


def _arc_points(v: View, xa, ya, xb, yb, n: int = 20):
    apex = min(ARC_MAX, ARC_BASE + ARC_PER_M * abs(xb - xa))
    return [v.p(xa + (xb - xa) * t, ya + (yb - ya) * t, CAB_Z1 + apex * math.sin(math.pi * t))
            for t in np.linspace(0.0, 1.0, n)]


def render_panel(bg_ss: Image.Image, v_ss: View, x_c: float, vehicles, links) -> tuple[Image.Image, int]:
    img = bg_ss.convert("RGBA")
    lo, hi = x_c - WINDOW_HALF_M, x_c + WINDOW_HALF_M
    shown = []
    for (xa, la, xb, lb), col in links:
        if lo <= xa <= hi and lo <= xb <= hi:
            span = abs(xb - xa)
            fade = 0.4 if span > ARC_FADE_SPAN else 1.0
            shown.append((_arc_points(v_ss, xa, lane_y(la), xb, lane_y(lb)), col, fade))
    shown.sort(key=lambda s: (s[1] == ORANGE, s[2]))  # orange and unfaded on top
    halo_w = max(3, int(round(5.0 * v_ss.k)))
    core_w = max(2, int(round(1.4 * v_ss.k)))
    if shown:
        halo = Image.new("RGBA", img.size, (0, 0, 0, 0))
        hd = ImageDraw.Draw(halo, "RGBA")
        for pts, col, fade in shown:
            hd.line(pts, fill=col + (int(70 * fade),), width=halo_w, joint="curve")
        img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(radius=3.0 * v_ss.k)))
    d = ImageDraw.Draw(img, "RGBA")
    margin = WINDOW_HALF_M + 450
    for x, lane in sorted(vehicles, key=lambda c: c[0] + lane_y(c[1])):  # painter's order by x + y
        if x_c - margin <= x <= x_c + margin:
            _draw_car(d, v_ss, x, lane)
    for pts, col, fade in shown:
        d.line(pts, fill=col + (int(225 * fade),), width=core_w, joint="curve")
    for km in range(0, int(ROAD_LEN) + 1, 500):  # distance posts on the near verge
        d.line([v_ss.p(km, HW_HALF + 8, 0), v_ss.p(km, HW_HALF + 8, 14)], fill=(70, 76, 84, 255),
               width=max(2, int(round(1.2 * v_ss.k))))
    return img.convert("RGB").reduce(SS), len(shown)


def _panel_overlay(panel: Image.Image, view: View, fonts, hud_lines) -> None:
    d = ImageDraw.Draw(panel, "RGBA")
    for km in range(0, int(ROAD_LEN) + 1, 500):
        x, y = view.p(km, HW_HALF + 8, 14)
        if -30 < x < PANEL_W + 30 and -10 < y < PANEL_H + 10:
            txt = f"{km / 1000:g} km"
            bw = d.textlength(txt, font=fonts["post"])
            d.rounded_rectangle([x - bw / 2 - 3, y - 15, x + bw / 2 + 3, y - 2], radius=3, fill=(255, 255, 255, 215))
            d.text((x - bw / 2, y - 15), txt, font=fonts["post"], fill=(40, 45, 52))
    widths = [d.textlength(t, font=f) for t, f in hud_lines]
    d.rounded_rectangle([6, 6, 18 + max(widths), 10 + 16 * len(hud_lines)], radius=4,
                        fill=(255, 255, 255, 230), outline=(192, 202, 213))
    for i, (t, f) in enumerate(hud_lines):
        d.text((12, 9 + 16 * i), t, font=f, fill=(20, 24, 30))
    tag = "cars ~28 m, lanes widened (not to scale)"
    tw = d.textlength(tag, font=fonts["post"])
    d.rounded_rectangle([PANEL_W - tw - 14, PANEL_H - 22, PANEL_W - 6, PANEL_H - 6], radius=3,
                        fill=(255, 255, 255, 200))
    d.text((PANEL_W - tw - 10, PANEL_H - 21), tag, font=fonts["post"], fill=(70, 76, 84))


def _title_band(fonts) -> Image.Image:
    band = Image.new("RGB", (W, TITLE_H), (255, 255, 255))
    d = ImageDraw.Draw(band)
    lines = [
        ("2.5D isometric city map: density hurts connectivity; receiver persistence recovers it",
         fonts["title"], (26, 32, 44), 2),
        ("Decorative city backdrop \u2014 the real simulation is the straight 2-lane highway "
         "(same-direction traffic, seed 42, 600 steps). Side avenues are context only (no cars).",
         fonts["sub"], (82, 96, 109), 23),
        ("Blue = viable rx, orange = k-step NLOS persistence. Arcs: links inside the ~800 m camera window; "
         "HUD counts are network-wide. Visualization of an existing result, not a new result.",
         fonts["sub"], (82, 96, 109), 36),
        ("Panel A shows 0-3 arcs in the window because low density has only 23 links across the full 3 km; "
         "HUD counts are network-wide.", fonts["sub"], (82, 96, 109), 49),
    ]
    for txt, font, col, y in lines:
        d.text(((W - d.textlength(txt, font=font)) / 2, y), txt, font=font, fill=col)
    return band


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def _load_saved_active(out_dir: Path) -> list[dict[int, int]]:
    maps = []
    for _, _, _, rel in PANELS:
        path = out_dir / rel
        if not path.is_file():
            raise FileNotFoundError(f"Saved metrics missing for cross-check: {path}")
        df = pd.read_csv(path)
        maps.append(dict(zip(df["step"].astype(int), df["active_links"].astype(int))))
    return maps


def render(out_dir: Path, fig_dir: Path, preview_steps: set[int] | None = None) -> dict:
    t_start = time.time()
    saved_maps = _load_saved_active(out_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)
    mp4_path = fig_dir / "topology_iso_city.mp4"
    poster_path = fig_dir / "topology_iso_city_poster.png"
    fonts = {"title": _font("DejaVuSans-Bold.ttf", 17), "sub": _font("DejaVuSans.ttf", 11),
             "hud": _font("DejaVuSansMono.ttf", 11), "hud_b": _font("DejaVuSansMono-Bold.ttf", 11),
             "post": _font("DejaVuSans.ttf", 10)}
    if preview_steps:
        bad = [s for s in preview_steps if s % STEP_STRIDE or not 0 < s <= N_STEPS]
        if bad:
            raise ValueError(f"preview steps must be multiples of {STEP_STRIDE} in 1..{N_STEPS}: {bad}")

    city = build_city_map()
    t_map = time.time() - t_start
    title = _title_band(fonts)
    panel_lefts = [i * (PANEL_W + PANEL_GAP) for i in range(len(PANELS))]
    n_frames = (N_STEPS // STEP_STRIDE) * HOLD_FRAMES

    proc = None
    if preview_steps is None:
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg not found on PATH")
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium",
             "-crf", X264_CRF, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4_path)],
            stdin=subprocess.PIPE)

    iterators = [
        iter_simulation_steps(seed=SEED, density_level=d, environment=config.ENV_URBAN,
                              n_steps=N_STEPS, out_dir=None, mode=config.MODE_IDM,
                              link_nlos_persistence_k=k)
        for _, d, k, _ in PANELS
    ]
    prev_counts: list[dict] = [{} for _ in PANELS]
    frame_idx = checked = 0
    hud_at: dict[int, str] = {}
    arcs_at: dict[int, str] = {}
    try:
        for snaps in zip(*iterators):
            step = snaps[0].step
            states = []
            for idx, snap in enumerate(snaps):
                replayed = int(snap.update_result["active_links"])
                saved = saved_maps[idx].get(step)
                if saved != replayed:
                    raise RuntimeError(f"Replay mismatch panel {PANELS[idx][0]} step {step}: "
                                       f"replayed={replayed}, saved={saved}")
                cur = {pk: len(ol.rx_samples_dbm) for pk, ol in snap.topology_manager.active_links.items()}
                pos = {v.veh_id: (v.x_m, v.lane_index) for v in snap.road.vehicles}
                links = []
                for pk, cnt in cur.items():
                    # topology.py appends an rx sample only when rx >= sensitivity, so a link
                    # whose sample count did not grow is being held by NLOS persistence.
                    viable = pk not in prev_counts[idx] or cnt > prev_counts[idx][pk]
                    (xa, la), (xb, lb) = pos[pk[0]], pos[pk[1]]
                    links.append(((xa, la, xb, lb), BLUE if viable else ORANGE))
                prev_counts[idx] = cur
                states.append((list(pos.values()), links, replayed,
                               float(snap.update_result["mean_degree"])))
            checked += 1
            if step % STEP_STRIDE:
                continue

            for hold in range(HOLD_FRAMES):
                first = hold == 0
                if preview_steps is not None and not (first and step in preview_steps):
                    frame_idx += 1
                    continue
                x_c = camera_centre(frame_idx / max(1, n_frames - 1))
                view, v_ss = View(x_c), View(x_c, scale=SS)
                bg_ss = city.resize((PANEL_W * SS, PANEL_H * SS), Image.LANCZOS, box=v_ss.map_box())
                frame = Image.new("RGB", (W, H), (255, 255, 255))
                frame.paste(title, (0, 0))
                actives, n_arcs = [], []
                for idx, (vehicles, links, active, degree) in enumerate(states):
                    panel, n_shown = render_panel(bg_ss, v_ss, x_c, vehicles, links)
                    label, density, k, _ = PANELS[idx]
                    _panel_overlay(panel, view, fonts, [
                        (f"{label}: density={density}, k={k}", fonts["hud_b"]),
                        (f"t = {step * config.DT_S:6.2f} s", fonts["hud"]),
                        (f"active_links = {active}  degree = {degree:.2f}", fonts["hud"]),
                    ])
                    frame.paste(panel, (panel_lefts[idx], TITLE_H))
                    actives.append(str(active))
                    n_arcs.append(str(n_shown))
                if first:
                    hud_at[step] = " / ".join(actives)
                    arcs_at[step] = " / ".join(n_arcs)
                if proc is not None:
                    proc.stdin.write(frame.tobytes())
                    if step == POSTER_STEP and first:
                        frame.save(poster_path)
                else:
                    frame.save(fig_dir / f"topology_iso_city_preview_step{step:03d}.png")
                frame_idx += 1
                if proc is not None and frame_idx % 50 == 0:
                    print(f"  frame {frame_idx}/{n_frames}  ({time.time() - t_start:.0f} s)", flush=True)
    finally:
        if proc is not None:
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("ffmpeg encoding failed")

    return {
        "mp4": str(mp4_path) if proc else "(preview only)",
        "poster": str(poster_path) if proc else "(preview only)",
        "frames": frame_idx, "checked_steps": checked, "fps": FPS,
        "duration_s": round(frame_idx / FPS, 2), "resolution": f"{W}x{H}",
        "city_map_px": f"{city.width}x{city.height}", "city_map_build_s": round(t_map, 1),
        "render_wall_s": round(time.time() - t_start, 1),
        "hud_active_links_step150": hud_at.get(150, "-"),
        "hud_active_links_step300": hud_at.get(300, "-"),
        "hud_active_links_step600": hud_at.get(600, "-"),
        "arcs_in_window_step300": arcs_at.get(300, "-"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "output"),
                        help="directory with saved metrics.csv files for the cross-check")
    parser.add_argument("--fig-dir", default=str(REPO_ROOT / "figures"),
                        help="destination for topology_iso_city.mp4 and its poster")
    parser.add_argument("--preview", default=None,
                        help="comma-separated steps (multiples of 3), e.g. 300: write PNGs only, no MP4")
    args = parser.parse_args()
    preview = {int(s) for s in args.preview.split(",")} if args.preview else None
    info = render(Path(args.out_dir), Path(args.fig_dir), preview)
    for key, val in info.items():
        print(f"{key}: {val}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
