# Scope, Limitations & Future Work

Internal development instructions — not part of the academic submission.

## What This Project IS
A lightweight, first-principles Python simulation of **VANET dynamic topology** coupling 1D multi-lane IDM highway mobility with density-dependent 5.9 GHz V2X LOS/NLOS signal attenuation and configurable soft-decision receiver fade persistence (`k`). Emphasis is on physical mechanism isolation, transparent parameter calibration, reproducible CSV/figure artifacts, and statistical validation across traffic densities, environments, decay multipliers, and random seeds.

## Stated Limitations
1. **Per-step discrete LOS/NLOS channel decisions**: Under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (`rx_power_dbm < -90.0 dBm`, e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, an in-range link tolerates up to `k - 1` consecutive NLOS/low-signal steps before closing on the `k`-th step. Simulated closed-link durations (`0.5–2.5 s`) remain shorter than the IETF RFC 9365 order-of-magnitude DSRC highway estimate (`~15–30 s`), so the primary scientific result is relative ordering across densities and receiver persistence rather than absolute real-world link lifetime.
2. **Sharp transition band between NLOS and LOS horizons (`152.5 m` vs. `690.5 m`)**: Because the deterministic NLOS horizon (`152.52 m`) lies well below the deterministic LOS horizon (`690.47 m`), link survival for vehicle pairs separated by `153–690 m` depends directly on the per-step `p_los(local_density, environment)` draw and receiver persistence `k`, rather than spatially correlated obstacle geometry.
3. **No multi-transmitter interference**: Link existence is defined by single-transmitter received power meeting `RX_SENSITIVITY_DBM` (`-90.0 dBm`). Co-channel interference affects packet SINR and MAC throughput, which are separate from physical link availability.
4. **Right-censored active links at end of run**: Per-step `mean_link_duration_s` in `metrics.csv` averages closed links only; links still active at `final_step` are flushed to `links.csv` with `death_step = final_step`, meaning their true lifetimes are greater than or equal to the recorded window duration.
5. **Single-hop link topology only**: The simulator measures pairwise V2V link existence, node degree, link break counts, and link lifetimes; it does not simulate multi-hop packet forwarding, routing tables, or MAC contention.

## Out of Scope for the Current Submission (Stated Future Work)
- **Full 5G NR / LTE-V2X / MAC / routing protocol stack**: The current simulator models the physical link-existence topology layer only; HARQ, MIMO beamforming, sidelink SPS MAC scheduling, and multi-hop routing protocols (AODV, GPSR, DSR) are future work.
- **SUMO / OMNeT++ / Veins co-simulation**: A self-contained 1D multi-lane highway isolates the causal `local density -> p_los` mechanism without external simulator coupling; 2D urban street grids and signalized intersection dynamics are future work.
- **Concurrent-transmission interference & SINR**: Link survival is evaluated from single-transmitter path loss against receiver sensitivity; co-channel interference, hidden-node collisions, and throughput capacity modeling are future work.
- **Machine learning & surrogate models**: This repository is an explicit mechanism-modeling study; neural channel surrogates and reinforcement-learning topology or power control are future work.
- **Web application / live GUI dashboard**: Current deliverables are a deterministic CLI, 12 publication-quality PNG/GIF figures, and a static zero-JavaScript `results.html` report; interactive browser simulation runners or REST backends are future work.
- **OpenStreetMap ingestion, multi-hop clustering, and platooning**: Real-world road-network geometry, multi-hop connected-component tracking, cluster-head election, and cooperative adaptive cruise control (CACC) platooning are future work.

## Coding Conventions & Regression Contract
- **Explicit RNG injection**: Do NOT use global mutable RNG state, `random.random()`, or module-level `numpy.random` calls — pass an explicit `numpy.random.Generator` seeded from `--seed`.
- **Explicit SI/RF units**: Do NOT mix SI and non-SI units or omit unit suffixes (`_m`, `_s`, `_mps`, `_mps2`, `_ghz`, `_db`, `_dbm`) on dimensional variables.
- **Centralized parameters**: Do NOT hardcode magic numbers inside module functions — all physical, mobility, timing, and plotting constants reside in `vanet_sim/config.py`.
- **Diagnostics & error handling**: Library modules emit operational messages through Python `logging` rather than `print`; Do NOT silently swallow exceptions (`except: pass`).
- **Scientific & data-integrity invariants**:
  - Do NOT cache a single LOS/NLOS draw for the lifetime of a vehicle pair — channel state is drawn independently per candidate pair per timestep.
  - Do NOT replace local-density-dependent `p_los(local_density, environment)` with a constant or distance-only function, or replace log-distance path loss with a hard range cutoff.
  - Do NOT subsample candidate vehicle pairs inside `MAX_RANGE_M` — full pairwise evaluation within the `1500 m` horizon preserves exact degree and link-break counts.
- **Dependencies**: Current dependencies: `numpy`, `matplotlib`, `pandas`, `pillow`, `pytest`. New dependencies are allowed if they do not break the 47-test suite or change frozen results.
- **Module tree**: Current module tree (`vanet_sim/` and `tests/`) is the baseline contract; restructuring is allowed if all tests and the CLI contract are preserved.

## When to Re-Run Validation
- **Changing `config.py` defaults**: Re-run the full 47-test suite (`.venv/bin/python -m pytest tests/ -v`), re-run the 60-run multi-seed sweep, regenerate all 12 figures and `results.html`, and update frozen tables in `RESULTS.md`, `DEFENSE.md`, `README.md`, and `PRESENTATION.md`.
- **Adding a new figure or CLI flag**: Add corresponding automated tests in `tests/test_visualize.py` or `tests/test_main.py`, and update `README.md` and `SKILL.md`.
- **Any test failure**: Diagnose and fix the underlying model or code defect; Do NOT weaken a failing test assertion or physical invariant (such as `+/-1` count-lock or no-collision spacing) to force green tests.

## Style
Keep documentation concise and mechanism-focused: state physical causes alongside numerical outputs (for example, link breaks rise with vehicle density because lower local `p_los` increases sub-sensitivity NLOS steps in the `153–690 m` transition band).
