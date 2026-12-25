"""Render a TRUE 3D perspective city/highway video offline (Three.js in headless Chromium).

Pipeline (all offline; results.html never runs any JavaScript):

    simulation (Python)  ->  per-frame JSON  ->  Three.js scene in headless Chromium
    (software WebGL: ANGLE + SwiftShader)  ->  PNG frames  ->  ffmpeg  ->  MP4

The real simulation is ONE straight 2-lane highway with same-direction traffic.
It runs through a decorative, deliberately minimal city (neutral grey extruded
buildings, side avenues with no cars, a few trees and streetlights). The city is
context only: it does not feed the simulation, and its layout comes from a
separate fixed RNG (``CITY_LAYOUT_SEED``).

Three side-by-side panels replay the same runs as ``topology_k_comparison.gif``:

    A: low density,  k=1, urban, IDM
    B: high density, k=1, urban, IDM
    C: high density, k=5, urban, IDM

seed=42, 600 steps. Every step's ``active_links`` is asserted against the saved
``metrics.csv`` (``output/low``, ``output/high``, ``output/k5/high``); a mismatch
raises. This is a visualization of an existing result, not a new result.

Camera: a perspective camera (not orthographic) at a city-builder angle,
behind and beside the moving window, panning along the highway. Only links
whose two cars are both inside the ~850 m window are drawn (links > 500 m are
faded); the HUD counts are network-wide.

Link colours (same classification as ``scripts/render_3d_demo.py``):
    blue   - link up with viable received power this step (rx >= -90 dBm)
    orange - link held up by k-step NLOS persistence (no viable rx this step)

Requirements (render-time only; not needed to run the simulation or open results.html):
    pip install playwright        # Python package; no browser download needed if a
                                  # Chromium/Chrome binary is found (see --browser)
    ffmpeg on PATH
    three.js r188 is vendored in scripts/vendor/three/ (MIT)

Usage (from the repository root):

    .venv/bin/python scripts/render_3d_perspective.py --preview 300   # one PNG, no MP4
    .venv/bin/python scripts/render_3d_perspective.py                 # full MP4 + poster

Every request the page makes is served from scripts/ via Playwright routing under a
fake local origin; any other request is aborted, so the render touches no network.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import mimetypes
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vanet_sim import config  # noqa: E402
from vanet_sim.sim import iter_simulation_steps  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent
PAGE_ORIGIN = "http://render.local/"  # never resolved: every request is fulfilled from disk
PAGE_URL = PAGE_ORIGIN + "perspective/scene.html"

# ---------------------------------------------------------------------------
# Run / video parameters
# ---------------------------------------------------------------------------
SEED = 42
N_STEPS = 600
STEP_STRIDE = 3  # show every 3rd step (200 states)
HOLD_FRAMES = 2  # each state held 2 video frames -> 400 frames, 16.7 s at 24 fps
FPS = 24
W, H = 1280, 720
POSTER_STEP = 300
X264_CRF = "22"
CITY_LAYOUT_SEED = 11  # decorative layout only; independent of the simulation RNG

PANELS = (
    ("A", config.DENSITY_LOW, 1, Path(config.DENSITY_LOW) / "metrics.csv"),
    ("B", config.DENSITY_HIGH, 1, Path(config.DENSITY_HIGH) / "metrics.csv"),
    ("C", config.DENSITY_HIGH, 5, Path("k5") / config.DENSITY_HIGH / "metrics.csv"),
)

# ---------------------------------------------------------------------------
# Scene / camera parameters (metres; road and car widths exaggerated for visibility)
# ---------------------------------------------------------------------------
ROAD_LEN = 3000.0
X_EXTENT = (-900.0, 4000.0)
HIGHWAY_HALF, LANE_W = 26.0, 22.0
AVENUE_SPACING, AVENUE_OFFSET, AVENUE_W = 520.0, 130.0, 16.0
PAN_START, PAN_END = 380.0, 2420.0
WINDOW_BEHIND, WINDOW_AHEAD = 230.0, 620.0  # arc window around the camera centre x_c
FADE_SPAN = 500.0
NEAR_SIDE_MAX_H = 22.0  # camera-side building cap (keeps the foreground light)

SCENE_CONFIG = {
    "fov": 48.0,
    "cam_offset": [-430.0, 250.0, 330.0],  # camera position relative to (x_c, 0, 0)
    "look_offset": [170.0, 0.0, -50.0],    # look-at point relative to (x_c, 0, 0)
    "fog_near": 650.0, "fog_far": 2400.0,
    "x_extent": list(X_EXTENT),
    "highway_half": HIGHWAY_HALF, "lane_w": LANE_W, "avenue_w": AVENUE_W,
    "car_len": 28.0, "car_w": 10.0, "roof_y": 12.5,
    "arc_base": 14.0, "arc_per_m": 0.17, "arc_max": 120.0,
    "halo_r": 3.2, "core_r": 0.85,
    "colors": {
        "sky_top": "#c3cdd6", "horizon": "#e8ebed", "ground": "#b4bcab",
        "asphalt": "#3a3e44", "shoulder": "#5b6067", "avenue": "#a3a8ac", "tree": "#7f9175",
        "buildings": ["#c9ccd0", "#bcc0c5", "#d5d7d9", "#b0b5bb", "#cbc7c0"],
        "cars": ["#c8423b", "#f1f1f1"], "blue": "#2563c9", "orange": "#f08a00",
    },
}


def build_city_layout() -> dict:
    """Decorative city: building rows both sides, trees and lights on the verges, avenue gaps."""
    rng = np.random.default_rng(CITY_LAYOUT_SEED)
    avenues = [AVENUE_OFFSET + i * AVENUE_SPACING
               for i in range(int((X_EXTENT[0] - AVENUE_OFFSET) // AVENUE_SPACING),
                              int((X_EXTENT[1] - AVENUE_OFFSET) // AVENUE_SPACING) + 2)]

    def near_avenue(x0: float, x1: float, margin: float = 6.0) -> bool:
        return any(x0 - AVENUE_W / 2 - margin < a < x1 + AVENUE_W / 2 + margin for a in avenues)

    buildings = []
    cam_y, cam_z = SCENE_CONFIG["cam_offset"][1], SCENE_CONFIG["cam_offset"][2]
    for side in (-1, 1):
        z_edge = 62.0
        z_limit = 230.0 if side > 0 else 1300.0  # camera side kept shallow so it never blocks the road
        while z_edge < z_limit:
            depth = float(rng.uniform(34, 70))
            x = X_EXTENT[0]
            while x < X_EXTENT[1]:
                w = float(rng.uniform(34, 95))
                if not near_avenue(x, x + w) and rng.random() > 0.12:
                    d = depth * float(rng.uniform(0.7, 1.0))
                    h = float(rng.uniform(10, 48)) * (1.0 + 0.6 * min(1.0, z_edge / 700.0))
                    if side < 0 and 900 < x < 2100 and rng.random() < 0.5:
                        h = float(rng.uniform(70, 150))  # downtown behind the highway
                    if side > 0:  # camera side: low, well below the sight line to the near lane
                        sight = 10.0 + (cam_y - 10.0) * (z_edge - 11.0) / (cam_z - 11.0)
                        h = min(h, 0.4 * sight, NEAR_SIDE_MAX_H)
                    zc = side * (z_edge + d / 2)
                    buildings.append([round(x + w / 2, 1), round(zc, 1), round(w, 1), round(d, 1),
                                      round(h, 1), int(rng.integers(5))])
                x += w + float(rng.uniform(8, 22))
            z_edge += depth + float(rng.uniform(16, 26))

    trees, lights = [], []
    for x in np.arange(X_EXTENT[0], X_EXTENT[1], 42.0):
        if near_avenue(x - 6, x + 6):
            continue
        for z in (-46.0, 46.0):
            trees.append([round(float(x + rng.uniform(-6, 6)), 1), z, round(float(rng.uniform(5.5, 8.0)), 1)])
    for x in np.arange(X_EXTENT[0] + 50, X_EXTENT[1], 120.0):
        if not near_avenue(x - 3, x + 3):
            lights += [[float(x), -HIGHWAY_HALF - 8.0], [float(x), HIGHWAY_HALF + 8.0]]
    return {"config": SCENE_CONFIG, "avenues": avenues, "buildings": buildings, "trees": trees,
            "lights": lights, "km_posts": [0, 500, 1000, 1500, 2000, 2500, 3000]}


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def camera_centre(u: float) -> float:
    return PAN_START + (PAN_END - PAN_START) * _smooth(min(1.0, max(0.0, u)))


def _load_saved_active(out_dir: Path) -> list[dict[int, int]]:
    maps = []
    for _, _, _, rel in PANELS:
        path = out_dir / rel
        if not path.is_file():
            raise FileNotFoundError(f"Saved metrics missing for cross-check: {path}")
        df = pd.read_csv(path)
        maps.append(dict(zip(df["step"].astype(int), df["active_links"].astype(int))))
    return maps


def find_browser(explicit: str | None) -> str | None:
    """Chromium binary to use: --browser, else a cached Playwright headless shell, else system Chrome.

    Returns None to let Playwright use its own default browser.
    """
    if explicit:
        return explicit
    cache = Path.home() / ".cache" / "ms-playwright"
    for pattern in ("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
                    "chromium-*/chrome-linux64/chrome"):
        hits = sorted(glob.glob(str(cache / pattern)))
        if hits:
            return hits[-1]
    for name in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def render(out_dir: Path, fig_dir: Path, preview_steps: set[int] | None, browser_path: str | None,
           frames_dir: Path | None) -> dict:
    from playwright.sync_api import sync_playwright  # render-time dependency only

    t_start = time.time()
    saved_maps = _load_saved_active(out_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)
    mp4_path = fig_dir / "topology_3d_perspective.mp4"
    poster_path = fig_dir / "topology_3d_perspective_poster.png"
    if preview_steps:
        bad = [s for s in preview_steps if s % STEP_STRIDE or not 0 < s <= N_STEPS]
        if bad:
            raise ValueError(f"preview steps must be multiples of {STEP_STRIDE} in 1..{N_STEPS}: {bad}")
    n_frames = (N_STEPS // STEP_STRIDE) * HOLD_FRAMES
    layout = build_city_layout()

    tmp = None
    if preview_steps is None:
        if shutil.which("ffmpeg") is None:
            raise RuntimeError("ffmpeg not found on PATH")
        if frames_dir is None:
            tmp = tempfile.TemporaryDirectory(prefix="render_3d_perspective_")
            frames_dir = Path(tmp.name)
        frames_dir.mkdir(parents=True, exist_ok=True)

    blocked: list[str] = []
    console_errors: list[str] = []

    def route(r):
        url = r.request.url
        if url.startswith(PAGE_ORIGIN):
            path = (SCRIPTS_DIR / url[len(PAGE_ORIGIN):].split("?")[0]).resolve()
            if SCRIPTS_DIR in path.parents and path.is_file():
                ctype = "text/javascript" if path.suffix == ".js" else (mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                return r.fulfill(status=200, body=path.read_bytes(), headers={"Content-Type": ctype})
        blocked.append(url)
        return r.abort()

    hud_at: dict[int, str] = {}
    arcs_at: dict[int, str] = {}
    frame_times: list[float] = []
    exe = find_browser(browser_path)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=exe, headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                  "--ignore-gpu-blocklist"])
        browser_version = browser.version
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.route("**/*", route)
        page.goto(PAGE_URL)
        page.wait_for_function("window.sceneReady === true", timeout=60000)
        page.evaluate("layout => window.initCity(layout)", layout)
        gl_renderer = page.evaluate("""() => { const gl = document.getElementById('gl').getContext('webgl2');
            const d = gl && gl.getExtension('WEBGL_debug_renderer_info');
            return d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : 'unknown'; }""")

        iterators = [
            iter_simulation_steps(seed=SEED, density_level=d, environment=config.ENV_URBAN,
                                  n_steps=N_STEPS, out_dir=None, mode=config.MODE_IDM,
                                  link_nlos_persistence_k=k)
            for _, d, k, _ in PANELS
        ]
        prev_counts: list[dict] = [{} for _ in PANELS]
        frame_idx = checked = 0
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
                pos = {v.veh_id: (float(v.x_m), int(v.lane_index)) for v in snap.road.vehicles}
                links = []
                for pk, cnt in cur.items():
                    # topology.py appends an rx sample only when rx >= sensitivity, so a link
                    # whose sample count did not grow is being held by NLOS persistence.
                    viable = pk not in prev_counts[idx] or cnt > prev_counts[idx][pk]
                    (xa, la), (xb, lb) = pos[pk[0]], pos[pk[1]]
                    links.append((xa, la, xb, lb, "blue" if viable else "orange"))
                prev_counts[idx] = cur
                states.append((list(pos.values()), links, replayed, float(snap.update_result["mean_degree"])))
            checked += 1
            if step % STEP_STRIDE:
                continue

            for hold in range(HOLD_FRAMES):
                first = hold == 0
                if preview_steps is not None and not (first and step in preview_steps):
                    frame_idx += 1
                    continue
                x_c = camera_centre(frame_idx / max(1, n_frames - 1))
                lo, hi = x_c - WINDOW_BEHIND, x_c + WINDOW_AHEAD
                panels, actives, n_arcs = [], [], []
                for idx, (vehicles, links, active, degree) in enumerate(states):
                    shown = [[round(xa, 2), la, round(xb, 2), lb, c, abs(xb - xa) > FADE_SPAN]
                             for xa, la, xb, lb, c in links if lo <= xa <= hi and lo <= xb <= hi]
                    cars = [[round(x, 2), lane] for x, lane in vehicles if x_c - 700 <= x <= x_c + 2600]
                    label, density, k, _ = PANELS[idx]
                    hud = (f"<b>{label}: density={density}, k={k}</b>\n"
                           f"t = {step * config.DT_S:6.2f} s\n"
                           f"active_links = {active}  degree = {degree:.2f}")
                    panels.append({"cars": cars, "links": shown, "hud": hud})
                    actives.append(str(active))
                    n_arcs.append(str(len(shown)))
                t0 = time.time()
                page.evaluate("f => window.renderFrame(f)", {"xc": x_c, "panels": panels})
                png = page.screenshot(type="png")
                frame_times.append(time.time() - t0)
                if first:
                    hud_at[step] = " / ".join(actives)
                    arcs_at[step] = " / ".join(n_arcs)
                if preview_steps is not None:
                    (fig_dir / f"topology_3d_perspective_preview_step{step:03d}.png").write_bytes(png)
                else:
                    (frames_dir / f"frame_{frame_idx:04d}.png").write_bytes(png)
                    if step == POSTER_STEP and first:
                        poster_path.write_bytes(png)
                frame_idx += 1
                if preview_steps is None and frame_idx % 50 == 0:
                    print(f"  frame {frame_idx}/{n_frames}  ({time.time() - t_start:.0f} s)", flush=True)
        browser.close()

    if console_errors:
        raise RuntimeError("browser console errors:\n" + "\n".join(console_errors[:10]))
    if blocked:
        raise RuntimeError(f"page attempted {len(blocked)} non-local request(s), e.g. {blocked[0]}")

    encode_s = 0.0
    if preview_steps is None:
        t_enc = time.time()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
             "-i", str(frames_dir / "frame_%04d.png"), "-c:v", "libx264", "-preset", "medium",
             "-crf", X264_CRF, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4_path)],
            check=True)
        encode_s = time.time() - t_enc
        if tmp is not None:
            tmp.cleanup()

    return {
        "mp4": str(mp4_path) if preview_steps is None else "(preview only)",
        "poster": str(poster_path) if preview_steps is None else "(preview only)",
        "browser": f"{exe or 'playwright default'} ({browser_version})",
        "webgl_renderer": gl_renderer,
        "frames_rendered": len(frame_times), "checked_steps": checked,
        "mean_frame_s": round(float(np.mean(frame_times)), 2) if frame_times else None,
        "encode_s": round(encode_s, 1), "render_wall_s": round(time.time() - t_start, 1),
        "buildings": len(layout["buildings"]), "non_local_requests": len(blocked),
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
                        help="destination for topology_3d_perspective.mp4 and its poster")
    parser.add_argument("--preview", default=None,
                        help="comma-separated steps (multiples of 3), e.g. 300: write PNGs only, no MP4")
    parser.add_argument("--browser", default=None, help="path to a Chromium/Chrome binary")
    parser.add_argument("--frames-dir", default=None, help="keep PNG frames here (default: temp dir)")
    args = parser.parse_args()
    preview = {int(s) for s in args.preview.split(",")} if args.preview else None
    info = render(Path(args.out_dir), Path(args.fig_dir), preview, args.browser,
                  Path(args.frames_dir) if args.frames_dir else None)
    for key, val in info.items():
        print(f"{key}: {val}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
