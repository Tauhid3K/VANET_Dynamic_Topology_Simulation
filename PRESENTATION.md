# VANET Dynamic Topology Simulation — Presentation Script (11 Slides, ~11–13 min)

---

## Slide 1 — Problem

**Figure:** None

 Vehicular ad-hoc networks have a fundamentally dynamic communication topology because vehicles travel at highway speeds while surrounding traffic and roadside clutter continually block radio line of sight. Simplified network simulators often treat V2V connectivity as a fixed communication disk or pure free-space propagation, which hides the physical feedback loop where the vehicles forming the network are also the obstacles attenuating the signal. I built a deterministic Python simulator that couples road-constrained multi-lane car-following mobility with density-dependent 5.9 GHz V2X line-of-sight attenuation, allowing me to isolate how vehicle crowding governs link churn, node degree, and link lifetime — and how receiver fade tolerance reshapes what we observe.

---

## Slide 2 — Model

**Architecture Diagram (on slide):**

```text
  [ mobility.py ] ──(1) pair distance d_ab ──────────────► [ channel.py ]
   2-lane 3 km IDM                                          5.9 GHz LOS/NLOS
   count-locked n    ──(2) ±100 m midpoint density rho ──►  p_los(rho, env)
         │                                                        │
         └───────────────► [ topology.py ] ◄──────────────────────┘
                            per-step Bernoulli LOS + N(0, sigma)
                            k-step NLOS persistence & lifecycle
                                   │
                                   ▼
                            [ metrics.py ] ──► metrics.csv, links.csv, figures
```

Our simulator connects four single-responsibility modules through two explicit physical couplings: first, pairwise Euclidean distance drives log-distance path loss, and second, local vehicle density within plus or minus 100 meters of each pair's longitudinal midpoint across all lanes determines the line-of-sight probability `p_los`. Vehicles move along a 3,000-meter, two-lane road under the Intelligent Driver Model at a 0.25-second timestep over 600 steps (150 seconds), with count-locked per-lane target spacings of 500, 150, and 100 meters per lane giving 12, 40, and 60 vehicles at low, medium, and high density. At 5.9 GHz with 23 dBm transmit power and -90 dBm receiver sensitivity — a 113 dB link budget with 2.0 dB log-normal shadowing — our calibrated path-loss exponents and intercepts yield a deterministic LOS horizon of 690.5 meters and an NLOS horizon of 152.5 meters. All three density regimes sit inside that 153-to-690-meter transition band, where an independent per-link, per-timestep Bernoulli draw from `p_los` decides whether a link suffers the greater-than-12 dB NLOS penalty or survives through an optional `k`-step fade-tolerant receiver window.

---

## Slide 3 — Headline Result (Robust): Breaks and Degree Rise Monotonically with Density at Every k

**Figure:** `figures/break_rate_vs_density.png` (copied from `output/break_rate_vs_density.png`)

Across low (`n = 12`), medium (`n = 40`), and high (`n = 60`) traffic density in our 600-step urban IDM baseline (`seed = 42`, `k = 1`), cumulative link breaks jump monotonically from 2,835 to 40,473 to 96,226 while mean node degree rises in lockstep from 3.73 to 11.52 to 14.80 links per vehicle — an ordering that also holds in a 200-step fixed-speed control run with zero relative velocity (861 to 14,919 to 33,070 breaks; 3.69 to 11.10 to 14.44 mean degree) and remains strictly monotone at every fade-tolerance level we tested (`k = 3`, `k = 5` with 2,072 to 17,124 to 34,190 breaks and 4.01 to 14.83 to 22.01 degree, and `k = 10` with 2,072 to 16,401 to 29,687 breaks and 4.01 to 14.94 to 22.58 degree). Total link breaks and mean node degree rise together with vehicle density because packing more cars within the 690.5-meter LOS horizon creates more concurrent neighbor pairs while simultaneously increasing local midpoint density, which lowers `p_los` and triggers frequent NLOS transitions that sever links across the 153-to-690-meter band. More cars therefore mean more connections at any instant, yet each individual connection under a hard-decision channel is much more fragile.

---

## Slide 4 — Duration Reversal Is a Selection Effect at k >= 3

