# Model & Implementation Reference

Internal development instructions — not part of the academic submission.

## Project Overview
The VANET Dynamic Topology Simulator is a lightweight, self-contained Python model of **dynamic connectivity in Vehicular Ad-Hoc Networks (VANETs)** that couples three layers:
1. **Road-constrained vehicular mobility** — 2-lane, 3,000 m 1D unidirectional highway governed by the Intelligent Driver Model (IDM) with count-locked boundary respawning.
2. **Density-dependent 5.9 GHz V2X signal attenuation** — dual-slope log-distance LOS/NLOS path loss with log-normal shadowing and local-density-dependent line-of-sight probability `p_los`.
3. **Pairwise topology & link-lifecycle tracking** — per-step link evaluation across all pairs within `MAX_RANGE_M`, configurable soft-decision NLOS fade persistence (`k`), exact link birth/death accounting (`links.csv`), and per-step graph statistics (`metrics.csv`).

The simulator produces deterministic CSV artifacts, 12 publication-quality PNG/GIF figures, and a static browsable report (`results.html`).

## Two Physical Coupling Mechanisms
1. **Pair separation -> path loss (`distance_m -> PL_state`)**: Longitudinal + lateral Euclidean separation determines deterministic log-distance attenuation (`N_LOS = 2.0`, `N_NLOS = 2.5`) plus zero-mean Gaussian shadowing (`SIGMA_DB = 2.0 dB`). At the 113.0 dB link budget (`23.0 dBm` Tx to `-90.0 dBm` Rx sensitivity), the deterministic LOS horizon is **690.5 m** (`690.47 m`) and the deterministic NLOS horizon is **152.5 m** (`152.52 m`).
2. **Local vehicle density -> line-of-sight probability (`rho_local -> p_los`)**: For each candidate pair, linear vehicle density `rho_local` (veh/m) is measured within `+/-100.0 m` (`LOCAL_DENSITY_RADIUS_M`) of the pair's longitudinal midpoint `(x_a + x_b) / 2` across all lanes, yielding `p_los = exp(-decay_env * rho_local)` with `LOS_DECAY_URBAN_M = 35.0 m` and `LOS_DECAY_HIGHWAY_M = 15.0 m`. Higher traffic density lowers `p_los`, converting links in the `153–690 m` transition band from LOS to sub-sensitivity NLOS.

## Module Tree

```text
vanet_sim/
├── __init__.py       # Package metadata
├── config.py         # Single source of truth for all RF, IDM, timing, and plotting constants
├── channel.py        # p_los, LOS/NLOS log-distance path loss, log-normal shadowing, rx_power_dbm
├── vehicle.py        # Vehicle dataclass and per-vehicle IDM acceleration/kinematic update
├── mobility.py       # Multi-lane 1D Road, uniform-lane count-locked spawn queue, step loop
├── topology.py       # TopologyManager, per-step LOS/NLOS draw, k-persistence, link lifecycle
├── metrics.py        # Per-step metrics.csv schema contract and row writer
├── sim.py            # Shared iter_simulation_steps generator used by CLI, sweeps, and GIFs
├── visualize.py      # Reproducible matplotlib PNG plots and PillowWriter GIF animations
└── __main__.py       # CLI entry point (python -m vanet_sim)
tests/
├── test_channel.py       # Path-loss monotonicity, horizons, p_los bounds, seeded shadowing
├── test_mobility.py      # IDM no-collision, +/-1 count-lock, spatial uniformity, conservation
├── test_topology.py      # Per-step redraw, lifecycle, right-censoring, k-persistence, no global RNG
├── test_density_sweep.py # Fixed-speed control sweep isolating p_los(density) churn
├── test_metrics.py       # Exact 8-column metrics.csv schema, cumulative closed duration, round-trip
├── test_visualize.py     # All 12 figures, out_dir I/O containment, 60-run multi-seed sweep (@slow)
└── test_main.py          # CLI flags, exit codes, --visualize-only, default full reproduction
```

