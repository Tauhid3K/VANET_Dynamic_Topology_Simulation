# VANET Dynamic Topology Simulator

A deterministic Python simulator coupling multi-lane Intelligent Driver Model (IDM) highway mobility with density-dependent 5.9 GHz LOS/NLOS V2X propagation to measure how traffic density and clutter govern link churn and lifetime.

## Headline result

| Density (`k=1` baseline) | Spacing (m/lane) | n | Breaks | Closed duration (s) | Mean degree |
|---|---|---|---|---|---|
| Low | 500 | 12 | 2,835 | 1.13 | 3.73 |
| Medium | 150 | 40 | 40,473 | 0.80 | 11.52 |
| High | 100 | 60 | 96,226 | 0.63 | 14.80 |

Higher vehicle density brings more neighbors within radio range (raising mean degree 4x), but lowers local midpoint `p_los` so the >12 dB NLOS penalty severs 153–690 m links. In the `k=1` baseline, mean duration of links that close during the run falls from `1.13` to `0.80` to `0.63` s. The reported duration excludes links still active at the final step; `links.csv` includes those right-censored links with `death_step` set to the final step.

| Density | Urban degree | Highway degree | Delta | Delta% |
|---|---|---|---|---|
| Low | 3.73 | 3.89 | +0.16 | +4.3% |
| Medium | 11.52 | 13.50 | +1.98 | +17.2% |
| High | 14.80 | 19.07 | +4.27 | +28.9% |

Because `p_los(urban) = exp(-35 * rho)` and `p_los(highway) = exp(-15 * rho)` both decay toward zero, their absolute difference peaks at intermediate density rather than diverging indefinitely. Across the tested density levels (`low`, `medium`, `high`), highway V2X sustains higher mean degree than urban (`+0.16`, `+1.98`, `+4.27` links/vehicle, or `+4.3%`, `+17.2%`, `+28.9%`), because `decay_urban > decay_highway`.

## Quickstart

