# Model Validation and Limitations

## Headline result
The primary headline is the robust increase in breaks and mean degree with density, which holds across receiver persistence settings. The `k=1` hard-decision baseline has closed-link durations `1.13 → 0.80 → 0.63` s, while `k=5` gives `1.33 → 2.23 → 2.53` s. This duration reversal occurs because persistence changes which links enter the closed sample. At `(low, k=5)`, 98.1% of closures are shadowing-related; the out-of-range fringe spikes alone are 62.5% and average 0.34 s. Meanwhile, total breaks at `k=5` (`2,072 → 17,124 → 34,190`) and mean degree (`4.01 → 14.83 → 22.01`) remain strictly increasing.

> Mean V2V link duration decreases monotonically with vehicle density at fixed speed (`0.78` s low → `0.63` s medium → `0.54` s high for closed links at `k=1`; `1.25` s → `0.73` s → `0.64` s including end-of-run right-censored links, alongside `861` → `14,919` → `33,070` link breaks over 200 steps at 25.0 m/s, `seed=42`), because local density lowers `p_los`, and the resulting NLOS penalty (>12 dB) removes links that LOS would have sustained.

Figures: break_rate_vs_density.png (topology churn), duration_histogram_low_vs_high.png (duration shift), mean_degree_timeseries.png (steady-state stability), environment_comparison.png (urban vs highway), duration_vs_k.png (receiver NLOS persistence), topology.gif (60 s churn animation), topology_k_comparison.gif (3-panel persistence recovery).

- **Fixed-speed 200-step control**: breaks `861 / 14,919 / 33,070`, durations `0.78 / 0.63 / 0.54` s
- **600-step IDM (figures)**: breaks `2,835 / 40,473 / 96,226`, durations `1.13 / 0.80 / 0.63` s

Both runs preserve the ordering. The absolute magnitudes differ because the IDM run is 3x longer (more time for links to close) and includes relative-velocity churn. The relative ordering is the result; the absolute magnitudes are run-specific.

Environment axis: at equal density, highway V2X sustains higher mean degree than urban V2X because `p_los(highway) > p_los(urban)`. This is a second independent result from the same model, not a separate experiment.