## Modeling Rules (current baseline)
- **RF link budget**: Carrier frequency **5.9 GHz** (`CARRIER_FREQ_GHZ`), transmit power **23.0 dBm** (`TX_POWER_DBM`), receiver sensitivity **-90.0 dBm** (`RX_SENSITIVITY_DBM`), giving a **113.0 dB** maximum allowable path loss.
- **Dual-state path loss**: `PL_state(d) = 10 * n_state * log10(max(d, 1.0 m)) + 20 * log10(f_GHz) + C_state + shadowing_dB`, with `N_LOS = 2.0`, `C_LOS_DB = 40.8 dB` (deterministic horizon **690.5 m**) and `N_NLOS = 2.5`, `C_NLOS_DB = 43.0 dB` (deterministic horizon **152.5 m**, `+12.2 dB` NLOS penalty at 100 m). Shadowing is drawn from `N(0, 2.0 dB)` when a seeded RNG is supplied (`0.0 dB` when `rng=None`). Outer pair evaluation uses `MAX_RANGE_M = 1500.0 m` (`2.17x` the LOS horizon) so path loss (not hard range gating) decides link survival.
- **Density-dependent `p_los`**: Current model uses local midpoint vehicle density (`p_los = exp(-decay_env * rho_local)`, decreasing monotonically with local traffic density and steeper in urban than highway environments) rather than a constant or distance-only probability.
- **Per-step channel redraws & soft-decision persistence**: Current model draws LOS/NLOS independently per candidate pair per timestep (`DT_S = 0.25 s`) rather than caching a static state per vehicle pair. Under the `k=1` binary baseline (`LINK_NLOS_PERSISTENCE_K = 1`), a link closes on the first step with `rx_power_dbm < -90.0 dBm`; for `k > 1`, an existing link inside `d_max_LOS` survives up to `k - 1` consecutive low-signal NLOS steps before closing on the `k`-th step.
- **IDM mobility & spacing-defined densities**: Current model uses IDM car-following for longitudinal spacing on a `3,000 m`, 2-lane highway (`low = 12` vehicles at `500 m/lane`, `medium = 40` at `150 m/lane`, `high = 60` at `100 m/lane`), reserving constant-speed motion (`25.0 m/s`) exclusively for `--mode debug` control runs.
- **Explicit seeded RNG**: Current model threads an explicit `numpy.random.Generator` seeded from `--seed` through mobility, channel, topology, and visualization rather than calling global `random` or `numpy.random` state.

## Metrics Contract (exact column names)
- `metrics.csv`:
  `step, time_s, density_level, active_links, mean_degree, link_breaks, mean_link_duration_s, n_vehicles`
  (`mean_link_duration_s` reports the cumulative mean duration of **closed** links up to `step`, `0.0` prior to the first break, excluding end-of-run right-censored flushes.)
- `links.csv`:
  `link_id, veh_a, veh_b, birth_step, death_step, duration_s, mean_rx_dbm`
  (Closed links are written as they break; links still active at `final_step` are flushed at run end with `death_step = final_step` as right-censored observations.)

## Quality Bar
- Every public function carries a docstring stating physical inputs, outputs, and units.
- Dimensional identifiers carry explicit SI/RF unit suffixes (`_m`, `_s`, `_mps`, `_mps2`, `_ghz`, `_db`, `_dbm`).
- All physical, timing, and plotting parameters live in `vanet_sim/config.py` with one-line defense rationales.
- Bit-for-bit deterministic given `--seed` on a fixed NumPy/Python environment.
- Default full CLI reproduction (`--density all --environment urban --steps 600 --seed 42`) completes in `< 30 seconds` on a laptop CPU (`~19 s` across both environments).
- Automated test coverage verifies path-loss monotonicity, horizon regimes, `p_los` bounds, IDM collision freedom, `+/-1` steady-state count lock, spatial uniformity, `k`-persistence lifecycle, I/O containment, and 10-seed robustness.

## Definition of Done (Current Baseline Status)
- Clean CLI execution across single densities (`--density low|medium|high`), full density sweeps (`--density all`), and dual-environment runs (`--environment all`), plus `--visualize-only`.
- Exact `metrics.csv` and `links.csv` schemas verified via pandas round-trip tests, with 15 primary summary CSVs tracked in `output/` and aggregated multi-seed statistics in `output/multi_seed_results.csv`.
- **12 visual figures** synced in `figures/` (and `output/`):
  1. `break_rate_vs_density.png`
  2. `duration_histogram_low_vs_high.png`
  3. `mean_degree_timeseries.png`
  4. `topology.gif`
  5. `environment_comparison.png`
  6. `duration_vs_k.png`
  7. `topology_k_comparison.gif`
  8. `p_los_sensitivity.png`
  9. `p_los_sensitivity_duration.png`
  10. `multi_seed_breaks.png`
  11. `multi_seed_degree.png`
  12. `multi_seed_duration.png`
- **47 automated tests passing** (`46` fast tests in `python -m pytest tests/ -m "not slow"` + `1` slow 60-run multi-seed robustness test in `python -m pytest tests/ -v`, 0 warnings).
- Complete documentation set: `README.md`, `DEFENSE.md`, `RESULTS.md`, `PRESENTATION.md`, and static self-contained `results.html`.

## How to Extend
- **New channel model**: Replace or extend `vanet_sim/channel.py` (preserving explicit `rng: np.random.Generator | None` injection and `config.py` constants), update unit tests in `tests/test_channel.py`, and re-run the 60-run multi-seed sweep to regenerate `RESULTS.md` and figures.
- **New metric**: Extend `TopologyManager.update()` in `vanet_sim/topology.py` and `write_metrics_row()` in `vanet_sim/metrics.py`, then update the `metrics.csv` schema contract in `tests/test_metrics.py` and documentation tables.
- **New figure**: Add the rendering function to `vanet_sim/visualize.py` (consuming saved CSVs in `out_dir` or `sim.iter_simulation_steps`), wire it into `__main__.py` if CLI-generated, and add existence, out-of-`out_dir` write protection, and no-global-RNG coverage in `tests/test_visualize.py`.
- **New CLI flag**: Add argument parsing and exit-code-2 validation in `vanet_sim/__main__.py`, thread the option through `vanet_sim/sim.py`, and update `README.md` and `tests/test_main.py`.
