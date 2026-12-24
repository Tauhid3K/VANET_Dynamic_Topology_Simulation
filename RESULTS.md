# RESULTS — Frozen Numbers

## Density sweep: k=1 baseline (600-step IDM, urban, seed=42)
| Density | Spacing (m/lane) | n | Breaks | Closed duration (s) | Mean degree |
|---|---|---|---|---|---|
| Low | 500 | 12 | 2,835 | 1.13 | 3.73 |
| Medium | 150 | 40 | 40,473 | 0.80 | 11.52 |
| High | 100 | 60 | 96,226 | 0.63 | 14.80 |

Closed duration includes links that actually closed during the run and excludes links still active at the final step. `links.csv` also records those end-of-run active links as right-censored with `death_step = final_step`.

## Density sweep: k=5 receiver persistence (600-step IDM, urban, seed=42)
| Density | Breaks | Closed duration (s) | Mean degree |
|---|---:|---:|---:|
| Low | 2,072 | 1.33 | 4.01 |
| Medium | 17,124 | 2.23 | 14.83 |
| High | 34,190 | 2.53 | 22.01 |

## Control run (200-step fixed-speed, urban, seed=42)
| Density | Breaks | Duration (s) | Mean degree |
|---|---|---|---|
| Low | 861 | 0.78 | 3.69 |
| Medium | 14,919 | 0.63 | 11.10 |
| High | 33,070 | 0.54 | 14.44 |

Both runs preserve ordering; IDM absolute magnitudes ~3x higher (longer
run + relative-velocity churn).

## Environment comparison (600-step IDM, seed=42)
| Density | Urban degree | Highway degree | Delta | Delta% |
|---|---|---|---|---|
| Low | 3.73 | 3.89 | +0.16 | +4.3% |
| Medium | 11.52 | 13.50 | +1.98 | +17.2% |
| High | 14.80 | 19.07 | +4.27 | +28.9% |

Mechanism: Because `p_los_urban = exp(-35*rho)` and `p_los_highway = exp(-15*rho)` both decay toward zero, their absolute difference peaks at intermediate density rather than diverging indefinitely. Across the tested density levels (`low`, `medium`, `high`), highway V2X sustains higher mean degree than urban (`+0.16`, `+1.98`, `+4.27` links/vehicle, or `+4.3%`, `+17.2%`, `+28.9%`), because `decay_urban > decay_highway`.

## p_los decay sensitivity (600-step IDM, urban, k=5, seed=42)
| LOS decay multiplier | 0.5x | 1.0x | 1.5x | 2.0x |
|---|---|---|---|---|
| Mean degree (high) | 23.01 | 22.01 | 20.31 | 18.27 |

Breaks and mean degree are strictly increasing low < medium < high at every multiplier.
Closed-duration ordering is high > medium > low at 0.5x, 1.0x, 1.5x but
medium > high > low at 2.0x, so the medium/high order is decay-dependent (a
boundary condition of the selection effect, not a refutation);
low density is the shortest at every multiplier. 1.0x row equals the k=5 baseline.

## Multi-seed robustness (600-step IDM, urban, 10 seeds; `seed=161` skipped at `high` for count-lock drift=2)
| k | Density | n_seeds | Breaks (mean ± std) | Mean degree (mean ± std) | Closed duration (mean ± std, s) | All-links duration (mean ± std, s) |
|---|---|---:|---:|---:|---:|---:|
| 1 | Low | 10 | 2,622 ± 155 | 3.71 ± 0.04 | 1.17 ± 0.07 | 1.26 ± 0.08 |
| 1 | Medium | 10 | 42,136 ± 880 | 11.26 ± 0.13 | 0.75 ± 0.02 | 0.80 ± 0.03 |
| 1 | High | 9 | 96,642 ± 669 | 14.67 ± 0.14 | 0.63 ± 0.01 | 0.68 ± 0.01 |
| 5 | Low | 10 | 1,830 ± 167 | 4.00 ± 0.07 | 1.60 ± 0.20 | 1.95 ± 0.20 |
| 5 | Medium | 10 | 16,610 ± 415 | 14.86 ± 0.07 | 2.29 ± 0.08 | 2.63 ± 0.07 |
| 5 | High | 9 | 33,249 ± 466 | 21.98 ± 0.05 | 2.62 ± 0.04 | 2.91 ± 0.04 |

At low and medium density, 10/10 seeds pass (`n_seeds=10`). At high density, 9/10 seeds pass; `seed=161` failed the ±1 count-lock invariant by 2 vehicles and was excluded rather than relaxing the invariant (`n_seeds=9`). Across the 9 complete 3-density seeds, breaks and mean degree are strictly monotone increasing (`low < medium < high`) at both `k=1` and `k=5`; closed duration is `low > medium > high` in 9/9 complete seeds at `k=1` and reversed (`high > medium > low`) in 9/9 complete seeds at `k=5`. Full summary: `output/multi_seed_results.csv`.

## Key channel facts
- 5.9 GHz, Tx 23 dBm, Rx sensitivity -90 dBm -> 113 dB link budget.
- LOS horizon 690 m; NLOS horizon 153 m.
- IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a modeling simplification, not a claim about real-world link duration (see [DEFENSE.md](DEFENSE.md#literature-references-v2v-link-duration)); relative ordering is the result.

## Reproducibility
Full command: python -m vanet_sim --density all --environment all --steps 600 --seed 42
Runtime: about 28 s on the reviewed environment. Outputs: 6 metrics.csv, 6 links.csv, and 5 base/environment figures. The README documents the additional command for receiver and sensitivity figures.
