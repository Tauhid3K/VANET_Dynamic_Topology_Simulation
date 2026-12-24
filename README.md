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

`output/multi_seed_results.csv` schema: `k, density, metric, mean, std, min, max, n_seeds` (24 rows: 2 `k` × 3 densities × 4 metrics `breaks`, `degree`, `duration_closed`, `duration_all`).

> **Submission & Git-tracked CSV note:** `.gitignore` tracks the 15 primary CSVs under `output/` (`output/{low,medium,high}/`, `output/highway/{low,medium,high}/`, `output/k5/high/`, and `output/multi_seed_results.csv`, ~13.2 MB) so every main-section CSV link in [results.html](results.html) resolves on a clean clone, while excluding the 84 MB `output/multi_seed/` per-seed bulk directory (120 files). Run the multi-seed command above to populate `output/multi_seed/` locally (or include `output/multi_seed/` when packaging an offline zip archive).

## Figures

- `break_rate_vs_density.png` — stacked bar panels showing total link breaks and mean node degree rising together across `low`, `medium`, and `high` density.
- `duration_histogram_low_vs_high.png` — overlaid normalized closed-link duration distributions showing the leftward shift from `low` (`1.13` s mean) to `high` (`0.63` s mean).
- `mean_degree_timeseries.png` — per-step node degree traces confirming stable, well-separated steady states (`3.73`, `11.52`, `14.80` links/vehicle).
- `environment_comparison.png` — highway vs. urban mean node degree across densities illustrating the `p_los(density, environment)` second axis (`+28.9%` at high density).
- `duration_vs_k.png` — high-density closed-link mean duration across receiver NLOS persistence `k in {1, 2, 3, 5, 10}`, rising from `0.63` s (`k=1`) to `2.53` s (`k=5`) and saturating at `2.63` s (`k=10`). IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a modeling simplification, not a claim about real-world link duration (see [DEFENSE.md](DEFENSE.md#literature-references-v2v-link-duration)).
- `p_los_sensitivity.png` — mean node degree vs density at LOS decay multipliers `0.5x / 1.0x / 1.5x / 2.0x` (`k=5`); degree and breaks stay strictly increasing with density at every multiplier.
- `p_los_sensitivity_duration.png` — closed-link duration vs density across the same multipliers; low density is shortest at every multiplier, but the medium/high order swaps at `2.0x` (a boundary condition of the selection effect).
- `topology.gif` — 48-frame, 12 s animation (60 s simulated highway flow at 4 fps) visualizing vehicle lanes and active V2V link arcs.
- `topology_k_comparison.gif` — Three-panel animation: low density / high density / high density with soft-decision receiver. Shows density degrades topology, and receiver quality recovers it.
- `multi_seed_breaks.png` — Grouped bars (`k=1` vs `k=5`) of total link breaks across 10 seeds (`mean ± std`), confirming strict monotonicity at every passing seed.
- `multi_seed_degree.png` — Grouped bars (`k=1` vs `k=5`) of mean node degree across 10 seeds (`mean ± std`), showing tight seed-to-seed variance.
- `multi_seed_duration.png` — Grouped bars (`k=1` vs `k=5`) of mean closed-link duration across 10 seeds (`mean ± std`; `n_seeds=10` at low/medium, `n_seeds=9` at high with `seed=161` excluded), showing the `k=5` selection-effect reversal holds across all 9 complete 3-density seeds.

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