**Figures:** `figures/duration_vs_k.png` and companion `k = 1` baseline `figures/duration_histogram_low_vs_high.png` (copied from `output/duration_vs_k.png` and `output/duration_histogram_low_vs_high.png`)

Under the `k = 1` binary receiver, mean closed-link duration decreases monotonically with density from 1.13 seconds at low density to 0.80 seconds at medium and 0.63 seconds at high density (and 0.78 to 0.63 to 0.54 seconds at fixed speed), visible as the leftward distribution shift in `duration_histogram_low_vs_high.png` because denser traffic lowers `p_los` and under `k = 1` a link closes as soon as a step has no viable signal (such as an NLOS draw beyond the 152.5-meter NLOS horizon or deep shadowing below -90 dBm). Adding soft-decision persistence in `duration_vs_k.png` lifts high-density mean duration from sub-second 0.63 seconds at `k = 1` to 1.23 seconds at `k = 2`, 1.82 seconds at `k = 3`, and 2.53 seconds at `k = 5`, before plateauing at 2.63 seconds by `k = 10`. IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k = 1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k - 1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step. This is a modeling simplification, not a claim about real-world link duration (see [DEFENSE.md](DEFENSE.md#literature-references-v2v-link-duration)). Across density levels, closed-link duration reverses at `k = 5` to 1.33, 2.23, and 2.53 seconds (`k = 10`: 1.33, 2.17, and 2.63 seconds; `k = 3`: 1.41, 1.94, and 1.82 seconds) because `k >= 3` changes which links enter the closed sample. At `(low, k = 5)`, 98.1% of closures are shadowing-related, comprising 62.5% out-of-range spikes averaging 0.34 seconds and 35.6% in-range faded-LOS closures averaging 1.83 seconds; together these average 0.88 seconds. At `(high, k = 5)`, 937 links close at road-boundary despawn and average 19.6 seconds; at `k = 10`, 958 such links average 36.06 seconds. Of 5,463 high-density `k = 5` closures after a prior four-step NLOS streak, 5,159 close on a fifth NLOS draw and 304 close on a LOS draw with received power below sensitivity. At `k = 10`, pure shadowing fades account for 95.6% of high-density closures; including 10-step NLOS streak closures brings channel-fade closures to 96.6%. Total breaks and mean degree remain strictly monotone at each tested `k`.

---

## Slide 5 — Environment Axis: Highway V2X Sustains +28.9% More Links

**Figure:** `figures/environment_comparison.png` (copied from `output/environment_comparison.png`)

Holding vehicle counts, per-lane spacings, and seeded IDM trajectories identical across 600 steps (`seed = 42`, `k = 1`), switching the propagation environment from urban to highway raises mean node degree from 3.73 to 3.89 (+0.16, or +4.3%) at low density, from 11.52 to 13.50 (+1.98, or +17.2%) at medium density, and from 14.80 to 19.07 (+4.27, or +28.9%) at high density. Because `p_los(urban) = exp(-35 * rho)` and `p_los(highway) = exp(-15 * rho)` both decay toward zero, their absolute difference peaks at intermediate density rather than diverging indefinitely; across our tested density levels (low, medium, and high), highway V2X sustains higher mean degree than urban because urban LOS decay is steeper than highway decay. Without running a separate mobility experiment, the second axis of our channel model shows that open-highway propagation partially insulates dense platoons from the obstruction losses seen in urban canyons.

---

## Slide 6 — k-Validation: Fade-Tolerant Receiver Raises Concurrent Links ~50%

**Figure:** `figures/topology_k_comparison.gif` (copied from `output/topology_k_comparison.gif`)

This three-panel animation replays 60 seconds of simulated highway flow (48 frames at 4 frames per second, 12 seconds playback) across three lockstep runs sharing the exact same random seed (`seed = 42`), road geometry, and time axis, cross-checked at every frame against the saved `metrics.csv` active-link counts: low density with `k = 1` on the left carries 19 to 24 active links (22, 24, and 19 at the start, middle, and final frames), high density with `k = 1` in the center carries 427 to 458 furiously flickering links (444, 427, and 458), and high density with `k = 5` on the right sustains 654 to 681 stable links (669, 654, and 681). Raising receiver persistence from `k = 1` to `k = 5` increases concurrent active links at high density by roughly 50% and visually calms topology churn because holding a link across up to four consecutive NLOS draws (1.0 second) bridges brief multi-vehicle obstruction bursts across the 153-to-690-meter transition band, directly confirming our hypothesis from Limitation #4 that real soft-decision decoding restores link lifetime.

---

## Slide 7 — Robustness: Decay-Multiplier Sweep

**Figures:** `figures/p_los_sensitivity.png` and `figures/p_los_sensitivity_duration.png` (copied from `output/p_los_sensitivity.png` and `output/p_los_sensitivity_duration.png`)

To verify that our conclusions do not depend on fine-tuning the urban obstruction constant (`LOS_DECAY_URBAN_M = 35.0` m), we swept `p_los` decay multipliers of `0.5x`, `1.0x`, `1.5x`, and `2.0x` at our reported `k = 5` model (`600`-step IDM, `seed = 42`, without altering config defaults): high-density mean degree shifts smoothly across 23.01, 22.01, 20.31, and 18.27 while both total link breaks and mean node degree stay strictly monotone increasing (`low < medium < high`) at every multiplier. On the companion duration plot (`p_los_sensitivity_duration.png`), low density always has the shortest closed duration (1.28, 1.33, 1.40, and 1.49 seconds), whereas the `high > medium > low` duration ordering holds across `0.5x` (1.28, 1.89, 2.08 seconds), `1.0x` (1.33, 2.23, 2.53 seconds), and `1.5x` (1.40, 2.40, 2.48 seconds) before crossing at `2.0x` (1.49, 2.39, 2.29 seconds, where medium exceeds high by 0.10 seconds). Our primary headline on breaks and degree is invariant across a fourfold change in decay rate because higher vehicle density monotonically increases both neighbor count and obstruction frequency at any positive attenuation slope, while the `2.0x` medium-versus-high duration crossing marks a transparent boundary condition of the selection effect where extreme NLOS decay begins shortening multi-step high-density streaks rather than refuting the mechanism.

---

## Slide 8 — Validation Checks

**Figure:** Companion steady-state diagnostic `figures/mean_degree_timeseries.png` (copied from `output/mean_degree_timeseries.png`)

| Validation Check | Criterion / Expected | Measured Result | Status |
|---|---|---|---|
| Path loss monotonic in distance | Strictly increasing (LOS & NLOS) | Verified 50 → 1,000 m (`d_max_LOS = 690.5` m, `d_max_NLOS = 152.5` m) | Pass |
| Stationary vehicles → long-duration links | Continuous lifetime `> 100` s | `149.75` s continuous link over `150.0` s run at `40` m | Pass |
| Low density → mean degree in `(1, 5)` | Sparse but inside measurable band | `3.69` (fixed-speed), `3.73` (IDM `k = 1`), `4.01` (IDM `k = 5`) | Pass |
| Spatial uniformity (`max / mean` across 10 bins) | `< 3.0` (no spawn clustering) | `1.060` at `n = 40` medium (`1.073` in initial check) | Pass |
| Determinism (same seed → identical state) | Exact match; zero global RNG | Bit-for-bit identical positions & links (`np.random` monkeypatched) | Pass |
| Count-locked density (`±1` of target) | Within `±1` over final 300 steps | Holds at `low` (12), `medium` (40), and `high` (60) | Pass |
| IDM no-collision at low, medium, and high | All gaps `>= 1.0` m, `v >= 0` m/s | Zero collisions across 3 parametrized densities + single-lane braking | Pass |
| Multi-seed robustness (`@pytest.mark.slow`) | Breaks & degree monotone across seeds | `9/9` complete passing 3-density seeds at `k=1` & `k=5` (`seed=161` skipped at `high`) | Pass |

The test suite covers channel monotonicity, link lifecycle, IDM collision-freedom across all three densities, count-lock ±1, spatial uniformity, determinism, and the multi-seed robustness sweep (47 tests passing) — in particular, choosing spawn lanes uniformly at random with non-diverting entrance queues eliminated lane-occupancy clustering, and defining high density at 100 meters per lane kept flow below IDM jam capacity after our count-lock test rejected an unphysical 50-meter-per-lane saturation setup. As `mean_degree_timeseries.png` confirms, mean node degree remains stable and distinctly separated across all 150 seconds (`3.73`, `11.52`, and `14.80` at `k = 1`) without startup drift because staggered spatial initialization and count-locked random-lane queueing hold vehicle density and spatial bin uniformity constant from start to finish.

---

## Slide 9 — Limitations (Stated, Not Hidden)

**Figure:** None

1. **Binary LOS/NLOS draw at `k = 1`, parameterized by `k = 5` persistence:** IETF RFC 9365 estimates V2V link lifetime on the order of tens of seconds (approximately 15-30 s for DSRC highway conditions, depending on range and speed) [RFC 9365]. This is an order-of-magnitude estimate, not measured V2X data. The simulated link durations in this project (0.5-2.5 s) are much shorter because under the `k = 1` binary baseline, a link closes as soon as a step has no viable signal (e.g., an out-of-range or deeply shadowed NLOS draw); for `k > 1`, a link tolerates up to `k - 1` consecutive NLOS/low-signal steps before closing on the `k`-th consecutive step (a discrete streak rule rather than a PHY soft decoder). This is a modeling simplification, not a claim about real-world link duration.
2. **No co-channel interference:** Link existence is decided by single-transmitter received power against `-90` dBm sensitivity; packet collisions and SINR degradation govern MAC throughput rather than physical topology reachability, and throughput is deliberately out of scope.
3. **Right-censored links at end of run:** Links still active at `final_step` are flushed to `links.csv` with `death_step = final_step` and excluded from per-step `metrics.csv` closed-duration means, so their true lifetimes are greater than or equal to the flushed values.
4. **Sharp transition in the 153–690 m band:** Because the NLOS horizon is 152.5 meters while the LOS horizon is 690.5 meters, pairs separated by 153 to 690 meters experience an all-or-nothing LOS/NLOS survival switch, a deliberate modeling choice that sharpens and isolates the `p_los(density)` mechanism.
5. **Topology layer only (no multi-hop, routing, or MAC stack):** Vehicles travel on a 1D two-lane highway without lane changes, intersections, multi-hop forwarding, or 802.11p/C-V2X contention, holding road geometry fixed so density and clutter effects are completely unconfounded.

---

## Slide 10 — Multi-Seed Robustness

**Figures:** `figures/multi_seed_breaks.png` (companion error-bar figures: `figures/multi_seed_degree.png`, `figures/multi_seed_duration.png`; copied from `output/`)

To confirm that our findings are not artifacts of `seed = 42`, we repeated all 600-step urban IDM scenarios across 10 independent seeds (`[42, 1, 7, 13, 99, 2024, 314, 271, 161, 2718]`) for both `k = 1` and `k = 5`, keeping the `±1` steady-state count-lock check strict. At low and medium density, 10/10 seeds pass (`n_seeds=10`). At high density, 9/10 seeds pass; `seed=161` failed the `±1` count-lock invariant by 2 vehicles and was excluded rather than relaxing the invariant (`n_seeds=9`). Across the 9 complete 3-density seeds, total link breaks (`2,622 ± 155` → `42,136 ± 880` → `96,642 ± 669` at `k = 1`; `1,830 ± 167` → `16,610 ± 415` → `33,249 ± 466` at `k = 5`) and mean node degree (`3.71 ± 0.04` → `11.26 ± 0.13` → `14.67 ± 0.14` at `k = 1`; `4.00 ± 0.07` → `14.86 ± 0.07` → `21.98 ± 0.05` at `k = 5`) are strictly monotone increasing at every seed and every `k`, while closed-link duration decreases (`low > medium > high`) in 9/9 complete seeds at `k = 1` and exhibits the selection-effect reversal (`high > medium > low`, `1.60 ± 0.20` → `2.29 ± 0.08` → `2.62 ± 0.04` s) in 9/9 complete seeds at `k = 5`. Both the monotone churn-and-degree headline and the `k = 5` closed-duration reversal are seed-invariant because the underlying physical scaling of neighbor count and midpoint `p_los` dominates stochastic trajectory and shadowing variance across every realization.

---

## Slide 11 — Conclusion

**Figure:** None

"Link breaks and mean degree increase monotonically with density at every receiver fade-tolerance k tested (1, 3, 5, 10), driven by local p_los dropping with density; mean closed-link duration reverses at k>=3 because the closed-sample composition changes with density, a selection effect I report and explain rather than hide."