Receiver persistence axis: mean link duration rises with receiver NLOS persistence `k`. At `k=1` (hard decision), high-density mean duration is `0.63` s. At `k=5` (soft decision, holds through 4 consecutive NLOS draws = `1.0` s at `DT_S = 0.25` s), it reaches `2.53` s. IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a modeling simplification and a contrast, not a validation or a claim about real-world link duration. (See Limitation #4 below.)

Note the plateau: beyond `k≈5`, NLOS-persistence gains show diminishing returns and saturate by `k≈10` (`2.63` s), **not** because closures become mobility range exits (true `d_max_LOS` range exits are only `0.2%` of closures, with mean `|dv| = 1.65` m/s implying a `~418.5` s range-exit timescale), but because closures remain fade-dominated (`95.6%` are Gaussian shadowing fades near the ~650–750 m threshold fringe, mean closure distance `714.5` m, where `k`-persistence does not shield out-of-range spikes or negative-margin LOS shadowing draws).

Boundary-despawn finding: at `k=10`, `958` links (`3.2%` of closures, mean duration `36.06` s) survive until a vehicle reaches the 3 km road boundary and despawns. They are the longest-lived links in the system, about `122x` the mean duration of the `~0.30` s fringe shadowing flickers that make up most closures, and `~0.09x` the `~418` s kinematic range-exit timescale for co-flowing traffic (mean `|dv| = 1.65` m/s), so their lifetime is bounded by road transit, not by the channel. At 25 m/s, 36.06 s is about 900 m of travel, more than the 690 m LOS horizon, and the road boundary, not range exit, is what closes them. (The pair forms somewhere along the road, so this is a mean partial crossing; a full 3 km crossing would take about 120 s.) This is the true mobility-limited population.

Sensitivity to the `p_los` decay rate (`k=5`, urban, `seed=42`, 600-step IDM; urban decay scaled by `0.5x / 1.0x / 1.5x / 2.0x`, config defaults unchanged): total link breaks and mean degree stay strictly increasing with density at every multiplier (mean degree at high density `23.01 / 22.01 / 20.31 / 18.27`). The closed-duration ordering is **not** identical at every multiplier: it is `high > medium > low` at `0.5x`, `1.0x`, `1.5x` but `medium > high > low` at `2.0x` (`2.39` vs `2.29` s), so the medium/high order is decay-dependent. This is a boundary condition of the selection effect, not a refutation of it. What is stable is that low density has the shortest closed duration at every multiplier. This is consistent with the selection-effect reading (closed duration depends on which links are in the closed sample), and it is a further reason to lead with breaks and degree, not closed duration.

Figure: `topology_k_comparison.gif` — three panels (`low k=1`, `high k=1`, `high k=5`) on the same time axis. The visual shows that receiver persistence at `k=5` largely restores the link stability that high density destroys, confirming the `duration_vs_k` curve visually.

## Parameter justifications
| Param | Value | Source / rationale |
|---|---|---|
| Carrier frequency | 5.9 GHz | Dedicated ITS / C-V2X sidelink band. |
| Transmit power / sensitivity | 23 dBm / -90 dBm | 113 dB link budget used by the calibrated link thresholds. |
| LOS / NLOS path-loss exponents | 2.0 / 2.5 | Free-space-like LOS decay with steeper NLOS attenuation. |
| LOS / NLOS intercepts | 40.8 / 43.0 dB | Calibrated to deterministic horizons of 690.5 m LOS and 152.5 m NLOS. |
| Shadowing standard deviation | 2.0 dB | Zero-mean Gaussian shadowing per link and timestep. |
| Urban / highway LOS decay | 35 / 15 m | Exponential local-density blockage model; highway decays more slowly. |
| Road / lanes / timestep | 3,000 m / 2 / 0.25 s | Straight two-lane road; 600 steps represent 150 s. |
| Density spacing / vehicle counts | 500/150/100 m per lane; 12/40/60 | Count targets derived from road length and lane count. |

## Validation checks
| Check | Expected | Actual | Pass |
|---|---|---|---|
| PL monotonic in distance | strictly increasing for LOS and NLOS | Verified from 50 to 1,000 m; LOS/NLOS horizons 690.5/152.5 m | Pass |
| Stationary → long links | continuous lifetime > 100 s | 149.75 s at 40 m over a 150 s run | Pass |
| At low density, `mean_degree` is in (1, 5) — links exist but are sparse, confirming the low regime is inside the measurable band, not below it | (1, 5) | 3.73 (IDM) / 3.69 (fixed) | Pass |
| p_los decreasing in density | strictly decreasing for positive density increments | Verified from `p_los = exp(-decay * rho)` for both configured environments | Pass |

## Why not SUMO/Veins

SUMO/Veins would add a full traffic and network co-simulation stack, while this course project isolates how local vehicle density and propagation assumptions affect pairwise V2V topology. The lightweight IDM road model keeps mobility, channel, and link-lifecycle mechanisms visible and reproducible without adding protocol behavior that is outside the stated scope. A SUMO/Veins comparison would be useful future validation, but it is not required to answer the current modeling question.

## Mechanism sentences per figure
- Break rate vs density: more candidate vehicle pairs raise instantaneous degree, while denser midpoint windows lower LOS probability and create more link breaks.
- Duration histogram: under the `k=1` hard-decision baseline, a link closes on the first step without viable received power (`rx_power_dbm < -90` dBm, such as an NLOS draw beyond `152.5` m), shifting high-density closed links toward shorter lifetimes.
- Degree time series: separated run means show that the three count-locked density regimes retain distinct connectivity levels over the 150 s simulation.

## Selection effect in closed-link duration (k>=3)

At `(low, k=5)`, 2,033 of 2,072 closures (98.1%) are shadowing-related: 1,295 (62.5%) are out-of-range spikes with mean duration 0.34 s, and 738 (35.6%) are in-range faded-LOS closures with mean duration 1.83 s. Their combined mean is 0.88 s; 0.30 s describes only the out-of-range spike population. At `(high, k=5)`, 937 links close at road-boundary despawn (mean duration 19.6 s; at `k=10`, 958 such links average 36.1 s). There are 5,463 high-density closures after a prior four-step NLOS streak at `k=5`; 5,159 actually close on a fifth NLOS draw and 304 close on a LOS draw with received power below sensitivity. The reversal of the closed-duration ordering is a composition change, not a mechanism reversal. Total breaks and mean degree remain strictly monotone at every tested `k`.

## Limitations (stated, not hidden)

1. **Binary LOS/NLOS transition in 153–690 m band.** NLOS horizon (153 m)
   is well below LOS horizon (690 m), so under `k=1` link survival for pairs
   separated by 153–690 m depends on each per-step Bernoulli draw from
   `p_los(density)` and shadowing (while `k > 1` tolerates up to `k-1`
   consecutive NLOS/low-signal steps). This sharpens the mechanism the model
   measures, though it is sharper than a continuous physical-layer channel.
   Deliberate modeling choice.

2. **No interference.** Link existence is single-transmitter received power.
   Interference affects throughput, not topology; throughput is out of scope.

3. **Right-censored links at end of run.** Links still active at final_step
   are flushed to links.csv with death_step = final_step. Their true
   durations are ≥ reported. Standard survival-analysis convention.

4. **Absolute link durations (0.5–2.5 s) are much shorter than the IETF RFC 9365 order-of-magnitude estimate.**
   IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds
   (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365].
   This is an order-of-magnitude estimate, not measured V2X data; moreover, the IETF source is
   DSRC-based and is an analytical estimate, not a 5G/V2X measurement, so the comparison is
   order-of-magnitude only. The simulated link durations in this project (0.5-2.5 s) are much
   shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable
   signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up
   to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This
   is a modeling simplification, not a claim about real-world link duration, and the simulation is
   shorter than the order-of-magnitude estimate, consistent with the binary-channel simplification
   (not a validation). The headline result is the relative ordering across densities
   (`0.78` → `0.63` → `0.54` s at `k=1` fixed speed; breaks and degree monotone across every `k`),
   not the absolute magnitude.

   **Full citation [RFC 9365]:**
   IETF. IPv6 Wireless Access in Vehicular Environments (IPWAVE): Problem Statement and Use Cases: RFC 9365[S/OL]. (2023-03)[2026-12-24]. https://www.rfc-editor.org/rfc/rfc9365.

5. **Density levels are defined by per-lane target spacing (500/150/100 m/lane -> 12/40/60 vehicles)**,
   not arbitrary vehicle counts, so all three levels exercise the LOS/NLOS
   transition mechanism. A low-density level at >690 m spacing was rejected
   because no pair would ever be in the LOS horizon and the link statistics
   would be noise. High at 100 m/lane is the densest configuration that stays
   below IDM jam capacity at 21.5 m/s, so count-lock holds there. A denser
   high (50 m/lane) was rejected because the lane saturated and the test
   correctly failed.

## Mobility model validation
- IDM no-collision across 600 steps at low, medium, and high density (multi-lane) and
  single-lane fast-approach braking.
- Count-lock: n_vehicles within ±1 of target across low/medium/high
  (steady state, 300-step window).
- Spatial uniformity: 10-bin vehicle-step counts at medium density (`n = 40`)
  have max/mean = 1.060 (no spawn clustering artifact).
- Determinism: same seed → identical positions after 100 steps.
- Conservation: total_spawned − total_despawned == n_vehicles.

## Multi-seed robustness

Ten seeds (`[42, 1, 7, 13, 99, 2024, 314, 271, 161, 2718]`, 600-step IDM, urban, `k in {1, 5}`) were run via `iter_simulation_steps` into `output/multi_seed/` (`output/multi_seed_results.csv`, without altering frozen baseline CSVs). At low and medium density, 10/10 seeds pass (`n_seeds=10`). At high density, 9/10 seeds pass; `seed=161` failed the ±1 count-lock invariant by 2 vehicles and was excluded rather than relaxing the invariant (`n_seeds=9`).

| `k` | Density | `n_seeds` | Total breaks (`mean ± std`) | Mean degree (`mean ± std`) | Closed duration (`mean ± std`, s) | All-links duration (`mean ± std`, s) |
|---|---|---:|---:|---:|---:|---:|
| `1` | Low | 10 | `2,622 ± 155` | `3.71 ± 0.04` | `1.17 ± 0.07` | `1.26 ± 0.08` |
| `1` | Medium | 10 | `42,136 ± 880` | `11.26 ± 0.13` | `0.75 ± 0.02` | `0.80 ± 0.03` |
| `1` | High | 9 | `96,642 ± 669` | `14.67 ± 0.14` | `0.63 ± 0.01` | `0.68 ± 0.01` |
| `5` | Low | 10 | `1,830 ± 167` | `4.00 ± 0.07` | `1.60 ± 0.20` | `1.95 ± 0.20` |
| `5` | Medium | 10 | `16,610 ± 415` | `14.86 ± 0.07` | `2.29 ± 0.08` | `2.63 ± 0.07` |
| `5` | High | 9 | `33,249 ± 466` | `21.98 ± 0.05` | `2.62 ± 0.04` | `2.91 ± 0.04` |

Across the 9 complete 3-density seeds, breaks and mean degree are strictly monotone in density at every seed and every `k`. Mean closed duration at `k=5` shows the selection-effect reversal (`high > medium > low`) in **9/9** complete seeds (`0/9` `medium > high > low`, `0/9` other), while `k=1` remains strictly decreasing (`low > medium > high`) in **9/9** complete seeds — confirming that neither the headline monotonicity nor the `k=5` duration reversal is a single-seed artifact.

## Literature references (V2V link duration)

IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions: ~30 s at ~1 km range and 100 km/h, ~15 s at ~500 m range and 100 km/h) [RFC 9365]. This is a DSRC-based analytical order-of-magnitude estimate, not measured V2X data and not a 5G/V2X measurement. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k=1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k-1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a contrast due to modeling simplification, not a validation or a claim about real-world link duration.

- **[RFC 9365]** IETF. IPv6 Wireless Access in Vehicular Environments (IPWAVE): Problem Statement and Use Cases: RFC 9365[S/OL]. (2023-03)[2026-12-24]. https://www.rfc-editor.org/rfc/rfc9365.