Install the dependencies and run the baseline suite:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m vanet_sim --density all --environment all --steps 600 --seed 42
```

The CLI writes six `metrics.csv` files, six `links.csv` files, and five base/environment figures under `./output/`. On the reviewed run, the full matrix took about 28 seconds. The default `python -m vanet_sim` run uses the urban environment.

Generate the four extended figures (the three receiver/sensitivity plots and the persistence comparison animation) from the saved baseline data with:

```bash
python -c 'from vanet_sim import visualize; out="./output"; visualize.plot_duration_vs_k(out, n_steps=600, seed=42); visualize.animate_topology_k_comparison(out, seed=42); results=visualize.run_p_los_sensitivity(seed=42, n_steps=600); visualize.plot_p_los_sensitivity(out, results=results, seed=42, n_steps=600)'
```

Generate the multi-seed robustness study (`output/multi_seed/`, `output/multi_seed_results.csv`, and `multi_seed_{breaks,degree,duration}.png`, 60 runs across 10 seeds and `k in {1, 5}`):

```bash
python -c 'from vanet_sim import visualize; summary_df, _, _ = visualize.run_multi_seed_study("./output"); visualize.plot_multi_seed_results("./output", summary_df=summary_df)'
```

### Optional: regenerate the videos

The two MP4 videos in `figures/` are already rendered, and nothing above needs them: `requirements.txt` and `python -m vanet_sim` do not depend on any video tooling. To re-render them you also need:

- `ffmpeg` on `PATH` (both videos);
- for the 3D perspective video only: Playwright (`pip install playwright`) and a Chromium build (`python -m playwright install chromium`, an existing system Chrome, or `--browser PATH`). Three.js r188 is vendored in `scripts/vendor/three/` (MIT), so rendering makes no network requests.

Both scripts replay the seeded simulation and assert `active_links` against the saved `output/{low,high,k5/high}/metrics.csv` at every step, so run the baseline and extended commands above first.

```bash
python scripts/render_iso_city.py                 # figures/topology_iso_city.mp4 (+ poster), Pillow + ffmpeg
python scripts/render_3d_perspective.py           # figures/topology_3d_perspective.mp4 (+ poster), Playwright + ffmpeg
python scripts/render_3d_perspective.py --preview 300 --fig-dir /tmp   # one-frame check without touching figures/
```

`output/multi_seed_results.csv` schema: `k, density, metric, mean, std, min, max, n_seeds` (24 rows: 2 `k` × 3 densities × 4 metrics `breaks`, `degree`, `duration_closed`, `duration_all`).

> **Submission & Git-tracked CSV note:** `.gitignore` tracks the 15 primary CSVs under `output/` (`output/{low,medium,high}/`, `output/highway/{low,medium,high}/`, `output/k5/high/`, and `output/multi_seed_results.csv`, ~13.6 MB) so every main-section CSV link in [results.html](results.html) resolves on a clean clone, while excluding the 87 MB `output/multi_seed/` per-seed bulk directory (120 files). Run the multi-seed command above to populate `output/multi_seed/` locally (or include `output/multi_seed/` when packaging an offline zip archive).

## Results walkthrough

> These figures follow the order of the sections in [`results.html`](results.html), the full self-contained report. Open that file in any web browser; it works offline. GitHub shows it as source code, so download the repository to view it as a page.

**Sections:** [02 Headline](#02--link-breaks-and-mean-node-degree-rise-together-with-density) ·
[03 Duration](#03--duration-reversal-is-a-selection-effect-at-k--3) ·
[04 Environment](#04--open-highway-v2x-sustains-up-to-289-higher-degree-than-urban) ·
[05 Persistence & Videos](#05--soft-decision-persistence-k--5-and-the-videos) ·
[06 Decay](#06--monotonicity-holds-across-a-fourfold-p_los-decay-sweep) ·
[07 Multi-seed](#07--multi-seed-replication-across-10-seeds) ·
[08 Validation](#08--mean-node-degree-is-stationary-across-150-s) ·
[Figure file reference](#figure-file-reference)

### 02 · Link breaks and mean node degree rise together with density

<p align="center">
  <img src="figures/break_rate_vs_density.png" alt="Bar charts: total link breaks and mean node degree rising with density" width="88%">
</p>
<p align="center"><sub>Breaks rise <code>2,835 → 40,473 → 96,226</code> while mean degree rises <code>3.73 → 11.52 → 14.80</code> links/vehicle (urban, <code>k = 1</code>, seed 42).</sub></p>

<p align="center">
  <img src="figures/topology.gif" alt="Animated high-density two-lane highway topology" width="88%">
</p>
<p align="center"><sub>60 s of high-density flow (n = 60, <code>k = 1</code>) replayed at 4 fps; vehicles coloured by lane, active V2V links as grey arcs. Every frame is cross-checked against <code>output/high/metrics.csv</code>.</sub></p>

### 03 · Duration reversal is a selection effect at k ≥ 3

<table>
  <tr>
    <td width="50%" valign="top" align="center">
      <img src="figures/duration_vs_k.png" alt="High-density closed-link duration versus receiver persistence k" width="100%"><br>
      <sub>High-density closed duration rises from <code>0.63</code> s (<code>k = 1</code>) to <code>2.53</code> s (<code>k = 5</code>), saturating at <code>2.63</code> s (<code>k = 10</code>).</sub>
    </td>
    <td width="50%" valign="top" align="center">
      <img src="figures/duration_histogram_low_vs_high.png" alt="Closed-link duration histograms, low versus high density" width="100%"><br>
      <sub>At <code>k = 1</code> high density shifts closed-link durations left: <code>1.13</code> s mean (low) vs <code>0.63</code> s (high).</sub>
    </td>
  </tr>
</table>

### 04 · Open-highway V2X sustains up to +28.9% higher degree than urban

<p align="center">
  <img src="figures/environment_comparison.png" alt="Urban versus highway mean node degree across densities" width="75%">
</p>
<p align="center"><sub>Same vehicles and trajectories, different clutter: highway beats urban by <code>+0.16 / +1.98 / +4.27</code> links/vehicle (<code>+4.3% / +17.2% / +28.9%</code>).</sub></p>

### 05 · Soft-decision persistence (k = 5) and the videos

All three views replay the same seeded runs: **panel A** = low, `k = 1` · **B** = high, `k = 1` · **C** = high, `k = 5`. Blue = viable rx, orange = held by `k`-step NLOS persistence. The two videos are visualizations of an existing result, not a new result; their city is decorative, and the real simulation is the straight 2-lane co-flowing highway.

<table>
  <tr>
    <td width="50%" valign="top" align="center">
      <a href="figures/topology_3d_perspective.mp4"><img src="figures/topology_3d_perspective_poster.png" alt="True 3D perspective city/highway video (poster frame)" width="100%"></a><br>
      <b>▶ <a href="figures/topology_3d_perspective.mp4">True 3D perspective city/highway</a></b> <sub>(MP4, 16.7 s, 6.4 MB)</sub><br>
      <sub>Three.js scene rendered offline from the simulation data. Arcs are limited to the ~850 m camera window; the HUD is network-wide and matches <code>metrics.csv</code>.</sub>
    </td>
    <td width="50%" valign="top" align="center">
      <a href="figures/topology_iso_city.mp4"><img src="figures/topology_iso_city_poster.png" alt="2.5D isometric city map video (poster frame)" width="100%"></a><br>
      <b>▶ <a href="figures/topology_iso_city.mp4">2.5D isometric city map</a></b> <sub>(MP4, 16.7 s, 8.9 MB)</sub><br>
      <sub>True 2:1 isometric map of the same cars on a diagonal highway. Arcs are limited to the ~800 m camera window; the HUD is network-wide.</sub>
    </td>
  </tr>
</table>

<sub>Click a poster to open the MP4. GitHub doesn't play repository videos inline in a README. Both videos also play inline in <code>results.html</code>.</sub>

<p align="center">
  <img src="figures/topology_k_comparison.gif" alt="Three-panel lockstep animation: low k=1, high k=1, high k=5" width="88%">
</p>
<p align="center"><sub>2D lockstep reference: density degrades the topology (A → B), and receiver persistence recovers it (B → C).</sub></p>

### 06 · Monotonicity holds across a fourfold p_los decay sweep

<table>
  <tr>
    <td width="50%" valign="top" align="center">
      <img src="figures/p_los_sensitivity.png" alt="Mean node degree versus density across LOS decay multipliers" width="100%"><br>
      <sub>Mean degree at decay multipliers <code>0.5x / 1.0x / 1.5x / 2.0x</code> (<code>k = 5</code>): high-density degree <code>23.01 → 22.01 → 20.31 → 18.27</code>, strictly increasing with density at every multiplier.</sub>
    </td>
    <td width="50%" valign="top" align="center">
      <img src="figures/p_los_sensitivity_duration.png" alt="Closed-link duration versus density across LOS decay multipliers" width="100%"><br>
      <sub>Low density is always shortest; the medium/high order swaps at <code>2.0x</code> (<code>2.39</code> vs <code>2.29</code> s), a boundary condition of the selection effect.</sub>
    </td>
  </tr>
</table>

### 07 · Multi-seed replication across 10 seeds

<table>
  <tr>
    <td width="33%" valign="top" align="center"><img src="figures/multi_seed_breaks.png" alt="Multi-seed total link breaks" width="100%"><br><sub>Breaks rise strictly with density in 9/9 complete seeds at both <code>k</code>.</sub></td>
    <td width="33%" valign="top" align="center"><img src="figures/multi_seed_degree.png" alt="Multi-seed mean node degree" width="100%"><br><sub>Degree at <code>k = 1</code>: <code>3.71 ± 0.04 → 11.26 ± 0.13 → 14.67 ± 0.14</code>.</sub></td>
    <td width="33%" valign="top" align="center"><img src="figures/multi_seed_duration.png" alt="Multi-seed closed-link duration" width="100%"><br><sub>Duration falls with density at <code>k = 1</code> and reverses at <code>k = 5</code> in 9/9 seeds.</sub></td>
  </tr>
</table>

### 08 · Mean node degree is stationary across 150 s

<p align="center">
  <img src="figures/mean_degree_timeseries.png" alt="Per-step mean node degree time series for low, medium and high density" width="80%">
</p>
<p align="center"><sub>Per-step degree holds around <code>3.73 / 11.52 / 14.80</code> with no startup transient or drift.</sub></p>

### Figure file reference

<details>
<summary>What each file in <code>figures/</code> shows, and how to regenerate it</summary>

- `break_rate_vs_density.png` — stacked bar panels showing total link breaks and mean node degree rising together across `low`, `medium`, and `high` density.
- `duration_histogram_low_vs_high.png` — overlaid normalized closed-link duration distributions showing the leftward shift from `low` (`1.13` s mean) to `high` (`0.63` s mean).
- `mean_degree_timeseries.png` — per-step node degree traces confirming stable, well-separated steady states (`3.73`, `11.52`, `14.80` links/vehicle).
- `environment_comparison.png` — highway vs. urban mean node degree across densities illustrating the `p_los(density, environment)` second axis (`+28.9%` at high density).
- `duration_vs_k.png` — high-density closed-link mean duration across receiver NLOS persistence `k in {1, 2, 3, 5, 10}`, rising from `0.63` s (`k=1`) to `2.53` s (`k=5`) and saturating at `2.63` s (`k=10`). IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a modeling simplification, not a claim about real-world link duration (see [DEFENSE.md](DEFENSE.md#literature-references-v2v-link-duration)).
- `p_los_sensitivity.png` — mean node degree vs density at LOS decay multipliers `0.5x / 1.0x / 1.5x / 2.0x` (`k=5`); degree and breaks stay strictly increasing with density at every multiplier.
- `p_los_sensitivity_duration.png` — closed-link duration vs density across the same multipliers; low density is shortest at every multiplier, but the medium/high order swaps at `2.0x` (a boundary condition of the selection effect).
- `topology.gif` — 48-frame, 12 s animation (60 s simulated highway flow at 4 fps) visualizing vehicle lanes and active V2V link arcs.
- `topology_k_comparison.gif` — Three-panel animation: low density / high density / high density with soft-decision receiver. Shows density degrades topology, and receiver quality recovers it.
- `topology_iso_city.mp4` (+ `topology_iso_city_poster.png`) — 2.5D isometric city map, embedded in `results.html` Section 05 (second card of the "Videos" gallery). True 2:1 isometric projection (`sx = (x−y)·cos30`, `sy = (x+y)·sin30 − z`), top-down 3/4 view, drawn back-to-front by `x+y`. The city (block grid, parks, extruded buildings, river, side avenues with no cars) is a decorative backdrop; the real simulation is the one straight 2-lane highway with same-direction traffic, drawn as a diagonal strip (seed 42, 600 steps; panels A/B/C = low k=1, high k=1, high k=5 side by side). Blue = viable rx, orange = held by `k`-step NLOS persistence. Arcs are limited to the ~800 m camera window (links over 500 m faded); HUD counts are network-wide. Pure 2D Pillow drawing piped to `ffmpeg` (H.264). 1280×720, every 3rd step shown and held 2 frames: 400 frames at 24 fps (16.7 s, ~8.9 MB). A visualization of an existing result, not a new result. Regenerate with `python scripts/render_iso_city.py` (`--preview 300` writes one PNG; requires `ffmpeg`; asserts `active_links` against the saved `metrics.csv` at every step).
- `topology_3d_perspective.mp4` (+ `topology_3d_perspective_poster.png`) — True 3D perspective city/highway scene rendered offline from the simulation data (seed 42, 600 steps, panels A/B/C = low k=1, high k=1, high k=5), embedded in `results.html` Section 05 as the first card of the "Videos" gallery, next to the isometric map. Decorative city backdrop (neutral grey buildings, trees, streetlights, side avenues with no cars); the real simulation is the straight 2-lane co-flowing highway; blue = viable rx, orange = `k`-step NLOS persistence; arcs are window-limited (~850 m camera window, links > 500 m faded), HUD is network-wide; `active_links` cross-checked against `metrics.csv` at every step. Visualization of an existing result, not a new result. 1280×720, every 3rd step held 2 frames: 400 frames at 24 fps (16.7 s, ~6.4 MB). Rendered with Three.js in headless Chromium (software WebGL via ANGLE/SwiftShader), PNG frames encoded by `ffmpeg` (H.264); `results.html` itself runs no JavaScript. Regenerate with `.venv/bin/python scripts/render_3d_perspective.py` (`--preview 300` writes one PNG). Render-time-only dependencies, not in `requirements.txt`: Playwright (`pip install playwright`; the script uses a cached Playwright Chromium/headless shell or system Chrome, or pass `--browser PATH`) and `ffmpeg`. Three.js r188 is vendored in `scripts/vendor/three/` (MIT); every page request during rendering is served from `scripts/`, any other request is aborted.
- `topology_3d_matplot.mp4` (+ `topology_3d_matplot.png`) — earlier matplotlib mplot3d version, no longer embedded in `results.html` (the script writes `topology_3d.mp4` / `topology_3d_poster.png`; kept here under the `_matplot` names): pre-rendered stylised 3D city scene of the same three panels as `topology_k_comparison.gif` (car-shaped vehicles on an asphalt road with lane markings, between decorative buildings, roadside trees and streetlights under a sky/skyline; links as arcs (beams) above the road; blue = viable rx, orange = held by `k`-step NLOS persistence), 1280×720, 600 frames at 24 fps (25 s, ~14.0 MB). A visualization of the existing mechanism, not a new result. Regenerate with `python scripts/render_3d_demo.py` (requires `ffmpeg`; asserts `active_links` against the saved `metrics.csv` at every step).
- `multi_seed_breaks.png` — Grouped bars (`k=1` vs `k=5`) of total link breaks across 10 seeds (`mean ± std`), confirming strict monotonicity at every passing seed.
- `multi_seed_degree.png` — Grouped bars (`k=1` vs `k=5`) of mean node degree across 10 seeds (`mean ± std`), showing tight seed-to-seed variance.
- `multi_seed_duration.png` — Grouped bars (`k=1` vs `k=5`) of mean closed-link duration across 10 seeds (`mean ± std`; `n_seeds=10` at low/medium, `n_seeds=9` at high with `seed=161` excluded), showing the `k=5` selection-effect reversal holds across all 9 complete 3-density seeds.

</details>

## Assumptions and limitations

See [DEFENSE.md](DEFENSE.md) for parameter justifications, validation checks, and stated modeling limitations (binary per-step LOS/NLOS transition, single-transmitter link budget without MAC interference, end-of-run right-censoring in `links.csv`, and deterministic GIF replay from `--seed` via `vanet_sim/sim.py` cross-checked against saved `metrics.csv` `active_links` at every step). Frozen presentation tables live in [RESULTS.md](RESULTS.md).

## CLI flags

- `--density {low,medium,high,all}` — traffic density regime (default: `all`).
- `--environment {urban,highway,all}` — propagation clutter regime (default: `urban`).
- `--steps INT` — discrete timesteps of `DT_S = 0.25` s (default: `600`).
- `--seed INT` — seed for explicit `numpy.random.Generator` instances (default: `42`).
- `--mode {idm,debug}` — IDM car-following or constant-speed control mode (default: `idm`).
- `--out-dir PATH` — output directory for CSVs and figures (default: `./output/`).
- `--visualize-only` — skip simulation and re-render figures from existing CSVs in `--out-dir`.

## Repository layout

```text
.
├── DEFENSE.md
├── README.md
├── RESULTS.md
├── pytest.ini
├── requirements.txt
├── results.html
├── scripts/
│   ├── render_3d_demo.py
│   ├── render_iso_city.py
│   ├── render_3d_perspective.py
│   ├── perspective/{scene.html,scene.js}
│   └── vendor/three/   (three.js r188, MIT; render-time only)
├── figures/
├── output/
│   ├── {low,medium,high}/{metrics.csv,links.csv}
│   ├── highway/{low,medium,high}/{metrics.csv,links.csv}
│   ├── k5/high/{metrics.csv,links.csv}
│   ├── multi_seed_results.csv
│   ├── multi_seed/
│   └── *.png, *.gif
├── tests/
│   ├── test_channel.py
│   ├── test_density_sweep.py
│   ├── test_main.py
│   ├── test_metrics.py
│   ├── test_mobility.py
│   ├── test_topology.py
│   └── test_visualize.py
└── vanet_sim/
    ├── __init__.py
    ├── __main__.py
    ├── channel.py
    ├── config.py
    ├── metrics.py
    ├── mobility.py
    ├── sim.py
    ├── topology.py
    ├── vehicle.py
    └── visualize.py
```

The `submission/` folder packages the exact academic submission tree above (`SKILL.md`, `POINTOUT.md`, and `PRESENTATION.md` remain in the development repository root only).

## References

- **[RFC 9365]** IETF. IPv6 Wireless Access in Vehicular Environments (IPWAVE): Problem Statement and Use Cases: RFC 9365[S/OL]. (2023-03)[2026-12-24]. https://www.rfc-editor.org/rfc/rfc9365.
